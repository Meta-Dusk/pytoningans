from __future__ import annotations

import os, shutil, subprocess, sys
from pathlib import Path
from typing import Optional


def resolve_vscode_executable() -> Optional[str]:
    """Locates the Visual Studio Code CLI executable on PATH or standard Windows paths."""
    code_exe: Optional[str] = shutil.which("code")
    if code_exe is None and sys.platform == "win32":
        code_exe = shutil.which("code.cmd")
    if code_exe is not None:
        return code_exe

    if sys.platform == "win32":
        env_roots: tuple[tuple[str, Path], ...] = (
            (
                os.environ.get("LOCALAPPDATA", ""),
                Path("Programs/Microsoft VS Code/bin/code.cmd"),
            ),
            (
                os.environ.get("ProgramFiles", ""),
                Path("Microsoft VS Code/bin/code.cmd"),
            ),
            (
                os.environ.get("ProgramFiles(x86)", ""),
                Path("Microsoft VS Code/bin/code.cmd"),
            ),
        )
        for root, rel in env_roots:
            if not root:
                continue
            candidate: Path = Path(root) / rel
            if candidate.is_file():
                return str(candidate)
    return None


def _spawn_vscode(args: list[str]) -> tuple[bool, str]:
    code_exe: Optional[str] = resolve_vscode_executable()
    if code_exe is None:
        return (
            False,
            "Could not locate the Visual Studio Code CLI ('code').\n"
            "Make sure VS Code is installed and added to your system PATH.",
        )
    try:
        if sys.platform == "win32":
            subprocess.Popen(
                [code_exe, *args],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            subprocess.Popen([code_exe, *args])
        return True, ""
    except Exception as exc:
        return False, f"Could not launch Visual Studio Code: {exc}"


def open_folder_in_vscode(folder: Path) -> tuple[bool, str]:
    """Opens `folder` as the root workspace in Visual Studio Code."""
    if not folder.exists():
        return False, f"Folder does not exist: {folder}"
    return _spawn_vscode([str(folder.resolve())])


def open_script_in_editor(workspace_dir: Path, script_path: Path) -> bool:
    """Opens `script_path` in VS Code (with `workspace_dir`), falling back to OS default."""
    ok, _msg = _spawn_vscode([str(workspace_dir.resolve()), str(script_path.resolve())])
    if ok:
        return True
    try:
        os.startfile(script_path)
        return True
    except Exception as exc:
        print(f"Failed to open script '{script_path}': {exc}")
        return False
