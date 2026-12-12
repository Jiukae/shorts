"""Procedural (royalty-free) BGM + SFX and the final audio mix.

Everything here is synthesized from scratch with numpy, so there is no music licensing issue.
Usage: python tools/audio.py <project_dir>
"bgm": false in scenes.json leaves the music out (narration + sound effects only), e.g. when
music is added later in the YouTube editor.
Needs build/narration.wav and build/cuts.json (written by render.py --plan).
Writes build/mix.wav (48 kHz stereo, loudness-normalized to about -14 LUFS later by ffmpeg).
"""
import json, subprocess, sys
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve, butter, sosfilt

SR = 48000
rng = np.random.default_rng(7)


def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def piano(freq, dur, vel=0.5):
    """Soft felt-piano-like tone: a few decaying harmonics with a gentle attack."""
    t = np.arange(int(dur * SR)) / SR
    env = (1 - np.exp(-t / 0.006)) * np.exp(-t / (0.9 + 140 / freq))
    y = np.zeros_like(t)
    for k, a in [(1, 1.0), (2, 0.35), (3, 0.12), (4, 0.05)]:
        y += a * np.sin(2 * np.pi * freq * k * t * (1 + 0.0004 * k)) * np.exp(-t * k * 0.6)
    return vel * env * y


def pad(freqs, dur):
    t = np.arange(int(dur * SR)) / SR
    y = np.zeros_like(t)
    for f in freqs:
        for det in (-0.12, 0.0, 0.12):
            y += np.sin(2 * np.pi * (f + det) * t + rng.uniform(0, 6.28))
    a = min(0.8, dur / 3)
    env = np.minimum(1, t / a) * np.minimum(1, (dur - t) / a)
    sos = butter(2, 1400, "low", fs=SR, output="sos")
    return sosfilt(sos, y * env) / (len(freqs) * 3)


def reverb(x, seconds=2.2, mix=0.28):
    n = int(seconds * SR)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 3.2)
    ir /= np.sqrt(np.sum(ir ** 2))
    wet = fftconvolve(x, ir)[: len(x)]
    return (1 - mix) * x + mix * wet


def bgm(total):
    """Gentle, slightly sad piano + pad loop in A minor, 76 BPM (Am - F - C - G)."""
    bpm = 76
    beat = 60 / bpm
    bar = 4 * beat
    chords = [  # (bass, chord tones as MIDI)
        (45, [57, 60, 64]),  # Am
        (41, [57, 60, 65]),  # F
        (48, [55, 60, 64]),  # C
        (43, [55, 59, 62]),  # G
    ]
    melody = [76, 74, 72, 71, 72, 69, 67, 69, 72, 71, 67, 74, 72, 71, 69, 67]
    n = int((total + 3) * SR)
    y = np.zeros(n)
    t0, i = 0.0, 0
    while t0 < total + 1:
        bass, tones = chords[i % 4]
        s = int(t0 * SR)
        p = pad([midi(m) for m in tones], bar + 0.4) * 0.22
        y[s:s + len(p)] += p[: n - s]
        b = piano(midi(bass), bar, 0.28)
        y[s:s + len(b)] += b[: n - s]
        arp = tones + [tones[1] + 12]
        for k in range(8):  # eighth-note arpeggio
            st = int((t0 + k * beat / 2) * SR)
            if st >= n:
                break
            note = piano(midi(arp[k % 4] + 12), 1.6, 0.10 + 0.03 * (k % 2 == 0))
            y[st:st + len(note)] += note[: n - st]
        for k in range(2):  # sparse melody, half notes
            st = int((t0 + k * 2 * beat) * SR)
            note = piano(midi(melody[(2 * i + k) % len(melody)]), 2.4, 0.16)
            y[st:st + len(note)] += note[: n - st]
        t0 += bar
        i += 1
    y = reverb(y)
    y = y[: int(total * SR)]
    fade = int(0.6 * SR)
    y[-fade:] *= np.linspace(1, 0, fade)
    y[: int(0.05 * SR)] *= np.linspace(0, 1, int(0.05 * SR))
    return y / (np.max(np.abs(y)) + 1e-9)


def whoosh(dur=0.45):
    t = np.arange(int(dur * SR)) / SR
    noise = rng.standard_normal(len(t))
    out = np.zeros_like(t)
    # sweep a band-pass upward by crossfading a few filtered bands
    bands = [(300, 800), (700, 1800), (1500, 4000), (3000, 8000)]
    for j, (lo, hi) in enumerate(bands):
        sos = butter(2, [lo, hi], "band", fs=SR, output="sos")
        w = np.clip(1 - np.abs(t / dur * len(bands) - j - 0.5) / 1.2, 0, 1)
        out += sosfilt(sos, noise) * w
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 2
    return out * env / (np.max(np.abs(out * env)) + 1e-9)


