"""Command registry and built-in commands for the in-app Developer Console."""
from __future__ import annotations

import shlex
from typing import TYPE_CHECKING, Optional

from ..mod_manager import ModManager
from ..settings import SettingsManager
from pytoningans.utils.paths import get_logs_directory
from .manager import LogManager
from .types import CommandSpec

if TYPE_CHECKING:
    from pathlib import Path
    from ..entity import BaseEntity
    from ..entity_manager import EntityManager
    from ..mod_manager import ModEntryInfo


CLS_SENTINEL: str = "__PYTONINGANS_CLS__"
CLOSE_CONSOLE_SENTINEL: str = "__CLOSE_CONSOLE__"


class CommandRegistry:
    """Stores console commands with argument completion and syntax hints."""

    def __init__(self) -> None:
        self._commands: dict[str, CommandSpec] = {}

    def register(self, spec: CommandSpec) -> None:
        self._commands[spec.name.lower().strip()] = spec

    def names(self) -> list[str]:
        return sorted(self._commands.keys())

    def get(self, name: str) -> Optional[CommandSpec]:
        return self._commands.get(name.lower().strip())

    def get_hint(self, text: str) -> str:
        stripped: str = text.strip()
        if not stripped:
            return "Type 'help' for commands. Use Tab for autocomplete."
        parts: list[str] = stripped.split()
        cmd_name: str = parts[0].lower()
        spec: Optional[CommandSpec] = self._commands.get(cmd_name)
        if spec is not None:
            return f"{spec.usage}  -  {spec.description}"
        matches: list[str] = [n for n in self.names() if n.startswith(cmd_name)]
        if matches:
            preview: str = ", ".join(matches[:5])
            return f"Suggestions: {preview}"
        return f"Unknown command '{cmd_name}'. Type 'help' for available commands."

    def get_completions(self, text: str) -> list[str]:
        if not text:
            return self.names()
        ends_with_space: bool = text.endswith(" ")
        try:
            tokens: list[str] = shlex.split(text)
        except ValueError:
            tokens = text.split()

        if not tokens:
            return self.names()
        if len(tokens) == 1 and not ends_with_space:
            prefix = tokens[0].lower()
            return [name for name in self.names() if name.startswith(prefix)]

        cmd_name: str = tokens[0].lower()
        spec: Optional[CommandSpec] = self._commands.get(cmd_name)
        if spec is None or spec.completer is None:
            return []

        args: list[str] = tokens[1:]
        if ends_with_space:
            args = [*args, ""]
        current_prefix: str = args[-1].lower()
        candidates: list[str] = spec.completer(args)
        prefix_str: str = f"{cmd_name} " + (
            " ".join(args[:-1]) + " " if len(args) > 1 else ""
        )
        return [
            f"{prefix_str}{cand}"
            for cand in candidates
            if cand.lower().startswith(current_prefix)
        ]

    def execute(self, raw_line: str) -> tuple[bool, str]:
        stripped: str = raw_line.strip()
        if not stripped:
            return True, ""
        try:
            tokens = shlex.split(stripped)
        except ValueError as exc:
            return False, f"Parse error: {exc}"
        if not tokens:
            return True, ""

        cmd_name: str = tokens[0].lower()
        spec: Optional[CommandSpec] = self._commands.get(cmd_name)
        if spec is None:
            return False, f"Unknown command '{cmd_name}'. Type 'help' for commands."
        try:
            return True, spec.handler(tokens[1:])
        except Exception as exc:
            return False, f"Command '{cmd_name}' failed: {exc}"


