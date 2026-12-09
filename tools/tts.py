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


def silent_runs(x, thr=0.01, min_len=0.15):
    """(start, end) seconds of stretches quieter than thr, measured in 10 ms windows."""
    win = int(0.01 * SR)
    n = len(x) // win
    quiet = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(1)) < thr
    runs, i = [], 0
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if (j - i) * 0.01 >= min_len:
                runs.append((i * 0.01, j * 0.01))
            i = j
        else:
            i += 1
    return runs


def set_pauses(x, words, pauses):
    """Shorten the pause after given words, e.g. {"루이바오,": 0.25}: the silence that follows the
    word is cut down to that many seconds and later word timings move earlier to match.
    Word times are line-local seconds; returns the new audio and words."""
    runs = silent_runs(x)
    cuts = []  # (start, end) seconds removed from the line audio
    for k, w in enumerate(words):
        if w["text"] not in pauses:
            continue
        nxt_end = words[k + 1]["end"] if k + 1 < len(words) else len(x) / SR
        run = next(((a, b) for a, b in runs if w["start"] <= a <= nxt_end), None)
        if run is None or run[1] - run[0] <= pauses[w["text"]]:
            continue
        a, b = run
        keep = pauses[w["text"]]
        c0, c1 = a + keep / 2, b - keep / 2
        cuts.append((c0, c1))
        if k + 1 < len(words):  # the next word starts when its sound does
            words[k + 1]["start"] = max(words[k + 1]["start"], b)

    def remap(t):
        shift = 0.0
        for c0, c1 in cuts:
            if t >= c1:
                shift += c1 - c0
            elif t > c0:
                return c0 - shift
        return t - shift

    for w in words:
        w["start"], w["end"] = remap(w["start"]), remap(w["end"])
    keep_mask = np.ones(len(x), bool)
    for c0, c1 in cuts:
        keep_mask[int(c0 * SR):int(c1 * SR)] = False
        print(f"  pause shortened by {c1 - c0:.2f}s")
    return x[keep_mask], words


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
            w["start"] = max(0.0, w["start"] + 0.04 - cut)
            w["end"] = max(0.0, w["end"] + 0.04 - cut)
        if ln.get("pauses"):
            x, words = set_pauses(x, words, ln["pauses"])
        for w in words:
            w["start"] = round(t + w["start"], 3)
            w["end"] = round(t + w["end"], 3)
        dur = len(x) / SR
        lines.append({"id": ln["id"], "text": ln["text"], "start": round(t, 3),
                      "end": round(t + dur, 3), "words": words})
        # optional extra silence after a line (e.g. a quiz countdown): "gap_after": seconds
        extra = np.zeros(int(ln.get("gap_after", 0.0) * SR), dtype=np.float32)
        audio += [x, gap, extra]
        t += dur + (len(gap) + len(extra)) / SR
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
