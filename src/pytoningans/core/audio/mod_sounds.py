"""Parsing, serialization, and safe dispatch helpers for mod sound hooks."""
from __future__ import annotations

import random
from pathlib import Path
from typing import Optional

from .manager import AudioManager
from .models import (
    SUPPORTED_AUDIO_EXTENSIONS,
    AudioCategory,
    ModSoundBinding,
    ModSoundEvent,
)

_MAX_COOLDOWN_MS: int = 60_000
_MIN_PLAYBACK_RATE: float = 0.25
_MAX_PLAYBACK_RATE: float = 2.50
_MAX_RATE_VARIANCE: float = 0.50
_MIN_WEIGHT: float = 0.01
_MAX_WEIGHT: float = 10_000.0


def _clamp_volume(raw: object, default: float = 1.0) -> float:
    if not isinstance(raw, (int, float, str)):
        return max(0.0, min(1.0, round(default, 3)))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(0.0, min(1.0, round(value, 3)))


def _clamp_cooldown_ms(raw: object, default: int = 45) -> int:
    if not isinstance(raw, (int, float, str)):
        return max(0, min(_MAX_COOLDOWN_MS, default))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = default
    return max(0, min(_MAX_COOLDOWN_MS, value))


def _clamp_playback_rate(raw: object, default: float = 1.0) -> float:
    if not isinstance(raw, (int, float, str)):
        return max(_MIN_PLAYBACK_RATE, min(_MAX_PLAYBACK_RATE, round(default, 2)))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(_MIN_PLAYBACK_RATE, min(_MAX_PLAYBACK_RATE, round(value, 2)))


def _clamp_rate_variance(raw: object, default: float = 0.0) -> float:
    if not isinstance(raw, (int, float, str)):
        return max(0.0, min(_MAX_RATE_VARIANCE, round(default, 2)))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(0.0, min(_MAX_RATE_VARIANCE, round(value, 2)))


def _clamp_weight(raw: object, default: float = 1.0) -> float:
    if not isinstance(raw, (int, float, str)):
        return max(_MIN_WEIGHT, min(_MAX_WEIGHT, round(default, 2)))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = default
    return max(_MIN_WEIGHT, min(_MAX_WEIGHT, round(value, 2)))


def _normalize_weights(
    files: list[str] | tuple[str, ...], weights: list[float] | tuple[float, ...]
) -> tuple[float, ...]:
    if not files:
        return ()
    clamped: tuple[float, ...] = tuple(
        _clamp_weight(weights[i] if i < len(weights) else 1.0)
        for i in range(len(files))
    )
    if all(abs(w - 1.0) < 1e-6 for w in clamped):
        return ()
    return clamped


def _has_supported_audio_ext(path_str: str) -> bool:
    lower: str = path_str.lower()
    return any(lower.endswith(ext) for ext in SUPPORTED_AUDIO_EXTENSIONS)


def _sanitize_rel_audio_path(raw: object) -> Optional[str]:
    """
    Validates a relative audio path string, rejecting traversal and unsupported types.
    """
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
    if not _has_supported_audio_ext(rel_posix):
        return None
    return rel_posix


def parse_mod_sounds(raw: object) -> dict[str, ModSoundBinding]:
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
        weights_list: list[float] = []
        volume: float = 1.0
        cooldown_ms: int = 45
        loop: bool = False
        allow_overlap: bool = True
        playback_rate: float = 1.0
        playback_rate_variance: float = 0.0

        def _append_file(raw_item: object, explicit_weight: object = None) -> None:
            if isinstance(raw_item, dict):
                rel_p: Optional[str] = _sanitize_rel_audio_path(raw_item.get("file"))
                w_val: float = _clamp_weight(raw_item.get("weight", 1.0))
            else:
                rel_p = _sanitize_rel_audio_path(raw_item)
                w_val = _clamp_weight(explicit_weight, default=1.0)
            if rel_p is not None and rel_p not in files_list:
                files_list.append(rel_p)
                weights_list.append(w_val)

        if isinstance(raw_val, str):
            _append_file(raw_val)
        elif isinstance(raw_val, (list, tuple)):
            for item in raw_val:
                _append_file(item)
        elif isinstance(raw_val, dict):
            volume = _clamp_volume(raw_val.get("volume", 1.0), default=1.0)
            cooldown_ms = _clamp_cooldown_ms(raw_val.get("cooldown_ms", 45), default=45)
            loop = bool(raw_val.get("loop", False))
            allow_overlap = bool(raw_val.get("allow_overlap", True))
            playback_rate = _clamp_playback_rate(
                raw_val.get("playback_rate", 1.0), default=1.0
            )
            playback_rate_variance = _clamp_rate_variance(
                raw_val.get("playback_rate_variance", 0.0), default=0.0
            )
            raw_files: object = raw_val.get("files")
            raw_single: object = raw_val.get("file")
            raw_weights: object = raw_val.get("weights")
            if isinstance(raw_single, str):
                _append_file(raw_single)
            if isinstance(raw_files, (list, tuple)):
                for item in raw_files:
                    _append_file(item)
            if isinstance(raw_weights, (list, tuple)):
                for idx, rw in enumerate(raw_weights):
                    if idx < len(weights_list):
                        weights_list[idx] = _clamp_weight(rw)
            elif isinstance(raw_weights, dict):
                weight_by_rel: dict[str, float] = {}
                for wk, wv in raw_weights.items():
                    norm_wk: Optional[str] = _sanitize_rel_audio_path(wk)
                    if norm_wk is not None:
                        weight_by_rel[norm_wk] = _clamp_weight(wv)
                for idx, rel_p in enumerate(files_list):
                    if rel_p in weight_by_rel:
                        weights_list[idx] = weight_by_rel[rel_p]

        if files_list:
            parsed[event_key] = ModSoundBinding(
                files=tuple(files_list),
                volume=volume,
                cooldown_ms=cooldown_ms,
                loop=loop,
                allow_overlap=allow_overlap,
                playback_rate=playback_rate,
                playback_rate_variance=playback_rate_variance,
                weights=_normalize_weights(files_list, weights_list),
            )

    return parsed


