"""Phase 1 tests — schema validation, chord parsing, and basic rendering."""

from pathlib import Path

import pytest

from sketchtune.schema import (
    PatternTrack,
    StuneFile,
    load_stune,
    parse_track,
)
from sketchtune.resolvers.pattern import (
    chord_to_midi_notes,
    parse_chord,
    parse_chord_progression,
    _generate_chord_midi,
    _generate_drum_midi,
    RenderContext,
)
from sketchtune.utils import bars_to_seconds, parse_trim, loop_to_duration
from sketchtune.cache import cache_key

EXAMPLES_DIR = Path(__file__).parent.parent / "examples"


class TestSchema:
    """Tests for .stune schema validation."""

    def test_load_basic_stune(self):
        """Load examples/basic.stune and verify no validation errors."""
        stune = load_stune(EXAMPLES_DIR / "basic.stune")
        assert stune.title == "Phase 1 Test"
        assert stune.bpm == 90
        assert stune.key == "Am"
        assert stune.measures == 8
        assert len(stune.tracks) == 3

    def test_bpm_range(self):
        """BPM must be 20-300."""
        with pytest.raises(Exception):
            StuneFile(title="X", bpm=10, key="C", measures=4, tracks={"d": "C"})
        with pytest.raises(Exception):
            StuneFile(title="X", bpm=400, key="C", measures=4, tracks={"d": "C"})

    def test_invalid_key(self):
        """Invalid keys should be rejected."""
        with pytest.raises(Exception):
            StuneFile(title="X", bpm=120, key="Z#", measures=4, tracks={"d": "C"})

    def test_invalid_time_sig(self):
        """Bad time signature format should be rejected."""
        with pytest.raises(Exception):
            StuneFile(title="X", bpm=120, key="C", measures=4, time_signature="waltz", tracks={"d": "C"})

    def test_parse_track_shorthand(self):
        """Chord shorthand strings should parse to PatternTrack."""
        track = parse_track("bass", "Am G F E")
        assert isinstance(track, PatternTrack)
        assert track.chords == "Am G F E"

    def test_parse_track_pattern_prefix(self):
        """pattern: prefix should parse to PatternTrack with preset."""
        track = parse_track("drums", "pattern:basic-rock")
        assert isinstance(track, PatternTrack)
        assert track.preset == "basic-rock"

    def test_parse_track_dict(self):
        """Dict track configs should parse by type field."""
        track = parse_track("guitar", {
            "type": "pattern",
            "chords": "Am G",
            "voicing": "power-chords",
        })
        assert isinstance(track, PatternTrack)
        assert track.voicing == "power-chords"


class TestChordParsing:
    """Tests for chord parsing and MIDI note generation."""

    def test_parse_chord_progression(self):
        """'Am G F E' should parse to 4 chord symbols."""
        chords = parse_chord_progression("Am G F E")
        assert chords == ["Am", "G", "F", "E"]

    def test_parse_chord_major(self):
        """C -> ('C', 'major')."""
        root, quality = parse_chord("C")
        assert root == "C"
        assert quality == "major"

    def test_parse_chord_minor(self):
        """Am -> ('A', 'minor')."""
        root, quality = parse_chord("Am")
        assert root == "A"
        assert quality == "minor"

    def test_parse_chord_sharp(self):
        """F#m -> ('F#', 'minor')."""
        root, quality = parse_chord("F#m")
        assert root == "F#"
        assert quality == "minor"

    def test_chord_to_midi_notes(self):
        """Am at octave 3 should produce 3 MIDI notes."""
        notes = chord_to_midi_notes("Am", octave=3)
        assert len(notes) == 3
        # A3 = MIDI 57, C4 = 60, E4 = 64
        assert notes == [57, 60, 64]

    def test_chord_to_midi_notes_major(self):
        """C at octave 4 should produce C-E-G."""
        notes = chord_to_midi_notes("C", octave=4)
        assert len(notes) == 3
        # C5 = 72, E5 = 76, G5 = 79 (MIDI convention: octave+1)*12
        assert notes[0] == 60  # C4 in standard, but our formula: (4+1)*12 + 0 = 60
        # Actually let me recalculate: base = NOTE_TO_MIDI["C"] + (octave+1)*12 = 0 + 5*12 = 60
        # intervals: [0, 4, 7] -> [60, 64, 67]
        assert notes == [60, 64, 67]


class TestUtils:
    """Tests for utility functions."""

    def test_bars_to_seconds(self):
        """8 bars at 90bpm, 4/4 = 21.333 seconds."""
        secs = bars_to_seconds(8, 90, 4)
        assert abs(secs - 21.333) < 0.01

    def test_parse_trim_valid(self):
        """Valid trim strings should parse correctly."""
        start, end = parse_trim("0:04-0:20")
        assert start == 4.0
        assert end == 20.0

    def test_parse_trim_invalid(self):
        """Invalid trim strings should raise ValueError."""
        with pytest.raises(ValueError):
            parse_trim("bad")

    def test_cache_key_deterministic(self):
        """Same inputs should produce same cache key."""
        k1 = cache_key("hello", "world")
        k2 = cache_key("hello", "world")
        assert k1 == k2

    def test_cache_key_different(self):
        """Different inputs should produce different keys."""
        k1 = cache_key("hello")
        k2 = cache_key("world")
        assert k1 != k2


class TestMIDIGeneration:
    """Tests for MIDI generation (no audio rendering needed)."""

    def _make_ctx(self) -> RenderContext:
        return RenderContext(
            bpm=90,
            key="Am",
            time_signature="4/4",
            measures=8,
            genre=None,
            project_root=Path("."),
            soundfont=Path("soundfonts/general-midi.sf2"),
        )

    def test_chord_midi_generation(self):
        """Chord progression should produce a valid MIDI object."""
        track = PatternTrack(chords="Am G F E", voicing="triad", octave=3)
        ctx = self._make_ctx()
        midi = _generate_chord_midi(track, "bass", ctx)
        assert len(midi.instruments) == 1
        assert len(midi.instruments[0].notes) > 0

    def test_drum_midi_generation(self):
        """Drum preset should produce MIDI with drum notes."""
        ctx = self._make_ctx()
        midi = _generate_drum_midi("basic-rock", ctx)
        assert len(midi.instruments) == 1
        assert midi.instruments[0].is_drum
        # 8 bars × (2 kicks + 2 snares + 8 hihats) = 96 notes
        assert len(midi.instruments[0].notes) == 8 * 12

    def test_unknown_drum_pattern(self):
        """Unknown pattern names should raise ValueError."""
        ctx = self._make_ctx()
        with pytest.raises(ValueError, match="Unknown drum pattern"):
            _generate_drum_midi("nonexistent", ctx)
