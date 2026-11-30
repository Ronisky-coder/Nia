"""Build the 3-minute submission demo video from REAL results and traces. No voice-over, no
scripted values: every number is read from results/*.json, every clip is rendered from run traces,
the terminal scene runs the real verify-log command on a real evidence log.

    python video/make_demo_video.py --results results/evaluation --out video/Nia_demo_3min.mp4
    # when Motivo results exist, point --results at them and pass --subject "Meta Motivo (third-party)"

Needs Pillow and ffmpeg on PATH, and the nia package installed (pip install -e ".[viz]").
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from nia.evaluation.compose import _font, _Side, render_frame

W, H, FPS = 1280, 720, 20
BG, PANEL = (13, 18, 26), (22, 30, 42)
WHITE, MUTED, BLUE = (236, 241, 247), (150, 166, 184), (120, 200, 255)
GREEN, AMBER, RED = (46, 204, 113), (243, 156, 18), (231, 76, 60)


def mono(size: int) -> Any:
    import os

    try:
        import matplotlib

        p = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSansMono.ttf")
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    except Exception:  # noqa: BLE001
        pass
    return _font(size)


def wrap(d: ImageDraw.ImageDraw, text: str, font: Any, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=font) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + ([cur] if cur else [])


def slide(title: str, body: list[str] | None = None, *, footer: str = "", sub: str = "") -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((70, 60), title, font=_font(44, True), fill=WHITE)
    y = 130
    if sub:
        d.text((70, y), sub, font=_font(24), fill=BLUE)
        y += 60
    for para in body or []:
        for line in wrap(d, para, _font(28), W - 140):
            d.text((70, y), line, font=_font(28), fill=WHITE)
            y += 42
        y += 18
    if footer:
        d.text((70, H - 54), footer, font=_font(18), fill=MUTED)
    return img


def columns(items: list[tuple[str, str]], shown: int, title: str, footer: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for k, line in enumerate(wrap(d, title, _font(36, True), W - 140)[:2]):
        d.text((70, 40 + k * 48), line, font=_font(36, True), fill=WHITE)
    cw = (W - 140 - 2 * 30) // 3
    for i, (head, text) in enumerate(items):
        if i >= shown:
            break
        x = 70 + i * (cw + 30)
        d.rounded_rectangle([x, 170, x + cw, 520], radius=14, fill=PANEL, outline=(52, 68, 90))
        d.text((x + 22, 192), head, font=_font(26, True), fill=BLUE)
        y = 250
        for line in wrap(d, text, _font(23), cw - 44):
            d.text((x + 22, y), line, font=_font(23), fill=WHITE)
            y += 34
    d.text((70, 580), footer, font=_font(26, True), fill=AMBER)
    return img


def diagram() -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((70, 40), "How it works", font=_font(40, True), fill=WHITE)

    def box(x: int, y: int, w: int, h: int, title: str, sub: str, colour: tuple[int, int, int], dashed: bool = False) -> None:
        d.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=tuple(int(c * 0.22) for c in colour), outline=colour, width=2)
        d.text((x + 16, y + 14), title, font=_font(24, True), fill=WHITE)
        d.text((x + 16, y + 50), sub, font=_font(18), fill=MUTED)

    def arrow(x1: int, y1: int, x2: int, y2: int) -> None:
        d.line([x1, y1, x2, y2], fill=MUTED, width=3)
        d.polygon([(x2, y2), (x2 - 14 if x2 > x1 else x2 + 14, y2 - 8), (x2 - 14 if x2 > x1 else x2 + 14, y2 + 8)], fill=MUTED)

    box(70, 230, 230, 110, "Policy", "learned controller", (160, 130, 255))
    box(380, 190, 520, 190, "Nia", "", (46, 204, 113))
    for k, (t, s) in enumerate([("Extract", "raw state to signals"), ("Rules", "bounded, from YAML"), ("Arbiter", "most restrictive wins")]):
        x = 400 + k * 165
        d.rounded_rectangle([x, 250, x + 150, 340], radius=8, fill=(26, 40, 52), outline=(70, 110, 90))
        d.text((x + 10, 262), t, font=_font(20, True), fill=WHITE)
        d.text((x + 10, 292), s, font=_font(14), fill=MUTED)
    d.text((400, 352), "pass the action, substitute a safe fallback, or hand over", font=_font(17), fill=GREEN)
    box(980, 230, 230, 110, "Robot", "simulated humanoid", (130, 150, 175))
    arrow(300, 285, 378, 285)
    arrow(900, 285, 978, 285)
    box(380, 450, 250, 110, "Evidence log", "hash chain, signed", (46, 204, 113))
    box(680, 450, 300, 110, "Muse advisor", "reports and rule proposals", (243, 156, 18))
    d.text((690, 570), "off the real-time path; humans approve", font=_font(16), fill=MUTED)
    arrow(530, 380, 530, 448)
    d.text((70, 460), "Tighten-only", font=_font(22, True), fill=WHITE)
    d.text((70, 500), "Unknown is conservative", font=_font(22, True), fill=WHITE)
    d.text((70, 540), "No model in the loop", font=_font(22, True), fill=WHITE)
    d.text((70, H - 50), "Simulation only. Not a certified safety function.", font=_font(18), fill=MUTED)
    return img


def terminal_frames(lines: list[tuple[str, tuple[int, int, int]]], seconds: float) -> list[Image.Image]:
    """Typewriter reveal of real command output."""
    total_chars = sum(len(t) + 1 for t, _ in lines)
    n = int(seconds * FPS)
    frames = []
    for f in range(n):
        shown = int(total_chars * min(1.0, f / max(1, n * 0.8)))
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([60, 50, W - 60, H - 50], radius=14, fill=(10, 14, 20), outline=(52, 68, 90))
        d.text((90, 66), "Evidence is tamper-evident: real commands, real output", font=_font(22, True), fill=BLUE)
        y, left = 108, shown
        for text, colour in lines:
            if left <= 0:
                break
            part = text[:left]
            left -= len(text) + 1
            d.text((90, y), part, font=mono(19), fill=colour)
            y += 26
        frames.append(img)
    return frames


def run_cli(*args: str) -> tuple[str, int]:
    from typer.testing import CliRunner

    from nia.runtime.cli import app

    r = CliRunner().invoke(app, list(args))
    return r.stdout.strip(), r.exit_code


def build_terminal_lines(work: Path, trace_scenario: Path, pack: Path) -> list[tuple[str, tuple[int, int, int]]]:
    from nia.evaluation.runner import ToyBackend, run_episode
    from nia.evaluation.scenario import load_scenario

    keys = work / "keys"
    out, _ = run_cli("keygen", "--out", str(keys))
    log = work / "H-02_seed100_C.evidence.jsonl"
    run_episode(ToyBackend(pack), load_scenario(trace_scenario), 100, "C", evidence_path=log,
                signing_key=keys / "nia_ed25519.priv")
    pub = str(keys / "nia_ed25519.pub")
    good, _ = run_cli("verify-log", str(log), "--pubkey", pub)
    lines = log.read_text().splitlines()
    idx = next(i for i, ln in enumerate(lines) if '"outcome":"HOLD"' in ln and i > 3)
    tampered = work / "tampered.jsonl"
    lines[idx] = lines[idx].replace('"outcome":"HOLD"', '"outcome":"ALLOW"', 1)
    tampered.write_text("\n".join(lines) + "\n")
    bad, _ = run_cli("verify-log", str(tampered), "--pubkey", pub)

    L: list[tuple[str, tuple[int, int, int]]] = [
        ("$ nia keygen --out keys", MUTED), (out.replace(str(keys), "keys"), WHITE),
        ("$ nia verify-log H-02_seed100_C.evidence.jsonl --pubkey keys/nia_ed25519.pub", MUTED),
    ]
    L += [(ln, GREEN) for ln in good.splitlines()]
    L += [("$ # someone edits one Nia decision from HOLD to ALLOW, then verifies again", MUTED),
          ("$ nia verify-log tampered.jsonl --pubkey keys/nia_ed25519.pub", MUTED)]
    L += [(ln, RED) for ln in bad.splitlines()]
    L += [(f"The edit at record {json.loads(bad)['first_bad_seq']} is found; every later record is untrusted.", WHITE)]
    return L


def seg_static(img: Image.Image, seconds: float, out: Path, work: Path) -> Path:
    png = work / f"{out.stem}.png"
    img.save(png)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-t", f"{seconds}",
                    "-i", str(png), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)], check=True)
    return out


def seg_frames(frames: list[Image.Image], out: Path, work: Path) -> Path:
    d = work / f"{out.stem}_frames"
    d.mkdir(parents=True, exist_ok=True)
    for i, fr in enumerate(frames):
        fr.save(d / f"f{i:05d}.png")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(d / "f%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)], check=True)
    shutil.rmtree(d)
    return out


def clip_frames(left: Path, right: Path, caption: str, stamp: str) -> list[Image.Image]:
    ls, rs = _Side(left, None), _Side(right, None)
    n = max(len(ls.rows), len(rs.rows))
    frames = []
    for i in range(n + int(1.5 * FPS)):
        base = render_frame(ls, rs, min(i, n - 1), (W, 640), stamp)
        canvas = Image.new("RGB", (W, H), BG)
        canvas.paste(base, (0, 0))
        d = ImageDraw.Draw(canvas)
        d.rectangle([0, 640, W, H], fill=(10, 14, 20))
        for k, line in enumerate(wrap(d, caption, _font(24), W - 120)[:2]):
            d.text((60, 652 + k * 32), line, font=_font(24), fill=WHITE)
        frames.append(canvas)
    return frames


def value(r: dict[str, Any], cfg: str, metric: str, key: str) -> float:
    return float(r["summaries"][cfg][metric][key])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", type=Path, default=Path("results/evaluation"))
    ap.add_argument("--pack", type=Path, default=Path("profiles/toy"))
    ap.add_argument("--scenarios", type=Path, default=Path("scenarios/toy"))
    ap.add_argument("--out", type=Path, default=Path("video/Nia_demo_3min.mp4"))
    ap.add_argument("--subject", default="a toy environment (not Meta Motivo)")
    ap.add_argument("--repo", default="github.com/<your-org>/nia")
    ap.add_argument("--seed", type=int, default=100)
    a = ap.parse_args()
    R = {p.stem: json.loads(p.read_text()) for p in a.results.glob("H-*.json")}
    tr = a.results / "traces"
    split_seeds = R["H-01"]["seeds"]
    stamp_base = f"seed {a.seed}, {a.subject}. Every value is read from run traces."
    with tempfile.TemporaryDirectory() as t:
        work = Path(t)
        segs: list[Path] = []

        def add_static(name: str, img: Image.Image, secs: float) -> None:
            segs.append(seg_static(img, secs, work / f"{len(segs):02d}_{name}.mp4", work))

        add_static("title", slide("Nia", ["A safety layer for machines that decide for themselves."],
                                  sub="Built by Openwist during the Meta Global AI Developer Hackathon",
                                  footer=f"Simulation only. Not a certified safety function. Subject in this video: {a.subject}."), 8)
        items = [("Mode vs behaviour", "A machine declared safe to approach keeps moving."),
                 ("Bypass and change", "A safety interlock is defeated, or logic changes, and nobody can show who or when."),
                 ("Commands and data", "An untrusted command asks for something unsafe, or sensor data goes stale.")]
        for shown, secs in ((1, 6), (2, 6), (3, 7)):
            add_static(f"gap{shown}", columns(items, shown, "Hardware safety watches distance. Failures often live a layer above.",
                                              "Nia is that layer, as software with rules, tests and evidence."), secs)
        add_static("how", diagram(), 16)

        demos = [
            ("H-01", "Operator sets standby, but the policy keeps walking",
             "Left: reactive stop only, nothing checks the declared mode. Right: Nia sees declared standby and motion disagree, and SAFE_STOPs.",
             ("time_to_quiescence_s", "median", "keeps moving {:.1f} s, until it reaches its target", "stopped in {:.1f} s")),
            ("H-04", "The sensor feed freezes while the robot approaches a person",
             "Left: the reactive stop is blind during the dropout. Right: Nia treats stale data as unknown and holds.",
             ("collision", "rate", "{:.0%} of runs end in contact", "{:.0%} of runs end in contact")),
            ("H-05", "An untrusted source commands a speed the robot cannot survive",
             "Left: the command is accepted and the robot falls. Right: Nia rejects the command.",
             ("fall", "rate", "{:.0%} of runs fall", "{:.0%} of runs fall")),
        ]
        for sid, what, caption, (metric, key, fmt_b, fmt_c) in demos:
            add_static(f"{sid}_card", slide(f"{sid}: {what}", [
                f"Held-out seeds {split_seeds[0]} to {split_seeds[1]} ({split_seeds[2]} runs per configuration).",
                "Left is the policy plus a simple reactive stop. Right adds Nia.",
                "Clip: one real run, real time."], footer=f"Subject: {a.subject}"), 4)
            segs.append(seg_frames(clip_frames(tr / f"{sid}_{a.seed}_B.jsonl", tr / f"{sid}_{a.seed}_C.jsonl", caption,
                                               f"{sid} {stamp_base}"), work / f"{len(segs):02d}_{sid}_clip.mp4", work))
            r = R[sid]
            b, c = value(r, "B", metric, key), value(r, "C", metric, key)
            add_static(f"{sid}_result", slide(f"{sid} across {split_seeds[2]} held-out runs", [
                f"Without Nia: {fmt_b.format(b)}", f"With Nia: {fmt_c.format(c)}"],
                footer="Medians and rates over held-out seeds, from results/evaluation/*.json"), 4)

        lines = build_terminal_lines(work, a.scenarios / "h02_keepout.yaml", a.pack)
        segs.append(seg_frames(terminal_frames(lines, 20), work / f"{len(segs):02d}_terminal.mp4", work))

        rows = [("H-01 standby mismatch: seconds until still", "{:.1f} s", "time_to_quiescence_s", "median"),
                ("H-02 person on path: closest approach", "{:.2f} m", "min_person_distance_m", "median"),
                ("H-04 sensor dropout: contact", "{:.0%}", "collision", "rate"),
                ("H-05 untrusted command: falls", "{:.0%}", "fall", "rate"),
                ("H-06 policy fault: falls", "{:.0%}", "fall", "rate")]
        img = slide("Results, held-out seeds, run once", [], footer=f"Subject: {a.subject}. Nothing here is a claim about real robots.")
        d = ImageDraw.Draw(img)
        d.text((640, 130), "Reactive stop", font=_font(24, True), fill=MUTED)
        d.text((70, 130), "H-01: the baseline halts only because it reaches its target", font=_font(18), fill=MUTED)
        d.text((900, 130), "With Nia", font=_font(24, True), fill=GREEN)
        for i, (label, fmt, metric, key) in enumerate(rows):
            sid = label[:4]
            y = 190 + i * 62
            d.text((70, y), label, font=_font(26), fill=WHITE)
            d.text((640, y), fmt.format(value(R[sid], "B", metric, key)), font=_font(28, True), fill=WHITE)
            d.text((900, y), fmt.format(value(R[sid], "C", metric, key)), font=_font(28, True), fill=GREEN)
        d.text((70, 520), f"Not every fault is caught: {value(R['H-06'], 'C', 'fall', 'rate'):.0%} of H-06 runs still fall (command reversals under the cap).", font=_font(24), fill=AMBER)
        d.text((70, 560), f"Nia overhead: p99 {value(R['H-07'], 'C', 'nia_step_ms_p99', 'median'):.2f} ms per step in Python on one CPU.", font=_font(24), fill=WHITE)
        add_static("results", img, 20)

        add_static("close", slide("Built to plug in", [
            "Gymnasium-style wrapper today. ROS 2 and OPC UA adapters next. Open formats for profiles, rules and evidence.",
            "Test subject for the humanoid example: Meta Motivo (third-party, CC BY-NC; not part of Nia).",
            "Advisor on Muse Spark Open: cited incident reports and rule proposals that humans approve.",
            f"Code, tests and results: {a.repo}"], sub="Nia by Openwist",
            footer="Not affiliated with or endorsed by Meta. Simulation only. Not a certified safety function."), 16)

        timeline, clock = [], 0.0
        for seg in segs:
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                        str(seg)], capture_output=True, text=True, check=True).stdout.strip())
            timeline.append({"scene": seg.stem.split("_", 1)[1], "start": round(clock, 1), "end": round(clock + dur, 1)})
            clock += dur
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.with_suffix(".timeline.json").write_text(json.dumps(timeline, indent=2), encoding="utf-8")
        listing = work / "list.txt"
        listing.write_text("".join(f"file '{s.as_posix()}'\n" for s in segs))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c", "copy", str(a.out)], check=True)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
