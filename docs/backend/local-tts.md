# Speech server (`svc/local-tts`)

A small HTTP server that turns dialogue lines into speech on this computer's GPU and
streams the audio while it is being generated. The desktop app is its only client.
It makes no outgoing connections (Hugging Face access is switched off at start-up).

## Model

| Part | What | Notes |
|------|------|-------|
| Language model | ZONOS3-Mini (Apache-2.0), `models/zonos3-hf` | Run by `engines/zonos3_lm.py`: one CUDA graph per token step, compiled with `torch.compile` (cached in `cache/inductor`) |
| Codec | ZAC-1, `models/zac-1` | 44.1 kHz, 15 frames per second, 10 codebooks. Only the decoder is loaded by the server |
| Voices | Reference clips in `voices/audio` | Each clip is encoded once into codec frames (`voices/encoded`) and used as the prompt the model continues from |

The model is not fine-tuned. A voice is "learned" by prompting: the encoded reference
clip is fed to the model in front of the text, and the model continues in that voice.
The prompt state of every voice is computed once and kept (GPU memory for the 32 most
recent, `cache/zonos3-prefix` on disk for all), so a line starts from the text.

## Voices

`voices/roster.json` lists every voice with the description and sample line that were
given to ElevenLabs voice design. Each design returns three previews; type voices
keep all three as variants (`<id>_1..3.mp3`), named characters keep one
(`<id>_1.mp3`). All 55 entries made this way have recordings. A recording longer
than 16 s is cut at a pause when it is encoded.

- **pool** voices: one per playable race and gender, plus elders and creature types.
  An NPC is pinned to one variant by a hash of its name, so the same NPC always
  sounds the same and a crowd does not share one voice.
- **named** voices: bound to specific characters through `speakers`.
- The voices of children and teenagers (`child_m`, `child_f`) are made on this
  computer, because ElevenLabs does not generate children's voices. Each entry's
  `made_from` names three recordings of light adult voices and a `raise` ratio for
  each; `tools/derive_voices.py` raises pitch and resonances together by that ratio,
  which is how a smaller, younger speaker sounds, keeps the pace, and writes
  `voices/audio/child_*_<n>.flac`. A higher ratio gives a younger child. After a
  change: run the tool, then encode (below).
- An entry without clips can `borrow` another entry's clips.
- An entry without clips and without `borrow` gets a **stand-in**: one of the voices
  shipped with the model, matched by gender and fixed per entry.
- `voices/rules.json` maps exact names, name patterns and ModelChara ids to voices.
- `voices/custom/<name>.wav` + `<name>.txt` (transcript) adds your own voice for the
  speaker called `<name>` (lower case, as the game shows it: `edmont.wav`,
  `feo ul.wav`). It wins over a roster character and over a rule for the same name.
- `voices/uploads/<voice id>.wav` holds recordings uploaded from the app's Voices
  page (see below). One takes the place of the voice with that id, whatever it was
  before; an id one past the last voice of a pool adds a voice to it.

Players (party chat and the other chat channels TextToTalk sends) get a voice the
same way as NPCs: by race and gender when the plugin could look the player up,
by gender alone, or from the narrator voices, and always the same one for the same
name. A preset override for the player's name wins.

Resolution order for a line: preset override for that speaker → named voice / rule →
preset `male`/`female` override → body type → race + gender → gender → preset
`default` override → narrator.

A speaker's name is matched as the game shows it, then without a title in front
(`Ser`, `Lord`, `Count`, `Archbishop`, `Master` and the like), then by its first word,
so "Count Edmont de Fortemps" finds the voice for `edmont`.

Body type is what TextToTalk reports for the speaker: `Youth` (the game's child
body, which children and teenagers have) selects the children's voices, `Elder` the
elders'; `Adult` and `Unknown` go on to race and gender.

### Uploaded voices

`PUT /voices/{id}/clip` takes an audio file (WAV, MP3, FLAC or OGG; at least 3 s of
sound, the first 30 s are used). It is trimmed, levelled and stored as
`voices/uploads/<id>.wav`, and the voice speaks from it at once:

- **Quick version.** The server works out the recording's speaker embedding (a small
  model, on the CPU) during the upload. That is enough to speak in the voice.
- **Full version.** The model follows a voice best when it is prompted with the
  recording itself, as codec frames. Those come from the codec's encoder, which needs
  about 2.7 GB of graphics memory in half precision and so does not fit beside the
  game. The server runs `tools/encode_voices.py --half` for the waiting uploads by
  itself once 4.3 GB are free, then prepares the voice afresh. On an 8 GB card that
  does not happen even with the game closed (3.5 GB were free); there, stop the
  server and run the tool by hand. `GET /voices` reports this under `uploads`
  (`waiting`, `state`: `idle` / `waiting` / `encoding`, `note`).

