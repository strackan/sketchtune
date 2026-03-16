"""Pattern resolver — generates MIDI from chord shorthand or built-in presets, renders to WAV via FluidSynth."""

from __future__ import annotations

import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pretty_midi

from sketchtune import cache
from sketchtune.schema import PatternTrack

logger = logging.getLogger(__name__)

# Chord/note definitions

NOTE_TO_MIDI = {
    "C": 0, "C#": 1, "Db": 1,
    "D": 2, "D#": 3, "Eb": 3,
    "E": 4,
    "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8,
    "A": 9, "A#": 10, "Bb": 10,
    "B": 11,
}

# Intervals from root for chord types
CHORD_INTERVALS = {
    "major": [0, 4, 7],
    "minor": [0, 3, 7],
    "dim": [0, 3, 6],
    "aug": [0, 4, 8],
    "sus2": [0, 2, 7],
    "sus4": [0, 5, 7],
    "7": [0, 4, 7, 10],
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
}


def parse_chord(symbol: str) -> tuple[str, str]:
    """Parse a chord symbol into (root_note, quality).

    Examples: 'Am' -> ('A', 'minor'), 'C' -> ('C', 'major'), 'F#m' -> ('F#', 'minor')
    """
    symbol = symbol.strip()
    # Try two-char root first (e.g. F#, Bb)
    if len(symbol) >= 2 and symbol[1] in ("#", "b"):
        root = symbol[:2]
        suffix = symbol[2:]
    else:
        root = symbol[0]
        suffix = symbol[1:]

    if root not in NOTE_TO_MIDI:
        raise ValueError(f"Unknown root note '{root}' in chord '{symbol}'")

    quality_map = {
        "": "major",
        "m": "minor",
        "min": "minor",
        "dim": "dim",
        "aug": "aug",
        "sus2": "sus2",
        "sus4": "sus4",
        "7": "7",
        "maj7": "maj7",
        "m7": "m7",
    }

    quality = quality_map.get(suffix)
    if quality is None:
        raise ValueError(f"Unknown chord quality '{suffix}' in chord '{symbol}'")

    return root, quality


def chord_to_midi_notes(symbol: str, octave: int = 3) -> list[int]:
    """Convert a chord symbol to a list of MIDI note numbers."""
    root, quality = parse_chord(symbol)
    base = NOTE_TO_MIDI[root] + (octave + 1) * 12  # MIDI octave convention
    intervals = CHORD_INTERVALS[quality]
    return [base + i for i in intervals]


def parse_chord_progression(chords_str: str) -> list[str]:
    """Parse a chord shorthand string into individual chord symbols.

    Example: 'Am G F E' -> ['Am', 'G', 'F', 'E']
    """
    return chords_str.strip().split()


@dataclass
class RenderContext:
    """Context passed to resolvers during rendering."""

    bpm: int
    key: str
    time_signature: str
    measures: int
    genre: str | None
    project_root: Path
    soundfont: Path


