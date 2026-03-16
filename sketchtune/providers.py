"""Provider layer — configurable backends with sensible defaults."""

from __future__ import annotations

import logging
import shutil
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config directory
# ---------------------------------------------------------------------------

CONFIG_DIR = Path.home() / ".sketchtune"
CONFIG_FILE = CONFIG_DIR / "config.yaml"
SOUNDFONT_DIR = CONFIG_DIR / "soundfonts"

# ---------------------------------------------------------------------------
# Built-in soundfont registry
# ---------------------------------------------------------------------------

@dataclass
class SoundfontInfo:
    """Metadata for a known soundfont."""

    id: str
    name: str
    size: str
    url: str
    filename: str


SOUNDFONT_REGISTRY: dict[str, SoundfontInfo] = {
    "vintage-dreams": SoundfontInfo(
        id="vintage-dreams",
        name="VintageDreamsWaves v2",
        size="307K",
        url="https://github.com/FluidSynth/fluidsynth/raw/master/sf2/VintageDreamsWaves-v2.sf2",
        filename="VintageDreamsWaves-v2.sf2",
    ),
    "generaluser-gs": SoundfontInfo(
        id="generaluser-gs",
        name="GeneralUser GS v1.471",
        size="30MB",
        url="https://github.com/mrbumpy409/GeneralUser-GS/raw/master/GeneralUser%20GS%20v1.471.sf2",
        filename="GeneralUser-GS-v1.471.sf2",
    ),
}

# ---------------------------------------------------------------------------
# Config dataclasses
# ---------------------------------------------------------------------------

@dataclass
class SynthConfig:
    soundfont: str = "vintage-dreams"


@dataclass
class VoiceConfig:
    backend: str = "rvc"
    elevenlabs_api_key: str | None = None


@dataclass
class GenerationConfig:
    backend: str = "musicgen"
    suno_api_key: str | None = None


@dataclass
class SeparationConfig:
    backend: str = "demucs"
    model: str = "htdemucs"


@dataclass
class SamplesConfig:
    search_paths: list[str] = field(default_factory=lambda: ["./samples"])


