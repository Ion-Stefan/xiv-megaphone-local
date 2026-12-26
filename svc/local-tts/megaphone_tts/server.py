"""HTTP API of the local speech server. Everything happens on this machine.

    POST   /tts/stream          -> {"streamId", "gain", "sampleRate", "voice"}   synthesis starts here
    GET    /tts/stream/{id}     -> audio as it is synthesised (?format=pcm|wav|mp3, mp3 by default)
    DELETE /tts/stream/{id}     -> stop synthesising a line nobody will hear
    POST   /tts/speak           -> audio in one round trip (same body as /tts/stream)
    GET    /health /voices /voices/resolve /metrics
    PUT    /voices/{id}/clip    <- an audio file: that voice now speaks like the recording
    DELETE /voices/{id}/clip    -> back to the voice it was

There are no accounts, credits or telemetry: the app talks to this server and to nothing else.
"""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from . import __version__, textproc, uploads
from .audio import make_encoder
from .config import settings
from .engines import load_engine
from .streams import Line, Synthesizer
from .voices import VOICE_ID, Voice, VoiceLibrary

log = logging.getLogger("megaphone.server")


class State:
    synth: Synthesizer | None = None
    voices: VoiceLibrary | None = None
    started: float = 0.0
    ready: bool = False               # model loaded, compiled and warm
    error: str | None = None
    loaded: asyncio.Event | None = None
    boot_seconds: float | None = None
    primed: int = 0                   # voices whose prompt state is ready
    to_prime: int = 0
    standins: dict | None = None      # the model's own voices, for rebuilding the library
    chores: threading.Event | None = None      # set when an upload wants finishing
    #: Where uploaded voices stand: "idle", "waiting" (for graphics memory) or "encoding".
    upload_state: str = "idle"
    upload_note: str = ""
    upload_failed: set | None = None  # (clip, mtime) the encoder could not handle


S = State()

_LANGUAGES = {
    "english": "en", "japanese": "ja", "german": "de", "french": "fr", "korean": "ko",
    "chinese": "zh", "chinesesimplified": "zh", "chinesetraditional": "zh", "spanish": "es",
}


def _language(value: object) -> str:
    """TextToTalk sends the client language as a word ("English"); the model wants a code."""
    raw = str(value or "").strip().lower().replace(" ", "").replace("_", "")
    if not raw:
        return "en"
    return _LANGUAGES.get(raw, raw[:2] if raw[:2].isalpha() else "en")


def _prime_voices() -> None:
    """Works out every voice's prompt state in the background, whenever nobody is speaking.

    The results are kept on disk, so this is real work only the first time a
    voice is seen; afterwards the first line in any voice starts as fast as the
    hundredth.
    """
    synth, lib = S.synth, S.voices
    assert synth is not None and lib is not None
    t0 = time.perf_counter()
    default = lib.groups.get(lib.default_group, [])
    ordered = list(dict.fromkeys([*default, *lib.voices.values()]))
    S.to_prime = len(ordered)
    todo = ordered
    while todo and not synth._stop:
        later = []
        for v in todo:
            while synth.busy and not synth._stop:
                time.sleep(0.2)
            if synth._stop:
                return
            try:
                if synth.engine.prime(synth.voice_state(v)):
                    S.primed += 1
                else:
                    later.append(v)
                    time.sleep(0.25)
            except Exception:
                log.exception("could not prepare voice %s", v.id)
                S.primed += 1
        todo = later
    log.info("%d voices ready in %.1f s", len(ordered), time.perf_counter() - t0)

    # Then measure how loud the model speaks in each voice, so that a voice's very
    # first line already comes out at the common level. Once per voice, ever.
    t0 = time.perf_counter()
    todo = [v for v in ordered if not synth.has_level(v)]
    measured = len(todo)
    while todo and not synth._stop:
        later = []
        for v in todo:
            # Not in the middle of a conversation: wait for a quiet moment.
            quiet = time.perf_counter()
            while not synth._stop and (synth.busy or time.perf_counter() - quiet < 1.0):
                if synth.busy:
                    quiet = time.perf_counter()
                time.sleep(0.1)
            if synth._stop:
                return
            try:
                if not synth.calibrate(v):
                    later.append(v)
            except Exception:
                log.exception("could not measure the level of voice %s", v.id)
        todo = later
    if measured:
        log.info("loudness of %d voices measured in %.1f s", measured, time.perf_counter() - t0)


