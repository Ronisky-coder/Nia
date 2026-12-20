"""Command-line tools for offline data: ``nia replay`` and ``nia calibrate``."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from nia.data.calibrate import calibrate, write_calibration
from nia.data.inject import Injection
from nia.data.readers import load_replay_config
from nia.data.replay import replay, write_report
from nia.spec.loader import LoadError


def register(app: typer.Typer) -> None:
    @app.command("replay")
    def replay_cmd(
        config: Path = typer.Argument(..., help="Replay config (YAML): files and column mapping."),
        pack: Path = typer.Option(..., help="Profile folder (profile.yaml, rules.yaml, optional derived.yaml)."),
        out: Path = typer.Option(Path("results/replay"), help="Output folder."),
        stride: int = typer.Option(1, help="Use every Nth row (faster; derived rates use the real time gaps)."),
        max_episodes: int | None = typer.Option(None, help="Stop after this many episodes."),
        inject: str | None = typer.Option(None, help="Fault to inject to measure detection: spike, reversal, freeze."),
        inject_signal: str | None = typer.Option(None, help="Signal to corrupt (spike and reversal)."),
        inject_factor: float = typer.Option(3.0, help="Spike size as a multiple of the signal's episode maximum."),
        inject_steps: int = typer.Option(10, help="How many samples the fault lasts."),
        inject_seed: int = typer.Option(0, help="Seed for choosing where faults go."),
    ) -> None:
        """Shadow replay: what would Nia have flagged in these recordings? Nothing is enforced."""
        try:
            cfg = load_replay_config(config)
            injection = Injection(inject, inject_signal, inject_factor, inject_steps, inject_seed) if inject else None
            if injection:
                injection.validate()
            report = replay(cfg, pack, stride=stride, max_episodes=max_episodes, injection=injection)
            paths = write_report(report, out)
        except (LoadError, ValueError, OSError) as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=2) from exc
        n = len(report.results)
        flagged = sum(1 for r in report.results if r.would_intervene)
        typer.echo(f"{n} episodes replayed (stride {stride}); {flagged} would have triggered a hold or stronger.")
        for item in report.not_derived:
            typer.echo(f"  NOT DERIVED {item['signal']}: {item['reason']}")
        for item in report.not_checked:
            typer.echo(f"  NOT CHECKED {item['rule']}: {item['reason']}")
        for item in report.disabled_rules:
            typer.echo(f"  DISABLED {item['rule']}: {item['reason']}")
        for w in report.warnings:
            typer.echo(f"  warning: {w}")
        if report.injection:
            i = report.injection
            typer.echo(f"  injection '{i['kind']}': detected {i['detected']} of {i['eligible']} eligible "
                       f"(95% CI {i['detection_ci95']}); already flagged {i['already_flagged']}")
        typer.echo("wrote " + ", ".join(str(p) for p in paths))

    @app.command("calibrate")
    def calibrate_cmd(
        config: Path = typer.Argument(..., help="Replay config (YAML)."),
        signals: str = typer.Option(..., help="Comma-separated signals to calibrate (raw or derived)."),
        pack: Path | None = typer.Option(None, help="Profile folder whose derived.yaml defines derived signals."),
        out: Path = typer.Option(Path("results/calibration"), help="Output folder."),
        ratio: float = typer.Option(0.5, help="Share of episodes used for calibration (the rest evaluate)."),
        seed: int = typer.Option(0, help="Seed for the episode split."),
        stride: int = typer.Option(1, help="Use every Nth row."),
        max_episodes: int | None = typer.Option(None, help="Limit episodes per pass."),
        percentile_key: float = typer.Option(99.0, help="Percentile written to limits_measured.yaml."),
    ) -> None:
        """Measure typical envelopes from data, with an episode-level split. Output is labelled 'measured'."""
        try:
            cfg = load_replay_config(config)
            result = calibrate(cfg, [s.strip() for s in signals.split(",") if s.strip()], pack_dir=pack,
                               ratio=ratio, seed=seed, stride=stride, max_episodes=max_episodes,
                               percentiles=(95.0, percentile_key, 99.9))
            paths = write_calibration(result, out, str(percentile_key))
        except (LoadError, ValueError, OSError) as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(code=2) from exc
        sp = result["split"]
        typer.echo(f"calibration episodes {sp['calibration_episodes']}, "
                   f"evaluation episodes {sp['evaluation_episodes']}")
        for name, info in result["signals"].items():
            typer.echo(f"  {name}: {json.dumps(info['thresholds_per_sample'])}")
        typer.echo("wrote " + ", ".join(str(p) for p in paths))

    @app.command("lint")
    def lint_cmd(
        pack: Path = typer.Argument(..., help="Profile folder (profile.yaml, rules.yaml, optional derived.yaml)."),
        json_out: bool = typer.Option(False, "--json", help="Print findings as JSON."),
        strict: bool = typer.Option(False, help="Treat warnings as failures too."),
    ) -> None:
        """Check a profile pack for mistakes. Exit code 1 on errors (and on warnings with --strict)."""
        from nia.lint import lint_pack, sort_findings

        findings = sort_findings(lint_pack(pack))
        if json_out:
            typer.echo(json.dumps([f.as_dict() for f in findings], indent=2))
        else:
            for f in findings:
                typer.echo(f"{f.level:<7} {f.code}  {f.where}: {f.message}")
            counts = {lv: sum(1 for f in findings if f.level == lv) for lv in ("ERROR", "WARNING", "INFO")}
            typer.echo(f"{counts['ERROR']} errors, {counts['WARNING']} warnings, {counts['INFO']} notes in {pack}")
        if any(f.level == "ERROR" for f in findings) or (strict and any(f.level == "WARNING" for f in findings)):
            raise typer.Exit(code=1)

    @app.command("serve")
    def serve_cmd(
        stdio: bool = typer.Option(False, "--stdio", help="Talk JSON lines on standard input and output."),
    ) -> None:
        """Run the decision server (protocol nia-stdio/0). See docs/STDIO_PROTOCOL.md."""
        import sys

        from nia.serve import serve

        if not stdio:
            typer.echo("error: only --stdio is supported; run: nia serve --stdio", err=True)
            raise typer.Exit(code=2)
        utf8 = {"encoding": "utf-8"}
        for stream, kwargs in ((sys.stdin, utf8), (sys.stdout, {**utf8, "newline": "\n"})):
            reconfigure = getattr(stream, "reconfigure", None)
            if callable(reconfigure):
                reconfigure(**kwargs)
        raise typer.Exit(code=serve(sys.stdin, sys.stdout))
