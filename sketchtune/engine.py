"""Core render pipeline — validates, resolves tracks, mixes, and exports."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from sketchtune.mixer import export_audio, mix_stems
from sketchtune.providers import SketchTuneConfig, get_soundfont, load_config
from sketchtune.resolvers.pattern import RenderContext, resolve as resolve_pattern
from sketchtune.schema import PatternTrack, StuneFile, load_stune, parse_track
from sketchtune.utils import bars_to_seconds

logger = logging.getLogger(__name__)


def build_context(
    stune: StuneFile,
    project_root: Path,
    config: SketchTuneConfig | None = None,
) -> RenderContext:
    """Build a RenderContext from a StuneFile."""
    if config is None:
        config = load_config()
    return RenderContext(
        bpm=stune.bpm,
        key=stune.key,
        time_signature=stune.time_signature,
        measures=stune.measures,
        genre=stune.genre,
        project_root=project_root,
        soundfont=get_soundfont(config, project_root),
    )


def resolve_track(
    name: str,
    raw_config: PatternTrack | str | dict,
    ctx: RenderContext,
) -> Path:
    """Resolve a single track config to a WAV file path."""
    track = parse_track(name, raw_config)

    if isinstance(track, PatternTrack):
        return resolve_pattern(track, name, ctx)

    # Future phases will add more resolvers here
    raise NotImplementedError(f"Track type '{track.type}' not yet implemented (track: '{name}')")


def render(
    stune_path: Path,
    output_path: Path | None = None,
    fmt: str | None = None,
) -> Path:
    """Render a .stune file to audio.

    This is the main entry point for the render pipeline:
    1. Load and validate the .stune file
    2. Resolve each track to a WAV stem
    3. Mix all stems together
    4. Normalize and export
    """
    start_time = time.time()
    project_root = stune_path.parent.resolve()

    # 1. Load
    logger.info("[render] Loading: %s", stune_path)
    stune = load_stune(stune_path)
    logger.info(
        "[render] Starting render: %s (%d bars, %dbpm, %s)",
        stune.title, stune.measures, stune.bpm, stune.key,
    )

    # Build context
    ctx = build_context(stune, project_root)

    # Check soundfont exists
    if not ctx.soundfont.exists():
        raise FileNotFoundError(
            f"Soundfont not found: {ctx.soundfont}\n"
            f"Download a General MIDI soundfont (e.g. FluidR3_GM.sf2) and place it at:\n"
            f"  {project_root / 'soundfonts' / 'general-midi.sf2'}"
        )

    # 2. Resolve tracks
    stems: dict[str, Path] = {}
    for track_name, track_config in stune.tracks.items():
        stem_path = resolve_track(track_name, track_config, ctx)
        stems[track_name] = stem_path

    # 3. Mix
    beats_per_bar = int(stune.time_signature.split("/")[0])
    duration_sec = bars_to_seconds(stune.measures, stune.bpm, beats_per_bar)
    duration_ms = int(duration_sec * 1000)

    normalize_db = -3.0 if stune.output.normalize else None
    mixed = mix_stems(stems, duration_ms, normalize_db)

    # 4. Export
    output_fmt = fmt or stune.output.format
    if output_path is None:
        output_dir = project_root / "output"
        output_dir.mkdir(parents=True, exist_ok=True)
        safe_title = stune.title.lower().replace(" ", "-")
        output_path = output_dir / f"{safe_title}.{output_fmt}"

    result = export_audio(mixed, output_path, output_fmt, stune.output.bitrate)

    elapsed = time.time() - start_time
    logger.info("[output] Written: %s (%.1fs render time)", result, elapsed)
    return result