def _quiet_moment(synth: Synthesizer, seconds: float = 1.0) -> bool:
    """Waits until nobody has been speaking for a while. False if the server is stopping."""
    quiet = time.perf_counter()
    while not synth._stop and (synth.busy or time.perf_counter() - quiet < seconds):
        if synth.busy:
            quiet = time.perf_counter()
        time.sleep(0.1)
    return not synth._stop


def _encoder_fits() -> tuple[bool, str]:
    """Whether the codec's encoder can be run beside the model right now, and if not, why."""
    try:
        import torch

        if not torch.cuda.is_available():
            return False, "no graphics card is available to the speech server"
        free, _ = torch.cuda.mem_get_info()
    except Exception as e:
        return False, f"graphics memory could not be read ({e})"
    need = 4.3
    if free < need * 2**30:
        return False, (f"{free / 2**30:.1f} GB of graphics memory is free and {need} GB is needed: "
                       "close the game to finish")
    return True, ""


def _finish_uploads() -> None:
    """Brings uploaded voices as far as they can go right now.

    A new upload first gets its level measured, which makes it usable (from its
    speaker embedding). The full-quality prompt needs the codec's encoder, a few
    gigabytes that do not fit beside the game: it is run, as a separate process,
    once the graphics card has room, and the voice is then prepared afresh.
    """
    synth, lib = S.synth, S.voices
    assert synth is not None and lib is not None
    mine = [v for v in lib.voices.values() if v.source == "upload"]
    for v in mine:
        if synth.has_level(v) or not _quiet_moment(synth):
            continue
        try:
            synth.engine.prime(synth.voice_state(v))
            synth.calibrate(v)
        except Exception:
            log.exception("could not prepare uploaded voice %s", v.id)
    failed = S.upload_failed if S.upload_failed is not None else set()
    todo = [v for v in mine if not uploads.is_encoded(v.path)
            and (str(v.path), v.path.stat().st_mtime_ns) not in failed]
    if not todo or synth.engine.name != "zonos3":
        S.upload_state, S.upload_note = "idle", ""
        return
    fits, why = _encoder_fits()
    if not fits or synth.busy:
        S.upload_state, S.upload_note = "waiting", why
        return
    S.upload_state, S.upload_note = "encoding", ""
    names = sorted({v.path.stem for v in todo})
    log.info("encoding uploaded voices: %s", ", ".join(names))
    root = settings.voices_dir.parent
    try:
        done = subprocess.run(
            [sys.executable, str(root / "tools" / "encode_voices.py"), "--half", "--device", "cuda",
             "--voices", str(settings.voices_dir), "--models", str(settings.models_dir),
             "--only", ",".join(names)],
            cwd=str(root), capture_output=True, text=True, timeout=900)
        code, out = done.returncode, (done.stdout + done.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        code, out = 1, str(e)
    if code == 2:                                   # the encoder found too little memory after all
        S.upload_state, S.upload_note = "waiting", out.splitlines()[-1] if out else ""
        return
    for v in todo:
        if uploads.is_encoded(v.path):
            synth.forget(v.id)                      # prepared afresh, now from the encoded clip
        else:
            failed.add((str(v.path), v.path.stat().st_mtime_ns))
            log.warning("could not encode uploaded voice %s: %s", v.id, out[-400:])
    S.upload_failed = failed
    S.upload_state, S.upload_note = "idle", ""
    S.chores.set()                                  # one more pass: prepare the encoded voices


def _background() -> None:
    """Everything done behind the scenes, in one thread so two jobs never share the engine."""
    synth = S.synth
    assert synth is not None and S.chores is not None
    _prime_voices()
    while not synth._stop:
        try:
            _finish_uploads()
        except Exception:
            log.exception("finishing uploaded voices failed")
        # Woken by an upload; otherwise look again now and then while one waits for memory.
        S.chores.wait(timeout=20.0 if S.upload_state == "waiting" else 3600.0)
        S.chores.clear()


def _load() -> None:
    """Everything slow, off the event loop: model, voices, a warm-up line."""
    t0 = time.perf_counter()
    engine = load_engine(settings)
    S.standins = engine.builtin_voices()
    S.voices = VoiceLibrary.load(settings.voices_dir, standins=S.standins)
    own = sum(1 for v in S.voices.voices.values() if v.source == "clip")
    log.info("voice library: %d voices in %d groups (%d from reference clips, %d stand-ins)",
             len(S.voices), len(S.voices.groups), own, len(S.voices) - own)
    cache_dir = settings.cache_dir / engine.name if settings.disk_cache else None
    S.synth = Synthesizer(engine, cache_mb=settings.cache_mb, cache_dir=cache_dir,
                          target_lufs=settings.target_lufs, stream_ttl=settings.stream_ttl)
    if len(S.voices):
        default = S.voices.resolve().voice
        engine.warmup(S.synth.voice_state(default))
        S.synth.calibrate(default, background=False)      # so there is a level to start from
    S.boot_seconds = time.perf_counter() - t0
    log.info("ready after %.1f s", S.boot_seconds)


async def _boot() -> None:
    assert S.loaded is not None
    try:
        await asyncio.to_thread(_load)
        S.ready = True
    except Exception as e:
        log.exception("could not start the speech engine")
        S.error = f"{type(e).__name__}: {e}"
    finally:
        S.loaded.set()
    if S.ready and settings.preload_voices and S.voices is not None and len(S.voices):
        S.chores = threading.Event()
        threading.Thread(target=_background, name="background", daemon=True).start()


@asynccontextmanager
async def lifespan(app: Starlette):
    """The HTTP server answers at once; the model loads behind it and requests wait for it."""
    S.started = time.time()
    S.loaded = asyncio.Event()
    boot = asyncio.create_task(_boot())
    yield
    boot.cancel()
    if S.synth is not None:
        S.synth.shutdown()


async def _engine_ready() -> JSONResponse | None:
    """Waits for the model. Returns an error response when it could not be loaded."""
    assert S.loaded is not None
    if not S.loaded.is_set():
        try:
            await asyncio.wait_for(S.loaded.wait(), timeout=300)
        except asyncio.TimeoutError:
            return JSONResponse({"error": "the speech engine is still starting"}, status_code=503)
    if S.error or S.synth is None:
        return JSONResponse({"error": S.error or "the speech engine is not running"}, status_code=503)
    return None


# ------------------------------------------------------------------- TTS
def _submit(body: dict) -> tuple[Line, str]:
    is_chat = (body.get("audioClass") or "").lower() == "chat" or body.get("source") == "Chat"
    text = textproc.normalize(str(body.get("text") or ""), chat=is_chat)
    if S.synth.engine.streaming:
        # A streaming engine speaks from the first frames of a unit, so nothing is
        # gained by cutting a line up. One take per line keeps volume, pace and tone
        # the same across its sentences; only very long lines are split.
        units = textproc.chunk(text, max_chars=settings.max_chunk_chars, whole=True)
    else:
        units = textproc.chunk(text, max_chars=settings.max_chunk_chars,
                               first_max_chars=settings.first_chunk_chars)
    res = S.voices.resolve(
        speaker=body.get("speaker"), race=body.get("race"), gender=body.get("gender"),
        body_type=body.get("bodyType"), model_chara_id=body.get("modelCharaId"),
        overrides=body.get("voiceOverrides") or {},
    )
    forced = body.get("voice")
    if forced:
        v = S.voices.lookup(str(forced), str(body.get("speaker") or ""))
        if v is not None:
            res.voice, res.reason = v, "request"
    try:
        speed = float(body.get("speakingRate") or body.get("speed") or 1.0)
    except (TypeError, ValueError):
        speed = 1.0
    speed = min(2.0, max(0.5, speed))
    line = S.synth.submit(units, res.voice, speed, _language(body.get("language")))
    log.info("say %s speaker=%r race=%r gender=%r -> %s (%s) %r", line.id[:8], body.get("speaker"),
             body.get("race"), body.get("gender"), res.voice.id, res.reason, text[:80])
    return line, res.reason


async def _audio(request: Request, line: Line, fmt: str) -> AsyncIterator[bytes]:
    enc = make_encoder(fmt, line.sample_rate, settings.mp3_bitrate)
    line.readers += 1
    line.fetched = True
    finished = False
    try:
        head = enc.header()
        if head:
            yield head
        sent = False
        async for block in line.read():
            # Encode the opening of the line in small pieces so its first bytes leave
            # at once instead of after the whole block has been compressed.
            at = 0
            while at < len(block):
                n = 16384 if sent else 2304
                data = enc.feed(block[at : at + n])
                at += n
                if data:
                    sent = True
                    yield data
        tail = enc.finish()
        if tail:
            yield tail
        finished = True
    finally:
        line.readers -= 1
        # The listener went away mid-line (dialogue skipped): stop synthesising it.
        if not finished and line.readers == 0 and not line.done:
            S.synth.cancel(line.id)


def _audio_response(request: Request, line: Line) -> Response:
    fmt = (request.query_params.get("format") or "mp3").lower()
    try:
        media = make_encoder(fmt, line.sample_rate).media_type
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    headers = {
        "Cache-Control": "no-store",
        "X-Sample-Rate": str(line.sample_rate),
        "X-Channels": "1",
        "X-Voice": line.voice.id,
        "X-Accel-Buffering": "no",
    }
    if media == "audio/L16":
        media = f"audio/L16;rate={line.sample_rate};channels=1"
    return StreamingResponse(_audio(request, line, fmt), media_type=media, headers=headers)


async def create_stream(request: Request) -> Response:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    if (problem := await _engine_ready()) is not None:
        return problem
    try:
        line, reason = _submit(body)
    except LookupError as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    try:
        gain = float(body.get("volume") if body.get("volume") is not None else 1.0)
    except (TypeError, ValueError):
        gain = 1.0
    return JSONResponse({
        "streamId": line.id, "gain": gain, "voice": line.voice.id, "reason": reason,
        "cached": line.cached, "sampleRate": line.sample_rate,
    })


async def get_stream(request: Request) -> Response:
    if S.synth is None:
        return JSONResponse({"error": "unknown or expired stream"}, status_code=404)
    line = S.synth.lines.get(request.path_params["stream_id"])
    if line is None:
        return JSONResponse({"error": "unknown or expired stream"}, status_code=404)
    return _audio_response(request, line)


async def delete_stream(request: Request) -> Response:
    ok = S.synth is not None and S.synth.cancel(request.path_params["stream_id"])
    return JSONResponse({"cancelled": ok}, status_code=200 if ok else 404)


async def speak(request: Request) -> Response:
    """One round trip: body in, audio out. GET with ?text=&speaker= also works."""
    if request.method == "GET":
        body: dict = dict(request.query_params)
    else:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "body must be JSON"}, status_code=400)
    if (problem := await _engine_ready()) is not None:
        return problem
    try:
        line, _ = _submit(body)
    except LookupError as e:
        return JSONResponse({"error": str(e)}, status_code=503)
    return _audio_response(request, line)


