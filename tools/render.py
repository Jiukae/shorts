"""Compose the 1080x1920 Shorts video: AI motion clips (or stills with 2.5D parallax as a fallback),
real footage frames, fixed top title, big hook caption, word-synced pop-in captions with keyword
highlights, a stamp graphic and an end card.

Usage:
  python tools/render.py <project_dir> --plan     # writes build/cuts.json (needed by audio.py)
  python tools/render.py <project_dir>            # renders build/video.mp4 (no audio)
  python tools/render.py <project_dir> --stills   # writes a few preview frames to build/preview/
  python tools/render.py <project_dir> --stills --at 4.8,10.7   # preview frames at given times
"""
import argparse, json, math, subprocess
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
ROOT = Path(__file__).resolve().parent.parent
FONT_CAP = str(ROOT / "assets/fonts/Pretendard-Black.otf")
FONT_SUB = str(ROOT / "assets/fonts/Pretendard-ExtraBold.otf")
FONT_TITLE = str(ROOT / "assets/fonts/BlackHanSans-Regular.ttf")
YELLOW = (255, 217, 61)
WHITE = (255, 255, 255)
RED = (255, 48, 48)      # "red" keys in a line (e.g. the word 피 in a hook)
CAP_Y = 1420          # caption center line: lower-middle of the frame (bottom edge ~1495)
SAFE_BOTTOM = int(H * 0.85)  # nothing is drawn below this line (Shorts buttons/title area)
TAIL = 0.2            # seconds of picture after the last word before the end card


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    return 0.5 - 0.5 * math.cos(math.pi * min(max(x, 0), 1))


# ----------------------------------------------------------------------------- planning
def plan(proj):
    cfg = json.loads((proj / "scenes.json").read_text())
    tl = json.loads((proj / "build/timeline.json").read_text())
    lines = {l["id"]: l for l in tl["lines"]}
    end_start = round(tl["lines"][-1]["end"] + cfg.get("tail", TAIL), 3)
    ec = cfg.get("endcard")
    duration = round(end_start + (ec["duration"] if ec else 0.0), 3)
    shots = []
    for i, s in enumerate(cfg["shots"]):
        if s["line"] == "END":
            t = end_start
        elif s.get("after"):   # starts when that line ends (e.g. a silent quiz after its question)
            t = lines[s["after"]]["end"] + s.get("after_offset", 0.0)
        else:
            ln = lines[s["line"]]
            t = 0.0 if i == 0 else (ln["start"] if s["word"] == 0 else ln["words"][s["word"]]["start"])
        shots.append({**s, "start": round(t, 3)})
    for i, s in enumerate(shots):
        s["end"] = shots[i + 1]["start"] if i + 1 < len(shots) else duration
    thuds, dings, thunders = [], [], []
    for s in shots:
        if s.get("overlay") in ("stamp", "contract"):
            ln = lines[s["line"]]
            # slam the stamp on a word: "만" (start of "만 4살 전에") / "빌려준" for the paw print
            key = s.get("stamp_word", "만" if s["overlay"] == "stamp" else "빌려준")
            k = next(j for j, w in enumerate(ln["words"]) if strip_punct(w["text"]) == key)
            s["stamp_t"] = ln["words"][k]["start"]
            thuds.append(s["stamp_t"])
    for s in shots:
        # "events": {name: word} -> seconds from the shot start, used by diagrams / photo pins;
        # "sfx": {name: "thud"|"ding"|"thunder"} adds a sound on that event
        if s.get("events") and s["line"] in lines:
            s["event_t"] = {}
            for name, key in s["events"].items():
                # "L5:철분이" points at a word of another line (a shot spanning several lines)
                lid, key = key.split(":", 1) if ":" in key and key.split(":", 1)[0] in lines else (s["line"], key)
                ws = lines[lid]["words"]
                w = next(w for w in ws if strip_punct(w["text"]).startswith(key) or key in w["text"])
                s["event_t"][name] = round(w["start"] - s["start"], 3)
                kind = s.get("sfx", {}).get(name)
                if kind:
                    {"thud": thuds, "thunder": thunders}.get(kind, dings).append(w["start"])
    hook = lines[cfg["lines"][0]["id"]]
    keys = cfg["lines"][0].get("highlight", []) + cfg["lines"][0].get("red", [])
    hook_sfx = cfg.get("hook", {}).get("sfx", "ding")   # sound on the hook's first highlighted word
    if keys and hook_sfx:
        k = next(j for j, w in enumerate(hook["words"]) if keys[0] in w["text"])
        {"thud": thuds, "thunder": thunders}.get(hook_sfx, dings).append(hook["words"][k]["start"])
    # stopwatch ticking during a quiz: from the quiz start until its "timeup" event
    ticks = [[round(s["start"] + s.get("timer_start", 0.3), 3), round(s["start"] + s["event_t"]["timeup"], 3)]
             for s in shots if s["type"] == "quiz" and "timeup" in s.get("event_t", {})]
    if ec and "stages" in ec:
        dings += [end_start + st["at"] for st in ec["stages"]]
    elif ec:
        dings += [end_start, end_start + ec["question_at"]]
    out = {"duration": duration, "end_start": end_start if ec else None,
           "cuts": [{"t": s["start"], "id": s["id"]} for s in shots],
           "thuds": thuds, "dings": dings, "thunders": thunders, "ticks": ticks, "shots": shots}
    (proj / "build/cuts.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return cfg, tl, out


# ----------------------------------------------------------------------------- captions
def strip_punct(s):
    return s.rstrip(".,!?")


def segments(word, keys, base=WHITE, red=()):
    """Split one word into (text, color) runs, coloring every highlight substring yellow
    (and every `red` substring red)."""
    marks = [None] * len(word)
    for ks, col in ((keys, YELLOW), (red, RED)):
        for k in ks:
            i = word.find(k)
            while k and i >= 0:
                for j in range(i, i + len(k)):
                    marks[j] = col
                i = word.find(k, i + len(k))
    runs = []
    for ch, m in zip(word, marks):
        col = m or base
        if runs and runs[-1][1] == col:
            runs[-1] = (runs[-1][0] + ch, col)
        else:
            runs.append((ch, col))
    return runs


def caption_chunks(tl, cfg, skip_lines=()):
    """Group words into short one-line chunks (Korean shorts style: 2-3 words, <= ~10 chars)."""
    hl = {l["id"]: [strip_punct(h) for h in l.get("highlight", [])] for l in cfg["lines"]}
    # "breaks": words after which a caption must end (keeps phrases like "1월에 한국은 한겨울" together)
    brk = {l["id"]: set(l.get("breaks", [])) for l in cfg["lines"]}
    reds = {l["id"]: l.get("red", []) for l in cfg["lines"]}
    rep = cfg.get("caption_replace", {})

    def shown(text):
        for a, b in rep.items():
            text = text.replace(a, b)
        return text
    chunks = []

    def split_phrase(ws):
        """DP split: chunks near 7 Hangul chars, never over 10, avoid 1-2 char orphans."""
        L = [len(shown(strip_punct(w["text"]))) for w in ws]
        n = len(ws)
        best = [0.0] + [math.inf] * n
        back = [0] * (n + 1)
        for i in range(1, n + 1):
            for j in range(i):
                c = sum(L[j:i])
                cost = (c - 7) ** 2 if (c <= 10 or i - j == 1) else math.inf
                if i - j == 1 and c <= 2:
                    cost += 12
                if best[j] + cost < best[i]:
                    best[i], back[i] = best[j] + cost, j
        cuts, i = [], n
        while i > 0:
            cuts.append((back[i], i)); i = back[i]
        return [ws[a:b] for a, b in reversed(cuts)]

    for ln in tl["lines"]:
        if ln["id"] in skip_lines:
            continue
        phrases, cur = [], []
        for w in ln["words"]:
            cur.append(w)
            if w["text"].endswith((",", ".", "!", "?")) or strip_punct(w["text"]) in brk[ln["id"]]:
                phrases.append(cur); cur = []
        if cur:
            phrases.append(cur)
        for ph in phrases:
            for cur in split_phrase(ph):
                chunks.append({"words": [segments(shown(strip_punct(x["text"])), hl[ln["id"]], red=reds[ln["id"]])
                                         for x in cur],
                               "start": cur[0]["start"], "line_end": ln["end"]})
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1]["start"] if i + 1 < len(chunks) else c["line_end"] + TAIL
        c["end"] = nxt if nxt - c["line_end"] < 0.4 else c["line_end"] + 0.15
    return chunks


