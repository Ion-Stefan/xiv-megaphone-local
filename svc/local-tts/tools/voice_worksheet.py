"""Writes a worksheet for making the missing voices by hand.

Lists every roster voice that has no recording yet, with its description and
sample line ready to copy into ElevenLabs Voice Design (or any other source of
a clean 5-20 s recording), and where to put the result in the app.

    .venv/bin/python tools/voice_worksheet.py "/mnt/c/Users/<you>/Desktop/Voices to make.html"
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"yshtola": "Y'shtola", "graha": "G'raha Tia", "emet_selch": "Emet-Selch",
         "wuk_lamat": "Wuk Lamat", "kan_e_senna": "Kan-E-Senna"}

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Voices to make</title>
<style>
 body { font: 15px/1.5 system-ui, sans-serif; max-width: 860px; margin: 2em auto; padding: 0 1em; color: #1c1c1c; }
 h1 { font-size: 1.5em; } h2 { font-size: 1.15em; margin: 0; }
 ol { padding-left: 1.3em; } li { margin: .3em 0; }
 .voice { border: 1px solid #c9c9c9; border-radius: 8px; padding: .8em 1em; margin: 1em 0; }
 .voice.done { opacity: .45; }
 .head { display: flex; align-items: center; gap: .8em; }
 .where { color: #555; font-size: .9em; margin-left: auto; }
 .text { background: #f3f3f3; border-radius: 6px; padding: .5em .7em; margin: .3em 0 .6em; }
 .label { font-weight: 600; font-size: .85em; margin-top: .6em; display: flex; gap: .6em; align-items: center; }
 button { font: inherit; font-size: .85em; padding: .15em .7em; cursor: pointer; }
 #left { font-weight: 600; }
</style></head><body>
<h1>Voices to make (<span id="left"></span> left)</h1>
<ol>
 <li>Start XIV Megaphone and open <b>Voices</b>.</li>
 <li>In ElevenLabs open <b>Voices &rarr; Voice Design</b>, paste the <b>description</b> and generate. The
     <b>line</b> is optional: if the page offers no field for the preview text, the text it makes up is fine.</li>
 <li>Download the preview you like as an audio file. If previews cannot be downloaded, save the voice, open
     <b>Text to Speech</b>, choose that voice, paste the same line, generate and download.</li>
 <li>In Megaphone find the voice (tab and name are on each card below), press <b>Replace with a file</b> and
     pick the download. Press play to check it.</li>
 <li>Tick the box here and go on to the next one.</li>
</ol>
<p>Any clear recording of 5 to 20 seconds of one person speaking works (WAV, MP3, FLAC or OGG), so the
recordings do not have to come from Voice Design.</p>
__CARDS__
<script>
 const key = id => "voices-to-make." + id;
 function count() {
   document.getElementById("left").textContent = document.querySelectorAll(".voice:not(.done)").length;
 }
 function copy(button) {
   const text = button.closest(".label").nextElementSibling.textContent;
   const done = () => { const old = button.textContent; button.textContent = "Copied"; setTimeout(() => button.textContent = old, 900); };
   const fallback = () => { const t = document.createElement("textarea"); t.value = text; document.body.appendChild(t);
                            t.select(); document.execCommand("copy"); t.remove(); done(); };
   if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
 }
 document.querySelectorAll(".voice").forEach(card => {
   const box = card.querySelector("input");
   box.checked = localStorage.getItem(key(card.id)) === "1";
   card.classList.toggle("done", box.checked);
   box.addEventListener("change", () => { localStorage.setItem(key(card.id), box.checked ? "1" : "0");
                                          card.classList.toggle("done", box.checked); count(); });
 });
 count();
</script></body></html>
"""

CARD = """<div class="voice" id="{id}">
 <div class="head"><input type="checkbox" aria-label="done"><h2>{name}</h2><span class="where">{where}</span></div>
 <div class="label">Description <button onclick="copy(this)">Copy</button></div><div class="text">{description}</div>
 <div class="label">Line <button onclick="copy(this)">Copy</button></div><div class="text">{line}</div>
</div>"""


def missing(voices_dir: Path) -> list[dict]:
    roster = json.loads((voices_dir / "roster.json").read_text())["voices"]
    audio = voices_dir / "audio"
    return [e for e in roster
            if not e.get("borrow") and not e.get("made_from") and not any(audio.glob(f"{e['id']}_1.*"))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", help="where to write the HTML page")
    ap.add_argument("--voices", default=str(ROOT / "voices"))
    args = ap.parse_args()
    cards = []
    for e in missing(Path(args.voices)):
        named = e.get("kind") == "named"
        name = NAMES.get(e["id"]) or e["id"].replace("_", " ").title()
        where = ("Characters tab, one voice" if named
                 else "Other voices tab, voices 1 to 3: use all three previews")
        cards.append(CARD.format(id=html.escape(e["id"]), name=html.escape(name), where=where,
                                 description=html.escape(e["voice_description"]), line=html.escape(e["text"])))
    Path(args.out).write_text(PAGE.replace("__CARDS__", "\n".join(cards)), encoding="utf-8")
    print(f"{len(cards)} voices written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
