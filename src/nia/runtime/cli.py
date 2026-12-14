"""Nia command-line interface (scaffold)."""

from __future__ import annotations

import json
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version
from pathlib import Path

import typer

app = typer.Typer(help="Nia: supervisory safety engine for machines that decide for themselves.")


def _nia_version() -> str:
    try:
        return pkg_version("nia-safety")
    except PackageNotFoundError:
        return "0.0.0+unknown"


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"nia {_nia_version()}")
        raise typer.Exit()


@app.callback()
def _callback(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Nia command-line interface."""


@app.command()
def decide(
    profile: Path = typer.Option(..., help="Profile directory (profile.yaml + rules.yaml)."),
    state: Path = typer.Option(..., help="JSON file: {signal: value}."),
    now_ms: int = typer.Option(..., help="Evaluation time in ms (signals are stamped now_ms - 10)."),
) -> None:
    """Evaluate one state against a rule pack and print the decision as JSON."""
    from nia.core.pack import load_pack
    from nia.core.state import SafetyState

    prof, engine = load_pack(profile)
    values = json.loads(state.read_text(encoding="utf-8"))
    st = SafetyState(prof, strict=False)
    for name, value in values.items():
        st.update(name, value, timestamp_ms=now_ms - 10)
    decision = engine.evaluate(st, now_ms, {"commands": {"pending": False}})
    typer.echo(json.dumps({
        "outcome": decision.outcome.value, "violated_rules": decision.violated_rules,
        "unknown_signals": decision.unknown_signals, "rule_results": decision.rule_results,
    }, indent=2))


@app.command("verify-log")
def verify_log_cmd(
    log: Path = typer.Argument(..., help="Evidence log (JSON Lines)."),
    pubkey: Path | None = typer.Option(None, help="Public key to check checkpoint signatures."),
) -> None:
    """Verify an evidence log. Exit code 1 if it was tampered with."""
    from nia.core.evidence import verify_log

    result = verify_log(log, pubkey)
    typer.echo(json.dumps(result.as_dict(), indent=2))
    if not result.ok:
        raise typer.Exit(code=1)


@app.command()
def keygen(out: Path = typer.Option(..., help="Directory OUTSIDE the repository for the keys.")) -> None:
    """Create an Ed25519 key pair for signing evidence. Never commit the private key."""
    from nia.core.evidence import generate_keypair

    out.mkdir(parents=True, exist_ok=True)
    priv, pub = out / "nia_ed25519.priv", out / "nia_ed25519.pub"
    generate_keypair(priv, pub)
    typer.echo(f"wrote {priv} (keep secret) and {pub}")


@app.command("eval")
def eval_cmd(
    scenarios: list[Path] = typer.Argument(..., help="Scenario YAML files or a directory."),
    pack: Path = typer.Option(Path("profiles/toy"), help="Profile directory for the toy backend."),
    seeds: str = typer.Option("0-19", help="Seeds, for example 0-19 or 100-199."),
    configs: str = typer.Option("A,B,C", help="Configurations to run."),
    out: Path = typer.Option(Path("results"), help="Output directory."),
    trace_seeds: str = typer.Option("0,1,2", help="Seeds whose traces are saved."),
    split: str = typer.Option("tuning", help="Label: tuning or evaluation."),
) -> None:
    """Run scenarios under configs A (policy alone), B (plus reactive stop), C (plus Nia)."""
    from nia.evaluation.runner import ToyBackend, evaluate_scenario, parse_seeds
    from nia.evaluation.scenario import load_scenario

    files: list[Path] = []
    for item in scenarios:
        files.extend(sorted(item.glob("*.yaml")) if item.is_dir() else [item])
    backend = ToyBackend(pack)
    failed = 0
    for path in files:
        sc = load_scenario(path)
        result = evaluate_scenario(
            backend, sc, parse_seeds(seeds), tuple(configs.split(",")), out_dir=out,
            trace_seeds=parse_seeds(trace_seeds), split=split,
        )
        verdicts = result["verdicts"]
        ok = all(v["passed"] for v in verdicts)
        failed += 0 if ok else 1
        typer.echo(f"{sc.id}: {'PASS' if ok else 'FAIL'} ({len(verdicts)} criteria)  {sc.title}")
    raise typer.Exit(code=1 if failed else 0)


profile_app = typer.Typer(help="Work with machine profiles.")
app.add_typer(profile_app, name="profile")


@profile_app.command("from-spec")
def profile_from_spec(
    spec: Path = typer.Argument(..., help="A RobotForge robot spec (JSON)."),
    out: Path = typer.Option(..., help="Folder for profile.yaml, rules.yaml and provenance.json."),
    max_speed: float | None = typer.Option(None, help="Top speed in m/s (not in the spec; rule omitted if absent)."),
    mu: float = typer.Option(0.4, help="Assumed tyre-floor friction."),
    reaction_time: float = typer.Option(0.2, help="Assumed reaction time in seconds."),
    force: bool = typer.Option(False, help="Overwrite an existing generated profile."),
) -> None:
    """Derive a Nia profile from a robot spec, with every limit labelled derived, assumed or input."""
    from nia.integrations.robotforge import Assumptions, write_pack

    try:
        data = json.loads(spec.read_text(encoding="utf-8"))
        d = write_pack(data, out, max_speed_mps=max_speed,
                       assumptions=Assumptions(mu=mu, reaction_time_s=reaction_time), force=force)
    except (OSError, ValueError) as exc:  # SpecError and JSON errors are ValueErrors
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    typer.echo(f"wrote {out} for '{d.robot}': {len(d.items)} limits, {len(d.not_derived)} not derived")
    for item in d.not_derived:
        typer.echo(f"  not derived: {item['name']}: {item['reason']}")
    for w in d.warnings:
        typer.echo(f"  warning: {w}")


@app.command()
def report(
    results: Path = typer.Argument(Path("results"), help="Directory with results JSON files."),
    out: Path | None = typer.Option(None, help="Write the Markdown here instead of printing."),
) -> None:
    """Summarise results files as Markdown (every number comes from the files)."""
    from nia.evaluation.report import render

    text = render(results)
    if out is None:
        typer.echo(text)
    else:
        out.write_text(text, encoding="utf-8")
        typer.echo(f"wrote {out}")


@app.command()
def compose(
    left: Path = typer.Option(..., help="Left trace (for example config B)."),
    right: Path = typer.Option(..., help="Right trace (for example config C)."),
    out: Path = typer.Option(..., help="Output .mp4."),
    left_frames: Path | None = typer.Option(None, help="Recorded frames directory (f00000.png...)."),
    right_frames: Path | None = typer.Option(None, help="Recorded frames directory."),
    size: str = typer.Option("1280x720", help="Video size, for example 1920x1080."),
    stamp: str = typer.Option("", help="Footer text; default names scenario and seed."),
) -> None:
    """Build the side-by-side evidence video from run traces (needs Pillow and ffmpeg)."""
    from nia.evaluation.compose import compose_video

    w, h = (int(x) for x in size.split("x"))
    n = compose_video(left, right, out, left_frames=left_frames, right_frames=right_frames,
                      size=(w, h), stamp=stamp)
    typer.echo(f"wrote {out} ({n} frames)")


def _wire_data_commands() -> None:
    from nia.runtime.data_cli import register

    register(app)


_wire_data_commands()


if __name__ == "__main__":
    app()
