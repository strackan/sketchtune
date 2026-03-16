"""Shared utilities for SketchTune."""

from __future__ import annotations

import re

from pydub import AudioSegment


def parse_trim(trim: str) -> tuple[float, float]:
    """Parse a trim string like '0:04-0:20' into (start_sec, end_sec).

    Format: m:ss-m:ss where m is minutes and ss is seconds.
    """
    if not re.match(r"^\d+:\d{2}-\d+:\d{2}$", trim):
        raise ValueError(f"Invalid trim format '{trim}'. Expected m:ss-m:ss (e.g. '0:04-0:20')")

    start_str, end_str = trim.split("-")

    def to_seconds(t: str) -> float:
        parts = t.split(":")
        return int(parts[0]) * 60 + int(parts[1])

    start = to_seconds(start_str)
    end = to_seconds(end_str)

    if end <= start:
        raise ValueError(f"Trim end ({end}s) must be after start ({start}s)")

    return start, end


def loop_to_duration(audio: AudioSegment, duration_sec: float) -> AudioSegment:
    """Loop audio until it fills the target duration, then trim exactly."""
    target_ms = int(duration_sec * 1000)
    if len(audio) == 0:
        return AudioSegment.silent(duration=target_ms)

    result = audio
    while len(result) < target_ms:
        result += audio
    return result[:target_ms]


def bars_to_seconds(bars: int, bpm: int, beats_per_bar: int = 4) -> float:
    """Convert a bar count to seconds given BPM and time signature."""
    beats = bars * beats_per_bar
    return beats * (60.0 / bpm)