def render_text_line(parts, font_path, size, stroke, shadow=True):
    """parts: list of words; a word is (text, color) or a list of (text, color) runs that are
    drawn without spaces between them. Returns an RGBA PIL image with outline + shadow."""
    words = [[p] if isinstance(p, tuple) else p for p in parts]
    font = ImageFont.truetype(font_path, size)
    space = font.getlength(" ")
    widths = [sum(font.getlength(t) for t, _ in w) for w in words]
    tw = int(sum(widths) + space * (len(words) - 1)) + stroke * 2 + 20
    asc, desc = font.getmetrics()
    th = asc + desc + stroke * 2 + 20
    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # two passes (all outlines, then all fills) so a run's outline never covers its neighbour
    for outline in (True, False):
        x = stroke + 10
        for w in words:
            for t, col in w:
                if outline:
                    d.text((x, stroke + 10), t, font=font, fill=(0, 0, 0, 255), stroke_width=stroke,
                           stroke_fill=(0, 0, 0, 255))
                else:
                    d.text((x, stroke + 10), t, font=font, fill=col + (255,))
                x += font.getlength(t)
            x += space
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sh.putalpha(img.getchannel("A").filter(ImageFilter.GaussianBlur(10)).point(lambda a: a * 0.6))
        base = Image.new("RGBA", (tw + 8, th + 8), (0, 0, 0, 0))
        base.alpha_composite(sh, (8, 8))
        base.alpha_composite(img, (0, 0))
        img = base
    return img


def fit_width(img, maxw):
    if img.width <= maxw:
        return img
    r = maxw / img.width
    return img.resize((maxw, int(img.height * r)), Image.LANCZOS)


# ----------------------------------------------------------------------------- compositing helpers
def alpha_over(dst, src_rgba, x, y):
    """Composite PIL RGBA (or numpy RGBA) onto numpy RGB frame at (x, y) top-left."""
    src = np.asarray(src_rgba) if not isinstance(src_rgba, np.ndarray) else src_rgba
    h, w = src.shape[:2]
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x0 >= x1 or y0 >= y1:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    a = s[..., 3:4] / 255.0
    d = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = (s[..., :3] * a + d * (1 - a)).astype(np.uint8)


def scaled(img_rgba, s):
    if abs(s - 1) < 1e-3:
        return img_rgba
    w, h = img_rgba.size
    return img_rgba.resize((max(1, int(w * s)), max(1, int(h * s))), Image.BILINEAR)


def cover(img, w, h):
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    r = cv2.resize(img, (math.ceil(iw * s), math.ceil(ih * s)), interpolation=cv2.INTER_LANCZOS4)
    y, x = (r.shape[0] - h) // 2, (r.shape[1] - w) // 2
    return r[y:y + h, x:x + w]


def rounded_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    return np.asarray(m)


