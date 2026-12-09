"""Split-screen quiz for shots with "type": "quiz" in scenes.json.

Two answer panels share the screen (top / bottom), each with a big action word and an icon, so the
answer doubles as a call to action ("1번이면 구독, 2번이면 좋아요"). A stopwatch between them runs
until the "timeup" event; at "reveal" the wrong panel greys out with an X and the right one turns
green with "정답!".

Shot fields
  bg       photo shown blurred behind the panels
  options  [{"num": "1", "text": [line, line], "action": "구독", "icon": "youtube", "color": [r, g, b]}, x2]
  answer   index of the right option (0 or 1)
  events   tap1 / tap2 (icon press), read2 (2nd option starts), timeup, reveal  -> shot["event_t"]
           without narration over the quiz: leave out read2 (no reading highlight); the icons
           then press at fixed times (tap_at) and the stopwatch runs from timer_start to timeup
  timer_start  seconds after the shot start when the stopwatch starts (default 0.3)
"""
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from diagrams import over, text_img, pill_img, ease_out, back_out, clamp01

W, H = 1080, 1920
ROOT = Path(__file__).resolve().parent.parent
GREEN = (46, 204, 113)
PANEL_X, PANEL_W, PANEL_H = 40, 1000, 520
PANEL_Y = (430, 1090)          # top of each panel; the bottom one ends at 1610 (< 85% line, 1632)
TIMER_C, TIMER_R = (540, 1010), 72
ICON_SCALE = {"youtube": 0.52, "like": 0.44}
PAD = 24
BOB_PX = 12          # up/down float of the whole quiz while the stopwatch runs


def load_icon(name):
    im = Image.open(ROOT / "assets/icons" / f"{name}.png").convert("RGBA")
    s = ICON_SCALE.get(name, 0.45)
    return np.asarray(im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS))


