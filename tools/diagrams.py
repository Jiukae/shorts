"""Animated explainer diagrams drawn in code, for shots with "type": "diagram" in scenes.json.

Image models cannot draw exact geometry or readable text, so the explanatory scenes are drawn here:
crisp labels, true proportions where they matter, and clearly marked exaggeration where they don't.

Kinds and phases
  heights  rise   - two mountains grow on a sea-level baseline; event "diff" shows the height gap
           crown  - same scene; event "crown" puts a crown and "해발 1위" on Everest
  globe    spin   - Earth turns on its axis; event "bulge" swells the equator (exaggerated)
           peak   - bulged Earth; event "pop" raises a mystery mountain on the equator
           distance - lines from the centre to both summits; event "badge" zooms in on the gap

Event times come from scenes.json ("events": {name: word}) and arrive as shot["event_t"] (seconds
from the start of the shot). Everything is drawn on a 1080x1920 RGB frame.
"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
ROOT = Path(__file__).resolve().parent.parent
F_BLACK = str(ROOT / "assets/fonts/Pretendard-Black.otf")
F_XB = str(ROOT / "assets/fonts/Pretendard-ExtraBold.otf")
YELLOW = (255, 217, 61)
WHITE = (255, 255, 255)
SKY = (140, 200, 255)
DARK = (24, 24, 28)

# real numbers shown on screen
EVEREST_M, CHIMBORAZO_M = 8849, 6263
EVEREST_KM, CHIMBORAZO_KM = "6,382km", "6,384km"   # summit distance from Earth's centre


# ----------------------------------------------------------------------------- helpers
def clamp01(x):
    return min(max(x, 0.0), 1.0)


def ease_out(x):
    return 1 - (1 - clamp01(x)) ** 3


def ease_in_out(x):
    return 0.5 - 0.5 * math.cos(math.pi * clamp01(x))


def back_out(x):
    """Pop with a small overshoot."""
    x = clamp01(x)
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def text_img(text, size, color=WHITE, font=F_BLACK, stroke=None, stroke_color=(0, 0, 0)):
    f = ImageFont.truetype(font, size)
    stroke = max(3, size // 11) if stroke is None else stroke
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    img = Image.new("RGBA", (r - l + 6, b - t + 6), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((3 - l, 3 - t), text, font=f, fill=color + (255,),
                             stroke_width=stroke, stroke_fill=stroke_color + (255,))
    return np.asarray(img)


def pill_img(text, size, fg=DARK, bg=YELLOW):
    f = ImageFont.truetype(F_BLACK, size)
    l, t, r, b = f.getbbox(text)
    pw, ph = (r - l) + int(size * 1.1), (b - t) + int(size * 0.75)
    img = Image.new("RGBA", (pw + 10, ph + 14), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([5, 9, pw + 4, ph + 8], ph // 2, fill=(0, 0, 0, 110))      # soft shadow
    d.rounded_rectangle([5, 5, pw + 4, ph + 4], ph // 2, fill=bg + (250,))
    d.text((5 + (pw - (r - l)) / 2 - l, 5 + (ph - (b - t)) / 2 - t), text, font=f, fill=fg + (255,))
    return np.asarray(img)


def over(dst, src, x, y, scale=1.0, alpha=1.0, anchor="c"):
    """Composite RGBA numpy `src` onto RGB `dst`. anchor: c=center, b=bottom-center, l/r=left/right-middle."""
    if alpha <= 0.001 or scale <= 0.01:
        return
    if abs(scale - 1.0) > 1e-3:
        src = cv2.resize(src, (max(1, int(src.shape[1] * scale)), max(1, int(src.shape[0] * scale))),
                         interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    h, w = src.shape[:2]
    if anchor == "c":
        x, y = x - w / 2, y - h / 2
    elif anchor == "b":
        x, y = x - w / 2, y - h
    elif anchor == "l":
        y = y - h / 2
    elif anchor == "r":
        x, y = x - w, y - h / 2
    x, y = int(round(x)), int(round(y))
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(dst.shape[1], x + w), min(dst.shape[0], y + h)
    if x0 >= x1 or y0 >= y1:
        return
    s = src[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32)
    a = s[..., 3:4] / 255.0 * alpha
    d = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = (s[..., :3] * a + d * (1 - a)).astype(np.uint8)


def blend_layer(dst, draw_fn, alpha):
    """Draw opaque shapes with cv2 on a copy, then mix the copy in with `alpha`."""
    if alpha <= 0.001:
        return
    layer = dst.copy()
    draw_fn(layer)
    cv2.addWeighted(layer, alpha, dst, 1 - alpha, 0, dst)


def dashed_polyline(img, pts, color, thick, dash=16, gap=11):
    pts = np.asarray(pts, np.float32)
    seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
    total, pos, on = seg[-1], 0.0, True
    while pos < total:
        end = min(total, pos + (dash if on else gap))
        if on:
            a, b = np.interp(pos, seg, pts[:, 0]), np.interp(pos, seg, pts[:, 1])
            c, d = np.interp(end, seg, pts[:, 0]), np.interp(end, seg, pts[:, 1])
            cv2.line(img, (int(a), int(b)), (int(c), int(d)), color, thick, cv2.LINE_AA)
        pos, on = end, not on


def arrow(img, p0, p1, color, thick, head=22):
    p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
    v = p1 - p0
    n = np.linalg.norm(v)
    if n < 2:
        return
    u = v / n
    base = p1 - u * head
    perp = np.array([-u[1], u[0]])
    cv2.line(img, tuple(p0.astype(int)), tuple(base.astype(int)), color, thick, cv2.LINE_AA)
    tri = np.array([p1, base + perp * head * 0.6, base - perp * head * 0.6], np.int32)
    cv2.fillPoly(img, [tri], color, cv2.LINE_AA)


def make_background():
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top, bot = np.array([6, 16, 38], np.float32), np.array([15, 36, 70], np.float32)
    bg = np.broadcast_to(top * (1 - y) + bot * y, (H, W, 3)).copy()
    # soft glow behind the diagram area
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    glow = np.exp(-(((xx - 540) / 620) ** 2 + ((yy - 860) / 560) ** 2))[..., None]
    bg += glow * np.array([18, 34, 60], np.float32)
    rng = np.random.default_rng(11)
    for _ in range(320):
        x, yv = int(rng.uniform(0, W)), int(rng.uniform(0, H))
        r = 1 if rng.random() < 0.8 else 2
        c = float(rng.uniform(90, 230))
        cv2.circle(bg, (x, yv), r, (c, c, min(255, c + 20)), -1, cv2.LINE_AA)
    return np.clip(bg, 0, 255).astype(np.uint8)


_BG = None


def background():
    global _BG
    if _BG is None:
        _BG = make_background()
    return _BG.copy()


def zoom_frame(frame, s, fx, fy):
    """Zoom by s toward focus point (fx, fy), keeping the frame filled."""
    if s <= 1.001:
        return frame
    cw, ch = W / s, H / s
    x0 = min(max(fx - cw / 2, 0), W - cw)
    y0 = min(max(fy - ch / 2, 0), H - ch)
    crop = frame[int(y0):int(y0 + ch), int(x0):int(x0 + cw)]
    return cv2.resize(crop, (W, H), interpolation=cv2.INTER_LINEAR)


# ----------------------------------------------------------------------------- mountains
EV_PTS = [(0, 0), (.12, .28), (.2, .36), (.3, .62), (.38, .7), (.47, .93), (.52, 1), (.58, .9),
          (.66, .78), (.72, .8), (.82, .5), (.9, .3), (1, 0)]
CH_PTS = [(0, 0), (.14, .3), (.26, .58), (.36, .8), (.44, .95), (.5, 1), (.57, .97), (.64, .9),
          (.72, .86), (.8, .62), (.9, .32), (1, 0)]


def mountain_layer(pts, width, height):
    """RGBA mountain silhouette, lit from the left, with a snow cap."""
    hh = height + 4
    poly = np.array([(u * (width - 1), 2 + height * (1 - v)) for u, v in pts], np.float32)
    mask = np.zeros((hh, width), np.uint8)
    cv2.fillPoly(mask, [np.round(poly * 4).astype(np.int32)], 255, cv2.LINE_AA, shift=2)
    peak_x = poly[np.argmin(poly[:, 1]), 0]
    yy, xx = np.mgrid[0:hh, 0:width].astype(np.float32)
    shade = 1.12 - 0.34 * np.clip((xx - peak_x) / width * 2.2 + 0.5, 0, 1)
    vert = yy / hh
    rock = np.stack([118 - 52 * vert, 126 - 54 * vert, 140 - 56 * vert], -1)
    snow_line = height * 0.38 + 16 * np.sin(xx / 23.0) + 9 * np.sin(xx / 8.5 + 1.3)
    snow = (yy < snow_line)[..., None]
    col = np.where(snow, np.array([236, 242, 252], np.float32), rock) * shade[..., None]
    rgba = np.dstack([np.clip(col, 0, 255), mask]).astype(np.uint8)
    return rgba


def crown_img(size=96):
    img = Image.new("RGBA", (size, int(size * 0.8)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size
    pts = [(s * .08, s * .72), (s * .08, s * .28), (s * .3, s * .5), (s * .5, s * .12), (s * .7, s * .5),
           (s * .92, s * .28), (s * .92, s * .72)]
    d.polygon(pts, fill=(255, 200, 40, 255), outline=(60, 40, 0, 255), width=4)
    for cx, cy in [(s * .08, s * .26), (s * .5, s * .1), (s * .92, s * .26)]:
        d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=(255, 235, 140, 255), outline=(60, 40, 0, 255), width=3)
    d.rectangle([s * .08, s * .62, s * .92, s * .72], fill=(230, 160, 20, 255))
    return np.asarray(img)


class Heights:
    SEA_Y = 1190
    PX_PER_M = 600 / EVEREST_M        # Everest peak at y=590; heights are to scale
    EV = dict(x0=95, x1=575, pts=EV_PTS)
    CH = dict(x0=545, x1=1000, pts=CH_PTS)

    def __init__(self, shot):
        self.phase = shot.get("phase", "rise")
        self.ev_t = shot.get("event_t", {})
        self.hev = int(EVEREST_M * self.PX_PER_M)
        self.hch = int(CHIMBORAZO_M * self.PX_PER_M)
        self.lev = mountain_layer(EV_PTS, self.EV["x1"] - self.EV["x0"], self.hev)
        self.lch = mountain_layer(CH_PTS, self.CH["x1"] - self.CH["x0"], self.hch)
        self.t_name_ev = text_img("에베레스트", 46)
        self.t_h_ev = text_img(f"{EVEREST_M:,}m", 66, YELLOW)
        self.t_name_ch = text_img("???", 52)
        self.t_h_ch = text_img(f"{CHIMBORAZO_M:,}m", 66)
        self.t_sea = text_img("해수면 0m", 32, (210, 230, 255), F_XB, stroke=3)
        self.t_diff = text_img(f"{EVEREST_M - CHIMBORAZO_M:,}m", 60, YELLOW)
        self.t_diff2 = text_img("더 낮다", 40)
        self.p_sea = pill_img("바다 높이(해수면) 기준", 40, fg=WHITE, bg=(30, 110, 210))
        self.crown = crown_img(104)
        self.p_first = pill_img("해발 1위", 50)
        self.ev_peak = (self.EV["x0"] + 0.52 * (self.EV["x1"] - self.EV["x0"]), self.SEA_Y - self.hev)
        self.ch_peak = (self.CH["x0"] + 0.5 * (self.CH["x1"] - self.CH["x0"]), self.SEA_Y - self.hch)

    def _sea(self, f, glow):
        y = self.SEA_Y
        band = np.linspace(0, 1, 70)[:, None, None]
        col = np.array([30, 100, 190]) * (1 - band) + np.array([10, 44, 104]) * band
        f[y:y + 70] = col.astype(np.uint8)
        c = tuple(int(v) for v in np.array([140, 205, 255]) * (0.75 + 0.25 * glow))
        xs = np.arange(0, W, 6)
        wave = np.stack([xs, y + 3 * np.sin(xs / 30.0)], -1).astype(np.int32)
        cv2.polylines(f, [wave], False, c, 4 + int(3 * glow), cv2.LINE_AA)

    def frame(self, t):
        f = background()
        rise = self.phase == "rise"
        glow = 0.0
        if not rise:
            glow = 0.5 + 0.5 * math.sin(t * 5.0) if t > 0.15 else 0.0
        self._sea(f, glow)
        # mountains (grow from the sea in the "rise" phase)
        for lay, m, delay in ((self.lev, self.EV, 0.0), (self.lch, self.CH, 0.15)):
            k = ease_out((t - delay) / 0.7) if rise else 1.0
            if k <= 0.01:
                continue
            h = max(2, int(lay.shape[0] * k))
            l2 = cv2.resize(lay, (lay.shape[1], h), interpolation=cv2.INTER_AREA)
            over(f, l2, (m["x0"] + m["x1"]) / 2, self.SEA_Y + 2, anchor="b")
        # labels inside the mountains, near their base
        la = ease_out((t - 0.45) / 0.3) if rise else 1.0
        evx = (self.EV["x0"] + self.EV["x1"]) / 2
        chx = (self.CH["x0"] + self.CH["x1"]) / 2
        over(f, self.t_name_ev, evx, self.SEA_Y - 150, alpha=la)
        over(f, self.t_h_ev, evx, self.SEA_Y - 82, alpha=la)
        over(f, self.t_name_ch, chx + 20, self.SEA_Y - 150, alpha=la)
        over(f, self.t_h_ch, chx + 20, self.SEA_Y - 82, alpha=la)
        if rise:
            over(f, self.t_sea, 120, self.SEA_Y + 36, anchor="l", alpha=0.9)
        if rise:
            td = self.ev_t.get("diff", 0.9)
            k = ease_out((t - td) / 0.35)
            if k > 0:
                ex, ey = self.ev_peak
                cy = self.ch_peak[1]
                xr = 1022
                x_end = ex + 30 + (xr - ex - 30) * k
                dashed_polyline(f, [(ex + 30, ey), (x_end, ey)], (235, 235, 235), 4)
                if k > 0.6:
                    kk = ease_out((t - td - 0.2) / 0.3)
                    arrow(f, (xr, ey + 4), (xr, ey + 4 + (cy - ey - 8) * kk), YELLOW, 6, 20)
                    arrow(f, (xr, cy - 4), (xr, cy - 4 - (cy - ey - 8) * kk), YELLOW, 6, 20)
                    over(f, self.t_diff, xr - 28, (ey + cy) / 2 - 22, anchor="r", scale=back_out(kk), alpha=kk)
                    over(f, self.t_diff2, xr - 28, (ey + cy) / 2 + 36, anchor="r", alpha=kk)
        else:
            over(f, self.p_sea, 560, self.SEA_Y + 36, alpha=ease_out((t - 0.15) / 0.3))
            tc = self.ev_t.get("crown", 1.2)
            k = (t - tc) / 0.35
            if k > 0:
                ex, ey = self.ev_peak
                over(f, self.crown, ex, ey - 16, anchor="b", scale=back_out(k))
                over(f, self.p_first, ex, ey - 136, scale=back_out(k - 0.25), alpha=clamp01(k * 2 - 0.4))
        # gentle camera drift keeps the frame alive
        return zoom_frame(f, 1.0 + 0.025 * ease_in_out(t / 3.0), 540, 900)


# ----------------------------------------------------------------------------- globe
class Globe:
    C = (540, 850)
    R = 300
    BULGE = 0.25              # strongly exaggerated (the real difference is ~0.3 %)

    def __init__(self, shot):
        self.phase = shot.get("phase", "spin")
        self.ev_t = shot.get("event_t", {})
        self.sphere = self._sphere()
        self.t_axis = text_img("하루 한 바퀴 자전", 42)
        self.t_bulge = text_img("적도가 불룩!", 60, YELLOW)
        self.t_note = text_img("※ 실제 차이는 약 21km, 이해를 돕기 위해 과장한 그림", 28, (205, 215, 230), F_XB, stroke=3)
        self.t_equator = text_img("적도", 40, YELLOW)
        self.t_q = pill_img("?", 64)
        self.t_center = text_img("지구 중심", 36)
        self.t_ev = text_img("에베레스트", 40)
        self.t_ch = text_img("침보라소", 44, YELLOW)
        self.t_dev = text_img(EVEREST_KM, 40)
        self.t_dch = text_img(CHIMBORAZO_KM, 44, YELLOW)
        self.p_badge = pill_img("약 2km 더 멀다!", 48)
        self.icon = self._mountain_icon()

    def _sphere(self):
        n = 2 * self.R
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        u, v = (xx + 0.5) / self.R - 1, (yy + 0.5) / self.R - 1
        r2 = u * u + v * v
        z = np.sqrt(np.clip(1 - r2, 0, 1))
        L = np.array([-0.55, -0.45, 0.70]); L /= np.linalg.norm(L)
        lam = np.clip(u * L[0] + v * L[1] + z * L[2], 0, 1)
        k = (0.22 + 0.78 * lam)[..., None]
        col = np.array([10, 36, 92]) * (1 - k) + np.array([58, 148, 238]) * k
        rim = np.clip((np.sqrt(r2) - 0.82) / 0.18, 0, 1)[..., None]
        col = col * (1 - 0.45 * rim) + np.array([150, 210, 255]) * 0.45 * rim
        alpha = np.clip((1 - np.sqrt(r2)) * self.R, 0, 1) * 255
        return np.dstack([np.clip(col, 0, 255), alpha]).astype(np.uint8)

    def _mountain_icon(self):
        """A clearly mountain-shaped icon (two faces, jagged snow cap) that still reads when rotated."""
        w, h = 132, 104
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        apex, base_l, base_r = (w * .5, 4), (3, h - 3), (w - 3, h - 3)
        side = (w * .2, h * .55)
        d.polygon([base_l, side, apex, (w * .5, h - 3)], fill=(168, 176, 190, 255))
        d.polygon([apex, base_r, (w * .5, h - 3)], fill=(98, 106, 122, 255))
        d.polygon([side, (w * .27, h * .44), (w * .33, h * .58), (w * .43, h * .40), (w * .5, h * .52),
                   (w * .58, h * .38), (w * .67, h * .50), (w * .74, h * .36), apex, (w * .3, h * .34)],
                  fill=(244, 248, 255, 255))
        d.polygon([base_l, apex, base_r], outline=(16, 18, 24, 255), width=4)
        return np.asarray(img)

    def axes(self, e):
        return self.R * (1 + e), self.R * (1 - 0.35 * e)

    def surface(self, lat_deg, side, e):
        """Point on the drawn (bulged) Earth outline and its outward normal; side=+1 right, -1 left."""
        a, b = self.axes(e)
        th = math.radians(lat_deg)
        x, y = self.C[0] + side * a * math.cos(th), self.C[1] - b * math.sin(th)
        nx, ny = side * math.cos(th) / a, -math.sin(th) / b
        n = math.hypot(nx, ny)
        return (x, y), (nx / n, ny / n)

    def draw_globe(self, f, e, phi, equator_hl=0.0, axis=False, ring=False):
        a, b = self.axes(e)
        cx, cy = self.C
        # atmosphere glow
        def glow(img):
            cv2.ellipse(img, (cx, cy), (int(a + 14), int(b + 14)), 0, 0, 360, (90, 160, 240), 26, cv2.LINE_AA)
        layer = f.copy(); glow(layer)
        layer = cv2.GaussianBlur(layer, (0, 0), 14)
        cv2.addWeighted(layer, 0.55, f, 0.45, 0, f)
        sp = cv2.resize(self.sphere, (int(2 * a), int(2 * b)), interpolation=cv2.INTER_LINEAR)
        over(f, sp, cx, cy)
        # grid: latitudes are straight lines when seen from the equator plane; meridians turn with phi
        def grid(img):
            for lat in (-60, -30, 30, 60):
                yy = cy - b * math.sin(math.radians(lat))
                hw = a * math.cos(math.radians(lat))
                cv2.line(img, (int(cx - hw), int(yy)), (int(cx + hw), int(yy)), (200, 225, 255), 2, cv2.LINE_AA)
            lats = np.radians(np.arange(-90, 91, 4))
            for k in range(12):
                lam = math.radians(k * 30) + phi
                if math.cos(lam) <= 0.02:
                    continue
                pts = np.stack([cx + a * np.cos(lats) * math.sin(lam), cy - b * np.sin(lats)], -1)
                cv2.polylines(img, [pts.astype(np.int32)], False, (200, 225, 255), 2, cv2.LINE_AA)
        blend_layer(f, grid, 0.35)
        # equator
        eq_col = tuple(int(c) for c in np.array([200, 225, 255]) * (1 - equator_hl) + np.array(YELLOW) * equator_hl)
        blend_layer(f, lambda img: cv2.line(img, (int(cx - a), cy), (int(cx + a), cy), eq_col, 3 + int(3 * equator_hl),
                                            cv2.LINE_AA), 0.45 + 0.55 * equator_hl)
        if ring:  # the perfect sphere, for comparison
            pts = [(cx + self.R * math.cos(t), cy + self.R * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 220)]
            dashed_polyline(f, pts, (235, 235, 235), 3, 14, 12)
        if axis:
            dashed_polyline(f, [(cx, cy - b - 80), (cx, cy + b + 80)], (230, 230, 230), 3, 14, 10)

    def spin_arrow(self, f, e, t):
        a, b = self.axes(e)
        cx, cy = self.C
        top = int(cy - b - 46)
        cv2.ellipse(f, (cx, top), (86, 22), 0, 200, 520, (255, 255, 255), 5, cv2.LINE_AA)
        end_ang = math.radians(520)
        p1 = (cx + 86 * math.cos(end_ang), top + 22 * math.sin(end_ang))
        p0 = (cx + 86 * math.cos(end_ang - 0.25), top + 22 * math.sin(end_ang - 0.25))
        arrow(f, p0, p1, (255, 255, 255), 5, 22)
        over(f, self.t_axis, cx, top - 62)

    def frame(self, t):
        f = background()
        cx, cy = self.C
        phi = t * 0.9
        ph = self.phase
        if ph == "spin":
            tb = self.ev_t.get("bulge", 1.8)
            kb = ease_in_out((t - tb) / 0.9)
            e = self.BULGE * kb
            self.draw_globe(f, e, phi, equator_hl=kb, axis=True, ring=kb > 0.01)
            self.spin_arrow(f, e, t)
            if kb > 0.05:
                a, b = self.axes(e)
                for side in (-1, 1):
                    x0 = cx + side * (a - 10)
                    arrow(f, (x0, cy), (x0 + side * 90 * kb, cy), YELLOW, 8, 26)
                over(f, self.t_bulge, cx, cy + b + 70, scale=back_out((t - tb - 0.3) / 0.35),
                     alpha=clamp01((t - tb - 0.3) / 0.2))
                over(f, self.t_note, cx, 1282, alpha=clamp01((t - tb - 0.5) / 0.3))
            return f
        e = self.BULGE
        a, b = self.axes(e)
        if ph == "peak":
            self.draw_globe(f, e, phi, equator_hl=1.0)
            over(f, self.t_equator, cx - a * 0.55, cy - 36)
            tp = self.ev_t.get("pop", 1.2)
            k = (t - tp) / 0.35
            px, py = cx + a * 0.6, cy
            if k > 0:
                sc = back_out(k)
                ic = self.icon if abs(sc - 1) < 1e-3 else cv2.resize(
                    self.icon, (max(1, int(self.icon.shape[1] * sc)), max(1, int(self.icon.shape[0] * sc))))
                over(f, ic, px, py + 4, anchor="b")
                over(f, self.t_q, px + 70, py - 150, scale=back_out(k - 0.2), alpha=clamp01(k * 2 - 0.3))
            f = zoom_frame(f, 1.0 + 0.16 * ease_in_out(t / 2.2), px - 40, py - 40)
            over(f, self.t_note, cx, 1282, alpha=0.9)
            return f
        # distance
        self.draw_globe(f, e, phi * 0.6, equator_hl=0.6)
        (ex, ey), (enx, eny) = self.surface(28, -1, e)
        (hx, hy), (hnx, hny) = self.surface(-1.5, 1, e)
        lift = 12   # summits drawn just above the surface
        e_top = (ex + enx * lift, ey + eny * lift)
        h_top = (hx + hnx * lift, hy + hny * lift)
        # reference arc: everything at Everest's distance from the centre
        r_ev = math.hypot(e_top[0] - cx, e_top[1] - cy)
        k1 = ease_out((t - 0.15) / 0.4)
        k2 = ease_out((t - 0.55) / 0.4)
        if k1 > 0:
            cv2.line(f, (cx, cy), (int(cx + (e_top[0] - cx) * k1), int(cy + (e_top[1] - cy) * k1)), WHITE, 5, cv2.LINE_AA)
        if k2 > 0:
            cv2.line(f, (cx, cy), (int(cx + (h_top[0] - cx) * k2), int(cy + (h_top[1] - cy) * k2)), YELLOW, 6, cv2.LINE_AA)
        cv2.circle(f, (cx, cy), 10, WHITE, -1, cv2.LINE_AA)
        for (qx, qy), col in ((e_top, WHITE), (h_top, YELLOW)):
            cv2.circle(f, (int(qx), int(qy)), 15, (20, 20, 24), -1, cv2.LINE_AA)
            cv2.circle(f, (int(qx), int(qy)), 11, col, -1, cv2.LINE_AA)
        over(f, self.t_center, cx, cy + 44)
        over(f, self.t_ev, e_top[0] - 20, e_top[1] - 50)
        over(f, self.t_ch, h_top[0] - 40, h_top[1] - 70)
        mev = ((cx + e_top[0]) / 2, (cy + e_top[1]) / 2)
        mch = ((cx + h_top[0]) / 2, (cy + h_top[1]) / 2)
        over(f, self.t_dev, mev[0] - 10, mev[1] - 48, alpha=k1)
        over(f, self.t_dch, mch[0] + 20, mch[1] + 46, alpha=k2)
        tb = self.ev_t.get("badge", 1.6)
        kb = ease_out((t - tb) / 0.5)
        if kb > 0:
            angs = np.linspace(-0.55, 0.30, 60)
            arc = [(cx + r_ev * math.cos(q), cy + r_ev * math.sin(q)) for q in angs]
            dashed_polyline(f, arc, (235, 235, 235), 3, 12, 9)
            gap0 = (cx + r_ev * math.cos(math.atan2(h_top[1] - cy, h_top[0] - cx)),
                    cy + r_ev * math.sin(math.atan2(h_top[1] - cy, h_top[0] - cx)))
            cv2.line(f, (int(gap0[0]), int(gap0[1]) - 18), (int(h_top[0]), int(h_top[1]) - 18), YELLOW, 6, cv2.LINE_AA)
            pulse = (t - tb) % 0.8 / 0.8
            cv2.circle(f, (int(h_top[0]), int(h_top[1])), int(10 + 40 * pulse), YELLOW, 3, cv2.LINE_AA)
            over(f, self.p_badge, h_top[0] - 150, h_top[1] + 150, scale=back_out((t - tb - 0.15) / 0.35))
        return zoom_frame(f, 1.0 + 0.32 * kb, h_top[0] - 120, h_top[1] + 40)

    def _rotated_icon(self, nx, ny, scale):
        ang = math.degrees(math.atan2(nx, -ny))   # icon points up (0,-1) by default
        ic = self.icon
        if abs(scale - 1) > 1e-3:
            ic = cv2.resize(ic, (max(1, int(ic.shape[1] * scale)), max(1, int(ic.shape[0] * scale))))
        h, w = ic.shape[:2]
        d = int(math.hypot(w, h)) + 4
        pad = np.zeros((d, d, 4), np.uint8)
        pad[(d - h) // 2:(d - h) // 2 + h, (d - w) // 2:(d - w) // 2 + w] = ic
        M = cv2.getRotationMatrix2D((d / 2, d / 2), -ang, 1.0)
        return cv2.warpAffine(pad, M, (d, d), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))


KINDS = {"heights": Heights, "globe": Globe}


class DiagramShot:
    def __init__(self, shot):
        self.d = KINDS[shot["kind"]](shot)

    def frame(self, t):
        return self.d.frame(t)