`DELETE /voices/{id}/clip` removes the recording; the voice is what it was before.
Either way the voice's prompt state and measured loudness are discarded and worked
out again in the background.

Adding clips by hand:

```bash
.venv/bin/python tools/fetch_previews.py     # downloads previews recorded in voices/audio/manifest.json
# stop the server first: the encoder needs about 6.5 GB of GPU memory
.venv/bin/python tools/encode_voices.py      # writes voices/encoded/*.safetensors
```

## HTTP API

| Route | Purpose |
|-------|---------|
| `POST /tts/stream` | Body: `text`, `speaker`, `race`, `gender`, `bodyType`, `modelCharaId`, `language`, `voiceOverrides`, `volume`, `speakingRate`, and optionally `voice` to speak in exactly that voice. Synthesis starts immediately. Returns `{ streamId, gain, sampleRate, voice }` |
| `GET /tts/stream/{id}?format=pcm\|wav\|mp3` | The audio, sent as it is generated. `pcm` is 16-bit little-endian mono at `sampleRate` |
| `DELETE /tts/stream/{id}` | Stop generating a line nobody will hear |
| `GET\|POST /tts/speak` | Same parameters, audio in one round trip (handy with `curl`) |
| `GET /health` | `ready`, `error`, engine and GPU details, voices loaded |
| `GET /voices` | The voice library: groups with race, gender or type, and per voice its `source` (`clip`, `standin`, `upload`), `quality` (`full`, `quick`) and measured loudness; plus the state of uploads |
| `GET /voices/resolve` | Which voice a speaker would get |
| `PUT /voices/{id}/clip` | Body: an audio file. That voice now speaks like the recording (or the file is added as a new voice of the pool). `422` with a reason when the file cannot be used |
| `DELETE /voices/{id}/clip` | Remove the uploaded recording |
| `GET /metrics` | Time-to-first-audio and speed of recent lines |

A dialogue line is spoken in **one take**: all its sentences go to the model together
(up to `MEGAPHONE_MAX_CHUNK_CHARS`, 300 by default; longer lines are cut into a few
even parts at sentence ends). Separate takes per sentence start a little sooner but
each has its own volume, pace and tone, which is audible at every full stop. Audio
is streamed from the first frames of the take either way.

### Loudness

Every line is brought to the same loudness, `MEGAPHONE_TARGET_LUFS` (-21 LUFS by
default), measured the way broadcast does it (ITU-R BS.1770: weighted like the ear,
pauses left out). This matters because the model speaks up to 8 dB louder in one
voice than in another, and a decibel or two louder or quieter from take to take.

- **Per voice.** After start-up the server speaks three sentences in each voice, in
  quiet moments in the background, and notes how loud they came out
  (`cache/<engine>/voice-levels.json`, once per voice, about five seconds each). A
  line that arrives meanwhile is not kept waiting: the measurement stops within a
  few frames. Every real line refines the figure.
- **Per line.** A line starts at the gain its voice needs. Once 0.6 s of it exists
  its own loudness begins to count, fully from 2.4 s on, and the gain glides to
  where the line lands on target, at no more than 2.5 dB per second and no further
  than 6 dB, which is too slow to hear as a change. A voice that has not been
  measured yet starts from the median of those that have.
- **Peaks** above 80 % of full scale are rounded off instead of clipped.
- **Repeated lines** come from the cache, where they are stored exactly on target.

`/metrics` lists the loudness each recent line was sent at (`lufs`).

The preset's speaking rate is passed to the model as its speaking-rate condition. The
condition counts a clip's lead-in and tail as well, so the server converts the
requested speed with the length of the text in mind; otherwise short lines race. At
1.0× no condition is set and the voice keeps its own pace.

The model now and then takes a pause inside a line, mostly at "...", for the line's
end. It is therefore not allowed to end the audio before a length no voice could speak
the text in (20 bytes of letters per second at normal speed, `LEAST_RATE` in
`engines/zonos3.py`). An end that comes too early but after that length still gets
through.

Finished lines are cached (memory and `cache/`), so a repeated line starts in a few
milliseconds.

## Settings

Environment variables, all optional (`megaphone_tts/config.py` has the full list):

