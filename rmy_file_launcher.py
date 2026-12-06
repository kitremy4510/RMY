#!/usr/bin/env python3
"""Console-free Windows launcher and file association handler for .rmy files."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox

from rmy import RmyError, RmyInterpreter, apply_rmy_icon


PROG_ID = "Rmy.SourceFile"


def dialog(kind: str, title: str, text: str) -> None:
    root = tk.Tk()
    apply_rmy_icon(root)
    root.withdraw()
    getattr(messagebox, kind)(title, text, parent=root)
    root.destroy()


def register_file_association(executable: Path) -> None:
    executable = executable.resolve()
    if executable.suffix.lower() != ".exe" or not executable.is_file():
        raise ValueError("The Rmy file association must point to an existing .exe")
    command = f'"{executable}" "%1"'
    entries = {
        r"Software\Classes\.rmy": PROG_ID,
        rf"Software\Classes\{PROG_ID}": "Rmy Source File",
        rf"Software\Classes\{PROG_ID}\DefaultIcon": f'"{executable}",0',
        rf"Software\Classes\{PROG_ID}\shell\open\command": command,
    }
    for key_name, value in entries.items():
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, value)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


def choose_file() -> Path | None:
    root = tk.Tk()
    apply_rmy_icon(root)
    root.withdraw()
    selected = filedialog.askopenfilename(
        title="Open an Rmy program",
        filetypes=[("Rmy programs", "*.rmy"), ("All files", "*.*")],
        parent=root,
    )
    root.destroy()
    return Path(selected) if selected else None


def run_rmy(path: Path) -> int:
    if not path.is_file() or path.suffix.lower() != ".rmy":
        dialog("showerror", "Rmy Error", f"Not an Rmy file:\n{path}")
        return 202
    output: list[str] = []
    interpreter = RmyInterpreter(
        output.append,
        compiled=True,
        warning=lambda value: dialog("showwarning", "Rmy Warning", value),
    )
    try:
        code = interpreter.run_file(path)
    except (OSError, RmyError, ValueError) as exc:
        dialog("showerror", "Rmy Error", str(exc))
        return 202
    lines = list(output)
    if not interpreter.suppress_exit_code:
        lines.append(f"[Rmy Exited With Code {code}]")
    if lines:
        dialog("showinfo", path.name, "\n".join(lines))
    return code


def main() -> int:
    arguments = sys.argv[1:]
    if arguments and arguments[0] in ("--register", "--register-silent"):
        executable = Path(sys.executable if getattr(sys, "frozen", False) else __file__)
        try:
            register_file_association(executable)
        except (OSError, ValueError) as exc:
            if arguments[0] != "--register-silent":
                dialog("showerror", "Rmy Registration Error", str(exc))
            return 1
        if arguments[0] != "--register-silent":
            dialog("showinfo", "Rmy", ".rmy files now open with the Rmy launcher.")
        return 0

    path = Path(arguments[0]) if arguments else choose_file()
    return run_rmy(path.resolve()) if path else 0


if __name__ == "__main__":
    raise SystemExit(main())