# Built-in drum patterns as (note, beat_position) pairs
# General MIDI drum map: 36=kick, 38=snare, 42=closed-hh, 46=open-hh, 49=crash, 51=ride
DRUM_PATTERNS: dict[str, list[tuple[int, float, float]]] = {
    "basic-rock": [
        # (midi_note, start_beat, duration_beats)
        (36, 0.0, 0.5), (36, 2.0, 0.5),  # kick on 1 and 3
        (38, 1.0, 0.5), (38, 3.0, 0.5),  # snare on 2 and 4
        (42, 0.0, 0.25), (42, 0.5, 0.25), (42, 1.0, 0.25), (42, 1.5, 0.25),  # hh eighth notes
        (42, 2.0, 0.25), (42, 2.5, 0.25), (42, 3.0, 0.25), (42, 3.5, 0.25),
    ],
    "reggae-skank": [
        (36, 2.0, 0.5),  # kick on 3 (one drop)
        (38, 2.0, 0.25),  # snare with kick
        (42, 0.5, 0.25), (42, 1.5, 0.25), (42, 2.5, 0.25), (42, 3.5, 0.25),  # offbeat hh
    ],
    "full-rock": [
        (36, 0.0, 0.5), (36, 1.5, 0.5), (36, 2.0, 0.5), (36, 3.5, 0.5),  # syncopated kick
        (38, 1.0, 0.5), (38, 3.0, 0.5),  # snare
        (42, 0.0, 0.25), (42, 0.5, 0.25), (42, 1.0, 0.25), (42, 1.5, 0.25),
        (42, 2.0, 0.25), (42, 2.5, 0.25), (42, 3.0, 0.25), (42, 3.5, 0.25),
        (49, 0.0, 1.0),  # crash on 1
    ],
    "hihat-only": [
        (42, 0.0, 0.25), (42, 0.5, 0.25), (42, 1.0, 0.25), (42, 1.5, 0.25),
        (42, 2.0, 0.25), (42, 2.5, 0.25), (42, 3.0, 0.25), (42, 3.5, 0.25),
    ],
    "brushed-jazz": [
        (36, 0.0, 0.5), (36, 2.5, 0.5),  # soft kick
        (38, 1.0, 0.3), (38, 3.0, 0.3),  # brush snare
        (51, 0.0, 0.33), (51, 0.67, 0.33), (51, 1.0, 0.33),  # ride triplets
        (51, 2.0, 0.33), (51, 2.67, 0.33), (51, 3.0, 0.33),
    ],
    "trap": [
        (36, 0.0, 0.75),  # 808 kick (long)
        (38, 1.0, 0.25), (38, 3.0, 0.25),  # clap
        (42, 0.0, 0.125), (42, 0.25, 0.125), (42, 0.5, 0.125), (42, 0.75, 0.125),
        (42, 1.0, 0.125), (42, 1.25, 0.125), (42, 1.5, 0.125), (42, 1.75, 0.125),
        (42, 2.0, 0.125), (42, 2.25, 0.125), (42, 2.5, 0.125), (42, 2.75, 0.125),
        (42, 3.0, 0.125), (42, 3.25, 0.125), (42, 3.5, 0.125), (42, 3.75, 0.125),
    ],
    "breakdown": [
        (36, 0.0, 1.0),  # kick on 1 only
        (38, 2.0, 0.5),  # snare on 3
        (46, 3.5, 0.5),  # open hh pickup
    ],
}

# MIDI program numbers for common instruments
INSTRUMENT_PROGRAMS = {
    "bass": 33,       # Fingered Bass
    "guitar": 25,     # Acoustic Guitar (steel)
    "chords": 0,      # Acoustic Grand Piano
    "keys": 0,        # Piano
    "piano": 0,       # Piano
    "strings": 48,    # String Ensemble
    "synth": 80,      # Square Lead
    "pad": 89,        # Warm Pad
}


def _guess_instrument_program(track_name: str, track: PatternTrack) -> int:
    """Guess a General MIDI program number from the track name."""
    if track.instrument != 0:
        return track.instrument
    name_lower = track_name.lower()
    for keyword, program in INSTRUMENT_PROGRAMS.items():
        if keyword in name_lower:
            return program
    return 0  # Piano default


def _generate_chord_midi(
    track: PatternTrack,
    track_name: str,
    ctx: RenderContext,
) -> pretty_midi.PrettyMIDI:
    """Generate a MIDI file from a chord progression."""
    chords = parse_chord_progression(track.chords)
    beats_per_bar = int(ctx.time_signature.split("/")[0])
    seconds_per_beat = 60.0 / ctx.bpm
    total_beats = ctx.measures * beats_per_bar

    # Distribute chords evenly across measures
    beats_per_chord = total_beats / len(chords)

    midi = pretty_midi.PrettyMIDI(initial_tempo=ctx.bpm)
    program = _guess_instrument_program(track_name, track)
    instrument = pretty_midi.Instrument(program=program, is_drum=False)

    voicing = track.voicing
    octave = track.octave

    for i, chord_sym in enumerate(chords):
        start_beat = i * beats_per_chord
        end_beat = start_beat + beats_per_chord
        start_time = start_beat * seconds_per_beat
        end_time = end_beat * seconds_per_beat

        if voicing == "root-only":
            root, _ = parse_chord(chord_sym)
            notes = [NOTE_TO_MIDI[root] + (octave + 1) * 12]
        elif voicing == "power-chords":
            root, _ = parse_chord(chord_sym)
            base = NOTE_TO_MIDI[root] + (octave + 1) * 12
            notes = [base, base + 7]
        else:
            # triad (default)
            notes = chord_to_midi_notes(chord_sym, octave)

        for note_num in notes:
            note = pretty_midi.Note(
                velocity=90,
                pitch=note_num,
                start=start_time,
                end=end_time,
            )
            instrument.notes.append(note)

    midi.instruments.append(instrument)
    return midi