# ------------------------------------------------------------ inspection
async def health(request: Request) -> Response:
    out: dict = {"ok": S.error is None, "ready": S.ready, "version": __version__, "error": S.error,
                 "uptime_s": round(time.time() - S.started, 1)}
    if S.synth is not None and S.voices is not None:
        out.update(engine=S.synth.engine.info(), voices=len(S.voices), boot_seconds=S.boot_seconds,
                   voices_primed=S.primed, voices_to_prime=S.to_prime)
    return JSONResponse(out)


def _group_info(gid: str) -> dict:
    lib, synth = S.voices, S.synth
    variants = lib.groups[gid]

    def one(v: Voice) -> dict:
        return {
            "id": v.id, "source": v.source, "replaces": v.replaces,
            # an upload speaks from its speaker embedding ("quick") until its clip is encoded
            "quality": "quick" if v.source == "upload" and not uploads.is_encoded(v.path) else "full",
            "lufs": round(synth.voice_level(v), 1) if synth.has_level(v) else None,
        }

    ids = {v.id for v in variants}
    return {
        "id": gid, "kind": variants[0].kind, "source": variants[0].source,
        **lib.meta.get(gid, {}),
        "variants": [v.id for v in variants],
        "voices": [one(v) for v in variants],
        "primary": variants[lib.primary.get(gid, 0)].id,
        "speakers": sorted(n for n, g in lib.speakers.items() if g == gid or g in ids),
        # one more voice can be added to a pool as <id>_<next number> (a character has one voice)
        "next": f"{gid}_{len(variants) + 1}" if len(variants) < 9 and variants[0].kind == "pool"
                and f"{gid}_{len(variants) + 1}" not in lib.voices else None,
    }


