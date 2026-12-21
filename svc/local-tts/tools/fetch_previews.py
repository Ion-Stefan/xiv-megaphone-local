"""Downloads ElevenLabs voice-design previews into voices/audio.

Voice design returns three short-lived preview URLs per voice. This keeps
voices/audio/manifest.json (roster id -> preview ids) and downloads any clip
that is not on disk yet as voices/audio/<id>_<n>.mp3.

Add entries from stdin, one voice per line:
    <roster id> <expires> <preview id> <signature> [<preview id> <signature> ...]

    .venv/bin/python tools/fetch_previews.py --workspace <id> < lines.txt
    .venv/bin/python tools/fetch_previews.py            # just (re)download what is missing

Expired links can be refreshed without spending credits (ElevenLabs
`get_voice_design_previews` with the stored preview ids).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://elevenlabsusercontent.com/database/workspace/{ws}/generated_voice/{gid}/sample/{gid}/audio.mp3"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--voices", default=str(ROOT / "voices"))
    ap.add_argument("--workspace", default="")
    args = ap.parse_args()
    audio = Path(args.voices) / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    path = audio / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {"workspace": "", "voices": {}}
    if args.workspace:
        manifest["workspace"] = args.workspace
    if not sys.stdin.isatty():
        for line in sys.stdin.read().splitlines():
            parts = line.split()
            if len(parts) < 4 or (len(parts) - 2) % 2:
                continue
            vid, expires, rest = parts[0], int(parts[1]), parts[2:]
            manifest["voices"][vid] = {"expires": expires,
                                       "previews": [[rest[i], rest[i + 1]] for i in range(0, len(rest), 2)]}
    path.write_text(json.dumps(manifest, indent=1))

    ok = failed = have = 0
    for vid, entry in manifest["voices"].items():
        for n, (gid, sig) in enumerate(entry["previews"], 1):
            dest = audio / f"{vid}_{n}.mp3"
            if dest.exists() and dest.stat().st_size > 10_000:
                have += 1
                continue
            url = (BASE.format(ws=manifest["workspace"], gid=gid)
                   + f"?Expires={entry['expires']}&KeyName=assets-cdn-key-1&Signature={sig}")
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
                data = urllib.request.urlopen(req, timeout=60).read()
                if len(data) < 10_000:
                    raise ValueError(f"only {len(data)} bytes")
                dest.write_bytes(data)
                ok += 1
            except (urllib.error.URLError, ValueError, OSError) as e:
                failed += 1
                print(f"  FAILED {dest.name}: {e}")
    print(f"{len(manifest['voices'])} voices in manifest: {ok} downloaded, {have} already present, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