def _generate_drum_midi(preset: str, ctx: RenderContext) -> pretty_midi.PrettyMIDI:
    """Generate a MIDI file from a built-in drum pattern preset."""
    pattern = DRUM_PATTERNS.get(preset)
    if pattern is None:
        available = ", ".join(sorted(DRUM_PATTERNS.keys()))
        raise ValueError(f"Unknown drum pattern '{preset}'. Available: {available}")

    beats_per_bar = int(ctx.time_signature.split("/")[0])
    seconds_per_beat = 60.0 / ctx.bpm

    midi = pretty_midi.PrettyMIDI(initial_tempo=ctx.bpm)
    drum = pretty_midi.Instrument(program=0, is_drum=True)

    # Repeat the pattern for each bar
    for bar in range(ctx.measures):
        bar_offset = bar * beats_per_bar * seconds_per_beat
        for note_num, start_beat, dur_beats in pattern:
            start = bar_offset + start_beat * seconds_per_beat
            end = start + dur_beats * seconds_per_beat
            note = pretty_midi.Note(
                velocity=100,
                pitch=note_num,
                start=start,
                end=end,
            )
            drum.notes.append(note)

    midi.instruments.append(drum)
    return midi


def midi_to_wav(midi: pretty_midi.PrettyMIDI, soundfont: Path, output: Path) -> Path:
    """Render a PrettyMIDI object to WAV using FluidSynth."""
    # Write MIDI to temp file, then synthesize
    with tempfile.NamedTemporaryFile(suffix=".mid", delete=False) as tmp:
        midi.write(tmp.name)
        tmp_path = Path(tmp.name)

    try:
        import fluidsynth

        fs = fluidsynth.Synth(samplerate=44100.0)
        sfid = fs.sfload(str(soundfont))
        fs.program_select(0, sfid, 0, 0)

        # Use fluidsynth to render MIDI file to raw audio
        audio = midi.fluidsynth(fs=str(soundfont), sf2_path=str(soundfont))
    except (ImportError, Exception):
        # Fallback: use pretty_midi's built-in fluidsynth synthesis
        logger.info("Using pretty_midi fluidsynth synthesis")
        audio = midi.fluidsynth(sf2_path=str(soundfont))

    # audio is a numpy array of float64 samples at 44100 Hz
    import numpy as np
    from pydub import AudioSegment

    # Normalize to 16-bit range
    if audio.max() > 0:
        audio = audio / max(abs(audio.max()), abs(audio.min()))
    audio_16bit = (audio * 32767).astype(np.int16)

    # Create AudioSegment and export
    sound = AudioSegment(
        data=audio_16bit.tobytes(),
        sample_width=2,
        frame_rate=44100,
        channels=1,
    )
    # Convert to stereo
    sound = sound.set_channels(2)
    sound.export(str(output), format="wav")

    # Cleanup temp
    tmp_path.unlink(missing_ok=True)

    return output


def resolve(track: PatternTrack, track_name: str, ctx: RenderContext) -> Path:
    """Resolve a pattern track to a WAV file.

    Generates MIDI from chords or a preset, then renders via FluidSynth.
    """
    # Build cache key
    key_data = {
        "type": "pattern",
        "chords": track.chords,
        "preset": track.preset,
        "voicing": track.voicing,
        "octave": track.octave,
        "bpm": ctx.bpm,
        "measures": ctx.measures,
        "time_signature": ctx.time_signature,
        "track_name": track_name,
    }
    ck = cache.cache_key(str(key_data))

    cached = cache.get(ck)
    if cached is not None:
        logger.info("[resolver] %s -> pattern -> cache HIT", track_name)
        return cached

    logger.info("[resolver] %s -> pattern -> generating MIDI", track_name)

    # Generate MIDI
    if track.preset:
        midi = _generate_drum_midi(track.preset, ctx)
    else:
        midi = _generate_chord_midi(track, track_name, ctx)

    # Render MIDI -> WAV
    output = Path(tempfile.mkdtemp()) / f"{track_name}.wav"
    midi_to_wav(midi, ctx.soundfont, output)

    # Cache and return
    return cache.put(ck, output)