async def list_voices(request: Request) -> Response:
    if (problem := await _engine_ready()) is not None:
        return problem
    waiting = sum(1 for v in S.voices.voices.values()
                  if v.source == "upload" and not uploads.is_encoded(v.path))
    return JSONResponse({
        "default": S.voices.default_group,
        "groups": [_group_info(gid) for gid in S.voices.groups],
        "uploads": {"waiting": waiting, "state": S.upload_state, "note": S.upload_note},
    })


def _reload_voices() -> None:
    """Reads the library again and drops what was prepared for voices whose clip changed."""
    old = S.voices
    new = VoiceLibrary.load(settings.voices_dir, standins=S.standins)
    for vid, v in old.voices.items():
        if vid not in new.voices or new.voices[vid].path != v.path:
            S.synth.forget(vid)
    S.voices = new
    if S.chores is not None:
        S.chores.set()


def _upload_target(voice_id: str) -> str | None:
    """The group an upload for ``voice_id`` belongs to; None if there is no such place."""
    m = VOICE_ID.match(voice_id)
    lib = S.voices
    if not m or m[1] not in lib.groups or lib.groups[m[1]][0].kind == "custom":
        return None
    gid = m[1]
    if voice_id in lib.voices or voice_id == _group_info(gid)["next"]:
        return gid
    return None


