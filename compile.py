#!/usr/bin/env python3
"""Compile a Python or Rmy source file into a native one-file application."""

from __future__ import annotations

import argparse
import base64
import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def rmy_launcher(source_file: Path, destination: Path) -> None:
    encoded = base64.b64encode(source_file.read_bytes()).decode("ascii")
    interpreter_dir = str(Path(__file__).resolve().parent)
    launcher = f'''import base64
import sys
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, {interpreter_dir!r})
from rmy import RmyInterpreter, apply_rmy_icon

output = []
try:
    source = base64.b64decode({encoded!r}).decode("utf-8")
    def show_warning(value):
        warning_root = tk.Tk()
        apply_rmy_icon(warning_root)
        warning_root.withdraw()
        messagebox.showwarning("Rmy Warning", value, parent=warning_root)
        warning_root.destroy()

    interpreter = RmyInterpreter(output.append, compiled=True, warning=show_warning)
    code = interpreter.run(source)
    lines = list(output)
    if not interpreter.suppress_exit_code:
        lines.append(f"[Rmy Exited With Code {{code}}]")
    if lines:
        root = tk.Tk()
        apply_rmy_icon(root)
        root.withdraw()
        messagebox.showinfo("Rmy", "\\n".join(lines))
        root.destroy()
except Exception as exc:
    root = tk.Tk()
    apply_rmy_icon(root)
    root.withdraw()
    messagebox.showerror("Rmy Error", str(exc))
    root.destroy()
'''
    destination.write_text(launcher, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile any Python script, or an Rmy program, into a native one-file application"
    )
    parser.add_argument("source", help="A .py, .rmy, or .rs source file")
    parser.add_argument("--name", help="Executable name (defaults to the source filename)")
    parser.add_argument("--icon", help="Optional .ico, .icns, or image file")
    parser.add_argument("--console", action="store_true", help="Keep a console window")
    parser.add_argument("--bundle-id", default="com.rmy-language.rmy", help="macOS bundle identifier")
    parser.add_argument("--codesign-identity", help="Optional macOS code-signing identity")
    args = parser.parse_args()

    source = Path(args.source).resolve()
    if not source.is_file() or source.suffix.lower() not in {".py", ".pyw", ".rmy", ".rs"}:
        parser.error("source must be an existing .py, .pyw, .rmy, or .rs file")
    if importlib.util.find_spec("PyInstaller") is None:
        print("PyInstaller is required. Install it with: python -m pip install pyinstaller")
        return 1

    name = args.name or source.stem
    project_root = Path(__file__).resolve().parent
    is_rmy_program = source.suffix.lower() in {".rmy", ".rs"}
    uses_rmy_runtime = is_rmy_program or source.name.lower() in {"rmy.py", "rmy.pyw", "rmy_file_launcher.py"}
    default_rmy_icon = project_root / "assets" / "rmy-icon.ico"
    default_python_icon = project_root / "assets" / "python-icon.ico"
    if sys.platform == "darwin":
        default_rmy_icon = project_root / "assets" / "rmy-icon.png"
        default_python_icon = project_root / "assets" / "python-icon.png"
    window_icon = project_root / "assets" / "rmy-icon.png"
    with tempfile.TemporaryDirectory(prefix="rmy-build-") as temporary:
        entry = source
        if is_rmy_program:
            entry = Path(temporary) / f"{source.stem}_launcher.py"
            rmy_launcher(source, entry)
        command = [
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile",
            "--name", name, "--distpath", str(source.parent / "dist"),
            "--workpath", str(Path(temporary) / "work"),
            "--specpath", str(Path(temporary) / "spec"),
        ]
        command.append("--console" if args.console else "--windowed")
        if sys.platform == "darwin" and not args.console:
            command.extend(["--osx-bundle-identifier", args.bundle_id])
            if args.codesign_identity:
                command.extend(["--codesign-identity", args.codesign_identity])
        if is_rmy_program:
            command.extend(["--paths", str(Path(__file__).resolve().parent)])
        selected_icon = Path(args.icon).resolve() if args.icon else default_rmy_icon if uses_rmy_runtime else default_python_icon
        if selected_icon:
            command.extend(["--icon", str(selected_icon)])
        if uses_rmy_runtime and window_icon.is_file():
            command.extend(["--add-data", f"{window_icon}{os.pathsep}assets"])
        command.append(str(entry))
        completed = subprocess.run(command, check=False)
    if completed.returncode == 0:
        suffix = ".exe" if os.name == "nt" else ""
        print(f"Created: {source.parent / 'dist' / (name + suffix)}")
        if sys.platform == "darwin" and not args.console:
            print(f"Created: {source.parent / 'dist' / (name + '.app')}")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
