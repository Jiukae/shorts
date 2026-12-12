"""Volcanic-lightning scenes, for shots with "type": "volcano" in scenes.json (#05).

Phases (shot["phase"])
  photo     - the real 1982 Galunggung eruption photo (USGS, public domain) across the upper frame,
              fading into black; the lightning in it flickers on events. Options: "view" (hook / dirty / end)
              sets the camera, "label" pops a pill on the "label" event.
  particles - magnified ash: rock grains fly up through a glowing ash cloud and smash together
              (event hit: the two big grains collide with a spark burst)
  charge    - grains carry + and - charge and drift into two groups; event charge: "정전기 쌓임",
              event flash: a bolt jumps between the groups with a white flash
  ice       - side view of a volcano and its ash column; small bolts near the vent; the column rises past
              the freezing line; event ice: ice crystals, event strong: big bolts in the icy top
  record    - the real GOES-17 satellite sequence of the 2022 Hunga Tonga eruption (NOAA/NASA, public
              domain) played back; event count: a counter runs up to 2,615 per minute
  compare   - bars: the 1999 US thunderstorm (993 per minute) vs Hunga Tonga (2,615 per minute);
              event win: "역대 1위"

Lightning drawn here is a graphic (in the explainer scenes only); nothing is added to the real photo or the
satellite images except a brightness flicker of the photo's own lightning.
"""
import math

import cv2
import numpy as np
from PIL import Image

import render as R
from diagrams import (W, H, ROOT, YELLOW, WHITE, DARK, F_BLACK, F_XB, ICE, clamp01, ease_out, ease_in_out,
                      back_out, text_img, pill_img, over, zoom_frame, crown_img)
from space3d import kf, punch

PHOTO = ROOT / "assets/real/galunggung_1982_usgs_pd.jpg"
TONGA = ROOT / "assets/real/hunga_tonga_goes17_20220115_noaa_nasa_pd"
PALE = (170, 215, 255)
PLUS = (255, 120, 90)
MINUS = (110, 170, 255)


# ----------------------------------------------------------------------------- shared bits
def flicker(t, te):
    """Lightning brightness: a strike and two quick re-strikes."""
    if te is None or t < te:
        return 0.0
    k = t - te
    v = math.exp(-k / 0.06)
    if k >= 0.11:
        v = max(v, 0.75 * math.exp(-(k - 0.11) / 0.05))
    if k >= 0.24:
        v = max(v, 0.45 * math.exp(-(k - 0.24) / 0.09))
    return v


def bolt_points(p0, p1, rng, rough=0.24, depth=6):
    pts = [np.array(p0, np.float32), np.array(p1, np.float32)]
    for _ in range(depth):
        new = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            v = b - a
            L = float(np.linalg.norm(v))
            n = np.array([-v[1], v[0]], np.float32) / max(L, 1e-6)
            new += [(a + b) / 2 + n * rng.normal(0, rough * L / 2), b]
        pts = new
    return np.array(pts, np.float32)


def make_bolt(p0, p1, seed, branches=3, rough=0.24):
    rng = np.random.default_rng(seed)
    main = bolt_points(p0, p1, rng, rough)
    segs = [(main, 1.0)]
    d = main[-1] - main[0]
    Lm = float(np.linalg.norm(d))
    d /= max(Lm, 1e-6)
    for _ in range(branches):
        i = int(rng.integers(len(main) // 6, len(main) * 3 // 4))
        a = rng.uniform(0.35, 0.9) * rng.choice([-1, 1])
        r = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]], np.float32) @ d
        segs.append((bolt_points(main[i], main[i] + r * Lm * rng.uniform(0.18, 0.4), rng, rough, 5), 0.45))
    return segs


def draw_bolt(f, segs, k, width=4, glow=(0.72, 0.78, 1.0)):
    """Additive bolt (white core + blue glow) on a float frame; k = brightness 0..1."""
    if k <= 0.01:
        return
    pts_all = np.concatenate([p for p, _ in segs])
    x0, y0 = np.maximum(pts_all.min(0) - 80, 0).astype(int)
    x1, y1 = np.minimum(pts_all.max(0) + 80, (W - 1, H - 1)).astype(int)
    lay = np.zeros((y1 - y0 + 1, x1 - x0 + 1), np.float32)
    for p, w in segs:
        q = np.round((p - (x0, y0)) * 4).astype(np.int32)
        cv2.polylines(lay, [q], False, w, max(1, int(round(width * w))), cv2.LINE_AA, shift=2)
    g1 = cv2.GaussianBlur(lay, (0, 0), 5)
    g2 = cv2.GaussianBlur(lay, (0, 0), 20)
    gl = np.array(glow, np.float32)
    f[y0:y1 + 1, x0:x1 + 1] += (lay[..., None] * 1.2 + g1[..., None] * gl * 1.5 + g2[..., None] * gl * 1.4) * k


