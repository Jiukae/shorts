"""Animated explainer diagrams drawn in code, for shots with "type": "diagram" in scenes.json.

Image models cannot draw exact geometry or readable text, so the explanatory scenes are drawn here:
crisp labels, true proportions where they matter, and clearly marked exaggeration where they don't.

Kinds and phases
  heights  rise   - two mountains grow on a sea-level baseline; event "diff" shows the height gap
           crown  - same scene; event "crown" puts a crown and "해발 1위" on Everest
  globe    spin   - Earth turns on its axis; event "bulge" swells the equator (exaggerated)
           peak   - bulged Earth; event "pop" raises a mystery mountain on the equator
           distance - lines from the centre to both summits; event "badge" zooms in on the gap
  orbit    hook / distance / months / date - Earth-Sun distance and the seasons (#04)
  tilt     tilt / beams - the 23.4 degree axis and sunlight spreading at a slant (#04)
  glacier  rust   - Blood Falls cross-section: trapped brine seeps out, meets oxygen, turns red
           microbes - close-up of the dark brine: no light / no oxygen badges, glowing microbes, "17종"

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



# ----------------------------------------------------------------------------- glacier (Blood Falls)
RUST = (186, 44, 26)
TEAL = (40, 150, 170)


class Glacier:
    """Cross-section of Taylor Glacier (phase "rust") and a close-up of the trapped brine ("microbes").
    rust:     events iron (label the brine), flow (it seeps out of the front), oxygen (O2 bubbles),
              red (the outflow turns rust red)
    microbes: events nolight, noox (badges), bugs (microbes appear), count ("17종" badge)"""
    BED_Y = 1110
    FRONT_X = 790
    PATH = [(585, 1086), (650, 1066), (715, 1030), (760, 1004), (792, 990),   # crack to the front face
            (798, 1030), (804, 1090),                                          # down the face
            (860, 1098), (930, 1104), (1010, 1108)]                            # across the ground

    def __init__(self, shot):
        self.phase = shot.get("phase", "rust")
        self.ev = shot.get("event_t", {})
        rng = np.random.default_rng(5)
        if self.phase == "rust":
            self.static = self._scene()
            self.t_glacier = text_img("빙하", 64)
            self.p_brine = pill_img("철분 가득한 짠물", 46, fg=WHITE, bg=(28, 112, 140))
            self.p_trap = pill_img("빙하 밑에 갇힌 물", 42, fg=WHITE, bg=(40, 60, 90))
            self.p_o2 = pill_img("공기 중 산소", 44, fg=DARK, bg=(170, 225, 255))
            self.p_red = pill_img("녹슨 철처럼 붉게!", 52, fg=WHITE, bg=(205, 40, 30))
            self.t_o2 = text_img("O₂", 30, (220, 240, 255), F_XB, stroke=3)
            self.bubbles = [(rng.uniform(860, 1060), rng.uniform(860, 1060), rng.uniform(0, 6.3),
                             rng.uniform(12, 20)) for _ in range(9)]
            self.dots = [(rng.uniform(-1, 1), rng.uniform(-1, 1), rng.random() < 0.6) for _ in range(46)]
        else:
            self.pool = self._pool()
            self.p_light = pill_img("빛 없음", 44, fg=WHITE, bg=(60, 64, 78))
            self.p_ox = pill_img("산소 거의 없음", 44, fg=WHITE, bg=(60, 64, 78))
            self.p_count = pill_img("미생물 17종 넘게 발견!", 58)
            self.x_small = self._x(54)
            cols = [(90, 240, 190), (190, 240, 90), (255, 180, 90), (230, 130, 230), (120, 200, 255)]
            self.bugs = []
            for _ in range(24):
                ang, rad = rng.uniform(0, 6.283), 330 * math.sqrt(rng.uniform(0.02, 1))
                self.bugs.append(dict(x=540 + rad * math.cos(ang), y=900 + rad * math.sin(ang) * 0.92,
                                      rod=rng.random() < 0.55, L=rng.uniform(40, 70), r=rng.uniform(11, 17),
                                      a=rng.uniform(0, 3.14), col=cols[rng.integers(len(cols))],
                                      ph=rng.uniform(0, 6.3), delay=rng.uniform(0, 0.45)))
            self.specks = [(rng.uniform(170, 910), rng.uniform(540, 1260), rng.uniform(0, 6.3)) for _ in range(60)]

    # --- rust phase -------------------------------------------------------------------------------
    def _scene(self):
        f = background()
        # bedrock under everything, soft lower edge so captions sit on the dark background
        rock_top = np.array([(0, self.BED_Y), (self.FRONT_X, self.BED_Y), (self.FRONT_X + 10, 1092),
                             (W, 1100), (W, 1330), (0, 1330)], np.int32)
        layer = f.copy()
        cv2.fillPoly(layer, [rock_top], (92, 72, 58), cv2.LINE_AA)
        for k, yy in enumerate(range(1140, 1330, 34)):
            cv2.line(layer, (0, yy), (W, yy + (k % 2) * 8), (74, 58, 47), 3, cv2.LINE_AA)
        fade = np.clip((1330 - np.arange(H)) / 60.0, 0, 1)[:, None, None]
        mask = np.zeros((H, W, 1), np.float32)
        cv2.fillPoly(mask, [rock_top], 1.0)
        a = mask * fade
        f = (layer * a + f * (1 - a)).astype(np.uint8)
        # lake ice in front of the glacier
        cv2.fillPoly(f, [np.array([(self.FRONT_X + 10, 1092), (W, 1100), (W, 1116), (self.FRONT_X + 10, 1108)],
                                  np.int32)], (205, 220, 235), cv2.LINE_AA)
        # glacier body with a jagged front cliff
        top = [(0, 610), (180, 596), (380, 612), (560, 646), (700, 690), (770, 716)]
        front = [(self.FRONT_X, 730), (782, 800), (796, 860), (784, 930), (798, 1000), (788, 1060),
                 (self.FRONT_X + 6, self.BED_Y)]
        poly = np.array(top + front + [(0, self.BED_Y)], np.int32)
        ice = np.zeros((H, W, 1), np.float32)
        cv2.fillPoly(ice, [poly], 1.0, cv2.LINE_AA)
        yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        g = np.clip((yy * H - 600) / 520, 0, 1)
        col = np.array([238, 246, 255], np.float32) * (1 - g) + np.array([150, 190, 228], np.float32) * g
        col = np.broadcast_to(col, (H, W, 3))
        f = (col * ice + f * (1 - ice)).astype(np.uint8)
        for k, y0 in enumerate(range(700, 1100, 46)):   # ice layers
            pts = np.array([(0, y0)] + [(x, y0 + 6 * math.sin(x / 90 + k)) for x in range(0, 800, 40)], np.int32)
            cv2.polylines(f, [pts], False, (178, 208, 236), 2, cv2.LINE_AA)
        for x0, y0, x1, y1 in [(240, 615, 252, 700), (470, 630, 478, 720), (640, 672, 650, 760)]:  # crevasses
            cv2.line(f, (x0, y0), (x1, y1), (120, 160, 200), 4, cv2.LINE_AA)
        cv2.polylines(f, [poly], True, (110, 150, 190), 3, cv2.LINE_AA)
        return f

    def _pocket(self, f, k, t):
        if k <= 0:
            return
        cx, cy, ax, ay = 360, 1092, int(230 * k), int(50 * k)
        cv2.ellipse(f, (cx, cy), (ax + 6, ay + 6), 0, 0, 360, (12, 40, 52), -1, cv2.LINE_AA)
        cv2.ellipse(f, (cx, cy), (ax, ay), 0, 0, 360, (24, 92, 110), -1, cv2.LINE_AA)
        ti = self.ev.get("iron", 1.0)
        if t >= ti:
            kk = clamp01((t - ti) / 0.4)
            for u, v, iron in self.dots:
                x, y = cx + u * ax * 0.85, cy + v * ay * 0.7
                if (u * u + v * v) > 1:
                    continue
                c = (214, 110, 50) if iron else (235, 245, 255)
                r = 5 if iron else 3
                tw = 0.6 + 0.4 * math.sin(t * 8 + u * 9)
                cv2.circle(f, (int(x), int(y)), max(1, int(r * kk * (0.8 + 0.3 * tw))), c, -1, cv2.LINE_AA)

    def _flow(self, f, k, red):
        """Draw the first k (0..1) of the seep path; red (0..1) mixes the water color to rust."""
        if k <= 0:
            return
        pts = np.asarray(self.PATH, np.float32)
        seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        L = seg[-1] * k
        n = max(2, int(np.searchsorted(seg, L)) + 1)
        sub = pts[:n].copy()
        if n <= len(pts):
            i = n - 1
            r = (L - seg[i - 1]) / max(seg[i] - seg[i - 1], 1e-3)
            sub[-1] = pts[i - 1] + (pts[i] - pts[i - 1]) * min(1, r)
        # one smooth stroke: dark outline first, then the water; the part inside the ice stays clear
        # and only water that reached the air (beyond the front face, path index >= 4) turns red
        ipts = np.round(sub).astype(np.int32)
        cv2.polylines(f, [ipts], False, (16, 30, 40), 20, cv2.LINE_AA)
        inside, outside = ipts[:5], ipts[4:]
        cv2.polylines(f, [inside], False, TEAL, 13, cv2.LINE_AA)
        if len(outside) >= 2:
            col = tuple(int(a * (1 - red) + b * red) for a, b in zip(TEAL, RUST))
            cv2.polylines(f, [outside], False, col, 14, cv2.LINE_AA)
        if k >= 0.999:  # puddle on the lake ice
            col = tuple(int(a * (1 - red) + b * red) for a, b in zip(TEAL, RUST))
            cv2.ellipse(f, (930, 1106), (110, 14), 0, 0, 360, col, -1, cv2.LINE_AA)
            if red > 0:
                glow = f.copy()
                cv2.ellipse(glow, (900, 1080), (150, 70), 0, 0, 360, RUST, -1, cv2.LINE_AA)
                glow = cv2.GaussianBlur(glow, (0, 0), 30)
                cv2.addWeighted(glow, 0.35 * red, f, 1 - 0.35 * red, 0, f)

    def _rust(self, t):
        f = self.static.copy()
        over(f, self.t_glacier, 330, 540, alpha=ease_out(t / 0.3))
        kp = back_out(t / 0.35)
        self._pocket(f, kp, t)
        ti, tf = self.ev.get("iron", 1.0), self.ev.get("flow", 2.1)
        to, tr = self.ev.get("oxygen", 3.1), self.ev.get("red", 3.9)
        over(f, self.p_trap if t < ti else self.p_brine, 360, 990, scale=back_out((t - 0.25) / 0.3))
        kf = ease_in_out((t - tf) / 0.75)
        red = ease_in_out((t - tr) / 0.5)
        self._flow(f, kf, red)
        if t >= to:  # oxygen bubbles drift toward the outflow
            ko = clamp01((t - to) / 0.4)
            for bx, by, ph, r in self.bubbles:
                x = bx - 40 * ko + 8 * math.sin(t * 3 + ph)
                y = by + 6 * math.cos(t * 2.5 + ph)
                cv2.circle(f, (int(x), int(y)), int(r * ko), (170, 225, 255), 3, cv2.LINE_AA)
            over(f, self.t_o2, 1000, 940, alpha=ko)
            over(f, self.p_o2, 900, 820, scale=back_out((t - to) / 0.3))
        if t >= tr:
            over(f, self.p_red, 820, 1220, scale=back_out((t - tr - 0.15) / 0.3))
        z = 1.0 + 0.05 * ease_in_out(t / 5.0)
        return zoom_frame(f, z, 760, 1000)

    # --- microbes phase ---------------------------------------------------------------------------
    @staticmethod
    def _x(size):
        img = np.zeros((size, size, 4), np.uint8)
        for a, b in (((8, 8), (size - 8, size - 8)), ((size - 8, 8), (8, size - 8))):
            cv2.line(img, a, b, (255, 59, 48, 255), 9, cv2.LINE_AA)
        return img

    def _pool(self):
        f = background()
        f = (f.astype(np.float32) * 0.6).astype(np.uint8)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        d = np.sqrt(((xx - 540) / 380) ** 2 + ((yy - 900) / 360) ** 2)
        inside = np.clip((1.0 - d) * 40, 0, 1)[..., None]
        shade = np.clip(1.15 - d * 0.8, 0.25, 1)[..., None]
        water = np.array([22, 84, 100], np.float32) * shade
        f = (water * inside + f * (1 - inside)).astype(np.uint8)
        cv2.ellipse(f, (540, 900), (380, 360), 0, 0, 360, (60, 140, 160), 4, cv2.LINE_AA)
        return f

    def _microbes(self, t):
        f = self.pool.copy()
        for x, y, ph in self.specks:   # drifting iron/salt specks
            cv2.circle(f, (int(x + 10 * math.sin(t * 0.8 + ph)), int(y - 12 * t % 30)), 2, (150, 110, 80), -1)
        tl, tx = self.ev.get("nolight", 1.0), self.ev.get("noox", 1.25)
        for tt, pill, x in ((tl, self.p_light, 290), (tx, self.p_ox, 760)):
            k = back_out((t - tt) / 0.3)
            if k > 0:
                over(f, pill, x, 470, scale=k)
                over(f, self.x_small, x - pill.shape[1] / 2 - 22, 470, scale=k)
        tb = self.ev.get("bugs", 2.4)
        if t >= tb:
            glow = np.zeros_like(f)
            core = f.copy()
            for b in self.bugs:
                k = back_out((t - tb - b["delay"]) / 0.3)
                if k <= 0.08:
                    continue
                x = b["x"] + 14 * math.sin(t * 1.3 + b["ph"])
                y = b["y"] + 10 * math.cos(t * 1.1 + b["ph"])
                a = b["a"] + 0.4 * math.sin(t * 0.9 + b["ph"])
                for img, extra in ((glow, 8), (core, 0)):
                    if b["rod"]:
                        L = b["L"] * k / 2
                        p0 = (int(x - L * math.cos(a)), int(y - L * math.sin(a)))
                        p1 = (int(x + L * math.cos(a)), int(y + L * math.sin(a)))
                        cv2.line(img, p0, p1, b["col"], max(1, int(2 * b["r"] * k)) + extra, cv2.LINE_AA)
                    else:
                        cv2.circle(img, (int(x), int(y)), max(1, int(b["r"] * k)) + extra // 2, b["col"], -1, cv2.LINE_AA)
            glow = cv2.GaussianBlur(glow, (0, 0), 12)
            f = cv2.add(core, (glow * 0.8).astype(np.uint8))
        tc = self.ev.get("count", 3.0)
        if t >= tc:
            over(f, self.p_count, 540, 1215, scale=back_out((t - tc) / 0.3))
        z = 1.0 + 0.04 * ease_in_out(t / 5.0)
        return zoom_frame(f, z, 540, 900)

    def frame(self, t):
        return self._rust(t) if self.phase == "rust" else self._microbes(t)



# ----------------------------------------------------------------------------- seasons (orbit, tilt)
ORANGE = (255, 150, 40)
ICE = (60, 130, 215)


def earth_sprite(R, snow=0.0, warm=0.0, seed=3):
    """Shaded Earth (ocean, smooth-noise continents). snow: 0..1 polar caps, warm: greener / drier land."""
    n = 2 * R
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    u, v = (xx + 0.5) / R - 1, (yy + 0.5) / R - 1
    r2 = u * u + v * v
    z = np.sqrt(np.clip(1 - r2, 0, 1))
    L = np.array([-0.6, -0.4, 0.69]); L /= np.linalg.norm(L)
    k = (0.28 + 0.72 * np.clip(u * L[0] + v * L[1] + z * L[2], 0, 1))[..., None]
    rng = np.random.default_rng(seed)
    noise = cv2.GaussianBlur(rng.standard_normal((n, n)).astype(np.float32), (0, 0), max(2.0, R * 0.17))
    noise = (noise - noise.mean()) / (noise.std() + 1e-6)
    land = np.clip((noise - 0.3) * 3.0, 0, 1)[..., None]
    ocean = np.array([16, 56, 138]) * (1 - k) + np.array([64, 156, 238]) * k
    green = np.array([74, 150, 84]) * (1 - warm) + np.array([150, 176, 58]) * warm
    col = ocean * (1 - land) + green * land * (0.45 + 0.55 * k)
    if snow > 0:
        cap = np.clip(((-v) - (1 - 0.62 * snow)) / 0.1, 0, 1)[..., None]
        bot = np.clip((v - (1 - 0.30 * snow)) / 0.1, 0, 1)[..., None]
        m = np.maximum(cap, bot)
        col = col * (1 - m) + np.array([246, 250, 255]) * (0.55 + 0.45 * k) * m
    rim = np.clip((np.sqrt(r2) - 0.84) / 0.16, 0, 1)[..., None]
    col = col * (1 - 0.4 * rim) + np.array([150, 210, 255]) * 0.4 * rim
    alpha = np.clip((1 - np.sqrt(r2)) * R, 0, 1) * 255
    return np.dstack([np.clip(col, 0, 255), alpha]).astype(np.uint8)


def sun_sprite(R):
    """Glowing Sun: bright core of radius R and a soft halo out to 2.5 R."""
    S = int(R * 5)
    c = S / 2
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32)
    d = np.hypot(xx - c, yy - c) / R
    core = np.clip((1.0 - d) * R * 0.5 + 0.5, 0, 1)
    glow = 0.7 * np.exp(-np.maximum(d - 1.0, 0) * 1.5) * np.clip((2.5 - d) / 0.6, 0, 1)
    a = np.maximum(core, glow * (d > 0.9))
    t = np.clip(d, 0, 1.15)[..., None]
    col = np.array([255, 247, 196]) * (1 - t) + np.array([255, 150, 28]) * t
    return np.dstack([col, a * 255]).clip(0, 255).astype(np.uint8)


def snowflake(size=54, color=(255, 255, 255)):
    img = np.zeros((size, size, 4), np.uint8)
    c = size / 2
    for k in range(6):
        a = k * math.pi / 3
        e = (int(c + size * 0.44 * math.cos(a)), int(c + size * 0.44 * math.sin(a)))
        cv2.line(img, (int(c), int(c)), e, color + (255,), 4, cv2.LINE_AA)
        b = (c + size * 0.26 * math.cos(a), c + size * 0.26 * math.sin(a))
        for sg in (-1, 1):
            q = (int(b[0] + size * 0.15 * math.cos(a + sg * 0.9)), int(b[1] + size * 0.15 * math.sin(a + sg * 0.9)))
            cv2.line(img, (int(b[0]), int(b[1])), q, color + (255,), 3, cv2.LINE_AA)
    return img


class Orbit:
    """Earth-Sun distance diagrams.
    hook     - the Sun right next to a snowy Earth ("closest in mid-winter"); event q: a "?" and shivering
    distance - the real orbit drawn to scale (nearly a circle) with both distances; event gap: "3%" badge
    months   - January (near, winter) vs July (far, summer); events jan, jul
    date     - like hook, ending on the perihelion date; event date (the same picture as the first frame,
               so the video loops smoothly)"""
    SUN_X, EARTH_X, MID_Y = 150, 790, 740
    A, CX, CY, E = 330, 540, 760, 0.0167      # orbit radius (px), centre, eccentricity of the real orbit

    def __init__(self, shot):
        self.phase = shot.get("phase", "hook")
        self.ev = shot.get("event_t", {})
        ph = self.phase
        if ph in ("hook", "date"):
            self.sun = sun_sprite(150)
            self.earth = earth_sprite(130, snow=1.0)
            self.flake = snowflake(54)
            self.p_near = pill_img("가장 가까움!", 54)
            self.p_winter = pill_img("한겨울", 56, fg=WHITE, bg=ICE)
            self.p_q = pill_img("?", 74)
            self.p_date = pill_img("1월 3일 · 가장 가까운 날", 54)
        elif ph == "distance":
            self.sun = sun_sprite(40)
            self.earth = earth_sprite(36, seed=4)
            self.p_jan = pill_img("1월", 58, fg=WHITE, bg=ICE)
            self.p_jul = pill_img("7월", 58, fg=DARK, bg=ORANGE)
            self.t_near = text_img("1억 4,710만 km", 46)
            self.t_far = text_img("1억 5,210만 km", 46)
            self.p_gap = pill_img("거리 차이는 고작 3%", 62)
            self.t_note = text_img("※ 실제 비율대로 그린 지구 궤도 (거의 원!)", 34, (205, 215, 230), F_XB, stroke=3)
        else:   # months
            self.sun = sun_sprite(46)
            self.e_jan = earth_sprite(110, snow=1.0, seed=3)
            self.e_jul = earth_sprite(110, warm=1.0, seed=3)
            self.p_jan = pill_img("1월", 64, fg=WHITE, bg=ICE)
            self.p_jul = pill_img("7월", 64, fg=DARK, bg=ORANGE)
            self.t_win = text_img("한겨울", 84, (160, 210, 255))
            self.t_sum = text_img("한여름", 84, (255, 190, 90))
            self.t_near = text_img("가장 가까움", 50)
            self.t_far = text_img("가장 멈", 50)
            self.flake = snowflake(76)

    # --- shared bits ---------------------------------------------------------------------------
    def _rays(self, f, x, y, r0, r1, t):
        def draw(img):
            for k in range(14):
                a = t * 0.25 + k * 2 * math.pi / 14
                cv2.line(img, (int(x + r0 * math.cos(a)), int(y + r0 * math.sin(a))),
                         (int(x + r1 * math.cos(a)), int(y + r1 * math.sin(a))), (255, 200, 80), 10, cv2.LINE_AA)
        blend_layer(f, draw, 0.25)

    # --- phases --------------------------------------------------------------------------------
    def _near(self, t, date=False):
        f = background()
        sx, ex, my = self.SUN_X, self.EARTH_X, self.MID_Y
        self._rays(f, sx, my, 190, 300, t)
        over(f, self.sun, sx, my, scale=1.0 + 0.012 * math.sin(t * 2.5))
        tq = self.ev.get("q", 1e9)
        shiver = 4 * math.sin(t * 55) * clamp01(1 - (t - tq) / 1.4) if t >= tq else 0.0
        over(f, self.earth, ex + shiver, my)
        for i in range(8):   # snowflakes drifting down around the Earth
            x = ex + (i - 3.5) * 52 + 14 * math.sin(t * 1.5 + i)
            y = 520 + ((t * 70 + i * 83) % 400)
            a = min(1.0, (y - 520) / 40, (920 - y) / 40)
            over(f, self.flake, x, y, alpha=0.9 * a)
        arrow(f, (485, my), (330, my), (255, 255, 255), 5, 24)
        arrow(f, (485, my), (645, my), (255, 255, 255), 5, 24)
        over(f, self.p_near, 485, my - 100)
        over(f, self.p_winter, ex, my - 190)
        if t >= tq:
            over(f, self.p_q, ex + 150, my - 150, scale=back_out((t - tq) / 0.25))
        if date:
            td = self.ev.get("date", 1e9)
            if t >= td:
                k = t - td
                drop = 1 - ease_out(k / 0.25)
                over(f, self.p_date, 540, my + 215 - 150 * drop, scale=back_out(k / 0.3))
                if k > 0.15:
                    r = int(150 + 70 * ((k - 0.15) % 0.9 / 0.9))
                    lay = f.copy()
                    cv2.circle(lay, (ex, my), r, YELLOW, 6, cv2.LINE_AA)
                    a = 1 - ((k - 0.15) % 0.9 / 0.9)
                    cv2.addWeighted(lay, a, f, 1 - a, 0, f)
        return zoom_frame(f, 1.0 + 0.04 * ease_in_out(t / 5.0), 540, 800)

    def _hook(self, t):
        return self._near(t)

    def _date(self, t):
        return self._near(t, date=True)

    def _orbit_points(self, k, a=None):
        a = self.A if a is None else a
        return [(self.CX + a * math.cos(th), self.CY + a * math.sin(th))
                for th in np.linspace(math.pi, math.pi + 2 * math.pi * k, 200)]

    def _distance(self, t):
        f = background()
        A, CX, CY = self.A, self.CX, self.CY
        sun_xy = (CX - self.E * A, CY)
        k = ease_out(t / 0.8)
        if k > 0.02:
            dashed_polyline(f, self._orbit_points(k), (170, 200, 235), 4, 18, 12)
        over(f, self.sun, sun_xy[0], sun_xy[1], scale=back_out((t - 0.15) / 0.3))
        left, right = (CX - A, CY), (CX + A, CY)
        for tt, xy in ((0.55, left), (0.7, right)):
            over(f, self.earth, xy[0], xy[1], scale=back_out((t - tt) / 0.3))
        kl = ease_out((t - 1.0) / 0.4)
        if kl > 0:
            for xy, col in ((left, (255, 255, 255)), (right, (255, 255, 255))):
                p1 = (sun_xy[0] + (xy[0] - sun_xy[0]) * kl, CY)
                cv2.line(f, (int(sun_xy[0]), CY), (int(p1[0]), CY), col, 4, cv2.LINE_AA)
            over(f, self.p_jan, left[0], CY - 100, alpha=kl)
            over(f, self.p_jul, right[0], CY - 100, alpha=kl)
            over(f, self.t_near, left[0], CY + 100, alpha=kl)
            over(f, self.t_far, right[0], CY + 100, alpha=kl)
        tg = self.ev.get("gap", 2.0)
        if t >= tg:
            over(f, self.p_gap, 540, CY + 215, scale=back_out((t - tg) / 0.3))
        over(f, self.t_note, 540, CY + A + 70, alpha=ease_out((t - 1.2) / 0.4))
        return zoom_frame(f, 1.0 + 0.03 * ease_in_out(t / 4.0), 540, 800)

    def _months(self, t):
        f = background()
        A, CX, CY = 340, self.CX, self.CY
        dashed_polyline(f, self._orbit_points(1.0, A), (130, 160, 200), 3, 18, 12)
        over(f, self.sun, CX, CY, scale=back_out(t / 0.3))
        tj, tl = self.ev.get("jan", 0.8), self.ev.get("jul", 2.4)
        left, right = (CX - A, CY), (CX + A, CY)
        kj, kl = back_out((t - tj) / 0.3), back_out((t - tl) / 0.3)
        if kj > 0:
            cv2.line(f, (int(CX - 70), CY), (int(left[0] + 120), CY), (255, 255, 255), 4, cv2.LINE_AA)
            over(f, self.e_jan, left[0], CY, scale=kj)
            over(f, self.p_jan, left[0], CY - 190, scale=kj)
            over(f, self.t_near, left[0], CY + 165, scale=kj)
            over(f, self.t_win, left[0], CY + 250, scale=kj)
            over(f, self.flake, left[0] + 170, CY + 250, scale=kj)
        if kl > 0:
            cv2.line(f, (int(CX + 70), CY), (int(right[0] - 120), CY), (255, 255, 255), 4, cv2.LINE_AA)
            over(f, self.e_jul, right[0], CY, scale=kl)
            over(f, self.p_jul, right[0], CY - 190, scale=kl)
            over(f, self.t_far, right[0], CY + 165, scale=kl)
            over(f, self.t_sum, right[0], CY + 250, scale=kl)
        return zoom_frame(f, 1.0 + 0.03 * ease_in_out(t / 4.0), 540, 800)

    def frame(self, t):
        return getattr(self, "_" + self.phase)(t)


class Tilt:
    """Why winter is cold.
    tilt  - the Earth's axis leans 23.4 degrees; event tilt: the axis swings out and the angle appears
    beams - the same sunlight spreads over a small patch when it hits straight and over a wide patch when
            it hits at a slant; events slant, spread, short ("낮도 짧아져요")"""
    THETA = 23.4
    EC, ER = (700, 780), 190

    def __init__(self, shot):
        self.phase = shot.get("phase", "tilt")
        self.ev = shot.get("event_t", {})
        if self.phase == "tilt":
            self.earth = earth_sprite(self.ER, snow=0.5, seed=5)
            self.sun = sun_sprite(120)
            self.t_deg = text_img(f"{self.THETA}°", 80, YELLOW)
            self.p_axis = pill_img("자전축", 54, fg=WHITE, bg=(70, 80, 110))
            self.p_ref = text_img("수직선", 40, (200, 210, 225), F_XB, stroke=4)
        else:
            self.sun = sun_sprite(34)
            self.t_straight = text_img("곧게 비추면", 48)
            self.t_hot = text_img("좁게 모여 뜨거움", 50, YELLOW)
            self.t_slant = text_img("비스듬히 비추면", 48)
            self.t_weak = text_img("넓게 퍼져 약함", 50, (160, 210, 255))
            self.p_short = pill_img("낮도 짧아져요", 58)
            self.t_same = text_img("같은 햇빛, 더 넓은 면적", 46, WHITE)

    def _tilt(self, t):
        f = background()
        cx, cy = self.EC
        R = self.ER
        over(f, self.sun, 40, cy, scale=1.0 + 0.012 * math.sin(t * 2.5))
        for dy in (-150, -75, 0, 75, 150):   # parallel sunlight
            hx = cx - math.sqrt(R * R - dy * dy) - 14
            arrow(f, (240, cy + dy), (hx, cy + dy), (255, 214, 90), 4, 18)
        over(f, self.earth, cx, cy)
        L = 1.5 * R
        top, bot = (cx, cy - L), (cx, cy + L)
        dashed_polyline(f, [top, bot], (150, 160, 180), 3, 12, 10)
        tt = self.ev.get("tilt", 1.0)
        k = ease_in_out((t - tt) / 0.7)
        th = math.radians(self.THETA) * k
        a_top = (cx + L * math.sin(th), cy - L * math.cos(th))
        a_bot = (cx - L * math.sin(th), cy + L * math.cos(th))
        cv2.line(f, (int(a_bot[0]), int(a_bot[1])), (int(a_top[0]), int(a_top[1])), (255, 255, 255), 7, cv2.LINE_AA)
        cv2.circle(f, (int(a_top[0]), int(a_top[1])), 12, YELLOW, -1, cv2.LINE_AA)
        if k > 0.05:
            r = int(1.2 * R)
            cv2.ellipse(f, (cx, cy), (r, r), 0, -90, -90 + math.degrees(th), YELLOW, 6, cv2.LINE_AA)
        if k > 0.9:
            kk = back_out((t - tt - 0.6) / 0.3)
            mid = th / 2
            over(f, self.t_deg, cx + 1.5 * R * math.sin(mid) + 30, cy - 1.5 * R * math.cos(mid) - 60, scale=kk)
        over(f, self.p_axis, 450, cy + 255, alpha=ease_out((t - tt - 0.3) / 0.3))
        over(f, self.p_ref, cx - 84, cy - L - 8)
        return zoom_frame(f, 1.0 + 0.03 * ease_in_out(t / 4.0), 600, 800)

    def _beams(self, t):
        f = background()
        GY, W_BEAM, PHI = 910, 120, math.radians(52)
        cv2.rectangle(f, (50, GY), (1030, GY + 34), (214, 230, 246), -1)
        cv2.rectangle(f, (50, GY + 34), (1030, GY + 62), (112, 140, 176), -1)
        # beam 1: straight down; beam 2: slanted
        d1, d2 = np.array([0.0, 1.0]), np.array([math.sin(PHI), math.cos(PHI)])
        n1, n2 = np.array([1.0, 0.0]), np.array([math.cos(PHI), -math.sin(PHI)])
        s1 = np.array([230.0, 590.0])
        s2 = np.array([430.0, 640.0])

        def beam(src, d, n, k, patch_col, label_alpha):
            """k: 0..1 grows from the source to the ground; returns the patch (x0, x1) on the ground."""
            ends = []
            for p in (src, src + n * W_BEAM):
                s_ground = (GY - p[1]) / d[1]
                ends.append(p + d * s_ground)
            starts = [src, src + n * W_BEAM]
            poly = np.array([starts[0], starts[1], starts[1] + (ends[1] - starts[1]) * k,
                             starts[0] + (ends[0] - starts[0]) * k], np.int32)
            blend_layer(f, lambda img: cv2.fillPoly(img, [poly], (255, 226, 110), cv2.LINE_AA), 0.62)
            for a, b in ((starts[0], ends[0]), (starts[1], ends[1])):
                cv2.line(f, tuple(a.astype(int)), tuple((a + (b - a) * k).astype(int)), (255, 236, 150), 3, cv2.LINE_AA)
            x0, x1 = sorted((ends[0][0], ends[1][0]))
            if k >= 0.999:
                cv2.line(f, (int(x0), GY - 3), (int(x1), GY - 3), patch_col, 14, cv2.LINE_AA)
            return x0, x1

        k1 = ease_out((t - 0.2) / 0.6)
        over(f, self.sun, s1[0] + W_BEAM / 2, s1[1] - 52, scale=back_out((t - 0.1) / 0.3))
        x0a, x1a = beam(s1, d1, n1, k1, (255, 110, 40), 1)
        if k1 >= 0.999:
            over(f, self.t_straight, (x0a + x1a) / 2, GY + 105)
            over(f, self.t_hot, (x0a + x1a) / 2, GY + 170)
        ts = self.ev.get("slant", 1.6)
        k2 = ease_out((t - ts) / 0.6)
        if k2 > 0:
            mid2 = s2 + n2 * W_BEAM / 2
            over(f, self.sun, mid2[0] - d2[0] * 70, mid2[1] - d2[1] * 70, scale=back_out((t - ts) / 0.3))
            x0b, x1b = beam(s2, d2, n2, k2, (255, 214, 120), 1)
            if k2 >= 0.999:
                over(f, self.t_slant, (x0b + x1b) / 2 - 10, GY + 105)
                over(f, self.t_weak, (x0b + x1b) / 2 - 10, GY + 170)
                tp = self.ev.get("spread", ts + 1.0)
                if t >= tp:
                    kk = ease_out((t - tp) / 0.3)
                    y = GY - 36
                    arrow(f, ((x0b + x1b) / 2, y), (x0b + 4, y), (255, 255, 255), 5, 16)
                    arrow(f, ((x0b + x1b) / 2, y), (x1b - 4, y), (255, 255, 255), 5, 16)
                    over(f, self.t_same, 540, GY + 245, alpha=kk)
        tsh = self.ev.get("short", 1e9)
        if t >= tsh:
            over(f, self.p_short, 540, GY + 325, scale=back_out((t - tsh) / 0.3))
        return zoom_frame(f, 1.0 + 0.025 * ease_in_out(t / 4.0), 540, 820)

    def frame(self, t):
        return self._tilt(t) if self.phase == "tilt" else self._beams(t)


KINDS = {"heights": Heights, "globe": Globe, "glacier": Glacier, "orbit": Orbit, "tilt": Tilt}


class DiagramShot:
    def __init__(self, shot):
        self.d = KINDS[shot["kind"]](shot)

    def frame(self, t):
        return self.d.frame(t)
