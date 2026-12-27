"""Single-token ZONOS3-Mini language model, written for streaming on one GPU.

The reference implementation in Transformers is general (batches, training,
any sequence length) and pays for it: about 1,500 tiny GPU kernels per audio
frame, each launched from Python. On this class of machine (and especially
under WSL2, where a kernel launch costs ~25 microseconds) that launch
overhead, not the arithmetic, is what limits speed.

This module re-states the same maths for exactly one sequence and one token
at a time, on buffers whose addresses never change. That makes a whole step
(embedding, 11 layers, output head, sampling and bookkeeping) capturable as a
CUDA graph, which replays as a single launch. `tools/check_lm.py` compares the
logits against the reference model.

Model layout (from the checkpoint's config):
  * 11 layers, hidden size 1024. Token mixers: gated DeltaNet (linear
    attention with a fixed-size recurrent state) everywhere except layers 3
    and 7, which use ordinary causal attention with rotary positions.
  * Feed-forward: dense in layer 0, a 64-expert top-2 mixture in a 256-d
    latent space in the others.
  * No running residual: the input of every sublayer is a learned softmax mix
    over the embedding and all earlier sublayer outputs ("attention residual").
  * Audio frames are 10 codebooks of 4,096 codes with a one-frame delay per
    codebook; a frame's embedding is the sum of its 10 code embeddings.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import torch
import torch.nn.functional as F

NEG_INF = float("-inf")


@dataclass
class Sampling:
    """Sampling settings of the released checkpoint (generation_config.json)."""

    temperature: float = 0.75
    top_k: int = 80
    top_p: float = 0.69
    repetition_penalty: float = 2.4
    repetition_window: int = 96
    repetition_codebooks: int = 6

    @classmethod
    def from_file(cls, path: Path) -> "Sampling":
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            return cls()
        known = {k: raw[k] for k in cls.__dataclass_fields__ if raw.get(k) is not None}
        return cls(**known)


@dataclass
class _Layer:
    kind: str
    in_norm: torch.Tensor
    post_norm: torch.Tensor
    w: dict[str, torch.Tensor] = field(default_factory=dict)
    state: dict[str, torch.Tensor] = field(default_factory=dict)
    dense: bool = False


def _rms(x: torch.Tensor, weight: torch.Tensor, eps: float) -> torch.Tensor:
    return x * torch.rsqrt(x.square().mean(-1, keepdim=True) + eps) * weight


def _urms(x: torch.Tensor, eps: float) -> torch.Tensor:
    return x * torch.rsqrt(x.square().mean(-1, keepdim=True) + eps)


def _rotate(x: torch.Tensor, cos: torch.Tensor, sin: torch.Tensor) -> torch.Tensor:
    half = x.shape[-1] // 2
    return x * cos + torch.cat((-x[..., half:], x[..., :half]), dim=-1) * sin


class LeanLM:
    """ZONOS3-Mini decoder for one sequence, one token per call."""

    def __init__(
        self,
        model_dir: Path,
        device: torch.device | str = "cuda",
        *,
        max_positions: int = 768,
        max_frames: int = 640,
        sampling: Sampling | None = None,
        expert_dtype: torch.dtype = torch.float16,
    ) -> None:
        from safetensors import safe_open

        self.device = torch.device(device)
        self.cfg = json.loads((Path(model_dir) / "config.json").read_text())
        cfg = self.cfg
        self.hidden = cfg["hidden_size"]
        self.n_layers = cfg["num_hidden_layers"]
        self.n_codebooks = cfg["num_codebooks"]
        self.codebook_size = cfg["codebook_size"]
        self.audio_vocab = self.codebook_size + 2
        self.eos_id = cfg["audio_stream_eos_id"]
        self.bos_id = cfg["audio_stream_bos_id"]
        self.audio_token_id = cfg["audio_token_id"]
        self.speaker_token_id = cfg["speaker_token_id"]
        self.silence_frame = list(cfg["silence_frame"])
        self.softcap = float(cfg["final_logit_softcapping"])
        self.eps = float(cfg["rms_norm_eps"])
        self.qk_eps = float(cfg["qk_norm_eps"])
        self.heads = cfg["num_attention_heads"]
        self.kv_heads = cfg["num_key_value_heads"]
        self.head_dim = cfg["head_dim"]
        self.lin_heads = cfg["linear_num_value_heads"]
        self.lin_kdim = cfg["linear_key_head_dim"]
        self.lin_vdim = cfg["linear_value_head_dim"]
        self.conv_kernel = cfg["linear_conv_kernel_dim"]
        self.max_positions = max_positions
        self.max_frames = max_frames
        self.sampling = sampling or Sampling.from_file(Path(model_dir) / "generation_config.json")
        if cfg["linear_num_key_heads"] != self.lin_heads:
            raise ValueError("grouped linear-attention heads are not supported")

        dev = self.device
        f32 = torch.float32
        with torch.no_grad(), safe_open(str(Path(model_dir) / "model.safetensors"), framework="pt") as st:

            def get(name: str, dtype: torch.dtype = f32) -> torch.Tensor:
                return st.get_tensor(name).to(device=dev, dtype=dtype)

            self.embed_tokens = get("model.embed_tokens.weight")
            self.embed_audio = get("model.embed_audio_tokens.embed_audio_tokens.weight")
            self.speaker_w = get("model.speaker_proj.weight")
            self.speaker_b = get("model.speaker_proj.bias")
            self.depth_queries = get("model.depth_queries")
            self.final_norm = get("model.norm.weight")
            self.head = get("lm_head.weight")

            self.layers: list[_Layer] = []
            for i in range(self.n_layers):
                p = f"model.layers.{i}."
                kind = cfg["layer_types"][i]
                layer = _Layer(kind, get(p + "input_layernorm.weight"), get(p + "post_attention_layernorm.weight"))
                w = layer.w
                if kind == "linear_attention":
                    a = p + "linear_attn."
                    w["qkv"] = get(a + "in_proj_qkv.weight")
                    w["z"] = get(a + "in_proj_z.weight")
                    # the two 4-row projections share one matmul
                    w["ba"] = torch.cat([get(a + "in_proj_b.weight"), get(a + "in_proj_a.weight")])
                    w["conv"] = get(a + "conv1d.weight").squeeze(1).contiguous()
                    w["neg_a"] = -get(a + "A_log").exp()
                    w["dt_bias"] = get(a + "dt_bias")
                    w["norm"] = get(a + "norm.weight")
                    w["out"] = get(a + "out_proj.weight")
                else:
                    a = p + "self_attn."

                    def rope_rows(weight: torch.Tensor) -> torch.Tensor:
                        # The checkpoint stores query/key rows for interleaved rotary pairs
                        # (x0,x1),(x2,x3)...; reorder them to the split-half layout used here.
                        heads = weight.shape[0] // self.head_dim
                        return (
                            weight.view(heads, self.head_dim // 2, 2, weight.shape[1])
                            .transpose(1, 2)
                            .reshape(weight.shape)
                        )

                    w["qkvg"] = torch.cat(
                        [rope_rows(get(a + "q_proj.weight")), rope_rows(get(a + "k_proj.weight")),
                         get(a + "v_proj.weight"), get(a + "g_proj.weight")]
                    )
                    w["temp"] = get(a + "temperature").abs().view(-1, 1)
                    w["o"] = get(a + "o_proj.weight")
                if cfg["mlp_layer_types"][i] == "dense":
                    layer.dense = True
                    w["gate_up"] = torch.cat([get(p + "mlp.gate_proj.weight"), get(p + "mlp.up_proj.weight")])
                    w["down"] = get(p + "mlp.down_proj.weight")
                else:
                    m = p + "mlp."
                    w["router_norm"] = get(m + "gate.norm.weight")
                    w["router"] = get(m + "gate.weight")
                    w["router_bias"] = get(m + "gate.balancing_biases")
                    w["fc1"] = get(m + "fc1_latent_proj.weight")
                    w["fc2"] = get(m + "fc2_latent_proj.weight")
                    # 755M of the model's 897M parameters live here and two experts
                    # per layer are used per token: keep them in half precision.
                    w["x_gate_up"] = get(m + "experts.gate_up_proj", expert_dtype)
                    w["x_down"] = get(m + "experts.down_proj", expert_dtype)
                self.layers.append(layer)

            self._alloc_state()
        self.graph_gen: torch.cuda.CUDAGraph | None = None
        self.graph_prompt: torch.cuda.CUDAGraph | None = None
        self.optimized = False

    # ------------------------------------------------------------------ state

    def _alloc_state(self) -> None:
        dev, f32 = self.device, torch.float32
        L, K = self.max_positions, self.n_codebooks
        n_src = 2 * self.n_layers + 1
        self.pos = torch.zeros(1, dtype=torch.long, device=dev)
        self.gen_idx = torch.zeros(1, dtype=torch.long, device=dev)
        self.src = torch.zeros(n_src, self.hidden, dtype=f32, device=dev)
        self.srcn = torch.zeros(n_src, self.hidden, dtype=f32, device=dev)
        self.prompt_embeds = torch.zeros(L, self.hidden, dtype=f32, device=dev)
        self.frame = torch.full((K,), self.bos_id, dtype=torch.long, device=dev)
        self.out_codes = torch.full((self.max_frames, K), self.bos_id, dtype=torch.long, device=dev)
        self.uniform = torch.rand(self.max_frames, K, 1, dtype=f32, device=dev)
        self.logits = torch.zeros(K, self.audio_vocab, dtype=f32, device=dev)
        rep_k = min(self.sampling.repetition_codebooks, K)
        self.rep_k = rep_k
        self.hist = torch.full((self.sampling.repetition_window, rep_k), self.bos_id, dtype=torch.long, device=dev)
        self.ones_hist = torch.ones(rep_k, self.sampling.repetition_window, dtype=f32, device=dev)
        self.code_offsets = torch.arange(K, device=dev) * self.audio_vocab
        # ids that are never sampled / never penalised
        ids = torch.arange(self.audio_vocab, device=dev)
        self.never = (ids == self.bos_id) | ((ids >= self.codebook_size) & (ids != self.eos_id))
        self.not_code = ids >= self.codebook_size
        self.positions = torch.arange(L, device=dev)
        inv_freq = 1.0 / (
            self.cfg["rope_parameters"]["rope_theta"]
            ** (torch.arange(0, self.head_dim, 2, dtype=f32, device=dev) / self.head_dim)
        )
        freqs = self.positions.to(f32)[:, None] * inv_freq[None]
        emb = torch.cat((freqs, freqs), dim=-1)
        self.cos, self.sin = emb.cos(), emb.sin()
        qkv_dim = 2 * self.lin_heads * self.lin_kdim + self.lin_heads * self.lin_vdim
        for layer in self.layers:
            if layer.kind == "linear_attention":
                layer.state["conv"] = torch.zeros(qkv_dim, self.conv_kernel, dtype=f32, device=dev)
                layer.state["S"] = torch.zeros(self.lin_heads, self.lin_kdim, self.lin_vdim, dtype=f32, device=dev)
            else:
                layer.state["K"] = torch.zeros(self.kv_heads, L, self.head_dim, dtype=f32, device=dev)
                layer.state["V"] = torch.zeros(self.kv_heads, L, self.head_dim, dtype=f32, device=dev)

    @torch.no_grad()
    def reset(self) -> None:
        """Forget the sequence. Attention buffers need no clearing: positions past `pos` are masked."""
        self.pos.zero_()
        self.gen_idx.zero_()
        self.hist.fill_(self.bos_id)
        for layer in self.layers:
            if layer.kind == "linear_attention":
                layer.state["conv"].zero_()
                layer.state["S"].zero_()

    @torch.no_grad()
    def snapshot(self) -> dict:
        """Copy of the sequence state, to resume from later (e.g. a voice's prompt prefix)."""
        n = int(self.pos.item())
        snap: dict = {"pos": n, "layers": []}
        for layer in self.layers:
            if layer.kind == "linear_attention":
                snap["layers"].append((layer.state["conv"].clone(), layer.state["S"].clone()))
            else:
                snap["layers"].append((layer.state["K"][:, :n].clone(), layer.state["V"][:, :n].clone()))
        return snap

    @torch.no_grad()
    def restore(self, snap: dict) -> None:
        n = snap["pos"]
        self.pos.fill_(n)
        self.gen_idx.zero_()
        self.hist.fill_(self.bos_id)
        for layer, (a, b) in zip(self.layers, snap["layers"]):
            if layer.kind == "linear_attention":
                layer.state["conv"].copy_(a)
                layer.state["S"].copy_(b)
            else:
                layer.state["K"][:, :n].copy_(a)
                layer.state["V"][:, :n].copy_(b)

    # ------------------------------------------------------------- embeddings

    @torch.no_grad()
    def embed_text(self, token_ids: list[int]) -> torch.Tensor:
        ids = torch.tensor(token_ids, dtype=torch.long, device=self.device)
        return self.embed_tokens.index_select(0, ids)

    @torch.no_grad()
    def embed_speaker(self, embedding: torch.Tensor) -> torch.Tensor:
        e = embedding.to(self.device, torch.float32).view(1, -1)
        return e @ self.speaker_w.T + self.speaker_b

    def _embed_frame(self, frame: torch.Tensor) -> torch.Tensor:
        return self.embed_audio.index_select(0, frame + self.code_offsets).sum(0)

    @torch.no_grad()
    def embed_frames(self, frames: torch.Tensor) -> torch.Tensor:
        """Embeddings of delayed frames `(n, num_codebooks)`."""
        frames = frames.to(self.device)
        return self.embed_audio[frames + self.code_offsets].sum(1)

    def silence_prefill(self, num_frames: int) -> torch.Tensor:
        """The delayed frames of `num_frames` of silence, as the prompt ends with."""
        frames = torch.tensor(self.silence_frame, dtype=torch.long).repeat(num_frames, 1)
        delayed = torch.arange(num_frames)[:, None] < torch.arange(self.n_codebooks)[None]
        return frames.masked_fill(delayed, self.bos_id)

    # ------------------------------------------------------------------- core

    def _mix(self, n: int, query: torch.Tensor) -> torch.Tensor:
        weights = torch.mv(self.srcn[:n], query).softmax(0)
        return torch.mv(self.src[:n].T, weights)

    def _push(self, n: int, value: torch.Tensor) -> None:
        self.src[n] = value
        self.srcn[n] = _urms(value, self.eps)

    def _delta(self, layer: _Layer, h: torch.Tensor) -> torch.Tensor:
        w, st = layer.w, layer.state
        H, dk, dv = self.lin_heads, self.lin_kdim, self.lin_vdim
        qkv = torch.mv(w["qkv"], h)
        z = torch.mv(w["z"], h).view(H, dv)
        ba = torch.mv(w["ba"], h)
        beta = torch.sigmoid(ba[:H])
        decay = (w["neg_a"] * F.softplus(ba[H:] + w["dt_bias"])).exp()

        conv = st["conv"]
        conv.copy_(torch.cat((conv[:, 1:], qkv[:, None]), dim=1))
        mixed = F.silu((conv * w["conv"]).sum(-1))
        q = mixed[: H * dk].view(H, dk)
        k = mixed[H * dk : 2 * H * dk].view(H, dk)
        v = mixed[2 * H * dk :].view(H, dv)
        q = q * torch.rsqrt(q.square().sum(-1, keepdim=True) + 1e-6) * (dk**-0.5)
        k = k * torch.rsqrt(k.square().sum(-1, keepdim=True) + 1e-6)

        S = st["S"]
        S.mul_(decay[:, None, None])
        # (H, dk, dv) state; k and q index the key axis
        memory = torch.bmm(k[:, None, :], S).squeeze(1)
        delta = (v - memory) * beta[:, None]
        S.add_(k[:, :, None] * delta[:, None, :])
        out = torch.bmm(q[:, None, :], S).squeeze(1)
        out = _rms(out, w["norm"], self.eps) * F.silu(z)
        return torch.mv(w["out"], out.reshape(-1))

    def _attention(self, layer: _Layer, h: torch.Tensor) -> torch.Tensor:
        w, st = layer.w, layer.state
        nq, nk, d = self.heads, self.kv_heads, self.head_dim
        proj = torch.mv(w["qkvg"], h)
        q = proj[: nq * d].view(nq, d)
        k = proj[nq * d : (nq + nk) * d].view(nk, d)
        v = proj[(nq + nk) * d : (nq + 2 * nk) * d].view(nk, d)
        gate = torch.sigmoid(proj[(nq + 2 * nk) * d :])
        cos = self.cos.index_select(0, self.pos)
        sin = self.sin.index_select(0, self.pos)
        q = _rotate(_urms(q, self.qk_eps) * w["temp"], cos, sin)
        k = _rotate(_urms(k, self.qk_eps), cos, sin)
        st["K"].index_copy_(1, self.pos, k[:, None, :])
        st["V"].index_copy_(1, self.pos, v[:, None, :])
        scores = torch.bmm(q.view(nk, nq // nk, d), st["K"].transpose(1, 2)) * (d**-0.5)
        scores = scores.masked_fill(self.positions > self.pos, NEG_INF)
        out = torch.bmm(scores.softmax(-1), st["V"]).reshape(nq, d)
        return torch.mv(w["o"], (out * gate[:, None]).reshape(-1))

    def _experts(self, layer: _Layer, x: torch.Tensor) -> torch.Tensor:
        w = layer.w
        logits = torch.mv(w["router"], _rms(x, w["router_norm"], self.eps))
        biased = logits - w["router_bias"]
        first = biased.argmax(0, keepdim=True)
        second = biased.scatter(0, first, NEG_INF).argmax(0, keepdim=True)
        idx = torch.cat((first, second))
        weights = logits.gather(0, idx).softmax(0)
        latent = torch.mv(w["fc1"], x)
        gate_up = torch.matmul(w["x_gate_up"].index_select(0, idx).float(), latent)
        half = gate_up.shape[-1] // 2
        hidden = F.silu(gate_up[:, :half]) * gate_up[:, half:]
        down = torch.bmm(w["x_down"].index_select(0, idx).float(), hidden[:, :, None]).squeeze(-1)
        return torch.mv(w["fc2"], torch.mv(down.T, weights))

    def _dense(self, layer: _Layer, x: torch.Tensor) -> torch.Tensor:
        gate_up = torch.mv(layer.w["gate_up"], x)
        half = gate_up.shape[0] // 2
        return torch.mv(layer.w["down"], F.silu(gate_up[:half]) * gate_up[half:])

    def _core(self, x: torch.Tensor) -> torch.Tensor:
        """Runs one token embedding through the layers, advancing the sequence state."""
        self._push(0, _urms(x, self.eps))
        n = 1
        dq = self.depth_queries
        for i, layer in enumerate(self.layers):
            h = _rms(self._mix(n, dq[2 * i]), layer.in_norm, self.eps)
            mixed = self._delta(layer, h) if layer.kind == "linear_attention" else self._attention(layer, h)
            self._push(n, mixed)
            n += 1
            h = _rms(self._mix(n, dq[2 * i + 1]), layer.post_norm, self.eps)
            self._push(n, self._dense(layer, h) if layer.dense else self._experts(layer, h))
            n += 1
        self.pos.add_(1)
        return _rms(self._mix(n, dq[-1]), self.final_norm, self.eps)

    def _head(self, h: torch.Tensor) -> torch.Tensor:
        logits = torch.mv(self.head, h).view(self.n_codebooks, self.audio_vocab)
        return self.softcap * torch.tanh(logits / self.softcap)

    def _sample(self, logits: torch.Tensor) -> torch.Tensor:
        """One code per codebook, with the release's processors in their order:
        vocabulary mask, windowed repetition penalty, temperature, top-k, top-p."""
        s = self.sampling
        scores = logits.masked_fill(self.never, NEG_INF)
        if s.repetition_penalty > 1.0 and self.rep_k > 0:
            counts = torch.zeros(self.rep_k, self.audio_vocab, dtype=torch.float32, device=self.device)
            counts.scatter_add_(1, self.hist.T, self.ones_hist)
            seen = (counts > 0) & ~self.not_code
            head = scores[: self.rep_k]
            penalised = torch.where(head > 0, head / s.repetition_penalty, head * s.repetition_penalty)
            scores = torch.cat((torch.where(seen, penalised, head), scores[self.rep_k :]))
        scores = scores / s.temperature
        values, indices = scores.topk(min(s.top_k, self.audio_vocab), dim=-1)
        probs = values.softmax(-1)
        cumulative = probs.cumsum(-1)
        keep = (cumulative - probs) < s.top_p
        probs = torch.where(keep, probs, torch.zeros_like(probs))
        cdf = probs.cumsum(-1)
        u = self.uniform.index_select(0, self.gen_idx)[0] * cdf[:, -1:]
        choice = (cdf <= u).sum(-1, keepdim=True).clamp_(max=values.shape[-1] - 1)
        return indices.gather(-1, choice).squeeze(-1)

    # ------------------------------------------------------------------ steps

    def _prompt_step(self) -> None:
        self._core(self.prompt_embeds.index_select(0, self.pos)[0])

    def _gen_step(self) -> None:
        logits = self._head(self._core(self._embed_frame(self.frame)))
        self.logits.copy_(logits)
        new = self._sample(logits)
        self.out_codes.index_copy_(0, self.gen_idx, new[None])
        if self.rep_k > 0:
            self.hist.copy_(torch.cat((self.hist[1:], new[None, : self.rep_k])))
        self.frame.copy_(new)
        self.gen_idx.add_(1)

    @torch.no_grad()
    def compile(self, optimize: bool = False) -> None:
        """Captures both steps as CUDA graphs (GPU only). Safe to call again.

        With `optimize`, the steps first go through `torch.compile`, which
        fuses the element-wise arithmetic into far fewer kernels (about 2.2x
        faster per frame here). That costs ~1 minute the first time and ~15 s
        from its disk cache afterwards, which is why the engine starts on the
        plain graphs and swaps to an optimised `shadow()` when it is ready.
        """
        if self.device.type != "cuda":
            return
        prompt_step, gen_step = self._prompt_step, self._gen_step
        if optimize:
            prompt_step = torch.compile(prompt_step, fullgraph=True)
            gen_step = torch.compile(gen_step, fullgraph=True)
        for _ in range(3):  # compile, and let cuBLAS and the allocator settle before capture
            prompt_step()
            gen_step()
        torch.cuda.synchronize()
        graph_prompt, graph_gen = torch.cuda.CUDAGraph(), torch.cuda.CUDAGraph()
        with torch.cuda.graph(graph_prompt):
            prompt_step()
        with torch.cuda.graph(graph_gen):
            gen_step()
        self.graph_prompt, self.graph_gen = graph_prompt, graph_gen
        self.optimized = optimize
        self.reset()

    def shadow(self) -> "LeanLM":
        """A second model on the same weights with its own sequence state (a few MB).

        Lets one instance be compiled in the background while another serves.
        State saved with `snapshot()` can be restored into either.
        """
        twin = object.__new__(LeanLM)
        twin.__dict__.update(self.__dict__)
        twin.layers = [
            _Layer(layer.kind, layer.in_norm, layer.post_norm, layer.w, {}, layer.dense) for layer in self.layers
        ]
        with torch.no_grad():
            twin._alloc_state()
        twin.graph_gen = twin.graph_prompt = None
        twin.optimized = False
        return twin

    # ------------------------------------------------------------------ usage

    @torch.no_grad()
    def feed(self, embeds: torch.Tensor) -> None:
        """Runs prompt embeddings `(n, hidden)` through the model."""
        n = embeds.shape[0]
        if n == 0:
            return
        start = int(self.pos.item())
        if start + n >= self.max_positions:
            raise ValueError("prompt too long")
        self.prompt_embeds[start : start + n] = embeds
        if self.graph_prompt is not None:
            for _ in range(n):
                self.graph_prompt.replay()
        else:
            for _ in range(n):
                self._prompt_step()

    @torch.no_grad()
    def start(self, last_frame: torch.Tensor, seed: int | None = None) -> None:
        """Arms generation: `last_frame` is the prompt's final (delayed) audio frame."""
        self.frame.copy_(last_frame.to(self.device))
        if seed is not None:
            gen = torch.Generator(device=self.device).manual_seed(seed)
            self.uniform.copy_(torch.rand(self.uniform.shape, generator=gen, device=self.device))
        else:
            self.uniform.uniform_()

    @torch.no_grad()
    def allow_end(self, allowed: bool) -> None:
        """Whether the model may end the audio from the next frame on.

        Changes the vocabulary mask in place: the captured graphs read it at every step.
        """
        self.never[self.eos_id] = not allowed

    @torch.no_grad()
    def generate(self, steps: int) -> None:
        """Queues `steps` frames. Returns immediately on GPU; `read` waits for them."""
        if self.graph_gen is not None:
            for _ in range(steps):
                self.graph_gen.replay()
        else:
            for _ in range(steps):
                self._gen_step()

    @torch.no_grad()
    def read(self, start: int, stop: int) -> torch.Tensor:
        """Generated delayed frames `[start, stop)` on the CPU (blocks until they exist)."""
        return self.out_codes[start:stop].cpu()

    @torch.no_grad()
    def step_logits(self, frame: torch.Tensor) -> torch.Tensor:
        """Teacher-forced step without sampling, for checks against the reference model."""
        return self._head(self._core(self._embed_frame(frame.to(self.device)))).clone()

    def room(self) -> int:
        """How many more positions fit in the attention buffers."""
        return self.max_positions - int(self.pos.item()) - 1

    def frames_per_second(self) -> float:
        return 15.0

    def describe(self) -> dict:
        return {
            "layers": self.n_layers,
            "hidden": self.hidden,
            "max_positions": self.max_positions,
            "max_frames": self.max_frames,
            "graphs": self.graph_gen is not None,
            "optimized": self.optimized,
            "sampling": self.sampling.__dict__,
            "sqrt_head_dim": math.sqrt(self.head_dim),
        }
