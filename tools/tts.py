"""Narration TTS with word-level timings (Microsoft Edge neural voices via edge-tts).

Usage: python tools/tts.py <project_dir>
Writes <project_dir>/build/narration.wav and <project_dir>/build/timeline.json
timeline.json: lines[] with start/end and words[] (whitespace tokens) with global start/end seconds.
"""
import asyncio, json, os, subprocess, sys
from pathlib import Path

import edge_tts
import numpy as np

SR = 48000


async def synth(text, voice, rate, pitch, mp3_path):
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    com = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch,
                               boundary="WordBoundary", proxy=proxy)
    bounds = []
    with open(mp3_path, "wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                bounds.append({"text": chunk["text"],
                               "start": chunk["offset"] / 1e7,
                               "end": (chunk["offset"] + chunk["duration"]) / 1e7})
    return bounds


def load_wav(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le",
                          "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def align_tokens(text, bounds):
    """Map TTS boundary events onto whitespace tokens of `text` by character position."""
    tokens, pos = [], 0
    for tok in text.split():
        i = text.index(tok, pos)
        tokens.append({"text": tok, "c0": i, "c1": i + len(tok)})
        pos = i + len(tok)
    ptr = 0
    for b in bounds:
        j = text.find(b["text"], ptr)
        if j < 0:
            continue
        ptr = j + len(b["text"])
        for t in tokens:
            if t["c0"] <= j < t["c1"] or (j <= t["c0"] < ptr):
                t["start"] = min(t.get("start", 1e9), b["start"])
                t["end"] = max(t.get("end", 0), b["end"])
    # fill any token the TTS did not report (rare) by interpolation
    for k, t in enumerate(tokens):
        if "start" not in t:
            prev = tokens[k - 1]["end"] if k else 0.0
            nxt = next((u["start"] for u in tokens[k + 1:] if "start" in u), prev + 0.3)
            t["start"], t["end"] = prev, nxt
    return [{"text": t["text"], "start": t["start"], "end": t["end"]} for t in tokens]


def trim_silence(x, thr=0.01):
    idx = np.where(np.abs(x) > thr)[0]
    if len(idx) == 0:
        return x, 0.0
    a = max(0, idx[0] - int(0.02 * SR))
    b = min(len(x), idx[-1] + int(0.06 * SR))
    return x[a:b], a / SR


def main():
    proj = Path(sys.argv[1])
    cfg = json.loads((proj / "scenes.json").read_text())
    v = cfg["voice"]
    build = proj / "build"; (build / "tts").mkdir(parents=True, exist_ok=True)
    gap = np.zeros(int(v["gap_sec"] * SR), dtype=np.float32)
    lead = np.zeros(int(0.05 * SR), dtype=np.float32)
    audio, t, lines = [lead], len(lead) / SR, []
    for ln in cfg["lines"]:
        mp3 = build / "tts" / f"{ln['id']}.mp3"
        bounds = asyncio.run(synth(ln["text"], v["name"], v["rate"], v["pitch"], mp3))
        x, cut = trim_silence(load_wav(mp3))
        words = align_tokens(ln["text"], bounds)
        # edge-tts offsets run ~40 ms ahead of the decoded audio; the first word's
        # offset also ignores the voice's leading silence, so clamp it to the line start.
        for w in words:
            w["start"] = round(max(t, t + w["start"] + 0.04 - cut), 3)
            w["end"] = round(max(t, t + w["end"] + 0.04 - cut), 3)
        dur = len(x) / SR
        lines.append({"id": ln["id"], "text": ln["text"], "start": round(t, 3),
                      "end": round(t + dur, 3), "words": words})
        audio += [x, gap]
        t += dur + len(gap) / SR
        print(f"{ln['id']} {dur:.2f}s  {ln['text']}")
    y = np.concatenate(audio)
    (build / "narration.f32").write_bytes(y.astype(np.float32).tobytes())
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1",
                    "-i", str(build / "narration.f32"), str(build / "narration.wav")], check=True)
    (build / "narration.f32").unlink()
    total = len(y) / SR
    (build / "timeline.json").write_text(json.dumps(
        {"duration": round(total, 3), "lines": lines}, ensure_ascii=False, indent=1))
    print(f"total narration {total:.2f}s")


if __name__ == "__main__":
    main()