def build_default_command_registry(
    entity_manager: EntityManager,
) -> CommandRegistry:
    """Builds the default Developer Console command registry."""
    registry = CommandRegistry()

    def _help_handler(args: list[str]) -> str:
        if args:
            spec: Optional[CommandSpec] = registry.get(args[0])
            if spec is None:
                return f"Unknown command: {args[0]}"
            return f"{spec.usage}\n  {spec.description}"
        lines: list[str] = ["Available commands:"]
        for name in registry.names():
            spec = registry.get(name)
            if spec is not None:
                lines.append(f"  {spec.usage:<26} {spec.description}")
        return "\n".join(lines)

    def _status_handler(_args: list[str]) -> str:
        settings = SettingsManager.get().settings
        log_mgr: LogManager = LogManager.get()
        log_path: str = (
            str(log_mgr.current_log_path) if log_mgr.current_log_path else "off"
        )
        return (
            f"Worlds: {len(entity_manager.active_worlds)} | "
            f"Entities: {len(entity_manager.active_entities)} | "
            f"Items: {len(entity_manager.active_items)} | "
            f"Structures: {len(entity_manager.active_structures)}\n"
            f"FPS Overlay: {settings.show_fps} | "
            f"Debug Mode: {settings.enable_debug_mode} | "
            f"Log File: {log_path}"
        )

    def _list_handler(args: list[str]) -> str:
        scope: str = args[0].lower() if args else "entities"
        names: list[str]
        if scope == "mods":
            mods: list[str] = sorted(
                entity_manager.mod_manager.get_available_mods_with_type().keys()
            )
            return f"Installed mods ({len(mods)}):\n  " + ", ".join(mods)
        if scope == "packs":
            from pytoningans.core.mod_manager.modpack import ModPackRegistry
            packs: list[str] = sorted(ModPackRegistry.get_all_packs().keys())
            return f"Loaded packs ({len(packs)}): " + (", ".join(packs) or "none")
        if scope == "items":
            names = [i.display_name for i in entity_manager.active_items]
            return f"Active items ({len(names)}): " + (", ".join(names) or "none")
        if scope == "structures":
            names = [s.display_name for s in entity_manager.active_structures]
            return f"Active structures ({len(names)}): " + (", ".join(names) or "none")
        names = [e.display_name for e in entity_manager.active_entities]
        return f"Active entities ({len(names)}): " + (", ".join(names) or "none")

    def _spawn_completer(args: list[str]) -> list[str]:
        if len(args) > 1:
            return ["1", "2", "3", "5"]
        return sorted(entity_manager.mod_manager.get_available_mods_with_type().keys())

    def _spawn_handler(args: list[str]) -> str:
        if not args:
            return "Usage: spawn <mod_id> [count]"
        mod_id: str = args[0]
        count: int = 1
        if len(args) >= 2:
            try:
                count = max(1, min(20, int(args[1])))
            except ValueError:
                return f"Invalid count: {args[1]}"
        spawned: int = 0
        for _ in range(count):
            if entity_manager.spawn_entity(mod_id) is not None:
                spawned += 1
        return f"Spawned {spawned}/{count} instance(s) of '{mod_id}'."

    def _clear_handler(args: list[str]) -> str:
        scope: str = args[0].lower() if args else "all"
        removed: int = 0
        groups: list[list[BaseEntity]] = []
        if scope in ("all", "entities"):
            groups.append(list(entity_manager.active_entities))
        if scope in ("all", "items"):
            groups.append(list(entity_manager.active_items))
        if scope in ("all", "structures"):
            groups.append(list(entity_manager.active_structures))
        if not groups:
            return "Usage: clear [entities|items|structures|all]"
        for group in groups:
            for obj in group:
                entity_manager.remove_entity(obj)
                removed += 1
        return f"Removed {removed} object(s) ({scope})."

    def _killall_handler(_args: list[str]) -> str:
        count: int = 0
        for entity in list(entity_manager.active_entities):
            if not entity.is_dead:
                entity.die()
                count += 1
        return f"Killed {count} living entity/entities."

    def _reviveall_handler(_args: list[str]) -> str:
        count: int = 0
        for entity in list(entity_manager.active_entities):
            if entity.is_dead:
                entity.revive()
                count += 1
        return f"Revived {count} entity/entities."

    def _toggle_setting(
        args: list[str], attr: str, label: str
    ) -> str:
        sm = SettingsManager.get()
        current = bool(getattr(sm.settings, attr))
        if not args:
            new_val = not current
        elif args[0].lower() in ("on", "true", "1", "yes"):
            new_val = True
        elif args[0].lower() in ("off", "false", "0", "no"):
            new_val = False
        else:
            return f"Usage: {attr} [on|off]"
        if attr == "show_fps":
            sm.update_settings(show_fps=new_val)
        elif attr == "enable_debug_mode":
            sm.update_settings(enable_debug_mode=new_val)
        return f"{label}: {'ON' if new_val else 'OFF'}"

    def _reload_handler(_args: list[str]) -> str:
        ModManager.clear_shared_cache()
        mm = entity_manager.mod_manager
        mods: list[ModEntryInfo] = mm.get_detailed_mod_list(force_refresh=True)
        return f"Reloaded mod cache ({len(mods)} mod(s) discovered)."

    def _logs_handler(_args: list[str]) -> str:
        log_mgr = LogManager.get()
        logs_dir: Path = log_mgr.logs_dir or get_logs_directory()
        current: str = (
            str(log_mgr.current_log_path) if log_mgr.current_log_path else "disabled"
        )
        return f"Logs folder: {logs_dir}\nCurrent session: {current}"

    def _quit_handler(_args: list[str]) -> str:
        from ...utils import request_application_quit

        request_application_quit()
        return "Shutting down PyToNingans..."

    registry.register(CommandSpec(
        name="help",
        usage="help [command]",
        description="List commands or show help for one command.",
        handler=_help_handler,
        completer=lambda args: registry.names() if len(args) <= 1 else [],
    ))
    registry.register(CommandSpec(
        name="status",
        usage="status",
        description="Show active world, entity, and debug status.",
        handler=_status_handler,
    ))
    registry.register(CommandSpec(
        name="list",
        usage="list [scope]",
        description="List entities, items, structures, mods, or packs.",
        handler=_list_handler,
        completer=lambda args: (
            ["entities", "items", "structures", "mods", "packs"]
            if len(args) <= 1 else []
        ),
    ))
    registry.register(CommandSpec(
        name="spawn",
        usage="spawn <mod_id> [count]",
        description="Spawn 1 to 20 instances of a mod.",
        handler=_spawn_handler,
        completer=_spawn_completer,
    ))
    registry.register(CommandSpec(
        name="clear",
        usage="clear [scope]",
        description="Remove entities, items, structures, or all.",
        handler=_clear_handler,
        completer=lambda args: (
            ["all", "entities", "items", "structures"] if len(args) <= 1 else []
        ),
    ))
    registry.register(CommandSpec(
        name="killall",
        usage="killall",
        description="Kill all living entities.",
        handler=_killall_handler,
    ))
    registry.register(CommandSpec(
        name="reviveall",
        usage="reviveall",
        description="Revive all dead entities.",
        handler=_reviveall_handler,
    ))
    registry.register(CommandSpec(
        name="fps",
        usage="fps [on|off]",
        description="Toggle or set the FPS overlay.",
        handler=lambda args: _toggle_setting(args, "show_fps", "FPS Overlay"),
        completer=lambda args: ["on", "off"] if len(args) <= 1 else [],
    ))
    registry.register(CommandSpec(
        name="debug",
        usage="debug [on|off]",
        description="Toggle or set Developer Mode.",
        handler=lambda args: _toggle_setting(
            args, "enable_debug_mode", "Developer Mode"
        ),
        completer=lambda args: ["on", "off"] if len(args) <= 1 else [],
    ))
    def _timescale_handler(args: list[str]) -> str:
        if not args:
            return f"Simulation timescale: {entity_manager.time_scale:g}x"
        try:
            scale = float(args[0])
        except ValueError:
            return "Usage: timescale [0.1..3.0]"
        entity_manager.set_time_scale(scale)
        return f"Simulation timescale set to {entity_manager.time_scale:g}x."

    def _pause_handler(_args: list[str]) -> str:
        paused: bool = entity_manager.toggle_pause()
        return "Simulation paused." if paused else "Simulation resumed."

    registry.register(CommandSpec(
        name="timescale",
        usage="timescale [0.1..3.0]",
        description="Get or set the simulation speed multiplier.",
        handler=_timescale_handler,
        completer=lambda args: (
            ["0.25", "0.5", "0.75", "1.0", "1.5", "2.0"]
            if len(args) <= 1 else []
        ),
    ))
    registry.register(CommandSpec(
        name="pause",
        usage="pause",
        description="Toggle pausing simulation ticks.",
        handler=_pause_handler,
    ))
    registry.register(CommandSpec(
        name="reload",
        usage="reload",
        description="Clear caches and rescan available mods.",
        handler=_reload_handler,
    ))
    registry.register(CommandSpec(
        name="logs",
        usage="logs",
        description="Print the logs folder and active log path.",
        handler=_logs_handler,
    ))
    registry.register(CommandSpec(
        name="echo",
        usage="echo <message>",
        description="Print a message back to the console.",
        handler=lambda args: " ".join(args),
    ))
    registry.register(CommandSpec(
        name="cls",
        usage="cls",
        description="Clear the Developer Console output view.",
        handler=lambda _args: CLS_SENTINEL,
    ))
    registry.register(CommandSpec(
        name="exit",
        usage="exit",
        description="Close the Developer Console window.",
        handler=lambda _args: CLOSE_CONSOLE_SENTINEL,
    ))
    registry.register(CommandSpec(
        name="quit",
        usage="quit",
        description="Close PyToNingans cleanly.",
        handler=_quit_handler,
    ))
    return registry
