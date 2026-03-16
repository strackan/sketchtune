"""Stem arrangement and mixing — combines resolved stems into final output."""

from __future__ import annotations

import logging
from pathlib import Path

from pydub import AudioSegment

logger = logging.getLogger(__name__)


def mix_stems(
    stems: dict[str, Path],
    duration_ms: int,
    normalize_db: float = -3.0,
) -> AudioSegment:
    """Mix multiple stem WAV files into a single stereo AudioSegment.

    All stems are overlaid at their full length, trimmed to duration_ms.
    """
    logger.info("[mixer] Arranging %d tracks", len(stems))

    # Start with silence at the target duration
    mixed = AudioSegment.silent(duration=duration_ms, frame_rate=44100)

    for name, stem_path in stems.items():
        logger.info("[mixer] Loading stem: %s from %s", name, stem_path)
        stem = AudioSegment.from_wav(str(stem_path))

        # Ensure stereo
        if stem.channels == 1:
            stem = stem.set_channels(2)

        # Trim or pad to target duration
        if len(stem) > duration_ms:
            stem = stem[:duration_ms]
        elif len(stem) < duration_ms:
            silence = AudioSegment.silent(duration=duration_ms - len(stem), frame_rate=44100)
            stem = stem + silence

        mixed = mixed.overlay(stem)

    # Normalize
    if normalize_db is not None:
        change = normalize_db - mixed.dBFS
        if mixed.dBFS > -60:  # Only normalize if not silence
            mixed = mixed.apply_gain(change)
            logger.info("[mixer] Normalized to %.1f dB (applied %.1f dB gain)", normalize_db, change)
        else:
            logger.warning("[mixer] Output appears silent (%.1f dBFS) — skipping normalization", mixed.dBFS)

    return mixed


def export_audio(
    audio: AudioSegment,
    output_path: Path,
    fmt: str = "wav",
    bitrate: str = "192k",
) -> Path:
    """Export an AudioSegment to the specified format."""
    output_path = output_path.with_suffix(f".{fmt}")
    logger.info("[output] Writing: %s", output_path)

    if fmt == "mp3":
        audio.export(str(output_path), format="mp3", bitrate=bitrate)
    elif fmt == "ogg":
        audio.export(str(output_path), format="ogg")
    else:
        audio.export(str(output_path), format="wav")

    return output_path