def to_u8(f):
    return (np.clip(f, 0, 1) * 255).astype(np.uint8)


def grain(img, t, amt=7):
    rng = np.random.default_rng(int(t * 30) + 11)
    n = rng.normal(0, amt, (H // 2, W // 2)).astype(np.float32)
    n = cv2.resize(n, (W, H), interpolation=cv2.INTER_LINEAR)
    return np.clip(img.astype(np.float32) + n[..., None], 0, 255).astype(np.uint8)


_ASH = None


def ash_texture():
    """Tall tileable-ish noise for the ash cloud (scrolled upward over time)."""
    global _ASH
    if _ASH is None:
        rng = np.random.default_rng(5)
        h = H + 1400
        n = np.zeros((h, W), np.float32)
        for sig, wgt in ((140, 1.0), (60, 0.6), (24, 0.35), (8, 0.15)):
            g = cv2.GaussianBlur(rng.standard_normal((h, W)).astype(np.float32), (0, 0), sig)
            n += wgt * g / (g.std() + 1e-6)
        n = (n - n.min()) / (n.max() - n.min())
        _ASH = n
    return _ASH


_YY = np.linspace(0, 1, H, dtype=np.float32)[:, None]


def ash_bg(t, glow=1.0, speed=110):
    tex = ash_texture()
    off = int(t * speed) % 1300
    n = tex[1300 - off:1300 - off + H]
    nn = n[..., None]
    base = np.array([0.05, 0.045, 0.045], np.float32) + nn ** 1.4 * np.array([0.34, 0.30, 0.27], np.float32)
    lit = (np.exp(-(1 - _YY) / 0.4) * (0.45 + 1.1 * n))[..., None] * np.array([0.78, 0.33, 0.07], np.float32)
    return base + lit * glow


def zpos(x, y, z, fx, fy):
    """Where a point of the unzoomed frame lands after zoom_frame(frame, z, fx, fy)."""
    if z <= 1.001:
        return x, y
    cw, ch = W / z, H / z
    x0 = int(min(max(fx - cw / 2, 0), W - cw))
    y0 = int(min(max(fy - ch / 2, 0), H - ch))
    return (x - x0) * z, (y - y0) * z


_EMBER_FADE = np.clip((R.SAFE_BOTTOM - 20 - np.arange(H, dtype=np.float32)) / 140, 0, 1)[:, None]   # none in the bottom 15%


def embers(f, t, seeds, rise=420):
    """Small glowing embers drifting up (additive, on a float frame)."""
    lay = np.zeros((H // 2, W // 2), np.float32)
    for e0, e1, e2, e3 in seeds:
        y = (1 - (e1 + t * rise * (0.6 + e2) / H) % 1.0) * H
        x = e0 * W + 30 * math.sin(t * 2 + e1 * 20)
        cv2.circle(lay, (int(x / 2), int(y / 2)), 1 + int(e3 * 2), 0.6 + 0.4 * e3, -1, cv2.LINE_AA)
    g = cv2.resize(lay + cv2.GaussianBlur(lay, (0, 0), 3) * 2.5, (W, H)) * _EMBER_FADE
    f += g[..., None] * np.array([1.0, 0.55, 0.15], np.float32)


def rock_shape(rng, r):
    k = int(rng.integers(7, 11))
    ang = np.sort(rng.uniform(0, 2 * np.pi, k))
    rad = r * rng.uniform(0.62, 1.0, k)
    return np.stack([np.cos(ang) * rad, np.sin(ang) * rad], 1).astype(np.float32)


def draw_rock(img, shape, x, y, rot, rim=(235, 120, 40), body=(58, 52, 48)):
    c, s = math.cos(rot), math.sin(rot)
    p = shape @ np.array([[c, s], [-s, c]], np.float32) + (x, y)
    q = np.round(p * 4).astype(np.int32)
    cv2.fillPoly(img, [q], rim, cv2.LINE_AA, shift=2)                  # lit from the glow below
    q2 = np.round((p + (0, -max(2.0, np.ptp(shape[:, 1]) * 0.06))) * 4).astype(np.int32)
    cv2.fillPoly(img, [q2], body, cv2.LINE_AA, shift=2)
    return p


def spark(f, x, y, k, seed, size=90):
    """Radial spark burst at (x, y); k: 0..1 age."""
    if k < 0 or k > 1:
        return
    rng = np.random.default_rng(seed)
    lay = np.zeros((H, W), np.float32)
    for _ in range(22):
        a = rng.uniform(0, 2 * np.pi)
        r0, r1 = size * 0.2 * k, size * (0.4 + 0.8 * rng.random()) * ease_out(k * 1.6)
        cv2.line(lay, (int(x + r0 * math.cos(a)), int(y + r0 * math.sin(a))),
                 (int(x + r1 * math.cos(a)), int(y + r1 * math.sin(a))), 1.0, 2, cv2.LINE_AA)
    cv2.circle(lay, (int(x), int(y)), max(3, int(size * 0.07)), 1.0, -1, cv2.LINE_AA)
    g = cv2.GaussianBlur(lay, (0, 0), 7)
    a = (1 - k) ** 1.5
    f += (lay[..., None] * np.array([1.0, 0.95, 0.8]) + g[..., None] * np.array([1.0, 0.65, 0.25]) * 2.0) * a


def red_label(text):
    return np.asarray(R.RealShot._label(text))


def credit_img(text):
    return np.asarray(R.render_text_line([(text, (225, 225, 225))], R.FONT_SUB, 28, 4, shadow=False))


# ----------------------------------------------------------------------------- shot
class VolcanoShot:
    def __init__(self, shot):
        self.phase = shot.get("phase", "photo")
        self.ev = shot.get("event_t", {})
        self.dur = shot.get("end", 3.0) - shot.get("start", 0.0)
        self.shot = shot
        getattr(self, "_init_" + self.phase)()

    def frame(self, t):
        return getattr(self, "_" + self.phase)(t)

    # --- the real photo --------------------------------------------------------------------------
    PY, PH = 330, 1000      # photo top and height on screen
    BOLTS = (540, 600)      # between the photo's two bolts, on screen
    LEFT_BOLT = (345, 600)

    def _init_photo(self):
        im = np.asarray(Image.open(PHOTO).convert("RGB"))
        s = self.PH / im.shape[0]
        big = cv2.resize(im, (int(im.shape[1] * s), self.PH), interpolation=cv2.INTER_LANCZOS4)
        blur = cv2.GaussianBlur(big, (0, 0), 1.4)
        big = cv2.addWeighted(big, 1.35, blur, -0.35, 0)
        x0 = int(430 * s - W / 2)                    # centre between the two bolts
        crop = big[:, x0:x0 + W].astype(np.float32) / 255
        yy = np.arange(self.PH, dtype=np.float32)[:, None]
        a = np.clip((self.PH - yy) / 240, 0, 1) * np.clip(yy / 60, 0, 1)
        canvas = np.zeros((H, W, 3), np.float32)
        canvas[self.PY:self.PY + self.PH] = crop * a[..., None]
        self.base = canvas
        lum = canvas.mean(-1)
        blue = canvas[..., 2] - canvas[..., 0]
        # the photo's own lightning: bright, whitish-blue pixels -> they flash brighter on a strike
        self.boltmask = cv2.GaussianBlur((np.clip((lum - 0.55) / 0.25, 0, 1) * np.clip(blue * 4 + 0.6, 0, 1)),
                                         (0, 0), 3)[..., None]
        self.label = red_label("실제 사진")
        self.credit = credit_img("1982년 인도네시아 갈룽궁 화산 · R. Hadian / USGS")
        lab = self.shot.get("label")
        self.pill = pill_img(lab, 70) if lab else None
        sub = self.shot.get("sub")
        self.sub = text_img(sub, 44, WHITE, F_XB, stroke=5) if sub else None
        self.view = self.shot.get("view", "hook")

    def _photo(self, t):
        ev, d = self.ev, max(self.dur, 0.4)
        fl = max(flicker(t, 0.0 if self.view == "hook" else None), flicker(t, ev.get("flash")),
                 0.6 * flicker(t, ev.get("boom")))
        f = self.base * (1 + 0.25 * fl) + self.boltmask * 0.9 * fl + 0.04 * fl
        img = grain(to_u8(f), t, 5)
        bx, by = self.BOLTS
        if self.view == "hook":    # slam: starts close and snaps back, then a slow push
            z, fx, fy = kf(t, [(0.0, (1.18, bx, by)), (0.3, (1.0, bx, 760)), (d, (1.06, bx, 700))])
        elif self.view == "dirty":  # close on the left bolt
            lx, ly = self.LEFT_BOLT
            z, fx, fy = kf(t, [(0.0, (1.35, lx, ly)), (d, (1.65, lx, ly))])
        else:                       # end: drift back to the hook's opening framing so the loop joins
            z, fx, fy = kf(t, [(0.0, (1.0, bx, 760)), (d, (1.18, bx, by))])
        img = zoom_frame(img, z + punch(t, ev.get("flash", 1e9), 0.05), fx, fy)
        over(img, self.label, 30, 435, anchor="l")
        over(img, self.credit, W - 24 - self.credit.shape[1] / 2, R.SAFE_BOTTOM - 34)
        tl = ev.get("label")
        if self.pill is not None and tl is not None and t >= tl:
            over(img, self.pill, 540, 1110, scale=back_out((t - tl) / 0.3))
            if self.sub is not None:
                over(img, self.sub, 540, 1205, alpha=ease_out((t - tl - 0.15) / 0.25))
        return img

    # --- magnified ash -----------------------------------------------------------------------------
    def _init_particles(self):
        rng = np.random.default_rng(3)
        self.grains = []
        for i in range(56):
            r = float(rng.uniform(10, 40))
            self.grains.append(dict(shape=rock_shape(rng, r), x=float(rng.uniform(0, W)), y=float(rng.uniform(0, 1900)),
                                    v=float(rng.uniform(260, 520)) * (30 / r) ** 0.35,
                                    w=float(rng.uniform(-3, 3)), ph=float(rng.uniform(0, 6.28)), r=r))
        self.ember_seeds = rng.uniform(0, 1, (90, 4))
        self.hero = [rock_shape(np.random.default_rng(8), 92), rock_shape(np.random.default_rng(9), 80)]
        self.p_grain = pill_img("화산재 알갱이", 52, fg=WHITE, bg=(70, 70, 80))
        self.p_hit = pill_img("쾅! 부딪힘", 64)
        self.t_mag = text_img("※ 확대한 모습", 36, (225, 225, 230), F_XB, stroke=4)

    def _grains(self, img, t, signs=None, targets=None, tk=0.0):
        """Background grains rising fast; with signs, they gather into their charge groups."""
        for i, g in enumerate(self.grains):
            y = (g["y"] - g["v"] * t) % 1900 + 10
            x = (g["x"] + 40 * math.sin(t * 1.3 + g["ph"])) % W
            if targets is not None:
                tx, ty = targets[i]
                x, y = x + (tx - x) * tk, y + (ty - y) * tk
            draw_rock(img, g["shape"], x, y, g["ph"] + g["w"] * t)
            if signs is not None and tk > 0.05:
                s = signs[i]
                col = PLUS if s > 0 else MINUS
                rr = int(max(12, g["r"] * 0.6) * min(1.0, tk * 2))
                cv2.circle(img, (int(x), int(y)), rr, col, -1, cv2.LINE_AA)
                L = int(rr * 0.55)
                cv2.line(img, (int(x - L), int(y)), (int(x + L), int(y)), WHITE, 4, cv2.LINE_AA)
                if s > 0:
                    cv2.line(img, (int(x), int(y - L)), (int(x), int(y + L)), WHITE, 4, cv2.LINE_AA)

    def _particles(self, t):
        f = ash_bg(t)
        th = self.ev.get("hit", 2.2)
        for j, tt in enumerate(np.arange(0.1, self.dur, 0.3)):     # small collisions all over the cloud
            rng = np.random.default_rng(40 + j)
            spark(f, rng.uniform(120, 960), rng.uniform(420, 1300), (t - tt) / 0.3, 70 + j, size=55)
        embers(f, t, self.ember_seeds)
        # the two big grains fly in from both sides and smash together on "hit"
        cx, cy = 540, 860
        k = ease_in_out(t / max(th, 0.1))
        if t < th:
            pA = (cx - 115 - 420 * (1 - k), cy + 260 * (1 - k))
            pB = (cx + 105 + 420 * (1 - k), cy + 300 * (1 - k))
        else:
            b = ease_out((t - th) / 0.6)
            pA = (cx - 115 - 190 * b, cy - 80 * b)
            pB = (cx + 105 + 200 * b, cy + 60 * b)
        img = to_u8(f)
        self._grains(img, t)
        draw_rock(img, self.hero[0], *pA, 0.3 + 0.8 * t, body=(70, 63, 58))
        draw_rock(img, self.hero[1], *pB, 1.2 - 0.9 * t, body=(70, 63, 58))
        f = img.astype(np.float32) / 255
        spark(f, cx, cy, (t - th) / 0.5, 7, size=260)          # the big spark, in front of the grains
        if t >= th:
            f += 0.3 * math.exp(-(t - th) / 0.07)
        img = to_u8(f)
        z, fx, fy = kf(t, [(0.0, (1.12, 540, 860)), (max(th - 0.1, 0.2), (1.0, 540, 860)),
                           (max(self.dur, th + 0.2), (1.08, 540, 860))])
        z += punch(t, th, 0.1)
        img = zoom_frame(img, z, fx, fy)
        over(img, self.t_mag, 30, 440, anchor="l")
        ta = 0.4
        if ta <= t < th + 0.1:
            ax, ay = zpos(pA[0], pA[1], z, fx, fy)
            kk = back_out((t - ta) / 0.3) * (1 - ease_out((t - th) / 0.1))
            cv2.line(img, (int(ax + 30), int(ay - 80)), (int(ax + 70), int(ay - 150)), WHITE, 3, cv2.LINE_AA)
            over(img, self.p_grain, ax + 130, ay - 185, scale=kk)
        if t >= th:
            hx, hy = zpos(cx, cy + 250, z, fx, fy)
            over(img, self.p_hit, hx, hy, scale=back_out((t - th) / 0.3))
        return img

    # --- charge separation + bolt -------------------------------------------------------------------
    PC, MC = (330, 700), (760, 1060)     # where the + and - grains gather

    def _init_charge(self):
        self._init_particles()
        rng = np.random.default_rng(12)
        n = len(self.grains)
        self.signs = np.array([1 if i % 2 == 0 else -1 for i in range(n)])
        self.targets = []
        for s in self.signs:      # + gather upper left, - lower right (a sketch, not a real charge layout)
            c = self.PC if s > 0 else self.MC
            self.targets.append((c[0] + rng.normal(0, 115), c[1] + rng.normal(0, 95)))
        self.bolt = make_bolt((self.PC[0] + 30, self.PC[1] + 40), (self.MC[0] - 30, self.MC[1] - 30), seed=21, branches=4)
        self.p_charge = pill_img("정전기 쌓임", 62)
        self.t_plus = text_img("+ 전기", 54, PLUS)
        self.t_minus = text_img("- 전기", 54, MINUS)

    def _charge(self, t):
        tc, tf = self.ev.get("charge", 0.3), self.ev.get("flash", 1.7)
        k = ease_in_out((t - tc + 0.25) / 0.9)
        f = ash_bg(t, glow=0.8)
        hk = k * (1 - ease_out((t - tf) / 0.3)) if t >= tf else k    # halos collapse after the strike
        yy, xx = np.mgrid[0:H:4, 0:W:4].astype(np.float32)
        h1 = np.exp(-(((xx - self.PC[0]) / 260) ** 2 + ((yy - self.PC[1]) / 220) ** 2))
        h2 = np.exp(-(((xx - self.MC[0]) / 260) ** 2 + ((yy - self.MC[1]) / 220) ** 2))
        halo = h1[..., None] * np.array([0.6, 0.14, 0.08]) + h2[..., None] * np.array([0.08, 0.22, 0.65])
        f += cv2.resize(halo.astype(np.float32), (W, H)) * 0.55 * hk
        embers(f, t, self.ember_seeds[:40])
        img = to_u8(f)
        self._grains(img, t * 0.5 + 1.0, signs=self.signs, targets=self.targets, tk=k * 0.88)
        f = img.astype(np.float32) / 255
        if t >= tf:
            draw_bolt(f, self.bolt, max(flicker(t, tf), 0.3 * (1 - ease_out((t - tf) / 0.8))), width=7)
            f += 0.6 * math.exp(-(t - tf) / 0.08)                 # white flash of the strike
        img = to_u8(f)
        z, fx, fy = kf(t, [(0.0, (1.0, 540, 880)), (max(tf - 0.05, 0.1), (1.1, 540, 880)),
                           (max(self.dur, tf + 0.3), (1.0, 540, 880))])
        z += punch(t, tf, 0.1)
        img = zoom_frame(img, z, fx, fy)
        if k > 0.05:
            over(img, self.t_plus, *zpos(self.PC[0], self.PC[1] - 185, z, fx, fy), alpha=k)
            over(img, self.t_minus, *zpos(self.MC[0] + 150, self.MC[1] - 175, z, fx, fy), alpha=k)
        if t >= tc:
            over(img, self.p_charge, *zpos(560, 880, z, fx, fy), scale=back_out((t - tc) / 0.3),
                 alpha=1 - ease_out((t - tf) / 0.2))
        return img

    # --- ash column, freezing line, ice -------------------------------------------------------------
    VENT = (540, 1150)
    FREEZE_Y = 640

    def _init_ice(self):
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        sky = np.array([0.02, 0.03, 0.07], np.float32) * (1 - y) + np.array([0.12, 0.06, 0.07], np.float32) * y
        self.sky = np.broadcast_to(sky, (H, W, 3)).copy()
        rng = np.random.default_rng(4)
        for _ in range(140):
            x, yy = int(rng.uniform(0, W)), int(rng.uniform(0, 900))
            c = float(rng.uniform(0.25, 0.7))
            cv2.circle(self.sky, (x, yy), 1, (c, c, c), -1, cv2.LINE_AA)
        n = 160         # billow sprite: soft disc, lit from the upper left
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        d = np.hypot(xx - n / 2, yy - n / 2) / (n / 2)
        self.b_a = np.clip((1 - d) * 3, 0, 1) ** 1.2
        self.b_shade = np.clip(1.15 - 0.55 * ((xx - n * 0.35) ** 2 + (yy - n * 0.3) ** 2) ** 0.5 / n * 2, 0.35, 1.15)
        rng = np.random.default_rng(6)
        self.billows = [dict(u=float(rng.uniform(0, 1)), off=float(rng.uniform(-1, 1)), s=float(rng.uniform(0.7, 1.2)),
                             ph=float(rng.uniform(0, 6.28))) for _ in range(80)]
        self.p_freeze = pill_img("0°C · 얼음이 생기는 높이", 40, fg=WHITE, bg=(60, 120, 200))
        self.p_ice = pill_img("얼음 알갱이", 52, fg=DARK, bg=(200, 235, 255))
        self.p_strong = pill_img("번개 훨씬 강해짐", 62)
        self.small = [make_bolt((520 + 40 * i, 1080 - 30 * i), (480 + 90 * i, 960 - 40 * i), seed=50 + i, branches=1,
                                rough=0.3) for i in range(3)]
        self.big = [make_bolt((420, 470), (650, 760), seed=61, branches=4),
                    make_bolt((700, 420), (560, 700), seed=62, branches=3),
                    make_bolt((450, 560), (780, 610), seed=63, branches=2)]
        rng = np.random.default_rng(9)
        self.ice_pts = [(float(rng.uniform(-1, 1)), float(rng.uniform(0, 1)), float(rng.uniform(0, 6.28))) for _ in range(60)]

    def _column(self, f, t, top_y):
        vx, vy = self.VENT
        Hc = vy - top_y
        lay = np.zeros((H, W), np.float32)
        col = np.zeros((H, W), np.float32)
        for b in self.billows:
            u = (b["u"] + t * 0.18) % 1.0                    # rises along the column
            y = vy - u * Hc
            if y < top_y - 20:
                continue
            width = 70 + 300 * u ** 0.8
            x = vx + b["off"] * width * 0.55 + 18 * math.sin(t * 1.5 + b["ph"])
            r = int((55 + 140 * u) * b["s"])
            if r < 6:
                continue
            a = cv2.resize(self.b_a, (2 * r, 2 * r))
            sh = cv2.resize(self.b_shade, (2 * r, 2 * r)).astype(np.float32)
            x0, y0 = int(x - r), int(y - r)
            xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + 2 * r), min(H, y0 + 2 * r)
            if xa >= xb or ya >= yb:
                continue
            aa = a[ya - y0:yb - y0, xa - x0:xb - x0]
            ss = sh[ya - y0:yb - y0, xa - x0:xb - x0]
            lay[ya:yb, xa:xb] = lay[ya:yb, xa:xb] * (1 - aa) + aa
            col[ya:yb, xa:xb] = col[ya:yb, xa:xb] * (1 - aa) + ss * aa
        tex = ash_texture()
        off = int(t * 60) % 1300
        col *= 0.6 + 0.8 * tex[1300 - off:1300 - off + H]     # cauliflower texture
        base = np.array([0.33, 0.30, 0.28], np.float32)
        glow = np.exp(-np.maximum(vy - np.arange(H, dtype=np.float32), 0) / 260)[:, None, None] * np.array([0.6, 0.24, 0.05])
        c = col[..., None] * base + glow * lay[..., None]
        f[:] = f * (1 - lay[..., None]) + c * lay[..., None]

    def _ice(self, t):
        ti, ts = self.ev.get("ice", 1.2), self.ev.get("strong", 2.4)
        f = self.sky.copy()
        top = self.VENT[1] - 760 * ease_out(t / 1.1) - 40
        self._column(f, t, top)
        vx, vy = self.VENT
        cone = np.array([(vx - 520, 1330), (vx - 70, vy), (vx + 70, vy), (vx + 520, 1330), (vx + 600, H), (vx - 600, H)], np.int32)
        img = to_u8(f)
        cv2.fillPoly(img, [cone], (24, 19, 19), cv2.LINE_AA)
        cv2.ellipse(img, (vx, vy + 4), (72, 14), 0, 0, 360, (255, 140, 40), -1, cv2.LINE_AA)
        f = img.astype(np.float32) / 255
        for i, sb in enumerate(self.small):                      # small bolts near the vent (grains colliding)
            draw_bolt(f, sb, flicker(t, 0.2 + 0.5 * i) * 0.7, width=3)
        if t >= ti:                                              # ice crystals above the freezing line
            kk = ease_out((t - ti) / 0.4)
            for ox, oy, ph in self.ice_pts:
                y = self.FREEZE_Y - 20 - oy * (self.FREEZE_Y - top - 40)
                x = vx + ox * (120 + 200 * (vy - y) / 760) + 10 * math.sin(t * 3 + ph)
                a = kk * (0.6 + 0.4 * math.sin(t * 9 + ph))
                cv2.circle(f, (int(x), int(y)), 4, (0.85 * a + 0.1, 0.95 * a + 0.05, a), -1, cv2.LINE_AA)
        for i, bb in enumerate(self.big):                        # big bolts up in the icy top
            if t >= ts + 0.16 * i:
                draw_bolt(f, bb, max(flicker(t, ts + 0.16 * i), 0.25 * (1 - ease_out((t - ts) / 0.9))) * 1.2, width=7)
        if t >= ts:
            f += 0.4 * math.exp(-(t - ts) / 0.08)
        img = to_u8(f)
        z, fx, fy = kf(t, [(0.0, (1.0, 540, 900)), (max(ti - 0.1, 0.1), (1.0, 540, 900)), (ti + 0.4, (1.15, 540, 700)),
                           (max(self.dur, ti + 0.5), (1.15, 540, 700))])
        z += punch(t, ts, 0.08)
        img = zoom_frame(img, z, fx, fy)
        kf_ = ease_out((t - 0.3) / 0.3)
        if kf_ > 0:
            _, ly = zpos(0, self.FREEZE_Y, z, fx, fy)
            x = 0
            while x < W * kf_:
                cv2.line(img, (x, int(ly)), (min(W, x + 26), int(ly)), (120, 190, 255), 4, cv2.LINE_AA)
                x += 44
            over(img, self.p_freeze, W - 24 - self.p_freeze.shape[1] / 2, ly + 46, alpha=kf_)
        if t >= ti:
            over(img, self.p_ice, *zpos(250, self.FREEZE_Y - 120, z, fx, fy), scale=back_out((t - ti) / 0.3))
        if t >= ts:
            over(img, self.p_strong, *zpos(540, 860, z, fx, fy), scale=back_out((t - ts - 0.12) / 0.3))
        return img

    # --- Hunga Tonga satellite sequence ---------------------------------------------------------------
    def _init_record(self):
        frames = []
        for i in range(9):
            im = np.asarray(Image.open(TONGA / f"frame{i}.jpg").convert("RGB"))
            crop = im[:, 400:1120]                               # 720 x 1280 around the plume, no logo
            big = cv2.resize(crop, (W, H), interpolation=cv2.INTER_LANCZOS4)
            frames.append(big.astype(np.float32) / 255)
        self.frames = frames
        y = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        self.shade = 0.9 - 0.45 * np.clip((y - 0.66) / 0.2, 0, 1) - 0.35 * np.clip((0.22 - y) / 0.22, 0, 1)
        self.label = red_label("실제 위성 영상")
        self.credit = credit_img("2022.1.15 통가 훙가 화산 · NOAA GOES-17 / NASA")
        self.p_place = pill_img("2022년 통가 화산 폭발", 56, fg=WHITE, bg=(200, 60, 40))
        self.t_per = text_img("분당 번개", 50, WHITE)

    def _record(self, t):
        tc, tn = self.ev.get("count", 1.9), self.ev.get("num", 2.2)
        p = clamp01(t / 3.0) * 8
        i0 = int(p); i1 = min(8, i0 + 1); a = p - i0
        f = (self.frames[i0] * (1 - a) + self.frames[i1] * a) * self.shade
        img = to_u8(f)
        z, fx, fy = kf(t, [(0.0, (1.0, 540, 900)), (max(self.dur, 0.5), (1.1, 560, 920))])
        img = zoom_frame(img, z + punch(t, tn + 0.4, 0.04), fx, fy)
        over(img, self.label, 30, 435, anchor="l")
        over(img, self.p_place, 540, 560, scale=back_out(t / 0.3))
        over(img, self.credit, W - 24 - self.credit.shape[1] / 2, R.SAFE_BOTTOM - 34)
        if t >= tc:
            ka = ease_out((t - tc) / 0.2)
            kc = ease_out((t - tc) / max(tn + 0.4 - tc, 0.2))
            lay = img.copy()       # dark panel so the number reads over the bright clouds
            cv2.rectangle(lay, (170, 990), (910, 1290), (12, 12, 16), -1, cv2.LINE_AA)
            cv2.addWeighted(lay, 0.65 * ka, img, 1 - 0.65 * ka, 0, img)
            over(img, self.t_per, 540, 1048, alpha=ka)
            num = text_img(f"{int(round(2615 * kc)):,}번", 150, YELLOW)
            bump = 0.12 * (1 - ease_out((t - tn - 0.4) / 0.25)) if t >= tn + 0.4 else 0.0
            over(img, num, 540, 1180, scale=1.0 + bump, alpha=ka)
        return img

    # --- record bars ------------------------------------------------------------------------------------
    def _init_compare(self):
        self.t_head = text_img("분당 번개 횟수", 56, WHITE)
        self.t_l1, self.t_l2 = text_img("1999년", 44, (200, 205, 215)), text_img("미국 뇌우", 44, (200, 205, 215))
        self.t_r1, self.t_r2 = text_img("2022년", 44, YELLOW), text_img("통가 화산", 44, YELLOW)
        self.t_v1, self.t_v2 = text_img("993", 72, WHITE), text_img("2,615", 84, YELLOW)
        self.p_win = pill_img("역대 1위", 54)
        self.crown = crown_img(110)
        self.t_x = pill_img("약 2.6배", 50, fg=YELLOW, bg=DARK)

    def _compare(self, t):
        tw = self.ev.get("win", 0.7)
        f = ash_bg(t, glow=0.5) * 0.45
        img = to_u8(f)
        base, hmax = 1150, 500
        kl, kr = ease_out(t / 0.35), ease_out((t - 0.1) / max(tw - 0.1, 0.2))
        hl, hr = hmax * 993 / 2615 * kl, hmax * kr
        cv2.rectangle(img, (230, int(base - hl)), (450, base), (150, 165, 190), -1, cv2.LINE_AA)
        lay = img.copy()
        cv2.rectangle(lay, (610, int(base - hr) - 10), (850, base), (255, 200, 60), -1, cv2.LINE_AA)
        lay = cv2.GaussianBlur(lay, (0, 0), 14)
        img = np.maximum(img, (lay.astype(np.float32) * 0.6).astype(np.uint8))
        cv2.rectangle(img, (630, int(base - hr)), (830, base), (255, 210, 60), -1, cv2.LINE_AA)
        cv2.line(img, (150, base), (930, base), (200, 200, 210), 3, cv2.LINE_AA)
        z, fx, fy = kf(t, [(0.0, (1.0, 540, 960)), (max(self.dur, 0.5), (1.04, 540, 960))])
        z += punch(t, tw, 0.05)
        img = zoom_frame(img, z, fx, fy)
        P = lambda x, y: zpos(x, y, z, fx, fy)
        over(img, self.t_head, *P(440, 440))
        over(img, self.t_l1, *P(340, base + 38)); over(img, self.t_l2, *P(340, base + 86))
        over(img, self.t_r1, *P(730, base + 38)); over(img, self.t_r2, *P(730, base + 86))
        if kl > 0.05:
            over(img, self.t_v1, *P(340, base - hl - 50), alpha=kl)
        if kr > 0.05:
            over(img, self.t_v2, *P(730, base - hr - 56), alpha=kr)
        if t >= tw:
            kw = back_out((t - tw) / 0.3)
            over(img, self.crown, *P(730, base - hmax - 148), scale=kw)
            over(img, self.p_win, *P(930, base - hmax - 140), scale=kw)
            over(img, self.t_x, *P(730, base - hmax + 110), scale=back_out((t - tw - 0.25) / 0.3))
        return img
