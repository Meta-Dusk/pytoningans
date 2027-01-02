"""Tests for Audio v2 models, weighted random picking, serialization, and AudioManager."""
from __future__ import annotations

import random
import wave
from typing import TYPE_CHECKING

from pytoningans.core.audio import (
    SUPPORTED_AUDIO_EXTENSIONS,
    AudioCategory,
    AudioManager,
    ModSoundBinding,
    SystemSound,
    parse_mod_sounds,
    serialize_mod_sounds,
)
from pytoningans.utils import get_asset_path

if TYPE_CHECKING:
    from typing import Any
    from pytoningans.core.settings import SettingsManager


def test_supported_audio_extensions_and_music_category() -> None:
    assert {".wav", ".ogg", ".mp3", ".flac"}.issubset(SUPPORTED_AUDIO_EXTENSIONS)
    assert AudioCategory.MUSIC.value == "music"


def test_weighted_pick_file_distribution() -> None:
    binding = ModSoundBinding(
        files=("sounds/rare.wav", "sounds/common.wav"),
        weights=(1.0, 100.0),
    )
    assert binding.effective_weights() == (1.0, 100.0)
    random.seed(42)
    counts: dict[str, int] = {"sounds/rare.wav": 0, "sounds/common.wav": 0}
    for _ in range(5000):
        picked = binding.pick_file()
        assert picked is not None
        counts[picked] += 1
    assert counts["sounds/common.wav"] > 4800


def test_parse_and_serialize_mod_sounds_round_trip() -> None:
    raw: dict[str, Any] = {
        "bgm": {
            "files": [{"file": "sounds/theme.ogg", "weight": 2.0}, "sounds/alt.mp3"],
            "volume": 0.45,
            "cooldown_ms": 0,
            "loop": True,
            "allow_overlap": False,
            "playback_rate": 1.25,
            "playback_rate_variance": 0.15,
        },
        "weighted_dict": {
            "files": ["sounds/a.wav", "sounds/b.wav"],
            "weights": {"sounds/a.wav": 1, "sounds/b.wav": 50},
        },
        "traversal_bad": {
            "files": ["../evil.wav", "sounds/bad.exe"],
        },
    }
    parsed: dict[str, ModSoundBinding] = parse_mod_sounds(raw)
    assert "bgm" in parsed
    assert "weighted_dict" in parsed
    assert "traversal_bad" not in parsed

    bgm: ModSoundBinding = parsed["bgm"]
    assert bgm.loop is True
    assert bgm.allow_overlap is False
    assert bgm.playback_rate == 1.25
    assert bgm.playback_rate_variance == 0.15
    assert bgm.weights == (2.0, 1.0)

    wd: ModSoundBinding = parsed["weighted_dict"]
    assert wd.weights == (1.0, 50.0)

    serialized: dict[str, Any] = serialize_mod_sounds(parsed)
    reparsed: dict[str, ModSoundBinding] = parse_mod_sounds(serialized)
    assert reparsed["bgm"] == bgm
    assert reparsed["weighted_dict"] == wd


def test_audio_manager_sync_stop_listeners_and_shutdown(
    isolated_settings: SettingsManager,
) -> None:
    mgr = AudioManager.get()
    calls: list[int] = []

    def _on_stop() -> None:
        calls.append(1)

    mgr.register_stop_listener(_on_stop)
    try:
        isolated_settings.update_settings(audio_music_volume=0.35, enable_audio=True)
        mgr.sync_with_settings(isolated_settings.settings)
        assert mgr.is_enabled is True
        assert abs(mgr._music_volume - 0.35) < 1e-6

        mgr.stop_all()
        assert len(calls) == 1

        mgr.unregister_stop_listener(_on_stop)
        mgr.stop_all()
        assert len(calls) == 1

        # Shutdown must be safe to call repeatedly
        mgr.shutdown()
        mgr.shutdown()
    finally:
        mgr.unregister_stop_listener(_on_stop)
        mgr.sync_with_settings(isolated_settings.settings)


def test_action_sound_assets_and_play_ui_action(
    isolated_settings: SettingsManager,
) -> None:
    for sound in (
        SystemSound.ACTION_CREATE,
        SystemSound.ACTION_EDIT,
        SystemSound.ACTION_DELETE,
    ):
        wav_path = get_asset_path(f"assets/audio/{sound.value}.wav")
        assert wav_path.is_file()
        with wave.open(str(wav_path), "rb") as wf:
            assert wf.getnchannels() == 1
            assert wf.getsampwidth() == 2
            assert wf.getnframes() > 0

    mgr = AudioManager.get()
    isolated_settings.update_settings(enable_ui_sounds=False)
    mgr.sync_with_settings(isolated_settings.settings)
    assert mgr.play_ui_action(SystemSound.ACTION_CREATE) is False

    isolated_settings.update_settings(enable_ui_sounds=True, audio_muted=True)
    mgr.sync_with_settings(isolated_settings.settings)
    assert mgr.play_ui_action(SystemSound.ACTION_DELETE) is False
