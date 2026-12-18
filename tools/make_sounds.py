#!/usr/bin/env python3
"""Synthesize Morten's sounds: soft, quiet, chill.

done.wav  - two warm rising notes (Claude finished)
alert.wav - one soft low note (Claude needs input)
Replace either file with your own 16-bit WAV at any time.
"""
import math, struct, wave
from pathlib import Path

RATE = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "sounds"
VOLUME = 0.30  # peak level, 0..1. Lower = quieter.


def note(freq, dur, start=0.0):
    """Soft marimba-ish pluck: sine + quiet octave, gentle attack, long decay."""
    out = []
    for i in range(int(RATE * dur)):
        t = i / RATE
        env = min(1.0, t / 0.012) * math.exp(-t * 5.0)
        s = math.sin(2 * math.pi * freq * t) + 0.12 * math.sin(4 * math.pi * freq * t) * math.exp(-t * 12)
        out.append(s * env)
    return [0.0] * int(RATE * start) + out


def mix(*tracks):
    n = max(len(t) for t in tracks)
    return [sum(t[i] for t in tracks if i < len(t)) for i in range(n)]


def write(name, samples):
    OUT.mkdir(parents=True, exist_ok=True)
    peak = max(abs(s) for s in samples) or 1.0
    with wave.open(str(OUT / name), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(s / peak * VOLUME * 32767)) for s in samples))


if __name__ == "__main__":
    write("done.wav", mix(note(523.25, 0.9), note(659.25, 1.1, start=0.14)))  # C5 -> E5
    write("alert.wav", note(392.0, 0.8))  # G4
    print(f"wrote {OUT}/done.wav and alert.wav")
