from __future__ import annotations

import os, subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def open_script_in_editor(workspace_dir: Path, script_path: Path) -> bool:
    """
    Opens `script_path` in VS Code (with `workspace_dir`), falling back to OS default.
    """
    try:
        subprocess.Popen(["code", str(workspace_dir), str(script_path)], shell=True)
        return True
    except Exception:
        try:
            os.startfile(script_path)
            return True
        except Exception as e:
            print(f"Failed to open script '{script_path}': {e}")
            return False
