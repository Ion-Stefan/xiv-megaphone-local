"""Measures what the app experiences: time from sending a line to the first audio bytes.

    .venv/bin/python tools/bench_http.py [--url http://127.0.0.1:57576] [--format mp3] [--runs 5]

Each line is requested the way the app does it (POST /tts/stream, then GET
/tts/stream/<id>), with a unique suffix so nothing is answered from the cache.
"""

from __future__ import annotations

import argparse
import http.client
import json
import statistics
import time
from urllib.parse import urlparse

LINES = [
    ("Hm.", "Alphinaud", "Elezen", "Male"),
    ("Well met.", "Guard", "Hyur", "Male"),
    ("Pray speak with Minfilia in the solar.", "Tataru", "Lalafell", "Female"),
    ("Well met, adventurer. The Scions have need of your aid, and time grows short.", "Y'shtola", "Miqo'te", "Female"),
    ("I have three hundred gil and a map of the Black Shroud. Shall we be off, or do you mean to "
     "stand about until the Garleans come knocking at the gates?", "Merchant", "Roegadyn", "Male"),
]
SUFFIXES = ["", " Come.", " Now.", " Go on.", " Quickly.", " Please.", " Well?", " Truly.", " Indeed.", " Hm."]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:57576")
    ap.add_argument("--format", default="mp3")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--pause", type=float, default=0.3)
    ap.add_argument("--tag", default="", help="extra text to dodge the server's cache between invocations")
    args = ap.parse_args()
    u = urlparse(args.url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=600)
    conn.request("GET", "/health")
    health = json.loads(conn.getresponse().read())
    print("health:", json.dumps({k: health.get(k) for k in ("ready", "voices", "voices_primed", "voices_to_prime")}))
    bytes_per_s = None
    worst = 0.0
    for text, speaker, race, gender in LINES:
        ttfb, total, audio_s, posts = [], [], [], []
        voice = "?"
        for r in range(args.runs):
            body = json.dumps({"text": text + SUFFIXES[r % len(SUFFIXES)] + args.tag if r else text + args.tag,
                               "speaker": speaker, "race": race, "gender": gender,
                               "source": "AddonTalk", "audioClass": "npc", "language": "English"})
            t0 = time.perf_counter()
            conn.request("POST", "/tts/stream", body=body, headers={"Content-Type": "application/json"})
            created = json.loads(conn.getresponse().read())
            t1 = time.perf_counter()
            voice = created.get("voice", "?")
            conn.request("GET", f"/tts/stream/{created['streamId']}?format={args.format}")
            resp = conn.getresponse()
            first = None
            n = 0
            while True:
                chunk = resp.read1(65536)
                if not chunk:
                    break
                if first is None:
                    first = time.perf_counter()
                n += len(chunk)
            t2 = time.perf_counter()
            posts.append((t1 - t0) * 1000)
            ttfb.append(((first or t2) - t0) * 1000)
            total.append((t2 - t0) * 1000)
            if args.format == "pcm":
                audio_s.append(n / 2 / int(resp.getheader("X-Sample-Rate", "44100")))
            time.sleep(args.pause)
        worst = max(worst, max(ttfb))
        line = (f"{len(text):3d} chars  {voice:14s} first audio bytes: median {statistics.median(ttfb):5.0f} ms, "
                f"worst {max(ttfb):5.0f} ms | POST {statistics.median(posts):4.1f} ms | whole line {statistics.median(total):5.0f} ms")
        if audio_s:
            line += f" for {statistics.median(audio_s):4.1f} s of audio ({statistics.median(audio_s) * 1000 / statistics.median(total):.1f}x real time)"
        print(line, flush=True)
    print(f"worst first-audio time over all requests: {worst:.0f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
