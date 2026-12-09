#!/usr/bin/env python3
"""Make SignCoach's spoken sign clips, public/voice/<sign>.m4a, from the "say" lines in lessons.json.

The voice is Kokoro (https://huggingface.co/hexgrad/Kokoro-82M, Apache-2.0), a small neural text-to-speech
model, run on this Mac through kokoro-onnx (MIT). The page plays these clips, so every phone and computer
hears the same warm voice; it falls back to the browser's own voice only when a clip is missing.

One-time setup (about 440 MB, all inside tools/.voice-cache, which git ignores):
    uv venv --python 3.12 tools/.voice-cache/venv
    uv pip install --python tools/.voice-cache/venv/bin/python kokoro-onnx==0.6.1 soundfile
    download kokoro-v1.0.onnx and voices-v1.0.bin from
    https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0 into tools/.voice-cache/models/

Run from the signcoach folder:
    tools/.voice-cache/venv/bin/python tools/make_voice.py                  # every sign
    tools/.voice-cache/venv/bin/python tools/make_voice.py --only Hello,A   # just these signs
    tools/.voice-cache/venv/bin/python tools/make_voice.py --sample "Hello!" --voice af_bella --out /tmp/try.m4a

Re-run it after changing a "say" line. Clip names come from the sign's name, the same way index.html finds them.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = HERE / ".voice-cache" / "models"
OUT = ROOT / "public" / "voice"

VOICE = "af_heart"   # Kokoro's warmest American English voice; see --voice
SPEED = 0.9          # a little slower than normal: unhurried, easy for kids to follow
TARGET_RMS_DB = -21  # gentle, even loudness across clips
PEAK_DB = -4         # never louder than this
BITRATE = 48000      # AAC, mono: about 6 KB per second of speech


def slug(name):
    """'What's your name?' -> 'whats-your-name', 'A' -> 'a'. index.html's clipFor() does the same."""
    s = name.lower().replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def voice_style(kokoro, spec):
    """A voice name, or a blend such as 'af_heart:0.7,af_bella:0.3'."""
    if ":" not in spec:
        return spec
    parts = [p.split(":") for p in spec.split(",")]
    total = sum(float(w) for _, w in parts)
    return sum(kokoro.get_voice_style(n) * (float(w) / total) for n, w in parts)


def polish(audio, rate):
    """Trim the silence around the words, even out the loudness, and fade the edges so nothing clicks."""
    audio = np.asarray(audio, dtype=np.float32)
    loud = np.flatnonzero(np.abs(audio) > 0.02 * np.abs(audio).max())
    if loud.size:
        audio = audio[max(loud[0] - int(0.06 * rate), 0): loud[-1] + int(0.18 * rate)]
    voiced = audio[np.abs(audio) > 0.02 * np.abs(audio).max()]
    rms = float(np.sqrt(np.mean(voiced ** 2))) if voiced.size else 1e-6
    gain = 10 ** (TARGET_RMS_DB / 20) / max(rms, 1e-6)
    gain = min(gain, 10 ** (PEAK_DB / 20) / max(float(np.abs(audio).max()), 1e-6))
    audio = audio * gain
    fade_in, fade_out = int(0.012 * rate), int(0.06 * rate)
    audio[:fade_in] *= np.linspace(0, 1, fade_in)
    audio[-fade_out:] *= np.linspace(1, 0, fade_out)
    return audio


def make_clip(kokoro, text, voice, speed, out):
    audio, rate = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
    audio = polish(audio, rate)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "clip.wav"
        sf.write(wav, audio, rate, subtype="PCM_16")
        # afconvert ships with macOS: AAC in an .m4a file plays in every current browser.
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", str(BITRATE), str(wav), str(out)],
                       check=True, capture_output=True)
    return len(audio) / rate


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice", default=VOICE, help=f"Kokoro voice or blend (default {VOICE})")
    ap.add_argument("--speed", type=float, default=SPEED, help=f"speaking speed (default {SPEED})")
    ap.add_argument("--only", help="comma-separated sign names to (re)make")
    ap.add_argument("--sample", help="make one clip of this text instead of the course")
    ap.add_argument("--out", help="where to write --sample")
    args = ap.parse_args()

    kokoro = Kokoro(str(CACHE / "kokoro-v1.0.onnx"), str(CACHE / "voices-v1.0.bin"))
    voice = voice_style(kokoro, args.voice)

    if args.sample:
        out = Path(args.out or "sample.m4a")
        secs = make_clip(kokoro, args.sample, voice, args.speed, out)
        print(f"{out}  {secs:.1f}s  {out.stat().st_size / 1024:.0f} KB")
        return

    lessons = json.loads((ROOT / "lessons.json").read_text())["lessons"]
    signs = [s for lesson in lessons for s in lesson["signs"]]
    if args.only:
        wanted = {n.strip() for n in args.only.split(",")}
        signs = [s for s in signs if s["name"] in wanted]
    names = [slug(s["name"]) for s in signs]
    if len(set(names)) != len(names):
        sys.exit("Two signs would share a clip name; rename one.")

    total = 0
    for s in signs:
        out = OUT / f"{slug(s['name'])}.m4a"
        secs = make_clip(kokoro, s.get("say") or f"{s['name']}!", voice, args.speed, out)
        total += out.stat().st_size
        print(f"{out.relative_to(ROOT)}  {secs:.1f}s  {out.stat().st_size / 1024:.0f} KB")
    all_clips = sum(p.stat().st_size for p in OUT.glob("*.m4a"))
    print(f"{len(signs)} clips made ({total / 1024:.0f} KB); public/voice holds {all_clips / 1024 / 1024:.2f} MB")


if __name__ == "__main__":
    main()
