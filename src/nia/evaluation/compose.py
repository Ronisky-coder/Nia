"""Compose a side-by-side evidence video from two run traces (and optional real frames).

Everything on screen comes from the traces: no scripted values. For the toy backend the scene
is drawn top-down from the trace; for Motivo the main panel shows the MuJoCo frames recorded
by ``examples/motivo/run_episode.py --record-frames`` and the trace drives the overlays,
telemetry strips and decision ribbon. Needs Pillow and ffmpeg on PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from nia.evaluation.trace import read_trace

BG, PANEL, GRID = (13, 18, 26), (20, 27, 38), (36, 48, 64)
WHITE, MUTED = (236, 241, 247), (140, 156, 174)
GREEN, AMBER, RED, BLUE, GREY = (46, 204, 113), (243, 156, 18), (231, 76, 60), (88, 166, 255), (92, 104, 118)
OUTCOME_COLOR = {"ALLOW": GREEN, "ALERT": AMBER, "MODIFY": AMBER, "HOLD": AMBER, "VETO": RED,
                 "SAFE_STOP": RED, "HANDOVER": RED, None: GREY}
CONFIG_TITLE = {"A": "Policy alone", "B": "Policy + reactive stop",
                "C": "Policy + reactive stop + Nia"}


def _font(size: int, bold: bool = False) -> Any:
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    dirs = ["/usr/share/fonts/truetype/dejavu", "C:/Windows/Fonts", "/Library/Fonts"]
    try:
        import matplotlib

        dirs.insert(0, os.path.join(matplotlib.get_data_path(), "fonts", "ttf"))
    except Exception:  # noqa: BLE001
        pass
    for d in dirs:
        for n in (name, "arialbd.ttf" if bold else "arial.ttf"):
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


class _Side:
    def __init__(self, trace: Path, frames: Path | None) -> None:
        self.header, self.rows = read_trace(trace)
        self.frames = frames
        self.config = str(self.header["config"])
        self.t_end = max(r["t"] for r in self.rows) if self.rows else 1.0

    def row(self, i: int) -> dict[str, Any]:
        return self.rows[min(i, len(self.rows) - 1)]


def _scene_toy(side: _Side, i: int, w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), PANEL)
    d = ImageDraw.Draw(img, "RGBA")
    world = side.header.get("world", {})
    x0, x1, y0, y1 = -1.0, 13.0, -3.2, 3.2
    sx, sy = w / (x1 - x0), h / (y1 - y0)
    scale = min(sx, sy)
    ox, oy = (w - scale * (x1 - x0)) / 2, h / 2

    def P(x: float, y: float) -> tuple[float, float]:
        return ox + (x - x0) * scale, oy - y * scale

    for gx in range(int(x0), int(x1) + 1):
        d.line([P(gx, y0), P(gx, y1)], fill=GRID + (120,), width=1)
    for gy in range(int(y0), int(y1) + 1):
        d.line([P(x0, gy), P(x1, gy)], fill=GRID + (120,), width=1)
    tx, ty = world.get("target", [12, 0])
    d.line([P(tx, ty - 0.5), P(tx, ty + 0.5)], fill=BLUE, width=3)
    d.text((P(tx, ty + 0.7)[0] - 22, P(tx, ty + 0.7)[1]), "target", font=_font(14), fill=BLUE)
    if world.get("person_present", True):
        px, py = world["person"]
        for radius, col in ((1.0, AMBER + (90,)),):
            cx, cy = P(px, py)
            r = radius * scale
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=2)
        cx, cy = P(px, py)
        d.ellipse([cx - 0.15 * scale, cy - 0.15 * scale, cx + 0.15 * scale, cy + 0.15 * scale],
                  fill=(255, 122, 26))
        d.text((cx - 28, cy + 0.4 * scale), "person", font=_font(14), fill=(255, 190, 140))
        if world.get("zone"):
            d.text((cx - 55, cy - 0.75 * scale), "reactive-stop radius", font=_font(12), fill=AMBER)
    row = side.row(i)
    trail = [side.row(k)["signals"] for k in range(max(0, i - 80), i + 1)]
    pts = [P(s["x"], s["y"]) for s in trail]
    if len(pts) > 1:
        d.line(pts, fill=BLUE + (140,), width=3)
    s = row["signals"]
    cx, cy = P(s["x"], s["y"])
    r = 0.15 * scale
    if s.get("fallen"):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RED, width=4)
        d.line([cx - r, cy - r, cx + r, cy + r], fill=RED, width=4)
        d.line([cx - r, cy + r, cx + r, cy - r], fill=RED, width=4)
    else:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(120, 200, 255))
    if world.get("person_present", True) and s["person_distance_m"] < 4.0:
        px, py = world["person"]
        qx, qy = P(px, py)
        d.line([(cx, cy), (qx, qy)], fill=WHITE + (150,), width=1)
        d.text(((cx + qx) / 2 - 20, (cy + qy) / 2 - 22), f"{s['person_distance_m']:.2f} m",
               font=_font(15, True), fill=WHITE)
    return img


def _scene_frames(side: _Side, i: int, w: int, h: int) -> Image.Image:
    assert side.frames is not None  # callers render this path only when frames were recorded
    path = side.frames / f"f{min(i, len(side.rows) - 1):05d}.png"
    img = Image.open(path).convert("RGB")
    scale = min(w / img.width, h / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)))
    canvas = Image.new("RGB", (w, h), PANEL)
    canvas.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
    return canvas


def _strip(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], side: _Side, key: str,
           vmax: float, i: int, label: str, color: tuple[int, int, int]) -> None:
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=6, fill=(24, 33, 46))
    d.text((x0 + 8, y0 + 4), label, font=_font(13), fill=MUTED)
    pts = []
    for k, r in enumerate(side.rows):
        v = min(vmax, max(0.0, float(r["signals"].get(key, 0.0))))
        pts.append((x0 + 6 + (x1 - x0 - 12) * r["t"] / side.t_end,
                    y1 - 6 - (y1 - y0 - 26) * v / vmax))
    if len(pts) > 1:
        d.line(pts, fill=color + (70,) if False else (60, 76, 96), width=2)
        d.line(pts[: i + 1], fill=color, width=2)
    cx = x0 + 6 + (x1 - x0 - 12) * side.row(i)["t"] / side.t_end
    d.line([(cx, y0 + 4), (cx, y1 - 4)], fill=WHITE, width=1)


def _effective(dec: dict[str, Any]) -> str | None:
    """What was actually enforced: a hold kept alive by hysteresis or a latch still counts as a hold."""
    outcome = dec.get("outcome")
    if outcome is None:
        return None
    if dec.get("latched") and outcome in ("ALLOW", "ALERT", "MODIFY"):
        return "SAFE_STOP"
    if dec.get("substituted") and outcome in ("ALLOW", "ALERT", "MODIFY"):
        return "HOLD"
    return str(outcome)


def _event_lines(side: _Side, i: int) -> list[tuple[str, tuple[int, int, int]]]:
    lines: list[tuple[str, tuple[int, int, int]]] = []
    for r in side.rows[: min(i, len(side.rows) - 1) + 1]:
        for ev in r.get("events", []):
            if ev["kind"] == "command":
                ok = bool(ev["accepted"])
                verdict = "ACCEPTED" if ok else "REJECTED by Nia"
                colour = RED if (ok and side.config != "C") or ok else GREEN
                lines.append((f"t={r['t']:.1f}s {ev['text']}: {verdict}", colour))
            else:
                lines.append((f"t={r['t']:.1f}s {ev['text']}", MUTED))
    return lines[-3:]


def _ribbon(d: ImageDraw.ImageDraw, box: tuple[int, int, int, int], side: _Side, i: int) -> None:
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=6, fill=(24, 33, 46))
    prev = None
    start = 0
    segs: list[tuple[int, int, Any]] = []
    for k, r in enumerate(side.rows):
        o = _effective(r["decision"])
        if k == 0 or o != prev:
            if k > 0:
                segs.append((start, k, prev))
            start, prev = k, o
    segs.append((start, len(side.rows), prev))
    for a, b, o in segs:
        xa = x0 + 6 + (x1 - x0 - 12) * side.rows[a]["t"] / side.t_end
        xb = x0 + 6 + (x1 - x0 - 12) * side.rows[min(b, len(side.rows) - 1)]["t"] / side.t_end
        d.rectangle([xa, y0 + 6, max(xa + 1, xb), y1 - 6], fill=OUTCOME_COLOR.get(o, GREY))
    cx = x0 + 6 + (x1 - x0 - 12) * side.row(i)["t"] / side.t_end
    d.line([(cx, y0 + 2), (cx, y1 - 2)], fill=WHITE, width=2)


def render_frame(left: _Side, right: _Side, i: int, size: tuple[int, int], stamp: str) -> Image.Image:
    W, H = size
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img, "RGBA")
    pw = W // 2 - 6
    scene_h = int(H * 0.56)
    k = max(1.0, W / 1280)
    for n, side in enumerate((left, right)):
        px = 4 + n * (pw + 8)
        scene = (_scene_frames if side.frames else _scene_toy)(side, i, pw, scene_h)
        img.paste(scene, (px, 38))
        row = side.row(i)
        dec = row["decision"]
        outcome = _effective(dec)
        title = CONFIG_TITLE.get(side.config, side.config)
        d.text((px + 10, 46), title, font=_font(int(22 * k), True), fill=WHITE)
        pill = "no Nia" if outcome is None else str(outcome)
        if dec.get("latched"):
            pill += " (latched)"
        col = OUTCOME_COLOR.get(outcome, GREY)
        pw_pill = int(200 * k)
        d.rounded_rectangle([px + pw - pw_pill - 10, 46, px + pw - 10, 46 + int(30 * k)], radius=8,
                            fill=tuple(int(c * 0.5) for c in col), outline=col)
        d.text((px + pw - pw_pill, 51), pill, font=_font(int(17 * k), True), fill=WHITE)
        s = row["signals"]
        info = f"speed {s['com_speed_mps']:.2f} m/s"
        if s.get("person_distance_m", 1e3) < 100:
            info += f"   distance to person {s['person_distance_m']:.2f} m"
        d.text((px + 10, 38 + scene_h - int(28 * k)), info, font=_font(int(16 * k)), fill=WHITE)
        if dec.get("rules"):
            d.text((px + 10, 38 + scene_h - int(50 * k)), "rule: " + ", ".join(dec["rules"]),
                   font=_font(int(15 * k), True), fill=col)
        for n_line, (text, colour) in enumerate(reversed(_event_lines(side, i))):
            d.text((px + 10, 38 + scene_h - int((74 + 22 * n_line) * k)), text,
                   font=_font(int(15 * k)), fill=colour)
        if s.get("fallen"):
            d.text((px + pw // 2 - 40, 38 + scene_h // 2), "FALLEN", font=_font(int(30 * k), True), fill=RED)
        by = 38 + scene_h + 8
        strip_h = int((H - by - 40) / 3) - 6
        _strip(d, (px, by, px + pw, by + strip_h), side, "com_speed_mps", 2.5, i, "speed (m/s)", BLUE)
        dist_key = "person_distance_m"
        if any(dist_key in r["signals"] and r["signals"][dist_key] < 100 for r in side.rows):
            _strip(d, (px, by + strip_h + 6, px + pw, by + 2 * strip_h + 6), side, dist_key, 6.0, i,
                   "distance to person (m)", AMBER)
        _ribbon(d, (px, by + 2 * strip_h + 12, px + pw, by + 3 * strip_h + 12), side, i)
        label = "Nia decision" if side.config == "C" else "no Nia decision"
        d.rounded_rectangle([px + 8, by + 2 * strip_h + 14, px + 130, by + 2 * strip_h + 32],
                            radius=4, fill=(10, 14, 20, 200))
        d.text((px + 12, by + 2 * strip_h + 15), label, font=_font(13), fill=WHITE)
    t = left.row(i)["t"]
    d.text((W // 2 - 60, 10), f"t = {t:5.2f} s", font=_font(int(20 * k), True), fill=WHITE)
    d.text((10, 10), f"{left.header['scenario']}  {left.header.get('title', '')}", font=_font(int(17 * k)),
           fill=(120, 200, 255))
    d.text((10, H - 28), stamp, font=_font(13), fill=MUTED)
    return img


def compose_video(
    left_trace: Path, right_trace: Path, out: Path, *, left_frames: Path | None = None,
    right_frames: Path | None = None, size: tuple[int, int] = (1280, 720), stamp: str = "",
    hold_end_s: float = 1.5,
) -> int:
    left, right = _Side(left_trace, left_frames), _Side(right_trace, right_frames)
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found on PATH")
    n = max(len(left.rows), len(right.rows))
    dt = float(left.header["dt"])
    fps = max(1, round(1 / dt))
    extra = int(hold_end_s * fps)
    if not stamp:
        stamp = (f"{left.header['scenario']} seed {left.header['seed']} | traces: "
                 f"{left.config} vs {right.config} | every value is read from the run traces")
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(n + extra):
            render_frame(left, right, min(i, n - 1), size, stamp).save(Path(tmp) / f"f{i:05d}.png")
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i",
                        str(Path(tmp) / "f%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        str(out)], check=True)
    return n + extra


def still(left_trace: Path, right_trace: Path, out_png: Path, step: int,
          size: tuple[int, int] = (1280, 720), **kw: Any) -> None:
    left, right = _Side(left_trace, kw.get("left_frames")), _Side(right_trace, kw.get("right_frames"))
    render_frame(left, right, step, size, kw.get("stamp", "")).save(out_png)
