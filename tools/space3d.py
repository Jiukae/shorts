"""Photo-real 3D space scenes, for shots with "type": "space" in scenes.json (#04 perihelion).

Earth is a real sphere: every pixel of the disc is traced back to a latitude / longitude and the NASA
Blue Marble map (day) and Black Marble city-lights map (night) are sampled there. The Sun lights it
(diffuse light, soft terminator with a warm twilight band, ocean glint, blue atmosphere at the limb and
a halo around it; city lights on the night side). The axis tilt and the spin are real 3D rotations, so
the continents slide around the globe and the polar regions fall into darkness in January.
The Sun has limb darkening, granulation and a corona; the background is a starfield with a faint
Milky Way. Orbit scenes use a perspective camera above the orbital plane.

Phases (shot["phase"])
  hook     - huge Sun on the left, Earth in January light on the right: "가장 가까움!", Korea in mid-winter
  distance - the real orbit in perspective (nearly a circle); events near, far (Earth travels from January
             to July), gap ("거리 차이는 고작 3%")
  tilt     - close-up Earth spinning; event tilt: the axis leans 23.4 degrees
  beams    - side view in January: two equal beams, one straight (south), one at a slant (Korea);
             events slant, spread, short (day / night split along Korea's latitude)
  months   - orbit with the axis fixed in space: January leans away from the Sun, July toward it;
             events jan, jul
  date     - the hook picture again, spinning back to the first frame so the video loops;
             event date: "1월 3일 · 가장 가까운 날"
"""
import math

import cv2
import numpy as np

from diagrams import (W, H, ROOT, YELLOW, WHITE, DARK, F_XB, ORANGE, ICE, clamp01, ease_out, ease_in_out,
                      back_out, text_img, pill_img, over, arrow, dashed_polyline, zoom_frame, snowflake)

DAY_TEX = ROOT / "assets/real/earth_bluemarble_nasa_pd.jpg"
NIGHT_TEX = ROOT / "assets/real/earth_citylights2012_nasa_pd.jpg"
TILT = 23.4
KOREA = (37.5, 127.0)    # lat, lon (Seoul)
PALE = (170, 215, 255)


# ----------------------------------------------------------------------------- math helpers
def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], np.float32)


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], np.float32)


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], np.float32)


def unit(v):
    v = np.asarray(v, np.float32)
    return v / np.linalg.norm(v)


def smoothstep(a, b, x):
    k = np.clip((x - a) / (b - a), 0, 1)
    return k * k * (3 - 2 * k)