# ----------------------------------------------------------------------------- shot sources
class AIShot:
    def __init__(self, shot, proj, depth_fn):
        path = proj / "ai_images" / shot["image"]
        if not path.exists():  # draft preview before every image is generated
            path = sorted((proj / "ai_images").glob("*.jpg"))[0]
            print(f"WARNING: {shot['image']} missing, using {path.name} as placeholder")
        rgb = np.asarray(Image.open(path).convert("RGB"))
        # cover 1080x1920 with 6% headroom for camera moves
        ih, iw = rgb.shape[:2]
        s = max(W / iw, H / ih) * 1.06
        self.img = cv2.resize(rgb, (math.ceil(iw * s), math.ceil(ih * s)), interpolation=cv2.INTER_LANCZOS4)
        d = depth_fn(path)
        self.depth = cv2.resize(d, (self.img.shape[1], self.img.shape[0]), interpolation=cv2.INTER_LINEAR)
        self.motion = shot.get("motion", "push_in")
        self.dur = shot["end"] - shot["start"]
        ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
        self.xs, self.ys = xs, ys

    def frame(self, t):
        p = ease_in_out(t / max(self.dur, 1e-3))
        ih, iw = self.img.shape[:2]
        cx, cy = iw / 2, ih / 2
        m = self.motion
        zoom = {"push_in": 1.0 + 0.10 * p, "push_in_fast": 1.0 + 0.16 * ease_out(t / max(self.dur, 1e-3)),
                "pull_out": 1.12 - 0.10 * p, "pan_right": 1.06}.get(m, 1.0 + 0.08 * p)
        pan = (p - 0.5) * 0.05 * iw if m == "pan_right" else 0.0
        par = {"push_in": 0.05, "push_in_fast": 0.06, "pull_out": 0.05, "pan_right": 0.03}.get(m, 0.04)
        ox, oy = self.xs - W / 2, self.ys - H / 2
        u0 = (cx + ox / zoom + pan).astype(np.float32)
        v0 = (cy + oy / zoom).astype(np.float32)
        d = cv2.remap(self.depth, u0, v0, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT) - 0.5
        z = zoom * (1 + par * p * d) if m != "pan_right" else zoom
        shift = (0.025 * iw * (p - 0.5) * d) if m == "pan_right" else 0.0
        u = (cx + ox / z + pan + shift).astype(np.float32)
        v = (cy + oy / z).astype(np.float32)
        return cv2.remap(self.img, u, v, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


class AIVideoShot:
    """An AI-generated motion clip (projects/<id>/ai_video/<shot>.mp4), upscaled to fill the frame,
    with the same gentle push-in / pull-out zoom the stills use."""

    def __init__(self, shot, path):
        self.dur = shot["end"] - shot["start"]
        self.motion = shot.get("motion", "push_in")
        probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                "stream=width,height", "-of", "csv=p=0", str(path)],
                               capture_output=True, text=True, check=True).stdout.strip().split(",")
        w, h = int(probe[0]), int(probe[1])
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        self.frames = np.frombuffer(raw, np.uint8).reshape(-1, h, w, 3)
        if shot.get("clip_range"):  # keep only the clean part of a generated clip: [first, last) frame
            a, b = shot["clip_range"]
            self.frames = self.frames[a:b]
        self.src_fps = shot.get("clip_fps", 24)
        clip_dur = len(self.frames) / self.src_fps
        # fit the clip's motion into the shot: speed up short shots (max 1.5x) and slow down long
        # ones (min 0.6x) so the action is always seen
        self.speed = max(0.6, min(1.5, clip_dur / max(self.dur, 1e-3)))
        s = max(W / w, H / h) * 1.10
        self.size = (math.ceil(w * s), math.ceil(h * s))

    def frame(self, t):
        i = min(int(t * self.speed * self.src_fps), len(self.frames) - 1)
        img = cv2.resize(self.frames[i], self.size, interpolation=cv2.INTER_LANCZOS4)
        blur = cv2.GaussianBlur(img, (0, 0), 1.2)
        img = cv2.addWeighted(img, 1.5, blur, -0.5, 0)  # light unsharp mask after upscaling
        p = ease_in_out(t / max(self.dur, 1e-3))
        zoom = {"push_in": 1.0 + 0.08 * p, "push_in_fast": 1.0 + 0.14 * ease_out(t / max(self.dur, 1e-3)),
                "pull_out": 1.10 - 0.08 * p}.get(self.motion, 1.0 + 0.06 * p)
        ih, iw = img.shape[:2]
        ch = int(min(ih, iw * H / W) / 1.10 / zoom)   # crop with the output's 9:16 aspect
        cw = int(ch * W / H)
        x0, y0 = (iw - cw) // 2, (ih - ch) // 2
        return cv2.resize(img[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)


class PhotoShot:
    """A real photo filling the whole 9:16 frame (crop [x, y, w, h] in source pixels) with a slow
    zoom ("push_in" | "pull_out"), a small "실제 사진" label and its credit."""

    def __init__(self, shot):
        self.dur = shot["end"] - shot["start"]
        self.motion = shot.get("motion", "push_in")
        x, y, w, h = shot["crop"]
        im = np.asarray(Image.open(ROOT / shot["src"]).convert("RGB"))[y:y + h, x:x + w]
        s = max(W / w, H / h) * 1.12
        img = cv2.resize(im, (math.ceil(w * s), math.ceil(h * s)), interpolation=cv2.INTER_LANCZOS4)
        blur = cv2.GaussianBlur(img, (0, 0), 1.6)
        self.img = cv2.addWeighted(img, 1.45, blur, -0.45, 0)  # unsharp after upscaling
        fx, fy = shot.get("focus", [0.5, 0.5])                   # zoom target, as a fraction of the crop
        self.fx, self.fy = fx * self.img.shape[1], fy * self.img.shape[0]
        self.label = RealShot._label(shot.get("label", "실제 사진")) if shot.get("label", "실제 사진") else None
        self.credit = render_text_line([(shot["credit"], (240, 240, 240))], FONT_SUB, 28, 4, shadow=False) \
            if shot.get("credit") else None
        self.crop, self.s_img = (x, y, w, h), self.img.shape[1] / w
        self.pin = shot.get("pin")
        if self.pin:
            self.pin_img = RealShot._pin_img()
            self.pin_label = RealShot._pill(self.pin["label"])
            self.pin_sub = RealShot._sub_pill(self.pin["sub"]) if self.pin.get("sub") else None
            self.pin_t = shot.get("event_t", {}).get("pin", 0.3)

    def frame(self, t):
        p = ease_in_out(t / max(self.dur, 1e-3))
        z = {"push_in": 1.0 + 0.12 * p, "pull_out": 1.12 - 0.12 * p}.get(self.motion, 1.0 + 0.08 * p)
        ih, iw = self.img.shape[:2]
        ch = ih / 1.12 / z
        cw = ch * W / H
        x0 = min(max(self.fx - cw / 2, 0), iw - cw)
        y0 = min(max(self.fy - ch / 2, 0), ih - ch)
        frame = cv2.resize(self.img[int(y0):int(y0 + ch), int(x0):int(x0 + cw)], (W, H),
                           interpolation=cv2.INTER_LINEAR)
        if self.pin and t >= self.pin_t:
            x, y, _, _ = self.crop
            tipx = ((self.pin["x"] - x) * self.s_img - x0) * W / cw
            tipy = ((self.pin["y"] - y) * self.s_img - y0) * H / ch
            k = t - self.pin_t
            drop = 1 - ease_out(min(1, k / 0.22))
            if k > 0.22:  # ring pulse at the tip
                r = int(14 + 56 * ((k - 0.22) % 0.9 / 0.9))
                cv2.circle(frame, (int(tipx), int(tipy)), r, (255, 217, 61), 5, cv2.LINE_AA)
            pi = self.pin_img
            alpha_over(frame, scaled(pi, 1.3), int(tipx - pi.width * 0.65), int(tipy - pi.height * 1.3 - 160 * drop))
            if k > 0.2:
                lab = scaled(self.pin_label, 0.7 + 0.3 * ease_out(min(1, (k - 0.2) / 0.15)))
                alpha_over(frame, lab, int(tipx - lab.width / 2), int(tipy - pi.height * 1.3 - lab.height - 8))
            if self.pin_sub is not None and k > 0.35:
                sub = scaled(self.pin_sub, 0.7 + 0.3 * ease_out(min(1, (k - 0.35) / 0.15)))
                alpha_over(frame, sub, int(tipx - sub.width / 2), int(tipy + 34))
        if self.label is not None:
            k = ease_out(min(1, t / 0.2))
            alpha_over(frame, scaled(self.label, 0.85 * (0.7 + 0.3 * k)), 30, 420)
        if self.credit is not None:
            alpha_over(frame, self.credit, W - self.credit.width - 24, SAFE_BOTTOM - self.credit.height - 8)
        return frame


class RealShot:
    """Real footage shown in a wide rounded frame over a blurred copy of itself, with a label,
    a readable description under it and the CC credit inside the frame."""
    BW, BH = 1040, 780      # 4:3, almost the full screen width
    TOP = 350

    def __init__(self, shot, proj):
        self.shot = shot
        self.dur = shot["end"] - shot["start"]
        x, y, w, h = shot["crop"]
        src = str(ROOT / shot["src"])
        if shot["type"] == "real_video":
            n = int(math.ceil(self.dur * FPS)) + 2
            # if the clean (subtitle-free) part of the source is shorter than the shot, slow it down
            avail = shot.get("max_len", self.dur)
            speed = min(1.0, avail / self.dur)
            vf = (f"crop={w}:{h}:{x}:{y},setpts=PTS/{speed:.4f},fps={FPS},"
                  f"scale={self.BW}:{self.BH}:flags=lanczos,unsharp=5:5:0.7,eq=saturation=1.08:contrast=1.04")
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", str(shot["ss"]), "-i", src, "-t", f"{avail + 0.05:.3f}",
                 "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
            fr = np.frombuffer(raw, np.uint8).reshape(-1, self.BH, self.BW, 3)
            self.frames = [fr[min(i, len(fr) - 1)] for i in range(n)]
            self.photo = None
        else:
            im = np.asarray(Image.open(src).convert("RGB"))[y:y + h, x:x + w]
            self.photo = cv2.resize(im, (int(self.BW * 1.12), int(self.BH * 1.12)), interpolation=cv2.INTER_LANCZOS4)
        self.mask = rounded_mask(self.BW, self.BH, 36)
        self.label = self._label(shot["label"])
        subs = [render_text_line([(s, WHITE)], FONT_CAP, 56, 8) for s in shot["sub"].split("\n")]
        self.sub = Image.new("RGBA", (max(s.width for s in subs), sum(s.height - 22 for s in subs) + 22), (0, 0, 0, 0))
        yy = 0
        for s in subs:
            self.sub.alpha_composite(s, ((self.sub.width - s.width) // 2, yy)); yy += s.height - 22
        self.credit = render_text_line([(shot["credit"], (235, 235, 235))], FONT_SUB, 26, 3, shadow=False)
        self.pin = shot.get("pin")
        if self.pin:
            self.pin_img = self._pin_img()
            self.pin_label = self._pill(self.pin["label"])
            self.pin_t = shot.get("event_t", {}).get("pin", 0.3)

    @staticmethod
    def _pin_img():
        img = Image.new("RGBA", (76, 108), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.polygon([(10, 46), (38, 104), (66, 46)], fill=(255, 217, 61, 255), outline=(20, 20, 20, 255), width=4)
        d.ellipse([6, 6, 70, 70], fill=(255, 217, 61, 255), outline=(20, 20, 20, 255), width=4)
        d.ellipse([26, 26, 50, 50], fill=(30, 30, 30, 255))
        return img

    @staticmethod
    def _pill(text):
        font = ImageFont.truetype(FONT_CAP, 44)
        tw = int(font.getlength(text))
        img = Image.new("RGBA", (tw + 60, 72), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, tw + 59, 71], 36, fill=(255, 217, 61, 250))
        d.text((30, 9), text, font=font, fill=(24, 24, 28, 255))
        return img

    @staticmethod
    def _sub_pill(text):
        font = ImageFont.truetype(FONT_CAP, 40)
        tw = int(font.getlength(text))
        img = Image.new("RGBA", (tw + 56, 66), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, tw + 55, 65], 33, fill=(255, 255, 255, 240))
        d.text((28, 8), text, font=font, fill=(24, 24, 28, 255))
        return img

    @staticmethod
    def _label(text):
        font = ImageFont.truetype(FONT_CAP, 40)
        tw = int(font.getlength(text))
        img = Image.new("RGBA", (tw + 92, 70), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, tw + 91, 69], 35, fill=(229, 45, 39, 245))
        d.ellipse([24, 26, 42, 44], fill=(255, 255, 255, 255))
        d.text((56, 10), text, font=font, fill=(255, 255, 255, 255))
        return img

    def frame(self, t):
        pin_xy = None
        if self.photo is not None:
            p = ease_in_out(t / max(self.dur, 1e-3))
            s = 1.0 + 0.10 * p
            ph = self.photo
            cy, cx = ph.shape[0] / 2, ph.shape[1] / 2
            hh, hw = self.BH / (2 * s), self.BW / (2 * s)
            crop = ph[int(cy - hh):int(cy + hh), int(cx - hw):int(cx + hw)]
            fg = cv2.resize(crop, (self.BW, self.BH), interpolation=cv2.INTER_LINEAR)
            if self.pin:
                x, y, w, h = self.shot["crop"]
                px = (self.pin["x"] - x) * ph.shape[1] / w
                py = (self.pin["y"] - y) * ph.shape[0] / h
                pin_xy = ((px - (cx - hw)) * self.BW / (2 * hw), (py - (cy - hh)) * self.BH / (2 * hh))
        else:
            fg = self.frames[min(int(t * FPS), len(self.frames) - 1)]
        bg = cover(fg, W // 4, H // 4)
        bg = cv2.GaussianBlur(bg, (0, 0), 9)
        bg = cv2.resize(bg, (W, H), interpolation=cv2.INTER_LINEAR)
        bg = (bg.astype(np.float32) * 0.42).astype(np.uint8)
        top = self.TOP
        x0 = (W - self.BW) // 2
        fg_rgba = np.dstack([fg, self.mask])
        # shadow under the frame
        sh = np.zeros((self.BH + 80, self.BW + 80, 4), np.uint8)
        sh[40:-40, 40:-40, 3] = (self.mask * 0.6).astype(np.uint8)
        sh[..., 3] = cv2.GaussianBlur(sh[..., 3], (0, 0), 18)
        alpha_over(bg, sh, x0 - 40, top - 20)
        alpha_over(bg, fg_rgba, x0, top)
        # label pops in during the first 0.2 s
        k = ease_out(min(1, t / 0.2))
        lab = scaled(self.label, 0.7 + 0.3 * k)
        alpha_over(bg, lab, x0 + 24, top + 24)
        alpha_over(bg, self.credit, x0 + self.BW - self.credit.width - 14, top + self.BH - self.credit.height - 8)
        alpha_over(bg, self.sub, (W - self.sub.width) // 2, top + self.BH + 6)
        if pin_xy is not None and t >= self.pin_t:
            k = t - self.pin_t
            drop = 1 - ease_out(min(1, k / 0.22))
            bounce = 10 * math.sin(min(1, max(0, k - 0.22) / 0.18) * math.pi) if k > 0.22 else 0
            tipx, tipy = x0 + pin_xy[0], top + pin_xy[1]
            if k > 0.22:  # ring pulse at the tip
                r = int(12 + 46 * ((k - 0.22) % 0.9 / 0.9))
                cv2.circle(bg, (int(tipx), int(tipy)), r, (255, 217, 61), 4, cv2.LINE_AA)
            pi = self.pin_img
            alpha_over(bg, pi, int(tipx - pi.width / 2), int(tipy - pi.height - 140 * drop + bounce * -1))
            if k > 0.2:
                lab = scaled(self.pin_label, 0.7 + 0.3 * ease_out(min(1, (k - 0.2) / 0.15)))
                alpha_over(bg, lab, int(tipx - lab.width / 2), int(tipy - pi.height - lab.height - 6))
        return bg


# ----------------------------------------------------------------------------- overlays
def stamp_img():
    font = ImageFont.truetype(FONT_TITLE, 118)
    l1, l2 = "만 4세 이전", "중국행"
    w = int(max(font.getlength(l1), font.getlength(l2))) + 120
    h = 340
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    red = (214, 30, 36, 240)
    d.rounded_rectangle([8, 8, w - 9, h - 9], 28, fill=(255, 248, 236, 150))  # paper plate for contrast
    d.rounded_rectangle([8, 8, w - 9, h - 9], 28, outline=red, width=14)
    d.rounded_rectangle([26, 26, w - 27, h - 27], 18, outline=red, width=4)
    d.text((w / 2, h * 0.33), l1, font=font, fill=red, anchor="mm")
    d.text((w / 2, h * 0.70), l2, font=font, fill=red, anchor="mm")
    # light ink texture so it reads as a rubber stamp
    a = np.asarray(img).copy()
    rng = np.random.default_rng(3)
    holes = rng.random(a.shape[:2]) < 0.03
    a[..., 3][holes] = (a[..., 3][holes] * 0.5).astype(np.uint8)
    return Image.fromarray(a).rotate(-8, expand=True, resample=Image.BICUBIC)


def paw_img(size=260, color=(214, 30, 36)):
    """A red panda paw print, like an ink stamp."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = color + (235,)
    u = size / 100
    d.ellipse([22 * u, 44 * u, 78 * u, 92 * u], fill=c)            # main pad
    for cx, cy in ((16, 36), (36, 16), (64, 16), (84, 36)):       # toes
        d.ellipse([(cx - 10) * u, (cy - 12) * u, (cx + 10) * u, (cy + 12) * u], fill=c)
    a = np.asarray(img).copy()
    rng = np.random.default_rng(5)
    holes = rng.random(a.shape[:2]) < 0.05
    a[..., 3][holes] = (a[..., 3][holes] * 0.45).astype(np.uint8)
    return Image.fromarray(a).rotate(12, expand=True, resample=Image.BICUBIC)


def contract_img():
    """A paper rental contract card with a signature box where the paw print lands."""
    w, h = 760, 520
    img = Image.new("RGBA", (w + 24, h + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([14, 18, w + 14, h + 18], 18, fill=(0, 0, 0, 90))        # soft shadow
    d.rounded_rectangle([4, 4, w + 4, h + 4], 18, fill=(252, 247, 236, 255))
    d.rounded_rectangle([22, 22, w - 14, h - 14], 10, outline=(150, 120, 80, 255), width=3)
    ft = ImageFont.truetype(FONT_TITLE, 82)
    d.text((w / 2 + 4, 104), "판다 대여 계약서", font=ft, fill=(40, 32, 26, 255), anchor="mm")
    for i, ln in enumerate((0.86, 0.72, 0.80)):                                  # body text lines
        y = 186 + i * 46
        d.rounded_rectangle([70, y, 70 + int((w - 140) * ln), y + 16], 8, fill=(196, 186, 170, 255))
    fs = ImageFont.truetype(FONT_SUB, 40)
    d.text((80, 400), "서명", font=fs, fill=(90, 74, 60, 255), anchor="lm")
    d.line([170, 424, 430, 424], fill=(120, 100, 80, 255), width=3)
    d.rounded_rectangle([w - 260, 300, w - 50, h - 40], 12, outline=(214, 30, 36, 200), width=4)
    return img


def title_img(lines):
    a = fit_width(render_text_line([(lines[0], WHITE)], FONT_TITLE, 88, 9), 1000)
    b = fit_width(render_text_line([(lines[1], YELLOW)], FONT_TITLE, 104, 10), 1000)
    w = max(a.width, b.width)
    img = Image.new("RGBA", (w, a.height + b.height - 30), (0, 0, 0, 0))
    img.alpha_composite(a, ((w - a.width) // 2, 0))
    img.alpha_composite(b, ((w - b.width) // 2, a.height - 30))
    return img


def stack(imgs, overlap=24):
    w = max(i.width for i in imgs)
    out = Image.new("RGBA", (w, sum(i.height - overlap for i in imgs) + overlap), (0, 0, 0, 0))
    y = 0
    for i in imgs:
        out.alpha_composite(i, ((w - i.width) // 2, y)); y += i.height - overlap
    return out


def hook_lines(cfg):
    """Big 3-line hook caption; returns per-line images (animated in one after another)."""
    keys = cfg["lines"][0].get("highlight", [])
    red = cfg["lines"][0].get("red", [])
    out = []
    for text, size, *_ in cfg["hook"]["lines"]:
        words = [segments(w, keys, red=red) for w in text.split()]
        out.append(fit_width(render_text_line(words, FONT_CAP, size, max(9, size // 9)), 980))
    return out


ICON_SCALE = {"subscribe": 0.6, "like": 0.42}   # assets/icons/*.png (tools/make_icons.js) -> on screen
ICON_GAP = 6


def endcard_stage_imgs(cfg):
    """New-style end card: [{"at": s, "text": ..., "size": px, "highlight": [...], "icon": name}, ...].
    Returns one (text image, icon image or None) row per stage; a row with its icon fits in 1000 px."""
    out = []
    for st in cfg["endcard"]["stages"]:
        words = [segments(w, st.get("highlight", [])) for w in st["text"].split()]
        size = st.get("size", 100)
        txt = render_text_line(words, FONT_CAP, size, max(9, size // 9))
        icon = None
        if st.get("icon"):
            icon = scaled(Image.open(ROOT / "assets/icons" / f"{st['icon']}.png").convert("RGBA"),
                          ICON_SCALE.get(st["icon"], 0.4))
        row_w = txt.width + (ICON_GAP + icon.width if icon else 0)
        if row_w > 1000:
            r = 1000 / row_w
            txt = txt.resize((int(txt.width * r), int(txt.height * r)), Image.LANCZOS)
            icon = icon.resize((int(icon.width * r), int(icon.height * r)), Image.LANCZOS) if icon else None
        out.append((txt, icon))
    return out


def endcard_imgs(cfg):
    ec = cfg["endcard"]
    date = stack([render_text_line([(t, YELLOW if hl else WHITE)], FONT_CAP, 120 if hl else 78, 12 if hl else 9)
                  for t, hl in ec["date_text"]], overlap=30)
    q = ec["question"]
    qimgs = [render_text_line([(t, YELLOW if i == len(q) - 1 else WHITE)], FONT_CAP, 62, 8) for i, t in enumerate(q)]
    return date, fit_width(stack(qimgs, overlap=22), 1000)


def bottom_gradient(y0, y1):
    g = np.zeros((y1 - y0, W, 4), np.uint8)
    a = np.clip(np.linspace(0, 1, y1 - y0) * 1.6, 0, 1) * 150
    g[..., 3] = a[:, None].astype(np.uint8)
    return g


def top_gradient():
    g = np.zeros((560, W, 4), np.uint8)
    g[..., 3] = (np.linspace(170, 0, 560) ** 1.0)[:, None].astype(np.uint8)
    return g


def vignette():
    ys, xs = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xs - W / 2) / (W * 0.75)) ** 2 + ((ys - H / 2) / (H * 0.75)) ** 2)
    return np.clip(1.05 - 0.35 * r ** 2, 0.6, 1.0)[..., None].astype(np.float32)


# ----------------------------------------------------------------------------- main
def get_depth_fn(proj):
    cache = proj / "build" / "depth"
    cache.mkdir(parents=True, exist_ok=True)
    pipe = None

    def fn(path):
        nonlocal pipe
        out = cache / (Path(path).stem + ".png")
        if not out.exists():
            if pipe is None:
                from transformers import pipeline
                pipe = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device="cpu")
            d = pipe(Image.open(path).convert("RGB"))["depth"]
            d.save(out)
        d = np.asarray(Image.open(out)).astype(np.float32)
        d = (d - d.min()) / (d.max() - d.min() + 1e-6)
        return cv2.GaussianBlur(d, (0, 0), 6)

    return fn


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--stills", action="store_true")
    ap.add_argument("--at", default="", help="with --stills: comma-separated times in seconds")
    args = ap.parse_args()
    proj = Path(args.project).resolve()
    cfg, tl, pl = plan(proj)
    if args.plan:
        print(json.dumps({k: pl[k] for k in ("duration", "cuts", "thuds", "dings", "thunders")}, ensure_ascii=False))
        return

    depth_fn = get_depth_fn(proj)
    sources = []
    for s in pl["shots"]:
        clip = proj / "ai_video" / f"{s['id']}.mp4"
        if s["type"] == "diagram":
            from diagrams import DiagramShot
            sources.append(DiagramShot(s))
        elif s["type"] == "space":
            from space3d import SpaceShot
            sources.append(SpaceShot(s))
        elif s["type"] == "volcano":
            from volcano import VolcanoShot
            sources.append(VolcanoShot(s))
        elif s["type"] == "photo":
            sources.append(PhotoShot(s))
        elif s["type"] == "quiz":
            from quiz import QuizShot
            sources.append(QuizShot(s))
        elif s["type"] == "ai" and clip.exists():
            sources.append(AIVideoShot(s, clip))
        elif s["type"] == "ai" and not (proj / "ai_images" / (s.get("image") or f"{s['id']}_s{s['seed']}.jpg")).exists():
            print(f"note: no keyframe for {s['id']} yet, using a placeholder")
            sources.append(type("Placeholder", (), {"frame": lambda self, t: np.full((H, W, 3), 40, np.uint8)})())
        elif s["type"] == "ai":
            s["image"] = s.get("image") or f"{s['id']}_s{s['seed']}.jpg"
            print(f"note: no motion clip for {s['id']}, using the still with parallax")
            sources.append(AIShot(s, proj, depth_fn))
        else:
            sources.append(RealShot(s, proj))

    hook_id = cfg["lines"][0]["id"] if cfg.get("hook") else None
    skip = {l["id"] for l in cfg["lines"] if l.get("caption") is False} | ({hook_id} if hook_id else set())
    chunks = caption_chunks(tl, cfg, skip_lines=skip)
    for c in chunks:
        c["img"] = fit_width(render_text_line(c["words"], FONT_CAP, 92, 11), 900)
    if chunks and not cfg.get("endcard"):   # no end card: the last caption stays up until the end
        chunks[-1]["end"] = pl["duration"] + 1
    hook = hook_lines(cfg) if hook_id else []
    hook_end = next(l["end"] for l in tl["lines"] if l["id"] == hook_id) + 0.05 if hook_id else 0
    hook_h = sum(i.height - 24 for i in hook) + 24 if hook else 0
    hook_top = min(1180 - hook_h // 2, SAFE_BOTTOM - hook_h)
    staged = bool(cfg.get("endcard") and "stages" in cfg["endcard"])
    ec_date, ec_q = endcard_imgs(cfg) if cfg.get("endcard") and not staged else (None, None)
    if staged:
        ec_imgs = endcard_stage_imgs(cfg)
        ec_rows = [max(t.height, i.height if i else 0) for t, i in ec_imgs]
        ec_tops, y = [], SAFE_BOTTOM - 40 - sum(h - 26 for h in ec_rows) - 26
        for h in ec_rows:
            ec_tops.append(y); y += h - 26
        ec_grad = bottom_gradient(ec_tops[0] - 220, H)  # run to the frame edge: no visible band
    if ec_date is not None:
        q_top = SAFE_BOTTOM - ec_q.height - 6
        date_top = q_top - ec_date.height + 10
        ec_grad = bottom_gradient(date_top - 160, SAFE_BOTTOM)
    title = title_img(cfg["title"])
    title_delay = cfg.get("title_delay", 0.0)
    hook_instant = bool(cfg.get("hook", {}).get("instant"))   # whole hook visible from the first frame
    hook_punch = cfg.get("hook", {}).get("punch", 0.06)        # size bump of the hook text at frame 0
    cut_punch = cfg.get("cut_punch", 0.06)
    grad = top_gradient()
    vig = vignette()
    stamp = stamp_img()
    contract, paw = contract_img(), paw_img()

    n_frames = int(round(pl["duration"] * FPS))
    if args.stills:
        outdir = proj / "build" / "preview"; outdir.mkdir(exist_ok=True)
        picks = [int((s["start"] + min(1.0, (s["end"] - s["start"]) * 0.6)) * FPS) for s in pl["shots"]]
        picks += [int(0.5 * FPS), int(pl["duration"] * FPS) - 2]  # hook and end card
        if args.at:
            picks = [int(float(x) * FPS) for x in args.at.split(",")]
        frames_iter = sorted(set(picks))
    else:
        frames_iter = range(n_frames)
        enc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(proj / "build" / "video.mp4")],
            stdin=subprocess.PIPE)

    for fi in frames_iter:
        t = fi / FPS
        k = max(i for i, s in enumerate(pl["shots"]) if s["start"] <= t + 1e-6)
        shot, src = pl["shots"][k], sources[k]
        lt = t - shot["start"]
        frame = src.frame(lt).copy()
        if shot["type"] == "ai":
            frame = (frame.astype(np.float32) * vig).astype(np.uint8)
        # punch-in on every cut (except the very first frame of the video)
        if k > 0 and lt < 0.16:   # "cut_punch" in scenes.json sets the strength (default 0.06)
            s = 1.0 + cut_punch * (1 - ease_out(lt / 0.16))
            ch, cw = int(H / s), int(W / s)
            y0, x0 = (H - ch) // 2, (W - cw) // 2
            frame = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)
        # rental contract card slides up onto the desk, then the paw print slams onto it
        card_t = t - shot["stamp_t"] + 0.35 if shot.get("overlay") == "contract" else -1
        if card_t >= 0:
            # the clip shows the paw press first; then the card slides up in front of the panda's
            # chest (below its face, above the captions) and the paw print slams onto it
            cs = shot.get("contract_scale", 0.66)
            card, pw = scaled(contract, cs), scaled(paw, cs)
            ut = min(1, card_t / 0.25)
            cx = (W - card.width) // 2
            cy = shot.get("contract_top", 985) + int(300 * (1 - ease_out(ut)))
            alpha_over(frame, card, cx, cy)
            if t >= shot["stamp_t"]:
                st = t - shot["stamp_t"]
                im = scaled(pw, 1.0 + 0.9 * (1 - ease_out(min(1, st / 0.12))))
                alpha_over(frame, im, cx + int((contract.width - 175) * cs) - im.width // 2,
                           cy + int(410 * cs) - im.height // 2)
                if 0.08 < st < 0.22:
                    frame = np.roll(frame, int(8 * math.sin(st * 120)), axis=1)
        # stamp overlay
        if shot.get("overlay") == "stamp" and t >= shot["stamp_t"]:
            st = t - shot["stamp_t"]
            sc = 1.0 + 0.7 * (1 - ease_out(min(1, st / 0.14)))
            im = scaled(stamp, sc)
            if st < 0.14:
                a = np.asarray(im).copy(); a[..., 3] = (a[..., 3] * min(1, st / 0.07 + 0.2)).astype(np.uint8)
                im = a
            ih, iw = (im.shape[:2] if isinstance(im, np.ndarray) else (im.height, im.width))
            alpha_over(frame, im, (W - iw) // 2, 700 - ih // 2)
            if 0.10 < st < 0.24:  # tiny screen shake on impact
                dx = int(10 * math.sin(st * 120))
                frame = np.roll(frame, dx, axis=1)
        # top title (fixed; "title_delay" keeps the very first seconds free for the hook alone)
        if t >= title_delay:
            tk = ease_out(min(1.0, (t - title_delay) / 0.2)) if title_delay > 0 else 1.0
            g = grad if tk >= 1.0 else np.dstack([grad[..., :3], (grad[..., 3] * tk).astype(np.uint8)])
            alpha_over(frame, g, 0, 0)
            ti = title if tk >= 1.0 else scaled(title, 0.85 + 0.15 * tk)
            alpha_over(frame, ti, (W - ti.width) // 2, 150 + (title.height - ti.height) // 2)
        # hook: the whole first sentence, big, fully on screen within ~0.4 s
        if hook and t < hook_end:
            y = hook_top
            for j, im0 in enumerate(hook):
                ct = t + 1.0 if hook_instant else t - 0.12 * j
                if ct >= 0:
                    if hook_instant:   # no build-up: full size at frame 0, with a small punch
                        s = 1.0 + hook_punch * (1 - ease_out(min(1, t / 0.2)))
                    else:
                        s = 0.80 + 0.20 * ease_out(min(1, ct / 0.12)) + 0.04 * math.sin(min(1, ct / 0.22) * math.pi)
                    im = scaled(im0, s)
                    alpha_over(frame, im, (W - im.width) // 2, y + (im0.height - im.height) // 2)
                y += im0.height - 24
        # caption
        cur = [c for c in chunks if c["start"] <= t < c["end"]]
        if cur:
            c = cur[-1]
            ct = t - c["start"]
            s = 0.86 + 0.14 * ease_out(min(1, ct / 0.09)) + 0.03 * math.sin(min(1, ct / 0.18) * math.pi)
            im = scaled(c["img"], s)
            alpha_over(frame, im, (W - im.width) // 2, CAP_Y - im.height // 2)
        # end card: date first, then the comment question
        if staged and t >= pl["end_start"]:
            et = t - pl["end_start"]
            alpha_over(frame, ec_grad, 0, ec_tops[0] - 220)
            for st, (txt0, icon0), top, rh in zip(cfg["endcard"]["stages"], ec_imgs, ec_tops, ec_rows):
                k = et - st["at"]
                if k < 0:
                    continue
                x0 = (W - txt0.width - (ICON_GAP + icon0.width if icon0 else 0)) // 2
                cy = top + rh // 2
                s = 0.78 + 0.22 * ease_out(min(1, k / 0.12)) + 0.04 * math.sin(min(1, k / 0.24) * math.pi)
                im = scaled(txt0, s)
                alpha_over(frame, im, x0 + (txt0.width - im.width) // 2, cy - im.height // 2)
                ki = k - 0.12  # the icon pops in just after its line, overshoots, then gets a "tap"
                if icon0 is not None and ki >= 0:
                    s = 0.4 + 0.6 * ease_out(min(1, ki / 0.16)) + 0.16 * math.sin(min(1, ki / 0.3) * math.pi)
                    kt = ki - 0.45
                    if 0 <= kt < 0.24:
                        s *= 1 - 0.14 * math.sin(kt / 0.24 * math.pi)
                    im = scaled(icon0, s)
                    ix = x0 + txt0.width + ICON_GAP
                    alpha_over(frame, im, ix + (icon0.width - im.width) // 2, cy - im.height // 2)
        if ec_date is not None and t >= pl["end_start"]:
            et = t - pl["end_start"]
            alpha_over(frame, ec_grad, 0, date_top - 160)
            s = 0.80 + 0.20 * ease_out(min(1, et / 0.12))
            im = scaled(ec_date, s)
            alpha_over(frame, im, (W - im.width) // 2, date_top + (ec_date.height - im.height) // 2)
            qt = et - cfg["endcard"]["question_at"]
            if qt >= 0:
                s = 0.85 + 0.15 * ease_out(min(1, qt / 0.12))
                im = scaled(ec_q, s)
                alpha_over(frame, im, (W - im.width) // 2, q_top + (ec_q.height - im.height) // 2)
        if args.stills:
            Image.fromarray(frame).save(proj / "build" / "preview" / f"f{fi:04d}_{shot['id']}.jpg", quality=88)
        else:
            enc.stdin.write(frame.tobytes())
    if not args.stills:
        enc.stdin.close()
        enc.wait()
        print("video", pl["duration"], "s,", n_frames, "frames")


if __name__ == "__main__":
    main()