def thud():
    t = np.arange(int(0.5 * SR)) / SR
    f = 90 * np.exp(-t * 6) + 45
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)
    click = sosfilt(butter(2, 2500, "low", fs=SR, output="sos"), rng.standard_normal(len(t))) * np.exp(-t * 60)
    y = body + 0.5 * click
    return y / np.max(np.abs(y))


def ding():
    t = np.arange(int(1.2 * SR)) / SR
    y = sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d) for f, a, d in
            [(1318.5, 1, 3.5), (2637, 0.3, 6), (3951, 0.12, 9)])
    return y / np.max(np.abs(y))


def thunder(seed=0):
    """Lightning crack (bright noise burst) followed by a low rolling rumble."""
    r = np.random.default_rng(100 + seed)
    t = np.arange(int(1.6 * SR)) / SR
    noise = r.standard_normal(len(t))
    crack = sosfilt(butter(2, 1200, "high", fs=SR, output="sos"), noise) * np.exp(-t * 28)
    crack += sosfilt(butter(2, [300, 3000], "band", fs=SR, output="sos"), noise) * np.exp(-np.maximum(t - 0.06, 0) * 18) * (t > 0.06) * 0.6
    rumble = sosfilt(butter(4, 160, "low", fs=SR, output="sos"), r.standard_normal(len(t)))
    rumble /= np.max(np.abs(rumble)) + 1e-9
    wob = 0.6 + 0.4 * np.sin(2 * np.pi * 3.1 * t + r.uniform(0, 6))
    rumble *= np.clip(t / 0.05, 0, 1) * np.exp(-t * 2.4) * wob
    y = 0.8 * crack / (np.max(np.abs(crack)) + 1e-9) + 1.1 * rumble
    return y / np.max(np.abs(y))


def tick(high=True):
    """Stopwatch tick (high) / tock (low): a short filtered click plus a fast-decaying blip."""
    t = np.arange(int(0.07 * SR)) / SR
    f = 2600 if high else 1900
    blip = np.sin(2 * np.pi * f * t) * np.exp(-t * 90)
    click = sosfilt(butter(2, 3000, "high", fs=SR, output="sos"), rng.standard_normal(len(t))) * np.exp(-t * 400)
    y = blip + 0.6 * click
    return y / np.max(np.abs(y))


def place(buf, clip, at, gain):
    s = int(at * SR)
    if s >= len(buf):
        return
    e = min(len(buf), s + len(clip))
    buf[s:e] += clip[: e - s] * gain


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1",
                          "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64)


def main():
    proj = Path(sys.argv[1])
    build = proj / "build"
    plan = json.loads((build / "cuts.json").read_text())
    total = plan["duration"]
    voice = load(build / "narration.wav")
    n = int(total * SR)
    voice = np.pad(voice, (0, max(0, n - len(voice))))[:n]

    cfg = json.loads((proj / "scenes.json").read_text())
    music = bgm(total) if cfg.get("bgm", True) else np.zeros(n)
    # duck the music under the voice (simple envelope follower)
    env = np.abs(voice)
    k = int(0.15 * SR)
    env = np.convolve(env, np.ones(k) / k, mode="same")
    duck = 1 - 0.55 * np.clip(env / (np.percentile(env, 95) + 1e-9), 0, 1)
    music = music * duck * 0.16

    sfx = np.zeros(n)
    w = whoosh()
    for c in plan["cuts"][1:]:
        place(sfx, w, c["t"] - 0.22, 0.10)
    for t in plan.get("thuds", []):
        place(sfx, thud(), t, 0.55)
    for t in plan.get("dings", []):
        place(sfx, ding(), t, 0.12)
    for j, t in enumerate(plan.get("thunders", [])):
        place(sfx, thunder(j), max(0.0, t - 0.02), 0.32)
    # quiz stopwatch: tick-tock every half second, louder where nobody is speaking
    speaking = np.clip(env / (np.percentile(env, 95) + 1e-9), 0, 1)
    for a, b in plan.get("ticks", []):
        k, t = 0, a + 0.05
        while t < b - 0.05:
            g = 0.10 + 0.16 * (1 - speaking[min(int(t * SR), n - 1)])
            place(sfx, tick(k % 2 == 0), t, g)
            t += 0.5; k += 1

    mix = voice * 1.0 + music + sfx
    # tiny stereo width for music/sfx only
    left = voice + music * 0.95 + sfx
    right = voice + np.roll(music, int(0.012 * SR)) * 0.95 + sfx
    st = np.stack([left, right], axis=1)
    st /= max(1.0, np.max(np.abs(st)) / 0.95)
    (build / "mix.f32").write_bytes(st.astype(np.float32).tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2",
                    "-i", str(build / "mix.f32"), str(build / "mix.wav")], check=True)
    (build / "mix.f32").unlink()
    print("mix", total, "s")


if __name__ == "__main__":
    main()