| Variable | Default | Meaning |
|----------|---------|---------|
| `MEGAPHONE_HOST` / `MEGAPHONE_PORT` | `127.0.0.1` / `57576` | Listen address |
| `MEGAPHONE_DEVICE` | `auto` | `cuda` or `cpu` |
| `MEGAPHONE_CACHE_MB` | `128` | Finished lines kept in memory |
| `MEGAPHONE_TARGET_LUFS` | `-21` | Loudness every line is brought to |
| `MEGAPHONE_MAX_CHUNK_CHARS` | `300` | Longest line spoken in one take |
| `MEGAPHONE_DISK_CACHE` | `1` | Keep finished lines on disk as well |
| `MEGAPHONE_ZONOS_COMPILE` | `on` | `off` skips `torch.compile` (faster start, slower speech) |
| `MEGAPHONE_ZONOS_SEED` | unset | Fix the randomness of generation |

## Measured on the reference machine

Ryzen 9 3900X, RTX 2070 SUPER (8 GB), WSL2, game not running.

| What | Result |
|------|--------|
| Start-up | ready about 20 s after launch (compile cache warm) |
| GPU memory | about 3.1 GB |
| First audio bytes after the request, game closed | 75–100 ms for a one-sentence line; 105–130 ms when the GPU had been idle for 2 s or more, because the card lowers its clocks |
| First audio bytes after the request, game running (GPU 77–90 % busy) | by line length: 40 characters 100–170 ms, 75 characters 130–170 ms, 155 characters 180–200 ms, 275 characters 230–260 ms (the text is fed to the model before it can speak). The first line in a voice after start-up took 550–680 ms. While the one-off loudness measurement of all voices runs in the background (a few minutes after the first start), lines start 300–400 ms later |
| Loudness of lines as sent (game running, 7 lines in 4 voices) | −20.8 to −22.1 LUFS for a target of −21; before levelling, lines were up to 11 dB apart |
| Generation speed | 9–12 times faster than real time with the game closed, 4–5 times with the game running |
| Repeated line (cache) | about 5 ms |
| Speech check (20 clips, Whisper transcript) | 9 % word error rate, mostly invented names and numbers |
| Very short lines ("Hm.", "Well met.") | 0 of 176 ran on past their text |
| Speaking rate | requests between 0.8× and 1.75× change the pace in the right direction; proportional for most voices, weaker for voices that are fast by nature |

In the app, the first sample is queued about 10 ms after its bytes arrive; the audio
device adds its own output delay (Windows reported 70 ms on this machine).

Not measured: CPU-only operation.

## What it takes while playing

Measured on the reference machine (16 GB RAM, 8 GB graphics card) with the game running.

| Resource | Use |
|----------|-----|
| Graphics memory | 3.2 GB, held all the time. The game used 3.4 to 4.2 GB beside it |
| Graphics card load | None between lines. A line is generated in a burst: 12 s of speech took 1.6 s (the card's draw rose from about 55 W to 150–175 W for that long); in demanding scenes generation is slower, 3 to 5 times real time |
| CPU | 0.4 % of one core between lines; one core while a line is generated (1.6 core-seconds for that 12 s line). Start-up keeps several cores busy for 20 to 45 s |
| Memory | Speech server 2.0 GB, app 0.35 GB. The WSL virtual machine as a whole held 6.2 GB of Windows memory, because Linux keeps files it has read in memory and WSL hands that back slowly; `autoMemoryReclaim=gradual` under `[experimental]` in `%UserProfile%\.wslconfig` makes it return it |
| Disk | Models 7.2 GB (5.0 GB of that is the codec's encoder, used only for new voice recordings), Python environment 6.0 GB, app 0.45 GB, cache of spoken lines 0.4 GB and growing |
| Network | None |

Not measured: the effect on the game's frame rate while a line is generated.

## Tools

| Tool | Purpose |
|------|---------|
| `tools/bench_http.py` | Time to first audio and speed over HTTP |
| `tools/voice_worksheet.py <page.html>` | A page listing every roster voice without a recording, with its description and line to copy, for making the voices by hand |
| `tools/short_lines.py` | Checks that very short lines end where their text ends |
| `tools/verify_audio.py` | Transcribes generated speech and compares voices with their reference clips |
| `tools/derive_voices.py` | Makes the clips of roster entries with `made_from` (the children's voices) out of other recordings; `--list` shows what it would make |
| `tools/encode_voices.py` | Encodes reference clips into codec frames (`--half` on an 8 GB card; `--max-seconds`, 16 by default, cuts longer recordings at a pause) |
| `tools/fetch_previews.py` | Downloads ElevenLabs voice-design previews listed in the manifest |
| `tools/check_lm.py` | Compares the lean language-model runtime with the reference implementation |