def serialize_mod_sounds(
    bindings: dict[str, ModSoundBinding],
) -> dict[str, dict[str, object]]:
    """Serializes normalized mod sound bindings into canonical JSON dictionaries."""
    if not bindings:
        return {}
    result: dict[str, dict[str, object]] = {}
    for event_key in sorted(bindings.keys()):
        binding: ModSoundBinding = bindings[event_key]
        if not binding.files:
            continue
        entry: dict[str, object] = {
            "files": list(binding.files),
            "volume": binding.volume,
            "cooldown_ms": binding.cooldown_ms,
            "loop": binding.loop,
            "allow_overlap": binding.allow_overlap,
            "playback_rate": binding.playback_rate,
            "playback_rate_variance": binding.playback_rate_variance,
        }
        if len(binding.files) > 1 or binding.weights:
            entry["weights"] = list(binding.effective_weights())
        result[event_key] = entry
    return result


def parse_sound_mappings(
    raw: object, sounds: dict[str, ModSoundBinding]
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
    category: Optional[AudioCategory] = None,
    loop: Optional[bool] = None,
    allow_overlap: Optional[bool] = None,
    playback_rate: Optional[float] = None,
    owner_id: Optional[int] = None,
) -> bool:
    """
    Dispatches a mapped mod sound event, declared sound name, or relative audio path.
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
        chosen: Optional[str] = binding.pick_file()
        if chosen is None:
            return False
        eff_vol: float = binding.volume * _clamp_volume(volume, default=1.0)
        eff_cooldown: int = (
            binding.cooldown_ms
            if cooldown_ms is None
            else _clamp_cooldown_ms(cooldown_ms)
        )
        eff_loop: bool = binding.loop if loop is None else bool(loop)
        eff_overlap: bool = (
            binding.allow_overlap if allow_overlap is None else bool(allow_overlap)
        )
        if playback_rate is not None:
            eff_rate: float = _clamp_playback_rate(playback_rate)
        elif binding.playback_rate_variance > 0.0:
            jitter: float = random.uniform(
                -binding.playback_rate_variance, binding.playback_rate_variance
            )
            eff_rate = _clamp_playback_rate(binding.playback_rate + jitter)
        else:
            eff_rate = _clamp_playback_rate(binding.playback_rate)
        eff_category: AudioCategory = (
            category
            if category is not None
            else (AudioCategory.MUSIC if eff_loop else AudioCategory.SFX)
        )
        return audio.play_mod_sound(
            mod_dir,
            chosen,
            category=eff_category,
            volume=eff_vol,
            cooldown_ms=eff_cooldown,
            loop=eff_loop,
            allow_overlap=eff_overlap,
            playback_rate=eff_rate,
            owner_id=owner_id,
        )

    if _has_supported_audio_ext(key):
        eff_cooldown = 45 if cooldown_ms is None else _clamp_cooldown_ms(cooldown_ms)
        eff_loop = bool(loop) if loop is not None else False
        eff_overlap = True if allow_overlap is None else bool(allow_overlap)
        eff_rate = _clamp_playback_rate(1.0 if playback_rate is None else playback_rate)
        eff_category = (
            category
            if category is not None
            else (AudioCategory.MUSIC if eff_loop else AudioCategory.SFX)
        )
        return audio.play_mod_sound(
            mod_dir,
            cleaned,
            category=eff_category,
            volume=_clamp_volume(volume, default=1.0),
            cooldown_ms=eff_cooldown,
            loop=eff_loop,
            allow_overlap=eff_overlap,
            playback_rate=eff_rate,
            owner_id=owner_id,
        )

    return False
