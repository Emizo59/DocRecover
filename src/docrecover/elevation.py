"""Windows Administrator privilege detection and one-click UAC elevation."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path
from typing import Iterable


def is_admin() -> bool:
    """Return True if the current process has Windows Administrator privileges."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: Iterable[str] = ()) -> bool:
    """Prompt Windows UAC to relaunch this application elevated.

    Returns True if the UAC launch was accepted and started; False if user cancelled or error.
    """
    if os.name != "nt":
        return False

    args = [str(a) for a in extra_args]
    if getattr(sys, "frozen", False):
        executable = sys.executable
        params = subprocess.list2cmdline(args)
    else:
        # Prefer pythonw.exe so no console window flashes on elevation
        exe_path = Path(sys.executable)
        pythonw = exe_path.with_name("pythonw.exe")
        executable = str(pythonw if pythonw.exists() else exe_path)
        script = str(Path(sys.argv[0]).resolve())
        params = subprocess.list2cmdline([script, *args])

    try:
        result = ctypes.windll.shell32.ShellExecuteW(
            None,
            "runas",
            executable,
            params,
            os.getcwd(),
            1,  # SW_SHOWNORMAL
        )
        return int(result) > 32
    except Exception:
        return False
