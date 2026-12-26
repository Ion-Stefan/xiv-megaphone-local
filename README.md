<div align="center">
  <h1>XIV Megaphone — local edition</h1>

  <img src="frontend/art-assets/logo-256.png" alt="XIV Megaphone" width="128" />

### Hear the story you've been reading — generated on your own PC.

</div>

Megaphone gives unvoiced Final Fantasy XIV dialogue a voice: it picks a voice for each
NPC and speaks the line as it appears. This edition is based on
[barrcodes/xiv-megaphone](https://github.com/barrcodes/xiv-megaphone) and replaces
its cloud service with a speech model that runs on your own graphics card.

- No account, no sign-in, no credits, no telemetry, no auto-update
- The app talks to one address only: the speech server on `127.0.0.1`
- A different voice per race and gender, with separate entries for named characters
- A dictionary for the words the voices get wrong: click the word, type how it sounds

![The Home page: what is running, and the lines spoken last](screenshots/megaphone-home.png)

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
player. To give a friend a particular voice, add their character name under
**Voices → Who speaks how**.

## Make it your own

### Voices

The **Voices** page lists every voice: one group per race and gender, further groups
for elders, children, moogles and other creatures, and one per named character.

- Type a sentence into **Test text** (or keep the default) and press play on any voice
  to hear it, at your speaking speed.
- **Replace with a file** gives a voice the sound of a recording of yours: a WAV, MP3,
  FLAC or OGG file with 5 to 20 seconds of one person speaking clearly. The voice
  works right away in a quick version; the full-quality version is prepared
  automatically once the game is closed, because it needs the graphics memory the
  game is using. **Restore the original** undoes it.
- **Add a voice** puts one more voice into a race's pool, for more variety among NPCs.

To decide yourself who speaks with which voice, open the tab **Who speaks how** on
the Voices page: type a name as the game shows it, pick a voice, and that speaker has
it from the next line on. The names `male`, `female` and `default` stand for everyone
without a voice of their own.

![Voices chosen for two speakers](screenshots/megaphone-speakers.png)

### Pronunciation

The voices read English, and the game is full of names that are not: when one comes
out wrong, give it a spelling that sounds right.

- On the **Home** page, **Last spoken** lists the lines as they are spoken. Click the
  word that sounded wrong, type how it should sound (`Koh-er-thas` for `Coerthas`),
  listen to both versions in the voice of that line, and save.
- The **Dictionary** page lists every word, lets you add, change, switch off and
  remove them, and shows and speaks what the dictionary makes of a sentence you type.

![A word from a spoken line gets a new spelling](screenshots/megaphone-word.png)

The game's text on screen does not change, only what the voices are given. A word
is found whatever its capital letters and with any kind of apostrophe, and is left
alone inside a longer word (both can be changed per word). A change applies from the
next line the game sends; nothing has to be restarted.

![The dictionary](screenshots/megaphone-dictionary.png)

### Speed and volume

**Speaking speed** on the Home page makes all voices faster or slower; the model
itself speaks at that pace, so the pitch stays natural. The slider in the sidebar
sets the volume.

### Profiles

A profile keeps the speaking speed and the voices you chose for speakers; make more
than one under **Settings** and switch between them there or on the Home page. The
dictionary is the same in every profile.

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
