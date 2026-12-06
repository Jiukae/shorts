"""Compose the 1080x1920 Shorts video: AI stills with 2.5D parallax, real footage frames,
fixed top title, word-synced pop-in captions with keyword highlights, and a stamp graphic.

Usage:
  python tools/render.py <project_dir> --plan     # writes build/cuts.json (needed by audio.py)
  python tools/render.py <project_dir>            # renders build/video.mp4 (no audio)
  python tools/render.py <project_dir> --stills   # writes a few preview frames to build/preview/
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
CAP_Y = 1250          # caption center line (keeps clear of the Shorts bottom UI)
TAIL = 0.35           # seconds of picture after the last word


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    return 0.5 - 0.5 * math.cos(math.pi * min(max(x, 0), 1))


# ----------------------------------------------------------------------------- planning
def plan(proj):
    cfg = json.loads((proj / "scenes.json").read_text())
    tl = json.loads((proj / "build/timeline.json").read_text())
    lines = {l["id"]: l for l in tl["lines"]}
    duration = round(tl["lines"][-1]["end"] + TAIL, 3)
    shots = []
    for i, s in enumerate(cfg["shots"]):
        ln = lines[s["line"]]
        t = 0.0 if i == 0 else (ln["start"] if s["word"] == 0 else ln["words"][s["word"]]["start"])
        shots.append({**s, "start": round(t, 3)})
    for i, s in enumerate(shots):
        s["end"] = shots[i + 1]["start"] if i + 1 < len(shots) else duration
    thuds, dings = [], []
    for s in shots:
        if s.get("overlay") == "stamp":
            ln = lines[s["line"]]
            # slam the stamp on the word "만" (start of "만 4살 전에")
            k = next(j for j, w in enumerate(ln["words"]) if w["text"] == "만")
            s["stamp_t"] = ln["words"][k]["start"]
            thuds.append(s["stamp_t"])
    hook = lines[cfg["lines"][0]["id"]]
    k = next(j for j, w in enumerate(hook["words"]) if w["text"].startswith("정해져"))
    dings.append(hook["words"][k]["start"])
    out = {"duration": duration, "cuts": [{"t": s["start"], "id": s["id"]} for s in shots],
           "thuds": thuds, "dings": dings, "shots": shots}
    (proj / "build/cuts.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return cfg, tl, out


# ----------------------------------------------------------------------------- captions
def strip_punct(s):
    return s.rstrip(".,!?")


def caption_chunks(tl, cfg):
    """Group words into short one-line chunks (Korean shorts style: 2-3 words, <= ~10 chars)."""
    hl = {l["id"]: {strip_punct(h) for h in l.get("highlight", [])} for l in cfg["lines"]}
    chunks = []

    def split_phrase(ws):
        """DP split: chunks near 7 Hangul chars, never over 10, avoid 1-2 char orphans."""
        L = [len(strip_punct(w["text"])) for w in ws]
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
        phrases, cur = [], []
        for w in ln["words"]:
            cur.append(w)
            if w["text"].endswith((",", ".")):
                phrases.append(cur); cur = []
        if cur:
            phrases.append(cur)
        for ph in phrases:
            for cur in split_phrase(ph):
                chunks.append({"words": [{"text": strip_punct(x["text"]),
                                          "hl": strip_punct(x["text"]) in hl[ln["id"]]} for x in cur],
                               "start": cur[0]["start"], "line_end": ln["end"]})
    for i, c in enumerate(chunks):
        nxt = chunks[i + 1]["start"] if i + 1 < len(chunks) else c["line_end"] + TAIL
        c["end"] = nxt if nxt - c["line_end"] < 0.4 else c["line_end"] + 0.15
    return chunks


def render_text_line(parts, font_path, size, stroke, shadow=True):
    """parts: list of (text, color). Returns RGBA PIL image of the line with outline + shadow."""
    font = ImageFont.truetype(font_path, size)
    space = font.getlength(" ")
    widths = [font.getlength(t) for t, _ in parts]
    tw = int(sum(widths) + space * (len(parts) - 1)) + stroke * 2 + 20
    asc, desc = font.getmetrics()
    th = asc + desc + stroke * 2 + 20
    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = stroke + 10
    for (t, col), wdt in zip(parts, widths):
        d.text((x, stroke + 10), t, font=font, fill=col + (255,), stroke_width=stroke,
               stroke_fill=(0, 0, 0, 255))
        x += wdt + space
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


class RealShot:
    """Real footage shown in a rounded frame over a blurred copy of itself, with a label."""
    BOX = 980

    def __init__(self, shot, proj):
        self.shot = shot
        self.dur = shot["end"] - shot["start"]
        x, y, w, h = shot["crop"]
        src = str(ROOT / shot["src"])
        if shot["type"] == "real_video":
            n = int(math.ceil(self.dur * FPS)) + 2
            raw = subprocess.run(
                ["ffmpeg", "-v", "error", "-ss", str(shot["ss"]), "-i", src, "-t", f"{self.dur + 0.2:.3f}",
                 "-vf", f"crop={w}:{h}:{x}:{y},fps={FPS},scale={self.BOX}:{self.BOX}:flags=lanczos,"
                        "unsharp=5:5:0.6,eq=saturation=1.08:contrast=1.04",
                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
            fr = np.frombuffer(raw, np.uint8).reshape(-1, self.BOX, self.BOX, 3)
            self.frames = [fr[min(i, len(fr) - 1)] for i in range(n)]
            self.photo = None
        else:
            im = np.asarray(Image.open(src).convert("RGB"))[y:y + h, x:x + w]
            self.photo = cv2.resize(im, (int(self.BOX * 1.12), int(self.BOX * 1.12)), interpolation=cv2.INTER_LANCZOS4)
        self.mask = rounded_mask(self.BOX, self.BOX, 36)
        self.label = self._label(shot["label"])
        self.sub = render_text_line([(shot["sub"], WHITE)], FONT_SUB, 44, 6)
        self.credit = render_text_line([(shot["credit"], (230, 230, 230))], FONT_SUB, 24, 3, shadow=False)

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
        if self.photo is not None:
            p = ease_in_out(t / max(self.dur, 1e-3))
            s = 1.0 + 0.10 * p
            ph = self.photo
            c = ph.shape[0] / 2
            half = self.BOX / (2 * s * 1.12) * 1.12
            crop = ph[int(c - half):int(c + half), int(c - half):int(c + half)]
            fg = cv2.resize(crop, (self.BOX, self.BOX), interpolation=cv2.INTER_LINEAR)
        else:
            fg = self.frames[min(int(t * FPS), len(self.frames) - 1)]
        bg = cover(fg, W // 4, H // 4)
        bg = cv2.GaussianBlur(bg, (0, 0), 9)
        bg = cv2.resize(bg, (W, H), interpolation=cv2.INTER_LINEAR)
        bg = (bg.astype(np.float32) * 0.45).astype(np.uint8)
        top = 380
        x0 = (W - self.BOX) // 2
        fg_rgba = np.dstack([fg, self.mask])
        # shadow under the frame
        sh = np.zeros((self.BOX + 80, self.BOX + 80, 4), np.uint8)
        sh[40:-40, 40:-40, 3] = (self.mask * 0.6).astype(np.uint8)
        sh[..., 3] = cv2.GaussianBlur(sh[..., 3], (0, 0), 18)
        alpha_over(bg, sh, x0 - 40, top - 20)
        alpha_over(bg, fg_rgba, x0, top)
        # label pops in during the first 0.2 s
        k = ease_out(min(1, t / 0.2))
        lab = scaled(self.label, 0.7 + 0.3 * k)
        alpha_over(bg, lab, x0 + 26, top + 26)
        alpha_over(bg, self.credit, x0 + self.BOX - self.credit.width - 16, top + self.BOX - self.credit.height - 10)
        alpha_over(bg, self.sub, (W - self.sub.width) // 2, top + self.BOX + 14)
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


def title_img(lines):
    a = render_text_line([(lines[0], WHITE)], FONT_TITLE, 88, 9)
    b = render_text_line([(lines[1], YELLOW)], FONT_TITLE, 104, 10)
    w = max(a.width, b.width)
    img = Image.new("RGBA", (w, a.height + b.height - 30), (0, 0, 0, 0))
    img.alpha_composite(a, ((w - a.width) // 2, 0))
    img.alpha_composite(b, ((w - b.width) // 2, a.height - 30))
    return img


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
    args = ap.parse_args()
    proj = Path(args.project).resolve()
    cfg, tl, pl = plan(proj)
    if args.plan:
        print(json.dumps({k: pl[k] for k in ("duration", "cuts", "thuds", "dings")}, ensure_ascii=False))
        return

    depth_fn = get_depth_fn(proj)
    sources = []
    for s in pl["shots"]:
        if s["type"] == "ai":
            s["image"] = s.get("image") or f"{s['id']}_s{s['seed']}.jpg"
            sources.append(AIShot(s, proj, depth_fn))
        else:
            sources.append(RealShot(s, proj))

    chunks = caption_chunks(tl, cfg)
    for c in chunks:
        c["img"] = fit_width(render_text_line(
            [(w["text"], YELLOW if w["hl"] else WHITE) for w in c["words"]], FONT_CAP, 92, 11), 900)
    title = title_img(cfg["title"])
    grad = top_gradient()
    vig = vignette()
    stamp = stamp_img()

    n_frames = int(round(pl["duration"] * FPS))
    if args.stills:
        outdir = proj / "build" / "preview"; outdir.mkdir(exist_ok=True)
        picks = [int((s["start"] + min(1.0, (s["end"] - s["start"]) * 0.6)) * FPS) for s in pl["shots"]]
        frames_iter = picks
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
        if k > 0 and lt < 0.16:
            s = 1.0 + 0.06 * (1 - ease_out(lt / 0.16))
            ch, cw = int(H / s), int(W / s)
            y0, x0 = (H - ch) // 2, (W - cw) // 2
            frame = cv2.resize(frame[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LINEAR)
        # stamp overlay
        if shot.get("stamp_t") is not None and t >= shot["stamp_t"]:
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
        # top title (fixed)
        alpha_over(frame, grad, 0, 0)
        alpha_over(frame, title, (W - title.width) // 2, 150)
        # caption
        cur = [c for c in chunks if c["start"] <= t < c["end"]]
        if cur:
            c = cur[-1]
            ct = t - c["start"]
            s = 0.86 + 0.14 * ease_out(min(1, ct / 0.09)) + 0.03 * math.sin(min(1, ct / 0.18) * math.pi)
            im = scaled(c["img"], s)
            alpha_over(frame, im, (W - im.width) // 2, CAP_Y - im.height // 2)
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
