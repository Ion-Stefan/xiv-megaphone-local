<div align="center">
  <h1>XIV Megaphone — local edition</h1>

  <img src="frontend/art-assets/icon-wake-256.png" alt="Megaphone" width="128" />

### Hear the story you've been reading — generated on your own PC.

</div>

Megaphone gives unvoiced Final Fantasy XIV dialogue a voice: it picks a voice for each
NPC and speaks the line as it appears. This edition is based on
[barrcodes/xiv-megaphone](https://github.com/barrcodes/xiv-megaphone) and replaces
its cloud service with a speech model that runs on your own graphics card.

- No account, no sign-in, no credits, no telemetry, no auto-update
- The app talks to one address only: the speech server on `127.0.0.1`
- A different voice per race and gender, with separate entries for named characters

## What you need

- Windows with FFXIV, [XIVLauncher](https://goatcorp.github.io/) and Dalamud
- An NVIDIA graphics card with 6 GB of memory or more (the model uses about 3 GB)
- The speech server set up in `svc/local-tts` (see its [README](svc/local-tts/README.md))

## Getting started

### 1. Start Megaphone

Run `Start XIV Megaphone.cmd` from the folder the app was packaged into. It starts
the speech server (a minimised window; ready after about 20 seconds) and the app. The
sidebar shows **Speech engine: Ready** when it can speak.

To build that folder yourself, see [building](docs/development/building.md).

### 2. Connect TextToTalk

Install [TextToTalk](https://github.com/karashiiro/TextToTalk) through the in-game
Dalamud plugin manager (version 1.39.2 or later). Open its settings, go to **Voices**
and select **Megaphone** from the provider dropdown. (The **Websocket** provider on
port 57575 works as well.) Whichever you pick needs a voice preset: if the preset list
is empty, click **New preset**, otherwise TextToTalk sends nothing.

![Megaphone selected as the TextToTalk provider](screenshots/ttt-megaphone.png)

### 3. Talk to an NPC

Leave Megaphone running and start an unvoiced conversation.

To try it without the game, see
[Trying it without the game](docs/development/setup.md#trying-it-without-the-game).

### 4. Hear your party (optional)

TextToTalk decides which chat channels are read out, and only NPC dialogue is ticked
by default. In its settings open **Channel Settings** and tick **Party** (and
**Cross-world Party**). Each party member then speaks in a voice of their own,
chosen by their character's race and gender, and always the same one for the same
player. To give a friend a particular voice, add their character name as a voice
override in your preset.

## Make it your own

### Voices

The **Voices** page lists every voice: one group per race and gender, further groups
for elders, children, moogles and other creatures, and one per named character.

- Type a sentence into **Test text** (or keep the default) and press play on any voice
  to hear it, at your preset's speaking rate.
- **Replace with a file** gives a voice the sound of a recording of yours: a WAV, MP3,
  FLAC or OGG file with 5 to 20 seconds of one person speaking clearly. The voice
  works right away in a quick version; the full-quality version is prepared
  automatically once the game is closed, because it needs the graphics memory the
  game is using. **Restore the original** undoes it.
- **Add a voice** puts one more voice into a race's pool, for more variety among NPCs.

Create a preset to give individual characters a different voice. The voice can be a
group such as `lalafell_m` or `thancred`, or a single variant such as `hyur_f_2`,
as shown under each voice on the Voices page.

![Custom voice assignment for Alphinaud](screenshots/megaphone-voice-override.png)

### Pronunciation

Use the lexicon to teach Megaphone how to pronounce your Warrior of Light's name.

![Custom pronunciation entries in the lexicon](screenshots/megaphone-lexicon.png)

### Speed and volume

Each preset has a speaking rate; the model itself speaks faster or slower, so the
pitch stays natural. The sidebar slider sets the volume.

## FAQ

### Do I need a powerful GPU?

You need an NVIDIA card with enough free memory next to the game. On an RTX 2070
SUPER a line starts playing roughly a tenth of a second after it is requested and is
generated about ten times faster than it is spoken.

### Is Megaphone affiliated with Square Enix?

No. Using third-party tools violates FFXIV's terms of service and can put your
account at risk.

### Why am I not hearing dialogue?

Check that the sidebar shows the speech engine as ready and the game as connected,
that only one copy of Megaphone is running, and that TextToTalk has Megaphone
selected. Megaphone can't replay missed lines.

## Status

What works, what was checked, known problems and what is left to do:
[STATUS.md](STATUS.md).

## Development

See [docs](docs/index.md). In short:

| Where | Command | Result |
| --- | --- | --- |
| `frontend/` | `npm ci`, `npm test`, `npm run lint` | Install, test, lint |
| `frontend/` | `scripts/package-win.sh [dest]` | Build the Windows app |
| `svc/local-tts/` | `./run.sh` | Start the speech server |
| `svc/local-tts/` | `.venv/bin/python -m unittest discover tests` | Server tests |