def kf(t, keys):
    """Camera keyframes [(time, (zoom, fx, fy)), ...], eased in and out between keys."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            k = ease_in_out((t - t0) / max(t1 - t0, 1e-6))
            return tuple(a + (b - a) * k for a, b in zip(v0, v1))
    return keys[-1][1]


def punch(t, te, amp=0.06, dur=0.35):
    """Quick zoom bump on an event (snaps in, eases back)."""
    if t < te:
        return 0.0
    k = t - te
    return amp * min(1.0, k / 0.05) * (1 - ease_out(k / dur))


def body_vec(lat, lon):
    la, lo = math.radians(lat), math.radians(lon)
    return np.array([math.cos(la) * math.sin(lo), math.sin(la), math.cos(la) * math.cos(lo)], np.float32)


def spin(lon_face):
    """Rotation about the pole that turns longitude `lon_face` (degrees) toward the viewer."""
    return rot_y(-math.radians(lon_face))


# ----------------------------------------------------------------------------- textures
_TEX = None


def textures():
    """Mip levels of (day RGBA with an ocean mask in A, night RGB), widths 3840 / 1920 / 960 / 480."""
    global _TEX
    if _TEX is None:
        day = cv2.cvtColor(cv2.imread(str(DAY_TEX)), cv2.COLOR_BGR2RGB)
        night = cv2.cvtColor(cv2.imread(str(NIGHT_TEX)), cv2.COLOR_BGR2RGB)
        night = cv2.resize(night, (day.shape[1], day.shape[0]), interpolation=cv2.INTER_AREA)
        f = day.astype(np.float32)
        ocean = np.clip((f[..., 2] - f[..., 0] - 25) / 40, 0, 1) * np.clip((150 - f.mean(-1)) / 60, 0, 1)
        day4 = np.dstack([day, (ocean * 255).astype(np.uint8)])
        _TEX = []
        for w in (3840, 1920, 960, 480):
            if w == day.shape[1]:
                _TEX.append((day4, night))
            else:
                sz = (w, w // 2)
                _TEX.append((cv2.resize(day4, sz, interpolation=cv2.INTER_AREA),
                             cv2.resize(night, sz, interpolation=cv2.INTER_AREA)))
    return _TEX


# ----------------------------------------------------------------------------- Earth
class Globe:
    """Earth sprite of radius R. render(M, S) -> (premultiplied float RGB, alpha), both (n, n).
    M maps body coordinates (y = north pole, lon 0 on +z, 90E on +x) to view coordinates
    (x right, y up, z toward the camera); S is the unit vector toward the Sun in view coordinates."""

    def __init__(self, R, atmo=0.11):
        self.R = R
        pad = int(math.ceil(R * atmo)) + 3
        self.n = n = 2 * (R + pad)
        c = R + pad
        yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
        u, v = (xx + 0.5 - c) / R, (c - yy - 0.5) / R
        r = np.sqrt(u * u + v * v)
        self.alpha = np.clip((1 - r) * R + 0.5, 0, 1).astype(np.float32)
        k = np.maximum(r, 1.0)
        z = np.sqrt(np.clip(1 - u * u - v * v, 0, 1))
        self.P = np.stack([u / k, v / k, z], -1).astype(np.float32)
        e = np.maximum(r - 1, 0)
        self.halo = ((0.9 * np.exp(-e / 0.02) + 0.32 * np.exp(-e / 0.065)) *
                     np.clip((1 + atmo - r) / (atmo * 0.45), 0, 1) * (r >= 0.98)).astype(np.float32)
        rr = np.maximum(r, 1e-6)
        self.rim = np.stack([u / rr, v / rr], -1).astype(np.float32)
        levels = textures()
        need = 2 * math.pi * R
        self.day, self.night = next((d, nt) for d, nt in reversed(levels) if d.shape[1] >= need) \
            if levels[0][0].shape[1] >= need else levels[0]

    def render(self, M, S, lights=1.0):
        P = self.P
        B = P @ M                                     # view -> body (M is orthonormal)
        lat = np.arcsin(np.clip(B[..., 1], -1, 1))
        lon = np.arctan2(B[..., 0], B[..., 2])
        Ht, Wt = self.day.shape[:2]
        mx = ((lon / (2 * math.pi) + 0.5) * Wt - 0.5).astype(np.float32)
        my = np.clip((0.5 - lat / math.pi) * Ht - 0.5, 0, Ht - 1.001).astype(np.float32)
        day = cv2.remap(self.day, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32) / 255
        nig = cv2.remap(self.night, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP).astype(np.float32) / 255
        S = unit(S)
        ndl = P @ S
        dayk = smoothstep(-0.10, 0.12, ndl)
        light = 0.015 + 1.12 * np.clip(ndl, 0, 1) ** 0.85
        col = day[..., :3] * (light * dayk)[..., None]
        nightk = 1 - smoothstep(-0.22, 0.03, ndl)
        col += nig * (0.9 * lights * nightk)[..., None]
        tw = np.exp(-(ndl / 0.075) ** 2) * dayk                         # warm twilight band
        col += tw[..., None] * np.array([0.16, 0.06, 0.015], np.float32)
        Hh = unit(S + np.array([0, 0, 1], np.float32))                  # ocean glint
        spec = np.clip(P @ Hh, 0, 1) ** 70 * day[..., 3] * dayk
        col += spec[..., None] * np.array([0.6, 0.55, 0.45], np.float32)
        fres = (1 - P[..., 2]) ** 2.2                                   # atmosphere at the limb
        sunny = smoothstep(-0.25, 0.35, ndl)
        col = col * (1 - 0.4 * fres * sunny)[..., None] + \
            (fres * sunny)[..., None] * np.array([0.30, 0.52, 1.0], np.float32) * 0.7
        a = self.alpha
        rgb = col * a[..., None]
        side = np.clip(0.2 + 0.95 * (self.rim @ S[:2]) + 0.25 * max(-S[2], 0), 0.06, 1.25)
        rgb += (self.halo * side * (1 - a))[..., None] * np.array([0.32, 0.56, 1.0], np.float32) * 0.85
        return rgb, a

    def screen(self, M, lat, lon, cx, cy):
        """Screen position of a place and whether it faces the camera."""
        p = M @ body_vec(lat, lon)
        return cx + self.R * p[0], cy - self.R * p[1], p[2] > 0.05


_GLOBES = {}


def globe(R):
    R = int(round(R))
    if R not in _GLOBES:
        _GLOBES[R] = Globe(R)
    return _GLOBES[R]


def put(dst, rgb, a, cx, cy, alpha=1.0):
    """Composite a premultiplied sprite centred at (cx, cy) onto a float frame."""
    n = rgb.shape[0]
    x, y = int(round(cx - n / 2)), int(round(cy - n / 2))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + n), min(H, y + n)
    if x0 >= x1 or y0 >= y1:
        return
    s = rgb[y0 - y:y1 - y, x0 - x:x1 - x] * alpha
    sa = a[y0 - y:y1 - y, x0 - x:x1 - x, None] * alpha
    d = dst[y0:y1, x0:x1]
    dst[y0:y1, x0:x1] = d * (1 - sa) + s


# ----------------------------------------------------------------------------- Sun, stars
def add_sun(dst, sx, sy, R, seed=7):
    """Sun with limb darkening, granulation and a corona, drawn into a float frame (in place)."""
    ext = int(R * 4.2)
    x0, y0 = max(0, int(sx - ext)), max(0, int(sy - ext))
    x1, y1 = min(W, int(sx + ext)), min(H, int(sy + ext))
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    d = np.hypot(xx - sx, yy - sy) / R
    mu = np.sqrt(np.clip(1 - d * d, 0, 1))
    disc_a = np.clip((1 - d) * R + 0.5, 0, 1)[..., None]
    rng = np.random.default_rng(seed)
    g = cv2.GaussianBlur(rng.standard_normal(d.shape).astype(np.float32), (0, 0), max(1.0, R / 95))
    g /= g.std() + 1e-6
    inten = (0.36 + 0.64 * mu) * (1 + 0.04 * g * mu)
    tl = ((1 - mu) ** 0.75)[..., None]
    col = np.array([1.0, 0.97, 0.86], np.float32) * (1 - tl) + np.array([1.0, 0.58, 0.18], np.float32) * tl
    disc = col * inten[..., None] * 1.3
    e = np.maximum(d - 1, 0)
    cor = 0.9 * np.exp(-e / 0.04) + 0.45 * np.exp(-e / 0.2) + 0.2 * np.exp(-e / 0.75) + 0.05 * np.exp(-e / 2.2)
    tc = np.clip(e / 1.4, 0, 1)[..., None]
    ccol = np.array([1.0, 0.8, 0.5], np.float32) * (1 - tc) + np.array([1.0, 0.5, 0.2], np.float32) * tc
    region = dst[y0:y1, x0:x1]
    dst[y0:y1, x0:x1] = region * (1 - disc_a) + disc * disc_a + cor[..., None] * ccol * (1 - 0.7 * disc_a)


_STARS = None


def starfield():
    global _STARS
    if _STARS is None:
        rng = np.random.default_rng(21)
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        bg = np.empty((H, W, 3), np.float32)
        bg[:] = (0.008, 0.011, 0.022)
        ang = math.radians(30)
        dist = (xx - 540) * math.cos(ang) + (yy - 960) * math.sin(ang) - 120
        band = np.exp(-(dist / 240) ** 2)
        n1 = cv2.GaussianBlur(rng.standard_normal((H, W)).astype(np.float32), (0, 0), 45)
        n2 = cv2.GaussianBlur(rng.standard_normal((H, W)).astype(np.float32), (0, 0), 9)
        n1 /= n1.std(); n2 /= n2.std()
        mw = band * np.clip(0.5 + 0.35 * n1 + 0.18 * n2, 0, None) * 0.04
        bg += mw[..., None] * np.array([0.78, 0.8, 0.95], np.float32)
        N = 1200
        x, y = rng.integers(0, W, N), rng.integers(0, H, N)
        b = 0.06 + 0.94 * rng.random(N) ** 5
        tint = rng.random(N)
        cols = np.where(tint[:, None] < 0.25, [0.78, 0.86, 1.0],
                        np.where(tint[:, None] > 0.85, [1.0, 0.88, 0.72], [1.0, 1.0, 1.0]))
        pts = np.zeros((H, W, 3), np.float32)
        pts[y, x] = cols * b[:, None]
        core = cv2.GaussianBlur(pts, (0, 0), 0.65) * 2.6
        bright = np.where(b[:, None] > 0.45, cols * b[:, None], 0)
        pb = np.zeros((H, W, 3), np.float32)
        pb[y, x] = bright
        halo = cv2.GaussianBlur(pb, (0, 0), 2.4) * 9
        _STARS = bg + core + halo * 0.35
    return _STARS.copy()


def to_u8(f):
    return (np.clip(f, 0, 1) * 255).astype(np.uint8)


def glow_line(f, pts, color, thick=3, glow=10, alpha=1.0):
    """Antialiased line with a soft glow, added onto a float frame."""
    pts = np.asarray(pts, np.float32)
    if len(pts) < 2:
        return
    x0, y0 = np.maximum(pts.min(0) - glow * 3 - thick, 0).astype(int)
    x1, y1 = np.minimum(pts.max(0) + glow * 3 + thick, (W - 1, H - 1)).astype(int)
    if x0 >= x1 or y0 >= y1:
        return
    lay = np.zeros((y1 - y0 + 1, x1 - x0 + 1), np.float32)
    p = np.round((pts - (x0, y0)) * 4).astype(np.int32)
    cv2.polylines(lay, [p], False, 1.0, thick, cv2.LINE_AA, shift=2)
    g = cv2.GaussianBlur(lay, (0, 0), glow) * 1.6
    c = np.array(color, np.float32) / 255
    f[y0:y1 + 1, x0:x1 + 1] += ((lay + 0.5 * g) * alpha)[..., None] * c


def glow_dot(img, x, y, r=8):
    cv2.circle(img, (int(x), int(y)), r + 4, (255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(img, (int(x), int(y)), r, (235, 50, 50), -1, cv2.LINE_AA)


# ----------------------------------------------------------------------------- scenes
class SpaceShot:
    # perspective camera for the orbit scenes
    EL, D, F = math.radians(24), 1750.0, 1750.0
    OCX, OCY, A, E = 546, 790, 380, 0.0167    # OCX: Sun 6 px right of centre, so the orbit is centred

    def __init__(self, shot):
        self.phase = shot.get("phase", "hook")
        self.ev = shot.get("event_t", {})
        self.dur = shot.get("end", 5.0) - shot.get("start", 0.0)
        self.cam = rot_x(self.EL)
        getattr(self, "_init_" + {"date": "hook"}.get(self.phase, self.phase))()

    def frame(self, t):
        return getattr(self, "_" + self.phase)(t)

    # --- hook / date ---------------------------------------------------------------------------
    SUN_HOOK = (-70, 700, 340)
    EARTH_HOOK = (770, 705, 205)

    def _init_hook(self):
        f = starfield()
        add_sun(f, *self.SUN_HOOK)
        self.bg = f
        self.g = globe(self.EARTH_HOOK[2])
        self.p_near = pill_img("가장 가까움!", 56)
        self.p_winter = pill_img("한국은 한겨울", 50, fg=WHITE, bg=ICE)
        self.flake = snowflake(46)
        self.p_date = pill_img("1월 3일 · 가장 가까운 날", 56)

    def _near(self, lon_face, t, fly=1.0, k_winter=1.0, k_near=1.0, date_t=None):
        """fly: 0..1 Earth flying in from the upper right; k_winter / k_near: 0..1 pop of the labels."""
        f = self.bg.copy()
        ex0, ey0, R0 = self.EARTH_HOOK
        e = ease_out(fly)
        sc = 0.22 + 0.78 * e
        ex, ey = 1040 + (ex0 - 1040) * e, 380 + (ey0 - 380) * e
        M = rot_z(-math.radians(TILT)) @ rot_x(math.radians(8)) @ spin(lon_face)
        S = unit([-1.0, 0.02, 0.30])
        rgb, a = self.g.render(M, S)
        if sc < 0.999:
            n = max(8, int(rgb.shape[0] * sc))
            rgb = cv2.resize(rgb, (n, n), interpolation=cv2.INTER_AREA)
            a = cv2.resize(a, (n, n), interpolation=cv2.INTER_AREA)
        put(f, rgb, a, ex, ey)
        R = R0 * sc
        img = to_u8(f)
        if k_near > 0:   # arrows shoot out from the middle, then the pill slams in
            sun_edge = self.SUN_HOOK[0] + self.SUN_HOOK[2] + 24
            mid = (sun_edge + ex0 - R0) / 2
            kk = ease_out(k_near / 0.7)
            arrow(img, (mid, ey0), (mid + (sun_edge + 6 - mid) * kk, ey0), WHITE, 5, 24)
            arrow(img, (mid, ey0), (mid + (ex0 - R0 - 18 - mid) * kk, ey0), WHITE, 5, 24)
            over(img, self.p_near, mid + 10, ey0 - 92, scale=back_out(k_near))
        if k_winter > 0:
            p = M @ body_vec(*KOREA)
            kx, ky = ex + R * p[0], ey - R * p[1]
            px, py = ex0 - 10, ey0 - R0 - 70
            if p[2] > 0.05:
                cv2.line(img, (int(kx), int(ky)), (int(px), int(py + 30)), WHITE, 3, cv2.LINE_AA)
                glow_dot(img, kx, ky, 8)
            ks = back_out(k_winter)
            over(img, self.p_winter, px, py, scale=ks)
            over(img, self.flake, px - self.p_winter.shape[1] / 2 - 30, py, scale=ks)
        if date_t is not None and t >= date_t:
            k = t - date_t
            drop = 1 - ease_out(k / 0.25)
            over(img, self.p_date, 540, ey0 + R0 + 105 - 120 * drop, scale=back_out(k / 0.3))
            if k > 0.15:
                ph = (k - 0.15) % 0.9 / 0.9
                lay = img.copy()
                cv2.circle(lay, (ex0, ey0), int(R0 + 12 + 70 * ph), YELLOW, 6, cv2.LINE_AA)
                cv2.addWeighted(lay, 1 - ph, img, ph, 0, img)
        return img

    W_SPIN = 4.0     # degrees per second in the hook / date scenes
    LON0 = 152.0

    def _hook(self, t):
        # frame 0: Earth far away, camera close; 0-0.5 s Earth flies in right next to the Sun while the
        # camera pulls back; the Korea label pops on landing, "가장 가까움!" slams in on "가장"
        tw = max(self.ev.get("winter", 0.0), 0.42)
        tn = self.ev.get("near", 1.4)
        img = self._near(self.LON0 - self.W_SPIN * t, t, fly=t / 0.5, k_winter=(t - tw) / 0.3,
                         k_near=(t - tn) / 0.3)
        z, fx, fy = kf(t, [(0.0, (1.22, 760, 600)), (0.55, (1.0, 600, 760)), (max(self.dur, 0.6), (1.06, 640, 760))])
        return zoom_frame(img, z + punch(t, tn, 0.06), fx, fy)

    def _date(self, t):
        # push in on Earth, punch on "1월", then back out to the hook framing so the loop restarts cleanly;
        # the spin ends at the hook's starting angle
        td = self.ev.get("date", 1.0)
        img = self._near(self.LON0 + self.W_SPIN * (self.dur - t), t, date_t=td)
        z, fx, fy = kf(t, [(0.0, (1.0, 600, 760)), (td, (1.12, 760, 720)), (td + 0.6, (1.12, 760, 720)),
                           (max(self.dur, td + 0.7), (1.0, 600, 760))])
        return zoom_frame(img, z + punch(t, td, 0.07), fx, fy)

    # --- orbit helpers -------------------------------------------------------------------------
    def proj(self, P):
        pc = self.cam @ np.asarray(P, np.float32)
        s = self.F / (self.D - pc[2])
        return self.OCX + pc[0] * s, self.OCY - pc[1] * s, s

    def orbit_xyz(self, nu):
        """Earth position at true anomaly nu (0 = perihelion, on the left), Sun at the origin."""
        a, e = self.A, self.E
        r = a * (1 - e * e) / (1 + e * math.cos(nu))
        return np.array([-r * math.cos(nu), 0.0, r * math.sin(nu)], np.float32)

    def orbit_pts(self, nu0, nu1, n=240):
        return [self.proj(self.orbit_xyz(nu))[:2] for nu in np.linspace(nu0, nu1, n)]

    def earth_at(self, f, nu, Rw, lon_face, alpha=1.0, axis=False):
        """Draw Earth on the orbit; its axis keeps the same direction in space (leaning left)."""
        P = self.orbit_xyz(nu)
        x, y, s = self.proj(P)
        R = max(6, Rw * s)
        g = globe(R)
        M = self.cam @ rot_z(math.radians(TILT)) @ spin(lon_face)
        S = self.cam @ unit(-P)
        if axis:
            ax = (self.cam @ rot_z(math.radians(TILT)) @ np.array([0, 1, 0], np.float32))
            L = 1.45 * g.R
            p0 = (x - ax[0] * L, y + ax[1] * L)
            p1 = (x + ax[0] * L, y - ax[1] * L)
            glow_line(f, [p0, p1], (215, 225, 240), 3, 4, alpha * 0.9)
        rgb, a = g.render(M, S)
        put(f, rgb, a, x, y, alpha)
        if axis:
            pole = (x + ax[0] * g.R, y - ax[1] * g.R)
            glow_line(f, [pole, p1], (235, 240, 250), 3, 4, alpha)
        return x, y, g, M

    # --- distance ------------------------------------------------------------------------------
    def _init_distance(self):
        f = starfield()
        sx, sy, s = self.proj((0, 0, 0))
        add_sun(f, sx, sy, 50 * s)
        self.bg = f
        self.full_orbit = self.orbit_pts(0, 2 * math.pi, 360)
        self.p_jan = pill_img("1월", 56, fg=WHITE, bg=ICE)
        self.p_jul = pill_img("7월", 56, fg=DARK, bg=ORANGE)
        self.t_near = text_img("1억 4,710만 km", 42)
        self.t_far = text_img("1억 5,210만 km", 42)
        self.sun_r = 50
        self.p_gap = pill_img("거리 차이는 고작 3%", 62)
        self.t_note = text_img("※ 궤도 모양은 실제 비율 그대로 (거의 원!)", 34, (205, 215, 230), F_XB, stroke=3)

    def _distance(self, t):
        f = self.bg.copy()
        glow_line(f, self.full_orbit, (150, 190, 240), 2, 5, 0.85)
        tf, tg = self.ev.get("far", 0.3), self.ev.get("gap", 1.7)
        sun = self.proj((0, 0, 0))
        lon = 90 - 6 * t
        x, y, g, _ = self.earth_at(f, 0.0, 56, lon)            # January Earth, there from frame 0
        labels = [("jan", x, y, g.R, ease_out(t / 0.2))]
        if t >= tf:
            km = ease_in_out((t - tf) / 0.6)
            nu = math.pi * km
            if km < 1:   # a short fading trail behind the travelling Earth
                trail = self.orbit_pts(max(0.0, nu - 0.9), nu, 40)
                glow_line(f, trail, (200, 225, 255), 4, 8, 0.6)
            x, y, g, _ = self.earth_at(f, nu, 56, lon + 40 * km)
            if km >= 1:
                labels.append(("jul", x, y, g.R, ease_out((t - tf - 0.6) / 0.2)))
        img = to_u8(f)
        for name, x, y, R, a in labels:   # Sun limb -> Earth limb; the distance goes under the Earth
            sgn = 1 if x > sun[0] else -1
            p0 = (sun[0] + sgn * (self.sun_r + 8), sun[1])
            p1 = (x - sgn * (R + 8), y)
            ln = (p0[0] + (p1[0] - p0[0]) * a, p1[1])
            cv2.line(img, (int(p0[0]), int(p0[1])), (int(ln[0]), int(ln[1])), WHITE, 3, cv2.LINE_AA)
            pill, txt = (self.p_jan, self.t_near) if name == "jan" else (self.p_jul, self.t_far)
            over(img, pill, x, y - R - 52, alpha=a)
            hw = txt.shape[1] / 2 + 16
            over(img, txt, min(max(x, hw), W - hw), y + R + 42, alpha=a)
        if t >= tg:
            over(img, self.p_gap, 540, 1085, scale=back_out((t - tg) / 0.3))
        over(img, self.t_note, 540, 1180, alpha=ease_out((t - tg - 0.25) / 0.3))   # after the pull-back
        z, fx, fy = kf(t, [(0.0, (1.3, 300, 800)), (tf, (1.3, 300, 800)), (tf + 0.65, (1.3, 800, 800)),
                           (tg - 0.15, (1.3, 800, 800)), (tg + 0.2, (1.0, 540, 820))])
        return zoom_frame(img, z + punch(t, tg + 0.2, 0.05), fx, fy)

    # --- months --------------------------------------------------------------------------------
    def _init_months(self):
        f = starfield()
        sx, sy, s = self.proj((0, 0, 0))
        add_sun(f, sx, sy, 48 * s)
        self.bg = f
        self.p_jan = pill_img("1월", 62, fg=WHITE, bg=ICE)
        self.p_jul = pill_img("7월", 62, fg=DARK, bg=ORANGE)
        self.t_win = text_img("한겨울", 84, (160, 210, 255))
        self.t_sum = text_img("한여름", 84, (255, 190, 90))
        self.t_near = text_img("가장 가까움", 48)
        self.t_far = text_img("가장 멂", 48)
        self.t_kr = text_img("한국", 40, WHITE, F_XB, stroke=5)
        self.flake = snowflake(70)

    def _months(self, t):
        f = self.bg.copy()
        glow_line(f, self.orbit_pts(0, 2 * math.pi, 360), (130, 165, 215), 2, 5, 0.6)
        tj, tl = self.ev.get("jan", 0.9), self.ev.get("jul", 2.4)
        k = back_out(t / 0.25)
        info = []
        for name, nu, te, lon in (("jan", 0.0, tj, 92 - 3 * t), ("jul", math.pi, tl, 162 - 3 * t)):
            x, y, g, M = self.earth_at(f, nu, 116 * max(k, 0.05), lon, axis=k > 0.95)
            info.append((name, x, y, g, M, (t - te) / 0.25))
        img = to_u8(f)
        for name, x, y, g, M, kl in info:
            if k > 0.95:
                kx, ky, vis = g.screen(M, *KOREA, x, y)
                if vis:
                    glow_dot(img, kx, ky, 7)
                    over(img, self.t_kr, kx + (52 if name == "jan" else -52), ky - 38)
            if kl <= 0:
                continue
            a, sc = ease_out(kl), back_out(kl)
            if name == "jan":
                over(img, self.p_jan, x, y - 215, scale=sc)
                over(img, self.t_near, x, y + 180, alpha=a)
                over(img, self.t_win, x, y + 265, scale=sc)
                over(img, self.flake, x + 165, y + 265, scale=sc)
            else:
                over(img, self.p_jul, x, y - 215, scale=sc)
                over(img, self.t_far, x, y + 180, alpha=a)
                over(img, self.t_sum, x, y + 265, scale=sc)
        z, fx, fy = kf(t, [(0.0, (1.0, 540, 820)), (tj - 0.25, (1.0, 540, 820)), (tj + 0.15, (1.22, 260, 840)),
                           (tl - 0.25, (1.22, 260, 840)), (tl + 0.15, (1.22, 820, 840))])
        return zoom_frame(img, z + punch(t, tj, 0.04) + punch(t, tl, 0.04), fx, fy)

    # --- tilt ----------------------------------------------------------------------------------
    TC, TR = (560, 815), 270

    def _init_tilt(self):
        f = starfield()
        add_sun(f, -360, self.TC[1], 280)
        self.bg = f
        self.g = globe(self.TR)
        self.t_deg = text_img(f"{TILT}°", 84, YELLOW)
        self.p_axis = pill_img("자전축", 54, fg=WHITE, bg=(70, 80, 110))
        self.t_ref = text_img("수직선", 40, (200, 210, 225), F_XB, stroke=4)

    def _tilt(self, t):
        f = self.bg.copy()
        cx, cy = self.TC
        R = self.TR
        tt = self.ev.get("tilt", 1.0)
        k = ease_in_out((t - tt) / 0.55)
        th = math.radians(TILT) * k
        el = math.radians(10)
        M = rot_z(-th) @ rot_x(el) @ spin(150 - 22 * t)
        S = unit([-0.88, 0.06, 0.47])
        L = 1.38 * R
        d = np.array([math.sin(th), -math.cos(th)])
        top, bot = np.array([cx, cy]) + d * L, np.array([cx, cy]) - d * L
        glow_line(f, [bot, top], (235, 240, 250), 4, 5, 0.95)
        rgb, a = self.g.render(M, S)
        put(f, rgb, a, cx, cy)
        pole = np.array([cx, cy]) + d * R * math.cos(el)
        glow_line(f, [pole, top], (240, 244, 252), 4, 5, 1.0)
        img = to_u8(f)
        dashed_polyline(img, [(cx, cy - L - 10), (cx, cy - R - 6)], (170, 180, 200), 3, 12, 10)
        dashed_polyline(img, [(cx, cy + R + 6), (cx, cy + L + 10)], (170, 180, 200), 3, 12, 10)
        over(img, self.t_ref, cx - 92, cy - L - 4)
        cv2.circle(img, (int(top[0]), int(top[1])), 12, YELLOW, -1, cv2.LINE_AA)
        if k > 0.05:
            r = int(1.18 * R)
            cv2.ellipse(img, (cx, cy), (r, r), 0, -90, -90 + math.degrees(th), YELLOW, 6, cv2.LINE_AA)
        if k > 0.9:
            over(img, self.t_deg, cx + 300, cy - L + 40, scale=back_out((t - tt - 0.45) / 0.3))
        over(img, self.p_axis, cx - 250, cy + R + 95, alpha=ease_out((t - tt - 0.3) / 0.3))
        # pull back from a close-up, punch on the tilt and on the angle, then drift toward the angle
        z, fx, fy = kf(t, [(0.0, (1.25, cx, cy)), (0.5, (1.0, cx, cy)), (tt + 0.5, (1.0, cx, cy)),
                           (max(self.dur, tt + 0.6), (1.1, 640, 700))])
        return zoom_frame(img, z + punch(t, tt, 0.05) + punch(t, tt + 0.45, 0.04), fx, fy)

    # --- beams ---------------------------------------------------------------------------------
    BC, BR, BW = (700, 860), 290, 0.11    # globe centre, radius, beam half-width (in R)

    def _init_beams(self):
        f = starfield()
        add_sun(f, -420, self.BC[1] - 120, 300)
        self.bg = f
        self.g = globe(self.BR)
        self.t_hot = text_img("곧게 비추면 뜨거움", 46, YELLOW)
        self.p_slant = pill_img("비스듬히", 52, fg=WHITE, bg=ICE)
        self.t_weak = text_img("넓게 퍼져 약함", 50, PALE)
        self.p_short = pill_img("낮도 짧아져요", 58)
        self.t_day = text_img("낮", 46, YELLOW)
        self.t_night = text_img("밤", 46, PALE)
        self.t_kr = text_img("한국", 36, WHITE, F_XB, stroke=4)
        # beam bands: centre heights above the subsolar point (units of R)
        self.dA = 0.0
        self.dB = math.sin(math.radians(TILT + KOREA[0]))

    def _beam(self, f, dc, k, strength):
        """Sunlight band from the left edge to the limb; k grows it from the left, returns limb angles."""
        cx, cy = self.BC
        R = self.BR
        d0, d1 = dc - self.BW, min(dc + self.BW, 0.995)
        ys = np.linspace(d0, d1, 40)
        limb = [(cx - R * math.sqrt(1 - d * d), cy - R * d) for d in ys]
        pts = [(-10, cy - R * d1)] + [(-10 + (x + 10) * k, y) for x, y in reversed(limb)] + [(-10, cy - R * d0)]
        lay = np.zeros((H, W), np.float32)
        cv2.fillPoly(lay, [np.round(np.array(pts) * 4).astype(np.int32)], 1.0, cv2.LINE_AA, shift=2)
        lay = cv2.GaussianBlur(lay, (0, 0), 2.0)
        ramp = np.clip(np.linspace(0.45, 1.0, W, dtype=np.float32), 0, 1)[None, :]
        core = cv2.GaussianBlur(lay, (0, 0), 9) * lay
        f += ((lay * 0.75 + core * 0.5) * ramp * strength)[..., None] * np.array([1.0, 0.86, 0.5], np.float32)
        return math.degrees(math.asin(d0)), math.degrees(math.asin(d1))

    def _arc(self, img, a0, a1, color, thick):
        cx, cy = self.BC
        cv2.ellipse(img, (cx, cy), (self.BR, self.BR), 0, 180 + a0, 180 + a1, color, thick, cv2.LINE_AA)

    def _beams(self, t):
        f = self.bg.copy()
        cx, cy = self.BC
        R = self.BR
        th = math.radians(TILT)
        M = rot_z(-th) @ spin(222 - 6 * t)
        d = np.array([math.sin(th), -math.cos(th)])
        top, bot = np.array([cx, cy]) + d * 1.22 * R, np.array([cx, cy]) - d * 1.22 * R
        glow_line(f, [bot, top], (225, 232, 245), 3, 4, 0.8)
        rgb, a = self.g.render(M, np.array([-1.0, 0.0, 0.0], np.float32))
        put(f, rgb, a, cx, cy)
        glow_line(f, [np.array([cx, cy]) + d * R, top], (235, 240, 250), 3, 4, 0.9)
        kA = ease_out(t / 0.25)
        if kA > 0:
            arcA = self._beam(f, self.dA, kA, 0.9)
        ts = self.ev.get("slant", 1.0)
        kB = ease_out((t - ts) / 0.35)
        if kB > 0:
            arcB = self._beam(f, self.dB, kB, 0.9)
        img = to_u8(f)
        cv2.circle(img, (int(top[0]), int(top[1])), 10, YELLOW, -1, cv2.LINE_AA)
        if kA >= 0.999:
            self._arc(img, *arcA, (255, 120, 40), 14)
            over(img, self.t_hot, 215, cy + 90, alpha=ease_out((t - 0.2) / 0.25))
        yB = cy - R * self.dB
        if kB > 0:
            over(img, self.p_slant, 200, yB - 85, scale=back_out((t - ts) / 0.3))
        tp = self.ev.get("spread", ts + 1.2)
        if kB >= 0.999:
            col = (255, 214, 120) if t < tp else PALE
            self._arc(img, *arcB, col, 10 if t < tp else 13)
            kx, ky = cx - R * math.cos(math.radians(TILT + KOREA[0])), yB
            glow_dot(img, kx, ky, 7)
            over(img, self.t_kr, kx + 40, ky - 60)
            if t >= tp:
                kk = ease_out((t - tp) / 0.3)
                over(img, self.t_weak, 255, cy - R * 0.43, alpha=kk)
        tsh = self.ev.get("short", 1e9)
        if t >= tsh:
            ksh = ease_out((t - tsh) / 0.4)
            phi = math.radians(KOREA[0])
            a_ = np.array([math.sin(th), -math.cos(th)])       # axis (screen, y down)
            p_ = np.array([math.cos(th), math.sin(th)])        # along the latitude circle
            c0 = np.array([cx, cy]) + a_ * R * math.sin(phi)
            e0, e1 = c0 - p_ * R * math.cos(phi), c0 + p_ * R * math.cos(phi)
            s_term = (cx - e0[0]) / (e1[0] - e0[0])
            mid = e0 + (e1 - e0) * s_term
            end = e0 + (e1 - e0) * ksh
            if ksh <= s_term:
                cv2.line(img, tuple(e0.astype(int)), tuple(end.astype(int)), YELLOW, 9, cv2.LINE_AA)
            else:
                cv2.line(img, tuple(e0.astype(int)), tuple(mid.astype(int)), YELLOW, 9, cv2.LINE_AA)
                dashed_polyline(img, [mid, end], (120, 150, 210), 7, 14, 9)
            if ksh >= 0.999:
                dm, nm = (e0 + mid) / 2, (mid + e1) / 2
                over(img, self.t_day, dm[0] - 10, dm[1] + 48)
                over(img, self.t_night, nm[0] + 10, nm[1] - 46)
            # the pill waits until the camera is back out, so it never lands in the bottom 15%
            over(img, self.p_short, 540, cy + R + 105, scale=back_out((t - tsh - 0.3) / 0.3))
        tp_ = self.ev.get("spread", ts + 1.0)
        z, fx, fy = kf(t, [(0.0, (1.15, 560, 820)), (0.45, (1.0, 540, 820)), (tp_ - 0.1, (1.0, 540, 820)),
                           (tp_ + 0.3, (1.35, 460, 640)), (tsh - 0.05, (1.35, 460, 640)),
                           (tsh + 0.3, (1.0, 540, 820))])
        return zoom_frame(img, z + punch(t, ts, 0.03), fx, fy)