@dataclass
class SketchTuneConfig:
    synth: SynthConfig = field(default_factory=SynthConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    generation: GenerationConfig = field(default_factory=GenerationConfig)
    separation: SeparationConfig = field(default_factory=SeparationConfig)
    samples: SamplesConfig = field(default_factory=SamplesConfig)


# ---------------------------------------------------------------------------
# Config loading / saving
# ---------------------------------------------------------------------------

def _parse_yaml(text: str) -> dict[str, Any]:
    """Parse YAML config. Uses PyYAML if available, falls back to simple parser."""
    try:
        import yaml
        return yaml.safe_load(text) or {}
    except ImportError:
        # Minimal YAML-subset parser for flat/nested key: value pairs
        result: dict[str, Any] = {}
        current_section: dict[str, Any] | None = None
        current_key: str | None = None
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            # Check if it's a list item
            if stripped.startswith("- "):
                val = stripped[2:].strip()
                if current_key and current_section is not None:
                    if not isinstance(current_section[current_key], list):
                        current_section[current_key] = []
                    current_section[current_key].append(val)
                continue
            if ":" in stripped:
                key, _, value = stripped.partition(":")
                key = key.strip()
                value = value.strip()
                # Remove inline comments
                if " #" in value:
                    value = value[:value.index(" #")].strip()
                if not value:
                    # Section header
                    result[key] = {}
                    current_section = result[key]
                    current_key = None
                elif not line.startswith(" ") and not line.startswith("\t"):
                    # Top-level key (treat as section)
                    result[key] = {}
                    current_section = result[key]
                    current_key = None
                else:
                    # Nested key
                    if current_section is not None:
                        current_section[key] = value
                        current_key = key
        return result


def _dump_yaml(data: dict[str, Any]) -> str:
    """Dump config dict to YAML string."""
    try:
        import yaml
        return yaml.dump(data, default_flow_style=False, sort_keys=False)
    except ImportError:
        lines: list[str] = []
        for section, values in data.items():
            lines.append(f"{section}:")
            if isinstance(values, dict):
                for k, v in values.items():
                    if isinstance(v, list):
                        lines.append(f"  {k}:")
                        for item in v:
                            lines.append(f"    - {item}")
                    elif v is None:
                        continue
                    else:
                        lines.append(f"  {k}: {v}")
            lines.append("")
        return "\n".join(lines) + "\n"


def _config_to_dict(config: SketchTuneConfig) -> dict[str, Any]:
    """Convert a SketchTuneConfig to a serializable dict (omitting None values)."""
    d: dict[str, Any] = {}
    d["synth"] = {"soundfont": config.synth.soundfont}
    voice: dict[str, Any] = {"backend": config.voice.backend}
    if config.voice.elevenlabs_api_key:
        voice["elevenlabs_api_key"] = config.voice.elevenlabs_api_key
    d["voice"] = voice
    gen: dict[str, Any] = {"backend": config.generation.backend}
    if config.generation.suno_api_key:
        gen["suno_api_key"] = config.generation.suno_api_key
    d["generation"] = gen
    d["separation"] = {"backend": config.separation.backend, "model": config.separation.model}
    d["samples"] = {"search_paths": config.samples.search_paths}
    return d


def load_config() -> SketchTuneConfig:
    """Load config from ~/.sketchtune/config.yaml, falling back to defaults."""
    if not CONFIG_FILE.exists():
        return SketchTuneConfig()

    try:
        text = CONFIG_FILE.read_text(encoding="utf-8")
        data = _parse_yaml(text)
    except Exception as e:
        logger.warning("Failed to parse config %s: %s — using defaults", CONFIG_FILE, e)
        return SketchTuneConfig()

    config = SketchTuneConfig()

    if "synth" in data and isinstance(data["synth"], dict):
        if "soundfont" in data["synth"]:
            config.synth.soundfont = data["synth"]["soundfont"]

    if "voice" in data and isinstance(data["voice"], dict):
        if "backend" in data["voice"]:
            config.voice.backend = data["voice"]["backend"]
        if "elevenlabs_api_key" in data["voice"]:
            config.voice.elevenlabs_api_key = data["voice"]["elevenlabs_api_key"]

    if "generation" in data and isinstance(data["generation"], dict):
        if "backend" in data["generation"]:
            config.generation.backend = data["generation"]["backend"]
        if "suno_api_key" in data["generation"]:
            config.generation.suno_api_key = data["generation"]["suno_api_key"]

    if "separation" in data and isinstance(data["separation"], dict):
        if "backend" in data["separation"]:
            config.separation.backend = data["separation"]["backend"]
        if "model" in data["separation"]:
            config.separation.model = data["separation"]["model"]

    if "samples" in data and isinstance(data["samples"], dict):
        if "search_paths" in data["samples"]:
            paths = data["samples"]["search_paths"]
            if isinstance(paths, list):
                config.samples.search_paths = paths

    return config


def save_config(config: SketchTuneConfig) -> Path:
    """Save config to ~/.sketchtune/config.yaml."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = _config_to_dict(config)
    text = _dump_yaml(data)
    CONFIG_FILE.write_text(text, encoding="utf-8")
    return CONFIG_FILE


# ---------------------------------------------------------------------------
# Soundfont resolution
# ---------------------------------------------------------------------------

def get_soundfont(config: SketchTuneConfig, project_root: Path) -> Path:
    """Resolve the configured soundfont to an actual file path.

    Resolution order:
    1. If the config value is an absolute path or relative path to an existing file, use it.
    2. If it matches a registry ID, look in ~/.sketchtune/soundfonts/.
    3. Fall back to project-local soundfonts/ directory.
    4. Walk up to repo root looking for soundfonts/.
    5. Check common system paths.
    """
    sf_value = config.synth.soundfont

    # 1. Direct path (absolute or relative)
    direct = Path(sf_value)
    if direct.is_absolute() and direct.exists():
        return direct
    # Relative to project root
    relative = project_root / sf_value
    if relative.exists():
        return relative

    # 2. Registry ID -> ~/.sketchtune/soundfonts/
    if sf_value in SOUNDFONT_REGISTRY:
        info = SOUNDFONT_REGISTRY[sf_value]
        installed = SOUNDFONT_DIR / info.filename
        if installed.exists():
            return installed

    # 3. Project-local soundfont
    local = project_root / "soundfonts" / "general-midi.sf2"
    if local.exists():
        return local

    # 4. Walk up to repo root
    candidate = project_root
    for _ in range(10):
        sf = candidate / "soundfonts" / "general-midi.sf2"
        if sf.exists():
            return sf
        if (candidate / "pyproject.toml").exists() or (candidate / ".git").exists():
            sf = candidate / "soundfonts" / "general-midi.sf2"
            return sf  # May not exist yet, but it's the right place
        parent = candidate.parent
        if parent == candidate:
            break
        candidate = parent

    # 5. Common system paths
    system_paths = [
        Path("/usr/share/sounds/sf2/FluidR3_GM.sf2"),
        Path("/usr/share/soundfonts/FluidR3_GM.sf2"),
        Path("/usr/local/share/fluidsynth/FluidR3_GM.sf2"),
    ]
    for p in system_paths:
        if p.exists():
            return p

    # Fall back to project path (will error later if missing)
    return local


# ---------------------------------------------------------------------------
# Soundfont download / upgrade
# ---------------------------------------------------------------------------

def download_soundfont(soundfont_id: str, progress: bool = True) -> Path:
    """Download a soundfont from the registry and install to ~/.sketchtune/soundfonts/."""
    if soundfont_id not in SOUNDFONT_REGISTRY:
        available = ", ".join(sorted(SOUNDFONT_REGISTRY.keys()))
        raise ValueError(f"Unknown soundfont '{soundfont_id}'. Available: {available}")

    info = SOUNDFONT_REGISTRY[soundfont_id]
    SOUNDFONT_DIR.mkdir(parents=True, exist_ok=True)
    dest = SOUNDFONT_DIR / info.filename

    if dest.exists():
        logger.info("Soundfont already installed: %s", dest)
        return dest

    logger.info("Downloading %s (%s) ...", info.name, info.size)
    tmp = dest.with_suffix(".tmp")
    try:
        urllib.request.urlretrieve(info.url, str(tmp))
        shutil.move(str(tmp), str(dest))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise

    logger.info("Installed: %s", dest)
    return dest


# ---------------------------------------------------------------------------
# Config mutation helpers
# ---------------------------------------------------------------------------

def config_set(dot_key: str, value: str) -> SketchTuneConfig:
    """Set a config value by dot-path (e.g. 'synth.soundfont') and save."""
    config = load_config()
    parts = dot_key.split(".", 1)
    if len(parts) != 2:
        raise ValueError(f"Key must be <section>.<field> (e.g. synth.soundfont), got '{dot_key}'")

    section, key = parts
    section_map = {
        "synth": config.synth,
        "voice": config.voice,
        "generation": config.generation,
        "separation": config.separation,
        "samples": config.samples,
    }

    obj = section_map.get(section)
    if obj is None:
        raise ValueError(f"Unknown config section '{section}'. Available: {', '.join(section_map)}")

    if not hasattr(obj, key):
        raise ValueError(f"Unknown key '{key}' in section '{section}'")

    current = getattr(obj, key)
    # Coerce type
    if isinstance(current, list):
        # For list fields, append
        current.append(value)
    else:
        setattr(obj, key, value)

    save_config(config)
    return config


def config_show(config: SketchTuneConfig | None = None) -> str:
    """Return a human-readable display of the current config."""
    if config is None:
        config = load_config()

    lines: list[str] = []
    lines.append("synth:")
    sf = config.synth.soundfont
    if sf in SOUNDFONT_REGISTRY:
        info = SOUNDFONT_REGISTRY[sf]
        installed = SOUNDFONT_DIR / info.filename
        status = "installed" if installed.exists() else "not installed"
        lines.append(f"  soundfont: {sf}  ({info.name}, {info.size}, {status})")
    else:
        lines.append(f"  soundfont: {sf}")

    lines.append("")
    lines.append("voice:")
    lines.append(f"  backend: {config.voice.backend}")
    if config.voice.elevenlabs_api_key:
        lines.append(f"  elevenlabs_api_key: {'*' * 8}...{config.voice.elevenlabs_api_key[-4:]}")

    lines.append("")
    lines.append("generation:")
    lines.append(f"  backend: {config.generation.backend}")
    if config.generation.suno_api_key:
        lines.append(f"  suno_api_key: {'*' * 8}...{config.generation.suno_api_key[-4:]}")

    lines.append("")
    lines.append("separation:")
    lines.append(f"  backend: {config.separation.backend}")
    lines.append(f"  model: {config.separation.model}")

    lines.append("")
    lines.append("samples:")
    lines.append("  search_paths:")
    for p in config.samples.search_paths:
        lines.append(f"    - {p}")

    lines.append("")
    lines.append(f"config file: {CONFIG_FILE}")

    # Available soundfonts
    lines.append("")
    lines.append("available soundfonts:")
    for sid, info in SOUNDFONT_REGISTRY.items():
        installed = SOUNDFONT_DIR / info.filename
        status = "installed" if installed.exists() else "download with: sketchtune upgrade soundfont " + sid
        marker = "*" if sid == config.synth.soundfont else " "
        lines.append(f"  {marker} {sid:<20} {info.name:<30} {info.size:<8} {status}")

    return "\n".join(lines)