async def put_voice_clip(request: Request) -> Response:
    """Replaces a voice's clip with the uploaded audio file (the request body), or adds a voice."""
    if (problem := await _engine_ready()) is not None:
        return problem
    voice_id = request.path_params["voice_id"]
    gid = _upload_target(voice_id)
    if gid is None:
        return JSONResponse({"error": f"there is no voice {voice_id!r} to replace"}, status_code=404)
    try:
        if int(request.headers.get("content-length") or 0) > uploads.MAX_BYTES:
            raise uploads.ClipError("The file is too large (64 MB at most).")
        data = await request.body()
        await asyncio.to_thread(uploads.store, settings.voices_dir, voice_id, data)
    except uploads.ClipError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    await asyncio.to_thread(_reload_voices)
    try:
        # Work out the voice now, so that its first line does not have to wait for it.
        await asyncio.to_thread(S.synth.voice_state, S.voices.voices[voice_id])
    except Exception as e:
        log.exception("uploaded clip for %s could not be turned into a voice", voice_id)
        await asyncio.to_thread(uploads.remove, settings.voices_dir, voice_id)
        await asyncio.to_thread(_reload_voices)
        return JSONResponse({"error": f"The recording could not be turned into a voice ({type(e).__name__})."},
                            status_code=500)
    log.info("voice %s now speaks from an uploaded clip", voice_id)
    return JSONResponse({"voice": voice_id, "group": _group_info(gid)})


async def delete_voice_clip(request: Request) -> Response:
    """Removes a voice's uploaded clip: the voice goes back to what it was (an added one disappears)."""
    if (problem := await _engine_ready()) is not None:
        return problem
    voice_id = request.path_params["voice_id"]
    m = VOICE_ID.match(voice_id)
    if not m or not await asyncio.to_thread(uploads.remove, settings.voices_dir, voice_id):
        return JSONResponse({"error": f"voice {voice_id!r} has no uploaded clip"}, status_code=404)
    await asyncio.to_thread(_reload_voices)
    log.info("uploaded clip for voice %s removed", voice_id)
    gid = m[1]
    return JSONResponse({"voice": voice_id, "group": _group_info(gid) if gid in S.voices.groups else None})


async def resolve_voice(request: Request) -> Response:
    if (problem := await _engine_ready()) is not None:
        return problem
    q = request.query_params
    mid = q.get("modelCharaId")
    res = S.voices.resolve(speaker=q.get("speaker"), race=q.get("race"), gender=q.get("gender"),
                           body_type=q.get("bodyType"), model_chara_id=int(mid) if mid else None)
    return JSONResponse({"voice": res.voice.id, "reason": res.reason})


async def metrics(request: Request) -> Response:
    if S.synth is None:
        return JSONResponse({"error": "the speech engine is still starting"}, status_code=503)
    return JSONResponse(S.synth.metrics())


routes = [
    Route("/tts/stream", create_stream, methods=["POST"]),
    Route("/tts/stream/{stream_id}", get_stream, methods=["GET"]),
    Route("/tts/stream/{stream_id}", delete_stream, methods=["DELETE"]),
    Route("/tts/speak", speak, methods=["GET", "POST"]),
    Route("/health", health),
    Route("/voices", list_voices),
    Route("/voices/{voice_id}/clip", put_voice_clip, methods=["PUT", "POST"]),
    Route("/voices/{voice_id}/clip", delete_voice_clip, methods=["DELETE"]),
    Route("/voices/resolve", resolve_voice),
    Route("/metrics", metrics),
]

app = Starlette(
    routes=routes,
    lifespan=lifespan,
    middleware=[Middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
        expose_headers=["X-Sample-Rate", "X-Channels", "X-Voice"], max_age=86400,
    )],
)


def main() -> None:
    import sys

    import uvicorn

    # The synthesis thread and the HTTP loop hand audio to each other constantly;
    # the default 5 ms thread switch interval would add that much to every hand-over.
    sys.setswitchinterval(0.0005)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname).1s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    uvicorn.run(app, host=settings.host, port=settings.port, log_level="warning",
                loop="uvloop", http="httptools", access_log=False, timeout_keep_alive=120)


if __name__ == "__main__":
    main()
