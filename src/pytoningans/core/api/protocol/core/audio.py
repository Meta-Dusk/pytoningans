from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from pathlib import Path


@runtime_checkable
class IAudioManager(Protocol):
    """Qt-free protocol for the optional sound-effect playback engine."""

    @property
    def is_enabled(self) -> bool:
        """True when the optional audio engine is enabled in Settings."""
        ...

    def play_file(
        self,
        path: Path | str,
        *,
        category: str = "sfx",
        volume: float = 1.0,
        cooldown_ms: int = 45,
    ) -> bool:
        """Plays a local `.wav` sound effect if audio is enabled and available."""
        ...

    def play_system(
        self,
        sound: str,
        *,
        volume: float = 1.0,
        cooldown_ms: int = 80,
    ) -> bool:
        """Plays a built-in system sound cue by name (e.g. `'notification_bell'`)."""
        ...

    def play_mod_sound(
        self,
        mod_dir: Path | str,
        sound_rel_path: str,
        *,
        category: str = "sfx",
        volume: float = 1.0,
        cooldown_ms: int = 45,
    ) -> bool:
        """Plays a mod-owned `.wav` file relative to `mod_dir` safely."""
        ...

    def stop_all(self) -> None:
        """Stops all currently playing sound-effect voices."""
        ...
