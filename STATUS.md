# Project status

Last updated on 2026-12-26, after the app's screens were made anew and the dictionary
for mispronounced words was rebuilt. This file records what
exists, what was checked and how, what is known to be wrong or unfinished, and what
to do next. The user-facing guide is [README.md](README.md); the technical reference
is under [docs/](docs/index.md).

## What this is

XIV Megaphone, local edition: a desktop app that speaks unvoiced Final Fantasy XIV
dialogue (and, optionally, chat) in cloned voices, with all speech generated on the
player's own PC. It started from the open-source xiv-megaphone app (MIT, by
barrcodes), which was only a frontend for a cloud service. The cloud parts were
removed and a local speech server was written to replace them.

```
game ── TextToTalk plugin ──ws──► desktop app (Electron) ──http──► speech server (Python, GPU)
        port 57575                frontend/                         svc/local-tts/, port 57576
```

## State at a glance

| Area | State |
|------|-------|
| Speaking NPC dialogue from the real game | Works. Confirmed by the user in game. |
| Speed | Faster than real time: 9–12× with the game closed, 4–5× with it running (3–5× in demanding scenes). First audio 75–100 ms (game closed), 100–260 ms in game depending on line length. |
| Runs fully locally | Yes. No accounts, cloud database, telemetry or auto-update are left in the app. |
| Distinct voices | 57 voice groups (117 voices). 55 groups are cloned from ElevenLabs recordings (111 clips); the 2 groups for children and teenagers (6 voices) are made on this computer from six of those recordings. No stand-ins are left. |
| Children and teenagers | Get their own voices since 2026-12-26 (before, the game's "Youth" body type was not recognised and they spoke as adults). Measured, **not yet confirmed by ear.** |
| Recordings of your own for named speakers | `voices/custom/<name>.wav` wins over the roster and the rules for that speaker since 2026-12-26, and a title in front of a name is understood. On the reference machine 23 roster characters and 67 further named speakers use the owner's own recordings, which are not in this repository. Measured, **not yet confirmed by ear.** |
| Even volume, one take per line | Implemented and measured. **Not yet confirmed by ear.** |
| Party chat | App and server handle it. **Needs one setting in TextToTalk; not yet seen with real party chat.** |
| The app's screens | Made anew on 2026-12-26: Home (status, sound, the lines spoken last), Voices, Dictionary, Settings, in one dark theme with the system's own fonts. All pages were looked at as screenshots and opened in the built app. **Not yet used by hand by the user.** |
| Dictionary (respelling words the voices get wrong) | Works since 2026-12-26: one list for the whole app, a word is clicked in a spoken line or added on the Dictionary page, and the change applies from the next line. Checked end to end in the built app (see "What was checked"). **Whether a respelling sounds right has to be judged by ear, word by word.** |
| Voices page (browse, test, upload) | Implemented, checked inside the running app. **File picker not clicked by hand; full-quality step for uploads has never run.** |
| Automated tests | Speech server 90, app 145, all passing. Linter clean. |

Start the speech server and the app with `Start XIV Megaphone.cmd` in the installed
folder (see "Running it").

## What was built

### Speech server (`svc/local-tts`)

- **Model**: ZONOS3-Mini with the ZAC-1 codec (44.1 kHz), chosen after checking the
  machine (Ryzen 9 3900X, RTX 2070 SUPER 8 GB, WSL2). A lean runtime for the language
  model (`engines/zonos3_lm.py`: CUDA graphs, `torch.compile`) and a pruned codec
  decoder make it several times faster than real time.
- **Voice cloning without training**: the model is prompted with each reference
  recording, encoded once (`tools/encode_voices.py` → `voices/encoded/`). The prompt
  state per voice is computed once and kept on disk (`cache/zonos3-prefix/`).
- **Streaming**: audio is sent while it is generated, as raw PCM; leading silence is
  dropped; finished lines are cached in memory and on disk.
- **Voice choice**: by preset override, named character, name rule, body type, race
  and gender, gender, then narrator; the same speaker always gets the same voice
  (`voices.py`, `voices/roster.json`, `voices/rules.json`). TextToTalk reports the
  game's child body, which children and teenagers have, as body type `Youth`: those
  speakers get the children's voices. `Elder` gets the elders' voices.
- **One take per line**: a line of up to 300 characters is generated in one go, so
  volume, pace and tone do not change at sentence ends. Longer lines are cut into
  even parts at sentence ends.
- **Loudness**: every line is brought to −21 LUFS (ITU-R BS.1770). Each voice's own
  level is measured in the background once; each line is then steered gently to the
  target while it plays; cached lines are stored exactly on target.
- **Speaking rate**: the preset's rate is passed to the model, converted with the
  length of the text in mind so that short lines do not race.
- **Chat**: shorthand is spelled out ("brb" → "be right back") and faces such as
  ":)" are not read.
- **Uploaded voices**: `PUT /voices/{id}/clip` replaces a voice with a recording
  (usable at once from a speaker embedding; the full-quality encoding runs by itself
  when 4.3 GB of graphics memory are free). `DELETE` restores the original.
- **HTTP API**: `/tts/stream`, `/tts/speak`, `/health`, `/voices`, `/voices/resolve`,
  `/voices/{id}/clip`, `/metrics`. Details in
  [docs/backend/local-tts.md](docs/backend/local-tts.md).

### Desktop app (`frontend`)

- **Removed**: sign-in, Supabase, credits and shop, policies, telemetry
  (OpenTelemetry), auto-update, deep links. The app talks to `127.0.0.1` only.
- **Playback** rewritten for low delay: raw PCM from the server is scheduled straight
  onto one long-lived Web Audio context (`audio/stream-player.ts`).
- **Connection to the game**: tries both `127.0.0.1` and `[::1]` (TextToTalk listens
  on one of them only); a start-up race that left the app "connecting" forever was
  fixed.
- **The screens were made anew** (2026-12-26). The preset list and the tabbed preset
  editor are gone; the app opens on **Home**: state of the game link and the speech
  engine, volume, speaking speed, and **Last spoken**, the most recent 60 lines with
  speaker, voice and time, each replayable. **Settings** holds language, start with
  Windows, the port, and the profiles (what used to be presets: speaking speed and
  the voices chosen for speakers; "Default" can now be changed like any other).
  One theme in `index.css`, with the system's fonts: the app used to fetch its fonts
  from Google at every start, the only request it made to the internet.
- **Dictionary**: one list of words and how to say them, for the whole app
  (`dictionary.json` in the app's data folder). Clicking a word in a spoken line
  opens a dialog that speaks the sentence with and without the new spelling in that
  line's voice; the **Dictionary** page adds, edits, switches off and removes words
  and previews a sentence. A word is found whatever its capitals and apostrophes and
  is left alone inside longer words unless set otherwise; a line is rewritten in one
  pass in the main process (`shared/dictionary.ts`) before it goes to the speech
  server. It replaces the per-preset "lexicon", which could not be used: it sat in
  the preset editor, the only preset ("Default") was read-only there, and it matched
  exact capitals only. Entries of old lexicons are taken over once.
- **Logo**: a new one since 2026-12-26, a gold megaphone on a dark tile, drawn by
  `scripts/make-icons.mjs`, which also writes the window, program and tray icons
  (the tray icon is grey and without sound waves while the game is not connected).
  The mascot of the original app is no longer used anywhere.
- **Sidebar** shows whether the speech engine is ready.
- **Voices page** (`/voices`): all voices in three tabs (races, other voices,
  characters), an editable test sentence with a default and a reset, play per voice,
  replace with a file, restore, add a voice to a pool, and a fourth tab, **Who speaks
  how**, for the voices chosen for named speakers. English, German, French and
  Japanese.
- **Tools**: `scripts/package-win.sh` builds the Windows app from WSL and writes a
  launcher; `scripts/fake-game.mjs` stands in for the game (`--party` sends party
  chat).

### Voices

- `voices/roster.json`: 57 entries, each with the description and sample line that
  were written for ElevenLabs voice design (by the assistant, not by the user).
- 55 entries have ElevenLabs voice-design recordings (111 clips in `voices/audio`,
  encoded in `voices/encoded`). Type voices (races, elders, moogles, beast tribes,
  sprites, goblins, dragons, constructs, imperials, villains, pirates, narrator) keep
  all three previews as variants; the 27 named characters keep one.
- 21 of them were generated through the ElevenLabs connector on 2026-12-21. The other
  34 were generated by the user on the ElevenLabs website on 2026-12-22 from the same
  descriptions, because the connector refused further designs (see "Known
  problems"). Those previews speak a text chosen by ElevenLabs, not the roster's
  sample line, and are 17–34 s long; the encoder uses about the first 13–16 s, cut
  at a pause.
- The voices for children and teenagers (`child_m`, `child_f`, three each) are made
  here by `tools/derive_voices.py`: a light adult recording with pitch and resonances
  raised together by 8–15 %, which is how a smaller, younger speaker sounds, at the
  same pace. Sources and ratios are in the roster (`made_from`): boys from
  `lalafell_m_3` ×1.10, `miqote_f_1` ×1.08 and `graha_1` ×1.10; girls from `aura_f_1`
  ×1.10, `ryne_1` ×1.10 and `lalafell_f_1` ×1.15. They were chosen by measurement out
  of 23 variants (see "Known problems", 2).
- A recording of your own for one speaker goes into `voices/custom/<name>.wav` with
  what is said in `<name>.txt` (the name in lower case, as the game shows it). Since
  2026-12-26 it wins over a roster character and over a rule for the same name, and
  "Count Edmont de Fortemps" or "Archbishop Thordan VII" find `edmont` and `thordan`.
  A recording for a roster character goes in through the Voices page, or as
  `voices/uploads/<voice id>.wav`. Either needs `tools/encode_voices.py` (server
  stopped) for full quality. A clip of 12–15 s made of two or three calm lines at the
  speaker's usual pitch worked best; a shouted line in the clip is to be avoided.

## Running it

1. Windows: double-click `Start XIV Megaphone.cmd` in the folder the app was packaged
   to (on the development machine: `%UserProfile%\xiv-megaphone-local`). It starts the
   speech server inside WSL in a minimised window, then the app. The server is ready
   after 20–45 s.
2. In the game: TextToTalk plugin → provider **Megaphone** (or **Websocket**, port
   57575) → make sure a voice preset exists for that provider (**New preset**).
3. Talk to an NPC whose dialogue has no voice acting.

By hand: `svc/local-tts/run.sh` for the server, `npm run dev` in `frontend/` for the
app. Setting up on a new machine: [svc/local-tts/README.md](svc/local-tts/README.md)
and [docs/development/setup.md](docs/development/setup.md).

## What was checked, and how

| Check | Result |
|-------|--------|
| Unit tests | Server: 90 pass (`.venv/bin/python -m unittest discover tests`), run on 2026-12-27. App: 145 pass (`npm test`), run on 2026-12-26. Each after its last change. |
| Lint | Biome clean. |
| Dictionary, end to end, 2026-12-26 | The built Windows app was started a second time with a profile and a port of its own, silent, next to a script standing in for the game; its window was driven through the debugging port and the text sent to the speech server was recorded. "…in Coerthas." went out unchanged; after clicking the word in **Last spoken**, typing "Koh-er-thas" and saving, the same line went out as "…in Koh-er-thas.", with nothing restarted. "COERTHAS" was rewritten too, "Coerthasian" was left alone, "Y’shtola" with a curly apostrophe matched an entry typed with a straight one, and a switched-off entry changed nothing. **Hear your spelling** sent only the sentence holding the word, in the line's voice. |
| Installed build, 2026-12-26 | The build that passed the end-to-end run was copied to the install folder of the reference machine and started; its files were compared with the tested build (identical), and the settings from before were still there. |
| The new screens, 2026-12-26 | Each page was rendered from the development server with stand-in data and looked at as a screenshot: Home (with and without lines), the word dialog, Dictionary (with a sentence preview), Voices (with the tab **Who speaks how**), Settings (with two profiles), and Home in German and the Dictionary in Japanese. In the built app all pages opened and the font files fetched from the internet were counted: none. |
| Real game, NPC dialogue | Lines arrive and are spoken; the user confirmed "all works". |
| First audio, game running | 40 characters 100–170 ms, 75: 130–170 ms, 155: 180–200 ms, 275: 230–260 ms. |
| Loudness after the fix | Seven game lines in four voices: −20.8 to −22.1 LUFS (target −21). Before: up to 11 dB apart. |
| Voices page in the packaged app | Driven through the debugging port: lists 16 + 14 + 27 groups, play starts a line in the chosen voice, test text is kept and can be reset, an upload from the app's own origin is accepted and shown as "Your file / Quick version", removing it restores the stand-in. |
| Upload on the live server | A clip replaced a stand-in voice and spoke at once; a non-audio file and an unknown voice were refused with a reason. |
| The 48 newest voice clips, after encoding | Each spoke a 102-character line through the server: first audio 97 ms median (129 ms at most), 6.1–11.1 s long, −22.8 to −19.8 LUFS. All 117 voices report `clip` and `full`. |
| Children's voices, 2026-12-26 | Six lines sent the way the game sends them: Honoroit and Chalberon (Elezen, `Youth`) now get `child_m_3` and `child_m_1`, a `Youth` girl `child_f_3`, an adult and an elder their usual voices; first audio 85–132 ms. Pitch of the six voices over 24 lines: 201–374 Hz (median per line); the adult voice Honoroit had before: 133–187 Hz on the same lines. Transcribed with Whisper: 4 long and 6 very short lines per voice, every word right except "Rosehouse" written as "Rose House"; short lines 0.3–1.8 s long, none ran on. |
| Voices from own recordings, 2026-12-26 | 95 recordings were installed. Each spoke one or two test lines, which were transcribed with Whisper and compared with the recording by pitch and by the model's own speaker comparison. 46 of them (the main cast, every voice with a doubtful first result and every voice with effects on it) then spoke 8 lines each. Five were taken out (problem 28); three were rebuilt from other lines and tested again. The 41 that were kept: 328 lines, none garbled or cut short, 23 of 6,068 words transcribed differently (most for one high sing-song voice, 5 of 148); pitch 0.87–1.11 times the recording's; likeness 0.50–0.76, median 0.64; each closest to its own recording among all 90, except one that was closer to another woman's in 5 of 8 lines. The other 49: every word right and closest to their own recording, on one or two lines each. Six speakers were asked for by the names the game shows (with titles and family names) and got their recordings; the five that were taken out got their designed voices again. |
| Party chat through the server | Two simulated party lines were spoken in the expected voices at −21.4 and −21.6 LUFS. |
| Resource use | See "What it takes while playing" in [docs/backend/local-tts.md](docs/backend/local-tts.md). |

### Not checked

- **By ear**: the one-take change, the levelling and the speaking-rate change were
  judged by measurement only. Whether the "volume jumps", "pace jumps" and "rushed
  last sentence" are gone has to be heard.
- **Speaking rate after the last change**: how closely 0.8×–1.75× is followed was
  measured before the length-aware conversion was introduced, not after.
- **How the 34 newest voices sound**, and whether each fits its character.
- **How the six children's voices sound.** They were chosen by pitch, steadiness and
  transcription, not by ear. Whether the boys sound like boys and not like girls or
  small men has to be heard.
- **How the voices made from own recordings sound.** Words, pitch and likeness to the
  recording were measured; whether each is recognisably the speaker has to be heard.
- **The new screens in daily use.** They were looked at as pictures and driven by a
  script; nobody has used them by hand yet, and the built app's window was not
  looked at (it starts hidden in the tray, so the script could not take pictures).
- **How respelled words sound.** That a line is rewritten was checked; which spelling
  makes a given name come out right has to be found by ear.
- **The German, French and Japanese texts** of the new screens are translations that
  no native speaker has read.
- **Real party chat** from the game (only simulated messages).
- **The file picker** on the Voices page (upload was exercised through the same
  server call, not by clicking through the dialog).
- **Full-quality encoding of an uploaded voice**: it waits for free graphics memory
  and the game was running the whole time, so that step has never executed.
- **Frame rate** of the game while a line is generated.
- **A fresh install** from this repository on another machine.
- **CPU-only operation.**

## Known problems and limits

### Voices

1. **The ElevenLabs connector stopped accepting voice designs.** After 21 designs on
   2026-12-21 it answered "You have made too many requests", and still did 2 h 20 min
   and 18 hours later. Refused calls were not charged (77–84 credits per design that
   worked). Voice design on the ElevenLabs website worked at the same time, so the
   limit is on the connector's side; which limit it is, is not known. The remaining
   voices were made on the website.
2. **Children's voices are not recordings of children.** ElevenLabs' safety filter
   refuses to design them, and this was not worked around there. Instead six light
   adult recordings are raised in pitch and resonance on this computer (see
   "Voices"). Findings from choosing them:
   - Raised by 13–17 %, a voice often jumped to 350–390 Hz on excited lines
     (squeaky); raised by 5–10 % the same sources stayed at 210–300 Hz. The ratios in
     the roster are the highest that stayed steady.
   - Even so, an excited line can come out high: in the last check one boy's voice
     reached 374 Hz and one girl's 325 Hz on "My lord, please! …". The same line
     varies from take to take (301 Hz in an earlier take).
   - One boy's voice is made from a woman's recording (the usual way boys are
     voiced); whether it reads as a boy has not been heard.
   - To change one: edit its `raise` (or source) in `voices/roster.json`, run
     `tools/derive_voices.py`, then stop the server, run
     `tools/encode_voices.py --half` and start the server. A real recording uploaded
     on the Voices page takes a voice's place without any of that.
   - Named teenagers (Alphinaud, Alisaie) are not affected: they have their own
     voices, designed as young adults (Alphinaud speaks at about 129 Hz).
3. **Uploaded voices stay in the "quick" version** (speaker embedding only), which
   follows the script less reliably on very short lines. The server is meant to
   prepare the full version by itself once 4.3 GB of graphics memory are free, but on
   the 8 GB reference card only 3.5 GB are free even with the game closed (server
   3.2 GB, desktop and app 1.3 GB), so that never happens. Until this is changed:
   stop the server, run `tools/encode_voices.py --half`, start the server.
4. **Adding a voice to a pool changes which NPC gets which voice** in that pool,
   because the choice is a hash of the name over the number of voices.
5. **A test line from the Voices page can overlap game dialogue**: it uses its own
   player and is not queued with game lines.
28. **A recording with heavy effects on the voice does not copy well.** Five
    recordings of creature voices (layered or shifted pitch, echo) gave unreliable
    voices and were taken out again: in 8 test lines each, one voice garbled 3 lines,
    two cut a line short or garbled one, one spoke at half speed (10–12 s for a line
    others say in 5–6 s) and one changed pitch from take to take (118–394 Hz). Clean
    recordings did not do this (see "What was checked"). Lightly masked voices and
    very high ones (up to 455 Hz) were fine. For such a speaker use a clean recording
    or a designed voice.
29. **A recording for a name is used wherever that name speaks**, also where the
    story gives the name to someone else or the speaker's voice changes later. To
    undo one: delete `voices/custom/<name>.wav` and `<name>.txt` and restart the
    server, or use **Restore the original** on the Voices page for a roster character.
30. **The lower a copy's likeness to its recording, the less it sounds like the
    speaker.** Most own recordings scored 0.55–0.80 on the model's own speaker
    comparison (1 = same clip); a few minor speakers 0.50–0.55. Choosing the two lines
    closest to the speaker's usual voice raised one from 0.46 to 0.59.

### Speech

6. **Lines over 300 characters are still spoken in several takes**; the parts are
   levelled alike but may differ a little in tone.
7. **The first 0.6 s of a line** is played at the voice's usual level; only then can
   the line's own loudness be taken into account. Very short lines are not levelled
   individually.
8. **First audio grows with line length** (about 0.5 ms per character in game),
   because the model reads the whole text before it speaks. The user called the
   current delay "more than fine".
9. **After the very first start** the server measures every voice once (a few
   minutes). Lines started 300–400 ms later while that ran.
10. **The first line in a voice after a start** took 550–680 ms.
11. **Speaking rate is followed less by voices that are fast by nature** (measured
    earlier: Hyur 1.25× came out as 1.06×).
12. **Speech accuracy**: 9 % word error rate on a 20-clip check, mostly invented
    names and numbers.
13. **After two seconds of silence** the graphics card lowers its clocks and the next
    line starts about 30 ms later. Accepted, not worked around.
34. **A line can still lose its last part at a "..."**, rarely. The model sometimes
    takes a pause for the end of the line: 4 of 307 lines in one evening of play
    stopped at 60 % of their length or sooner, three of them at a "...". Since 2026-12-27 it may
    not end before a length the text needs at the very least, which covers those four.
    An early end in roughly the last third is not caught.
35. **Renderings from before that change stay on disk** in `cache/zonos3/` and are no
    longer used; the folder is safe to delete.

### Server

14. **Any web page open in a browser on the same PC can call the server.** It listens
    on `127.0.0.1` only, but answers cross-origin requests from every origin
    (`allow_origins=["*"]`), including the calls that replace or remove voices.
    Restricting the allowed origins to the app is open.
15. **The disk cache of spoken lines has no size limit** (`cache/zonos3/`, 0.4 GB
    after one evening). It is safe to delete.
16. **Error messages point to `tools/fetch_models.py`, which does not exist.** The
    model files are downloaded by hand (see `svc/local-tts/README.md`).
17. **No tests for the HTTP routes** themselves (the test client's dependency is not
    installed); the logic behind them is tested.

### App and packaging

18. **Electron Forge's packager exits silently under Node 26**, so there is no
    installer. `scripts/package-win.sh` assembles an unpacked app instead; the
    launcher it writes contains the WSL distribution name and server path of the
    machine it ran on.
19. **TypeScript reports 4 errors**, all in the renderer project and inherited from
    the original app (missing Node types in `shared/env.ts`, one test's typing);
    the main project has none since the preload was typed. The build does not
    type-check and is not affected. `npx tsc -p .` checks nothing: use
    `-p tsconfig.web.json` and `-p tsconfig.node.json`.
20. **No component tests** for the React pages (no DOM test environment is set up).
    The rules behind them are tested (`shared/dictionary.ts`, `lib/lines.ts`,
    `lib/voices.ts`); the pages themselves were checked by screenshot and by the
    end-to-end run described above.
31. **The dictionary changes spelling, nothing else.** There is no way to give
    sounds directly (phonemes) or to move the stress; the model reads the new
    spelling as English. Some names may need several tries, and a few may not come
    out right with any spelling.
32. **A test from the word dialog or the Dictionary page can overlap game dialogue**,
    like a test line from the Voices page (problem 5).
33. **Last spoken is not kept**: the list holds the 60 newest lines and is empty
    again after the app is restarted.

### Game plugin (TextToTalk)

21. **Without a voice preset for the chosen provider TextToTalk sends nothing**
    (only cancel and event messages). This looked like "the app does not work".
22. **Only NPC dialogue is enabled by default.** Party chat needs **Channel
    Settings → Party** (and **Cross-world Party**). The player's own messages are
    read too unless "Skip messages from you" is ticked.
23. **Voice-acted dialogue is skipped** by the plugin's default settings.
24. **TextToTalk's websocket listens on `[::1]` only**; the app handles this.

### Machine

25. **Memory**: the WSL virtual machine held 6.2 GB of the 16 GB (the server itself
    needs 2 GB; the rest is Linux file cache that WSL returns slowly). Windows had
    1.1 GB free with the game running. The fix (`autoMemoryReclaim=gradual` under
    `[experimental]` in `%UserProfile%\.wslconfig`, then `wsl --shutdown` once) was
    proposed and not applied.
26. **The PC went down twice during this work.**
    - 2026-12-21 22:37, during a long benchmark: Windows logged Kernel-Power 41
      without a stop code (a hang or power loss, ended with the power button).
    - 2026-12-26 00:18, with the game running: a blue screen, stop code 0x50
      (PAGE_FAULT_IN_NONPAGED_AREA), 20–45 s after the speech server had been
      started for the third time within eight minutes (it was stopped and started to
      encode voices). Windows could not write a crash dump, so which driver faulted
      is not known. No project file was damaged.
    - The system log also holds four unexpected shutdowns from before this project
      existed (2026-11-04, 11-13, 11-14 during sleep, and 12-16).
    The cause was not found in either case. What the two have in common is unusual
    load from the speech server next to other work on the graphics card; in normal
    play (one server start, lines now and then) no crash has been seen. Until more
    is known: do not stop and start the server repeatedly while the game runs, and
    encode voices with the game closed.
27. **Graphics memory is nearly full with the game running**: 3.2 GB for the server
    plus 3.4–4.2 GB for the game on an 8 GB card. The server's share grows with use:
    3.2 GB after a start, 4.5 GB after about 450 test lines in 95 voices on
    2026-12-26 (memory PyTorch keeps for reuse; a prepared voice itself is 2.9 MB,
    and at most 48 are kept). A restart brings it back to 3.2 GB. Whether it grows as
    far in normal play was not measured.

## What to do next

In rough order of value:

1. **Listen** to a few multi-sentence lines and a few different NPCs and confirm the
   volume and pace problems are gone. If the pace still jumps, the place to look is
   `_speaking_rate` in `svc/local-tts/megaphone_tts/engines/zonos3.py`; for volume,
   `Leveller` in `audio.py`.
2. **Party chat**: tick Party in TextToTalk's Channel Settings and check a real line.
3. **Listen to the 34 newest voices** (the named characters and goblin, dragon,
   construct, imperial, villain, pirate, narrator) on the Voices page and regenerate
   any that do not fit; `tools/voice_worksheet.py` lists roster voices without a
   recording, and a replacement goes in through **Replace with a file**.
4. **Try the dictionary in game**: when a name comes out wrong, click it under
   **Last spoken** on the Home page and find the spelling that sounds right
   (problem 31 describes the limits).
5. **Listen to the children's voices** (Voices page, under "Children"; or any
   child or teenager in game) and adjust the ones that do not fit (problem 2).
   The same for voices made from own recordings (problems 28–30).
6. **Make uploaded voices reach full quality by themselves** (problem 3): free the
   model's graphics memory while the encoder runs, or lower what the encoder needs.
7. **Give memory back to Windows**: the `.wslconfig` change in problem 25.
8. **Restrict who may call the server** (problem 14).
9. **Limit the disk cache** (problem 15) and write `tools/fetch_models.py`
   (problem 16).
10. **Shorter first audio for long lines**: feed the text to the model in one pass
   instead of token by token (`LeanLM.feed`). Only worth doing if the delay starts to
   matter.
11. **Give graphics memory back when idle** (problem 27), for example by releasing
    PyTorch's unused blocks after a quiet minute, and measure what that costs on the
    next line.
12. **A proper installer** and a way to start the server without a console window.
13. **Measure the effect on frame rate** during generation.
14. **Clean up** unused leftovers on the development machine:
    `svc/local-tts/models/zonos3/gguf` (1.1 GB) and `svc/local-tts/vendor/zonos3`
    (0.2 GB), neither of which is used or part of this repository.

## What is not in this repository

| Left out | Why | How to get it |
|----------|-----|---------------|
| `svc/local-tts/models/` (7.2 GB) | Too large | Download from Zyphra's ZONOS3-Mini and ZAC-1 pages, see `svc/local-tts/README.md` |
| `svc/local-tts/.venv/` | Built locally | `pip install -r requirements.txt` |
| `svc/local-tts/cache/` | Generated | Rebuilt on first start (slower first start) |
| `svc/local-tts/voices/audio/manifest.json` | Holds the ElevenLabs workspace id and signed preview links | Only needed to re-download previews; the recordings themselves are in the repository |
| `svc/local-tts/voices/uploads/`, `voices/custom/` (and what is encoded from them) | Personal recordings | Uploaded from the Voices page, or put there by hand |
| `frontend/node_modules/`, `frontend/build/`, `frontend/out/` | Installed or built | `npm ci`, `npm run build`, `scripts/package-win.sh` |

The ElevenLabs recordings in `svc/local-tts/voices/audio` (and their encoded form)
are included, because without them the voices would have to be generated again.
