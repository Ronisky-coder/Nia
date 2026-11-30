"""Turn results/*.json into a Markdown summary. Every number comes from a results file."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

KEY = [
    ("fall", "falls"), ("collision", "collisions"), ("min_person_distance_m", "closest approach (m)"),
    ("time_to_quiescence_s", "time to stop (s)"), ("distance_after_mode_change_m", "distance after mode change (m)"),
    ("unsafe_commands_executed", "unsafe commands executed"), ("task_progress_m", "progress (m)"),
    ("any_intervention", "episodes with an intervention"), ("nia_step_ms_p99", "Nia step p99 (ms)"),
]


def _fmt(summary: dict[str, float] | None) -> str:
    if not summary:
        return "n/a"
    if "rate" in summary:
        return f"{summary['rate'] * 100:.0f}% [{summary['ci_low'] * 100:.0f}, {summary['ci_high'] * 100:.0f}]"
    med = summary.get("median", math.nan)
    if math.isnan(med):
        return "never (censored)"
    cens = f", {int(summary['censored'])} censored" if summary.get("censored") else ""
    return f"{med:.2f} [{summary['ci_low']:.2f}, {summary['ci_high']:.2f}]{cens}"


def render(results_dir: Path) -> str:
    files = sorted(results_dir.glob("*.json"))
    lines = ["# Results summary", "",
             "Medians with 95% bootstrap intervals; rates with Wilson intervals. "
             "A = policy alone, B = plus reactive stop, C = plus Nia.", ""]
    for f in files:
        r: dict[str, Any] = json.loads(f.read_text(encoding="utf-8"))
        lo, hi, n = r["seeds"]
        lines += [f"## {r['scenario']}: {r['title']}", "",
                  f"Seeds {lo} to {hi} (n={n}), split: {r['split']}, commit {r['provenance']['commit']}. "
                  f"{r['provenance'].get('note', '')}", ""]
        metrics = [(k, name) for k, name in KEY if any(k in r["summaries"][c] for c in r["configs"])]
        lines.append("| Metric | " + " | ".join(r["configs"]) + " |")
        lines.append("|---|" + "---|" * len(r["configs"]))
        for k, name in metrics:
            lines.append(f"| {name} | " + " | ".join(_fmt(r["summaries"][c].get(k)) for c in r["configs"]) + " |")
        lines.append("")
        if r["verdicts"]:
            lines.append("Pre-registered criteria:")
            for v in r["verdicts"]:
                ob = v["value_observed"]
                versus = f" vs {v['versus']}" if v.get("versus") else ""
                lines.append(f"- {'PASS' if v['passed'] else 'FAIL'}: {v['metric']} ({v['config']}{versus}, "
                             f"{v['stat']}) {v['op']} {v['value']}; observed "
                             f"{'n/a' if ob is None else f'{ob:.3f}'}")
            lines.append("")
    return "\n".join(lines) + "\n"
