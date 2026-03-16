"""SketchTune CLI — Typer-based command interface."""

from __future__ import annotations

import logging
import platform
import subprocess
import sys
from pathlib import Path

import typer

app = typer.Typer(
    name="sketchtune",
    help="Text-first music sketching system.",
    no_args_is_help=True,
)


def _setup_logging(verbose: bool = False) -> None:
    """Configure logging output."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        handlers=[logging.StreamHandler()],
    )


def _open_file(path: Path) -> None:
    """Open a file with the system default application."""
    system = platform.system()
    try:
        if system == "Darwin":
            subprocess.run(["open", str(path)], check=True)
        elif system == "Windows":
            subprocess.run(["start", "", str(path)], shell=True, check=True)
        else:
            subprocess.run(["xdg-open", str(path)], check=True)
    except Exception as e:
        typer.echo(f"Could not open file: {e}")


@app.command()
def render(
    path: Path = typer.Argument(..., help="Path to .stune file"),
    format: str = typer.Option("wav", "--format", "-f", help="Output format: wav, mp3, ogg"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output file path"),
    open_file: bool = typer.Option(False, "--open", help="Open output file after render"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Verbose logging"),
) -> None:
    """Render a .stune file to audio."""
    _setup_logging(verbose)

    if not path.exists():
        typer.echo(f"Error: File not found: {path}")
        raise typer.Exit(1)

    from sketchtune.engine import render as engine_render

    try:
        result = engine_render(path, output, format)
        typer.echo(f"Rendered: {result}")
        if open_file:
            _open_file(result)
    except Exception as e:
        typer.echo(f"Error: {e}")
        raise typer.Exit(1)


@app.command()
def validate(
    path: Path = typer.Argument(..., help="Path to .stune file"),
) -> None:
    """Validate a .stune file against the schema without rendering."""
    from sketchtune.schema import load_stune

    if not path.exists():
        typer.echo(f"Error: File not found: {path}")
        raise typer.Exit(1)

    try:
        stune = load_stune(path)
        typer.echo(f"Valid: {stune.title} ({stune.measures} bars, {stune.bpm}bpm, {stune.key})")
    except Exception as e:
        typer.echo(f"Invalid: {e}")
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Config commands
# ---------------------------------------------------------------------------

config_app = typer.Typer(name="config", help="Manage SketchTune configuration.", no_args_is_help=True)
app.add_typer(config_app)


@config_app.command("show")
def config_show_cmd() -> None:
    """Print current configuration with active/available options."""
    from sketchtune.providers import config_show

    typer.echo(config_show())


@config_app.command("set")
def config_set_cmd(
    key: str = typer.Argument(..., help="Dot-path key (e.g. synth.soundfont)"),
    value: str = typer.Argument(..., help="Value to set"),
) -> None:
    """Update a config value (e.g. sketchtune config set synth.soundfont generaluser-gs)."""
    from sketchtune.providers import config_set

    try:
        config_set(key, value)
        typer.echo(f"Set {key} = {value}")
    except ValueError as e:
        typer.echo(f"Error: {e}")
        raise typer.Exit(1)


@config_app.command("path")
def config_path_cmd() -> None:
    """Print config file location."""
    from sketchtune.providers import CONFIG_FILE

    typer.echo(str(CONFIG_FILE))


# ---------------------------------------------------------------------------
# Upgrade commands
# ---------------------------------------------------------------------------

upgrade_app = typer.Typer(name="upgrade", help="Download and install provider upgrades.", no_args_is_help=True)
app.add_typer(upgrade_app)


@upgrade_app.command("soundfont")
def upgrade_soundfont_cmd(
    soundfont_id: str = typer.Argument(..., help="Soundfont ID (e.g. generaluser-gs)"),
    set_default: bool = typer.Option(True, "--set-default/--no-set-default", help="Set as default after install"),
) -> None:
    """Download and install a soundfont from the registry."""
    _setup_logging(verbose=True)
    from sketchtune.providers import config_set, download_soundfont

    try:
        dest = download_soundfont(soundfont_id)
        typer.echo(f"Installed: {dest}")
        if set_default:
            config_set("synth.soundfont", soundfont_id)
            typer.echo(f"Set synth.soundfont = {soundfont_id}")
    except ValueError as e:
        typer.echo(f"Error: {e}")
        raise typer.Exit(1)
    except Exception as e:
        typer.echo(f"Download failed: {e}")
        raise typer.Exit(1)


@app.command("patterns")
def list_patterns() -> None:
    """List all available built-in pattern presets."""
    from sketchtune.resolvers.pattern import DRUM_PATTERNS

    typer.echo("Available drum patterns:")
    typer.echo()
    descriptions = {
        "basic-rock": "Four-on-floor rock drums",
        "reggae-skank": "Offbeat reggae drum pattern (one drop)",
        "full-rock": "Full rock kit with syncopated kick and crash",
        "hihat-only": "Minimal hi-hat eighth-note loop",
        "brushed-jazz": "Jazz brush kit with ride triplets",
        "trap": "Trap hi-hats + 808 kick",
        "breakdown": "Sparse, half-time feel",
    }
    for pattern_id in sorted(DRUM_PATTERNS.keys()):
        desc = descriptions.get(pattern_id, "")
        typer.echo(f"  pattern:{pattern_id:<16} {desc}")


if __name__ == "__main__":
    app()