def panel_img(opt, border, number_bg, dim=False):
    """RGBA panel (with PAD margin): rounded dark card, colored border, number badge, 2 text lines and
    the action word. The icon is drawn separately so it can animate."""
    w, h = PANEL_W + 2 * PAD, PANEL_H + 2 * PAD
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([PAD + 4, PAD + 12, PAD + PANEL_W + 4, PAD + PANEL_H + 12], 46, fill=(0, 0, 0, 120))
    d.rounded_rectangle([PAD, PAD, PAD + PANEL_W, PAD + PANEL_H], 46, fill=(14, 16, 28, 222),
                        outline=tuple(border) + (255,), width=8)
    # number badge
    cx, cy, r = PAD + 74, PAD + 74, 44
    d.ellipse([cx - r - 5, cy - r - 5, cx + r + 5, cy + r + 5], fill=(0, 0, 0, 255))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(number_bg) + (255,))
    num = Image.fromarray(text_img(opt["num"], 62, color=(20, 20, 24), stroke=0))
    img.alpha_composite(num, (cx - num.width // 2, cy - num.height // 2 - 2))
    # two text lines, centered in the upper part
    y = PAD + 64
    for line in opt["text"]:
        t = Image.fromarray(text_img(line, 70, color=(255, 255, 255), stroke=7))
        if t.width > PANEL_W - 190:
            t = t.resize((PANEL_W - 190, int(t.height * (PANEL_W - 190) / t.width)), Image.LANCZOS)
        img.alpha_composite(t, (PAD + (PANEL_W - t.width) // 2 + 30, y))
        y += 92
    # action word (left part of the action row; the icon goes to its right)
    act = Image.fromarray(text_img(opt["action"], 128, color=tuple(opt["color"]), stroke=11))
    icon_w = load_icon(opt["icon"]).shape[1]
    row_w = act.width + 26 + icon_w
    ax = PAD + (PANEL_W - row_w) // 2
    ay = PAD + PANEL_H - 70 - act.height // 2 - 60
    img.alpha_composite(act, (ax, ay))
    icon_c = (ax + act.width + 26 + icon_w / 2 - PAD, ay + act.height / 2 - PAD)   # panel-local center
    out = np.asarray(img).copy()
    if dim:
        rgb = out[..., :3].astype(np.float32)
        g = rgb.mean(-1, keepdims=True)
        out[..., :3] = ((0.35 * rgb + 0.65 * g) * 0.55).astype(np.uint8)
    return out, icon_c


def x_mark(size=230, thick=30):
    img = np.zeros((size, size, 4), np.uint8)
    for (a, b) in (((30, 30), (size - 30, size - 30)), ((size - 30, 30), (30, size - 30))):
        cv2.line(img, a, b, (0, 0, 0, 255), thick + 14, cv2.LINE_AA)
    for (a, b) in (((30, 30), (size - 30, size - 30)), ((size - 30, 30), (30, size - 30))):
        cv2.line(img, a, b, (255, 59, 48, 255), thick, cv2.LINE_AA)
    return img


def check_badge(r=58):
    s = 2 * r + 16
    img = np.zeros((s, s, 4), np.uint8)
    cv2.circle(img, (s // 2, s // 2), r + 6, (0, 0, 0, 255), -1, cv2.LINE_AA)
    cv2.circle(img, (s // 2, s // 2), r, GREEN + (255,), -1, cv2.LINE_AA)
    pts = np.array([(s * 0.30, s * 0.52), (s * 0.44, s * 0.66), (s * 0.71, s * 0.36)], np.int32)
    cv2.polylines(img, [pts], False, (255, 255, 255, 255), 14, cv2.LINE_AA)
    return img


class QuizShot:
    def __init__(self, shot):
        self.shot = shot
        ev = shot.get("event_t", {})
        self.dur = shot["end"] - shot["start"]
        self.read2 = ev.get("read2")          # None: nobody reads the options aloud
        taps = shot.get("tap_at", [1e9, 1e9])
        self.tap = [ev.get("tap1", taps[0]), ev.get("tap2", taps[1])]
        self.t0 = shot.get("timer_start", 0.3)
        self.timeup = ev.get("timeup", self.dur * 0.8)
        self.reveal = ev.get("reveal", self.timeup + 0.6)
        self.answer = shot.get("answer", 1)
        # blurred, darkened photo behind the panels
        bg = np.asarray(Image.open(ROOT / shot["bg"]).convert("RGB"))
        ih, iw = bg.shape[:2]
        s = max(W / iw, H / ih)
        bg = cv2.resize(bg, (math.ceil(iw * s), math.ceil(ih * s)))
        y0, x0 = (bg.shape[0] - H) // 2, (bg.shape[1] - W) // 2
        bg = cv2.GaussianBlur(bg[y0:y0 + H, x0:x0 + W], (0, 0), 14)
        self.bg = (bg.astype(np.float32) * 0.38).astype(np.uint8)
        opts = shot["options"]
        self.panels, self.icon_c = [], []
        for o in opts:
            p, c = panel_img(o, o["color"], o["color"])
            self.panels.append(p); self.icon_c.append(c)
        self.icons = [load_icon(o["icon"]) for o in opts]
        a = self.answer
        self.correct = panel_img(opts[a], GREEN, GREEN)[0]
        self.wrong = panel_img(opts[1 - a], (90, 90, 90), (120, 120, 120), dim=True)[0]
        self.xm, self.ck = x_mark(), check_badge()
        self.ok_pill = pill_img("정답!", 64, fg=(255, 255, 255), bg=GREEN)

    def _bob(self, t):
        """While the stopwatch runs, the whole quiz floats up and down (period 1 s, so each tick of
        the half-second tick-tock lands on a turning point); eases in and out at both ends."""
        if not (self.t0 <= t < self.timeup):
            return 0.0
        amp = BOB_PX * min(1.0, (t - self.t0) / 0.3) * min(1.0, (self.timeup - t) / 0.25)
        return amp * math.cos(2 * math.pi * (t - self.t0 - 0.05))

    def _panel(self, frame, i, t, dy=0.0):
        """Draw panel i (entry slide, reading emphasis, reveal state) and its icon."""
        y = PANEL_Y[i]
        k = ease_out(clamp01((t - 0.08 * i) / 0.32))
        dx = (1 - k) * (-W if i == 0 else W)
        revealed = t >= self.reveal
        img = self.panels[i]
        scale = 1.0
        if revealed:
            img = self.correct if i == self.answer else self.wrong
            if i == self.answer:
                scale = 1.0 + 0.05 * math.sin(clamp01((t - self.reveal) / 0.35) * math.pi) + 0.015
        else:
            reading = self.read2 is not None and (
                (i == 0 and t < self.read2) or (i == 1 and self.read2 <= t < self.timeup))
            if reading:
                scale = 1.0 + 0.012 * math.sin(t * 7)
        cx = PANEL_X + PANEL_W / 2 + dx
        cy = y + PANEL_H / 2 + dy
        over(frame, img, cx, cy, scale=scale)
        # icon: pops in after the slide, presses down on its tap word
        ic = self.icons[i]
        lx, ly = self.icon_c[i]
        ix = cx + (lx - PANEL_W / 2) * scale
        iy = cy + (ly - PANEL_H / 2) * scale
        ki = t - 0.3 - 0.08 * i
        if ki >= 0:
            s = back_out(ki / 0.3)
            kt = t - self.tap[i]
            if 0 <= kt < 0.36:
                s *= 1 - 0.18 * math.sin(kt / 0.36 * math.pi)
                r = int(60 + 140 * kt / 0.36)
                a = 1 - kt / 0.36
                lay = frame.copy()
                cv2.circle(lay, (int(ix), int(iy)), r, (255, 255, 255), 6, cv2.LINE_AA)
                cv2.addWeighted(lay, a, frame, 1 - a, 0, frame)
            if revealed and i != self.answer:
                s *= 0.9
                ic = (ic.astype(np.float32) * [0.5, 0.5, 0.5, 1]).astype(np.uint8)
            over(frame, ic, ix, iy, scale=s * scale)
        if revealed:
            kr = t - self.reveal
            if i != self.answer:
                over(frame, self.xm, cx, cy - 40, scale=back_out(kr / 0.22) * 1.0)
            else:
                over(frame, self.ck, PANEL_X + 74 + PAD - PAD, y + 74, scale=back_out(kr / 0.25))
                over(frame, self.ok_pill, PANEL_X + PANEL_W - 130, y + 8, scale=back_out((kr - 0.08) / 0.25))

    def _timer(self, frame, t, dy=0.0):
        if t >= self.reveal + 0.25:
            return
        k = back_out((t - 0.25) / 0.3)
        if k <= 0:
            return
        fade = 1 - clamp01((t - self.reveal) / 0.25)
        remain = max(0.0, min(self.timeup - self.t0, self.timeup - t))
        frac = remain / max(self.timeup - self.t0, 1e-3)
        r = int(TIMER_R * k)
        if r < 24:   # too small to draw during the first frames of the pop-in
            return
        cx, cy = TIMER_C[0], int(TIMER_C[1] + dy)
        lay = frame.copy()
        # stopwatch body: crown button on top, side button, white face, dark rim
        cv2.rectangle(lay, (cx - 16, cy - r - 30), (cx + 16, cy - r - 4), (30, 30, 34), -1)
        cv2.rectangle(lay, (cx - 26, cy - r - 40), (cx + 26, cy - r - 24), (30, 30, 34), -1)
        side = (int(cx + r * 0.78), int(cy - r * 0.78))
        cv2.circle(lay, side, 14, (30, 30, 34), -1, cv2.LINE_AA)
        cv2.circle(lay, (cx, cy), r + 10, (24, 24, 28), -1, cv2.LINE_AA)
        cv2.circle(lay, (cx, cy), r, (250, 250, 250), -1, cv2.LINE_AA)
        last = remain <= 3.0
        col = (255, 59, 48) if last else (255, 196, 0)
        if frac > 0:
            cv2.ellipse(lay, (cx, cy), (r - 12, r - 12), -90, 0, -360 * frac, col, 14, cv2.LINE_AA)
        # hand
        ang = -math.pi / 2 + 2 * math.pi * (1 - frac)
        cv2.line(lay, (cx, cy), (int(cx + (r - 26) * math.cos(ang)), int(cy + (r - 26) * math.sin(ang))),
                 (30, 30, 34), 6, cv2.LINE_AA)
        cv2.circle(lay, (cx, cy), 8, (30, 30, 34), -1, cv2.LINE_AA)
        cv2.addWeighted(lay, fade, frame, 1 - fade, 0, frame)
        if 0 < remain <= 5:   # count the last five seconds
            n = math.ceil(remain)
            pulse = 1.0 + (0.25 * (1 - (remain % 1.0)) ** 4 if last else 0.0)
            num = text_img(str(n), 64, color=col, stroke=7)
            over(frame, num, cx + r + 70, cy, scale=pulse * k, alpha=fade)

    def frame(self, t):
        frame = self.bg.copy()
        dy = self._bob(t)
        for i in (0, 1):
            self._panel(frame, i, t, dy)
        self._timer(frame, t, dy)
        return frame
