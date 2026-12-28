"""Parsing, serialization, and safe dispatch helpers for mod sound hooks."""
from __future__ import annotations

import random
from pathlib import Path
from typing import Any, Optional

from .manager import AudioManager
from .models import AudioCategory, ModSoundBinding, ModSoundEvent

_MAX_COOLDOWN_MS: int = 60_000


def _clamp_volume(raw: Any, default: float = 1.0) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(0.0, min(1.0, round(value, 3)))


def _clamp_cooldown_ms(raw: Any, default: int = 45) -> int:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return max(0, min(_MAX_COOLDOWN_MS, value))


def _sanitize_rel_wav_path(raw: Any) -> Optional[str]:
    """Validates a relative `.wav` path string, rejecting traversal and non-WAV files."""
    if not isinstance(raw, str):
        return None
    cleaned: str = raw.strip().replace("\\", "/")
    if not cleaned:
        return None
    if cleaned.startswith("/") or ":" in cleaned.split("/", 1)[0]:
        return None
    parts: list[str] = [p for p in cleaned.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    rel_posix: str = "/".join(parts)
    if not rel_posix.lower().endswith(".wav"):
        return None
    return rel_posix


def parse_mod_sounds(raw: Any) -> dict[str, ModSoundBinding]:
    """
    Parses the optional `sounds` mapping from `config.json`.

    Accepted forms per event key:
    - `"click": "sounds/click.wav"`
    - `"hurt": ["sounds/ow1.wav", "sounds/ow2.wav"]`
    - `"attack": {"file": "sounds/swing.wav", "volume": 0.8, "cooldown_ms": 120}`
    - `"attack": {"files": [...], "volume": 0.8, "cooldown_ms": 120}`
    """
    if not isinstance(raw, dict):
        return {}

    parsed: dict[str, ModSoundBinding] = {}
    for raw_key, raw_val in raw.items():
        if not isinstance(raw_key, str):
            continue
        event_key: str = raw_key.strip().lower()
        if not event_key:
            continue

        files_list: list[str] = []
        volume: float = 1.0
        cooldown_ms: int = 45

        if isinstance(raw_val, str):
            rel: Optional[str] = _sanitize_rel_wav_path(raw_val)
            if rel is not None:
                files_list.append(rel)
        elif isinstance(raw_val, (list, tuple)):
            for item in raw_val:
                rel = _sanitize_rel_wav_path(item)
                if rel is not None and rel not in files_list:
                    files_list.append(rel)
        elif isinstance(raw_val, dict):
            volume = _clamp_volume(raw_val.get("volume", 1.0), default=1.0)
            cooldown_ms = _clamp_cooldown_ms(raw_val.get("cooldown_ms", 45), default=45)
            raw_files: Any = raw_val.get("files")
            raw_single: Any = raw_val.get("file")
            if isinstance(raw_single, str):
                rel = _sanitize_rel_wav_path(raw_single)
                if rel is not None:
                    files_list.append(rel)
            if isinstance(raw_files, (list, tuple)):
                for item in raw_files:
                    rel = _sanitize_rel_wav_path(item)
                    if rel is not None and rel not in files_list:
                        files_list.append(rel)

        if files_list:
            parsed[event_key] = ModSoundBinding(
                files=tuple(files_list),
                volume=volume,
                cooldown_ms=cooldown_ms,
            )

    return parsed


def serialize_mod_sounds(bindings: dict[str, ModSoundBinding]) -> dict[str, Any]:
    """Serializes normalized mod sound bindings into canonical JSON dictionaries."""
    if not bindings:
        return {}
    result: dict[str, Any] = {}
    for event_key in sorted(bindings.keys()):
        binding: ModSoundBinding = bindings[event_key]
        if not binding.files:
            continue
        result[event_key] = {
            "files": list(binding.files),
            "volume": binding.volume,
            "cooldown_ms": binding.cooldown_ms,
        }
    return result


def parse_sound_mappings(
    raw: Any, sounds: dict[str, ModSoundBinding]
) -> dict[str, str]:
    """
    Parses `sound_mappings` (`event_or_trigger -> sound_name`).

    If `raw` is omitted (`None`), legacy direct `sounds` keys matching standard
    `ModSoundEvent` values are mapped automatically (`event -> event`).
    """
    if raw is None:
        known_events: set[str] = {ev.value for ev in ModSoundEvent}
        return {
            key: key for key in sounds.keys() if key in known_events
        }
    if not isinstance(raw, dict):
        return {}

    mappings: dict[str, str] = {}
    for raw_event, raw_target in raw.items():
        if not isinstance(raw_event, str) or not isinstance(raw_target, str):
            continue
        event_key: str = raw_event.strip().lower()
        target_name: str = raw_target.strip().lower()
        if event_key and target_name and target_name in sounds:
            mappings[event_key] = target_name
    return mappings


def play_mod_sound_event(
    mod_dir: Path,
    bindings: dict[str, ModSoundBinding],
    event_or_path: str,
    *,
    sound_mappings: Optional[dict[str, str]] = None,
    volume: float = 1.0,
    cooldown_ms: Optional[int] = None,
    category: AudioCategory = AudioCategory.SFX,
) -> bool:
    """
    Dispatches a mapped mod sound event, declared sound name, or relative `.wav` path.
    Performs zero disk I/O when audio is disabled or the event is unmapped.
    """
    audio: AudioManager = AudioManager.get()
    if not audio.is_enabled:
        return False

    cleaned: str = event_or_path.strip()
    if not cleaned:
        return False

    key: str = cleaned.lower()
    binding: Optional[ModSoundBinding] = None
    if sound_mappings:
        mapped_name: Optional[str] = sound_mappings.get(key)
        if mapped_name:
            binding = bindings.get(mapped_name)
    if binding is None:
        binding = bindings.get(key)
    if binding is not None and binding.files:
        chosen: str = (
            binding.files[0]
            if len(binding.files) == 1
            else random.choice(binding.files)
        )
        eff_vol: float = binding.volume * _clamp_volume(volume, default=1.0)
        eff_cooldown: int = (
            binding.cooldown_ms
            if cooldown_ms is None
            else _clamp_cooldown_ms(cooldown_ms)
        )
        return audio.play_mod_sound(
            mod_dir,
            chosen,
            category=category,
            volume=eff_vol,
            cooldown_ms=eff_cooldown,
        )

    if key.endswith(".wav"):
        eff_cooldown = 45 if cooldown_ms is None else _clamp_cooldown_ms(cooldown_ms)
        return audio.play_mod_sound(
            mod_dir,
            cleaned,
            category=category,
            volume=_clamp_volume(volume, default=1.0),
            cooldown_ms=eff_cooldown,
        )

    return False
