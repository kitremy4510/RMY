#!/usr/bin/env python3
"""Rmy language interpreter and small desktop runner."""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation
import http.server
import json
import locale
import math
import os
import platform
import re
import shlex
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, scrolledtext, ttk
from typing import Any

try:
    from PIL import Image, ImageGrab, ImageTk
except ImportError:
    Image = ImageGrab = ImageTk = None


RMY_VERSION = "0.22"


def rmy_asset(name: str) -> Path | None:
    """Find a bundled or source-tree Rmy asset."""
    roots = []
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        roots.append(Path(bundled))
    roots.append(Path(__file__).resolve().parent)
    for root in roots:
        candidate = root / "assets" / name
        if candidate.is_file():
            return candidate
    return None


def apply_rmy_icon(window: tk.Misc) -> None:
    """Apply the Rmy logo to a Tk window and retain the Tk image object."""
    icon_path = rmy_asset("rmy-icon.png")
    if icon_path is None:
        return
    try:
        icon = tk.PhotoImage(master=window, file=str(icon_path))
        window.iconphoto(True, icon)
        window._rmy_icon = icon
    except tk.TclError:
        pass


class RmyError(Exception):
    pass


class RmyCatchableError(RmyError):
    def __init__(self, error_type: str, message: str):
        super().__init__(message)
        self.error_type = error_type


@dataclass
class Instruction:
    text: str
    line: int


@dataclass
class RmyFunction:
    params: list[str]
    code: list[Instruction]
    labels: dict[str, int]


class RmyInterpreter:
    KEY_ALIASES = (
        "^^key^.key^", "^^k^.key^", "^key^.key", "^k^.key",
        "^key.key^", "^k.key^", "$key.key", "$k.key", "^0^", "$0",
    )

    EXIT_FLAG_ALIASES = {"-dontreturnexitcode", "-drec", "-dec", "-decoexe", "-de", "-dc", "-d"}

    def __init__(self, output=print, compiled: bool = False, warning=None, rich_output=None):
        self.output = output
        self.rich_output = rich_output
        self.warning = warning or output
        self.compiled = compiled
        self.variables: dict[str, Any] = {}
        self.variable_types: dict[str, str] = {}
        self.variable_visibility: dict[str, str] = {}
        self.variable_nullable: dict[str, bool] = {}
        self.variable_fields: dict[str, dict[str, Any]] = {}
        self.variable_bin_bits: dict[str, int] = {}
        self.functions: dict[str, RmyFunction] = {}
        self.sounds: dict[str, Any] = {}
        self.imported_images: dict[Path, Any] = {}
        self.update_blocks: list[tuple[list[Instruction], dict[str, int]]] = []
        self.processes: dict[str, tuple[str, subprocess.Popen]] = {}
        self.call_arguments: list[Any] = []
        self.local_scopes: list[dict[str, Any]] = []
        self._catch_list_fallback = False
        self.windows: list[tuple[tk.Toplevel | tk.Tk, dict[str, str], dict[str, Any]]] = []
        self.pages: list[dict[str, Any]] = []
        self.current_page = 1
        self.root: tk.Tk | None = None
        self.exit_code: int | None = None
        self.suppress_exit_code = False
        self._refresh_pending = False
        self._in_update = False
        self._protect_private_reads = False
        self._last_key = ""
        self._key_repeat = 0
        self._emergency_stage = 0
        self._escape_count = 0
        self._next_window_id = 0
        self._next_object_id = 0
        self._execution_lock = threading.RLock()
        self._timers: list[threading.Timer] = []
        self._servers: list[socketserver.TCPServer] = []
        self._last_element: dict[str, Any] | None = None
        self._time_format = 24
        self._accessibility_settings: dict[str, Any] = {}
        self._trusted_accessibility = False
        self.source_path: Path | None = None
        self._env_initialized = False
        self._env_sensitive_fields: set[str] = set()
        self._env_suppress_warning = False
        self._env_warning_emitted = False
        self.gs_outputs: dict[str, Any] = {}
        self._active_gs_name: str | None = None
        self._reset_builtins()

    def run_file(self, filename: str | Path) -> int:
        self.source_path = Path(filename).resolve()
        source = self.source_path.read_text(encoding="utf-8")
        return self.run(source)

    def run(self, source: str) -> int:
        self.variables.clear()
        self.variable_types.clear()
        self.variable_visibility.clear()
        self.variable_nullable.clear()
        self.variable_fields.clear()
        self.variable_bin_bits.clear()
        self._reset_builtins()
        self.functions.clear()
        self.sounds.clear()
        self.imported_images.clear()
        self.local_scopes.clear()
        self._catch_list_fallback = False
        self.update_blocks.clear()
        self.processes.clear()
        self._next_window_id = 0
        self._next_object_id = 0
        self._last_element = None
        self.windows.clear()
        self.pages.clear()
        self.current_page = 1
        self.exit_code = None
        self.suppress_exit_code = False
        self._env_initialized = False
        self._env_sensitive_fields.clear()
        self._env_suppress_warning = False
        self._env_warning_emitted = False
        self.gs_outputs.clear()
        self._active_gs_name = None
        source = self._extract_env_init(source)
        body = self._extract_code(source)
        body = self._strip_comments(body)
        body = self._expand_modules(body)
        body = self._extract_definitions(body)
        body = self._extract_updates(body)
        instructions, labels = self._compile(body)
        self._execute(instructions, labels)
        if self.windows:
            assert self.root is not None
            self._refresh_windows()
            self.root.mainloop()
        return self.exit_code or 0

    def _reset_builtins(self) -> None:
        battery_level, charging = self._battery_status()
        self.variables.update({
            "0": "", "1": self._detect_os(), "2": ":0", "3": 0, "4": 0, "5": 0, "6": 0,
            "7": battery_level,
        })
        self.variable_fields["7"] = {"val": battery_level, "charging": charging}
        self.variable_types["7"] = "int"
        self.variable_visibility["7"] = "public"
        self.variable_nullable["7"] = False

    @staticmethod
    def _run_quiet(command: list[str]) -> str:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
        try:
            completed = subprocess.run(
                command, capture_output=True, text=True, timeout=8,
                creationflags=flags, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return completed.stdout.strip() if completed.returncode == 0 else ""

    @staticmethod
    def _battery_status() -> tuple[int, int]:
        if sys.platform.startswith("win"):
            class SystemPowerStatus(ctypes.Structure):
                _fields_ = [
                    ("ACLineStatus", wintypes.BYTE),
                    ("BatteryFlag", wintypes.BYTE),
                    ("BatteryLifePercent", wintypes.BYTE),
                    ("SystemStatusFlag", wintypes.BYTE),
                    ("BatteryLifeTime", wintypes.DWORD),
                    ("BatteryFullLifeTime", wintypes.DWORD),
                ]

            status = SystemPowerStatus()
            try:
                if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                    level = int(status.BatteryLifePercent)
                    return (level if level <= 100 else -1, 1 if status.ACLineStatus == 1 else 0)
            except (AttributeError, OSError):
                pass
        elif sys.platform.startswith("linux"):
            for battery in Path("/sys/class/power_supply").glob("BAT*"):
                try:
                    level = int((battery / "capacity").read_text().strip())
                    state = (battery / "status").read_text().strip().lower()
                    return level, 1 if state in ("charging", "full") else 0
                except (OSError, ValueError):
                    continue
        elif sys.platform == "darwin":
            output = RmyInterpreter._run_quiet(["pmset", "-g", "batt"])
            match = re.search(r"(\d+)%", output)
            if match:
                return int(match.group(1)), 1 if "charging" in output.lower() else 0
        return -1, 0

    def _refresh_battery(self) -> None:
        level, charging = self._battery_status()
        self.variables["7"] = level
        self.variable_fields["7"] = {"val": level, "charging": charging}

    def _wifi_status(self) -> tuple[str, int]:
        if sys.platform.startswith("win"):
            output = self._run_quiet(["netsh", "wlan", "show", "interfaces"])
            state = re.search(r"(?im)^\s*State\s*:\s*(.+?)\s*$", output)
            ssid = re.search(r"(?im)^\s*SSID\s*:\s*(.+?)\s*$", output)
            connected = bool(state and state.group(1).strip().lower() == "connected")
            return (ssid.group(1).strip() if connected and ssid else ""), int(connected)
        if sys.platform.startswith("linux"):
            name = self._run_quiet(["iwgetid", "-r"])
            return name, int(bool(name))
        if sys.platform == "darwin":
            output = self._run_quiet(["networksetup", "-getairportnetwork", "en0"])
            match = re.search(r":\s*(.+)$", output)
            name = match.group(1).strip() if match and "not associated" not in output.lower() else ""
            return name, int(bool(name))
        return "", 0

    def _brightness_level(self) -> int:
        if sys.platform.startswith("win"):
            output = self._run_quiet([
                "powershell", "-NoProfile", "-NonInteractive", "-Command",
                "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness",
            ])
            match = re.search(r"\d+", output)
            return int(match.group(0)) if match else -1
        if sys.platform.startswith("linux"):
            for device in Path("/sys/class/backlight").glob("*"):
                try:
                    value = int((device / "brightness").read_text().strip())
                    maximum = int((device / "max_brightness").read_text().strip())
                    return round(value * 100 / maximum) if maximum else -1
                except (OSError, ValueError):
                    continue
        return -1

    def _extract_env_init(self, text: str) -> str:
        pattern = re.compile(r"(?im)^\s*#!\s*init\s+env\.std(?:\s*\|\s*(.*?))?\s*$")
        matches = list(pattern.finditer(text))
        if not matches:
            return text
        if len(matches) > 1:
            raise RmyError("env.std may only be initialized once")
        match = matches[0]
        raw_options = self._tokens(match.group(1) or "any")
        suppress = any(item.lower() == "--suppress_warning" for item in raw_options)
        requested = {item.lower() for item in raw_options if item.lower() != "--suppress_warning"}
        valid = {"any", "battery", "charging", "wifi_net", "wifi_connected", "brightness", "computername"}
        unknown = requested - valid
        if unknown:
            raise RmyError("unknown env.std option: " + ", ".join(sorted(unknown)))
        if "any" in requested:
            requested = valid - {"any"}

        battery, charging = self._battery_status()
        wifi_name, wifi_connected = self._wifi_status() if requested & {"wifi_net", "wifi_connected"} else ("", 0)
        available = {
            "battery": ("batterylevel", battery),
            "charging": ("charging", charging),
            "wifi_net": ("wifinet", wifi_name),
            "wifi_connected": ("wificonnected", wifi_connected),
            "brightness": ("brightness", self._brightness_level() if "brightness" in requested else -1),
            "computername": ("computername", platform.node()),
        }
        fields = {field: value for option, (field, value) in available.items() if option in requested}
        self.variables["env.std"] = next(iter(fields.values()), "")
        self.variable_fields["env.std"] = fields
        self.variable_types["env.std"] = self._infer_type(self.variables["env.std"])
        self.variable_visibility["env.std"] = "public"
        self.variable_nullable["env.std"] = False
        self._env_initialized = True
        self._env_sensitive_fields = {field for field in ("wifinet", "computername") if field in fields}
        self._env_suppress_warning = suppress
        return text[:match.start()] + "\n" * match.group(0).count("\n") + text[match.end():]

    def _warn_env_access(self, field: str | None = None) -> None:
        sensitive = self._env_sensitive_fields if field is None else {field} & self._env_sensitive_fields
        if not sensitive:
            return
        if self._env_suppress_warning and self._env_warning_emitted:
            return
        self.warning("Warning: This file may be harmful to your computer")
        self._env_warning_emitted = True

    @staticmethod
    def _detect_os() -> int:
        if sys.platform.startswith("win"):
            marker = Path("C:/WindowsV/WindowsVersion.info")
            try:
                identity = marker.read_text(encoding="utf-8").strip().lower()
                if identity == "remyos":
                    return 5
                if identity == "honeyos":
                    return 6
            except OSError:
                pass
            return 0
        if sys.platform == "darwin":
            return 1
        if "android" in platform.platform().lower():
            return 3
        if sys.platform.startswith("linux"):
            try:
                if "linux mint" in Path("/etc/os-release").read_text(encoding="utf-8").lower():
                    return 4
            except OSError:
                pass
            return 2
        return 7

    def _expand_modules(self, text: str, seen: set[Path] | None = None) -> str:
        seen = seen or set()
        pattern = re.compile(r"(?im)^\s*%use\s+(?:\\?<([^>]+)>|\(([^)]+)\))\s*;?\s*$")

        def load(match: re.Match) -> str:
            named, explicit = match.group(1), match.group(2)
            if explicit is not None:
                raw_path = explicit.strip().strip('"\'')
                root = Path.home().drive.rstrip(":") or "C"
                raw_path = raw_path.replace("%Root%", root).replace("%UserName%", os.environ.get("USERNAME", ""))
                module_path = Path(os.path.expandvars(raw_path)).expanduser()
                if not module_path.is_absolute() and self.source_path:
                    module_path = self.source_path.parent / module_path
            else:
                if self.variables.get("1") != 0:
                    raise RmyError("named and system modules are only available on Windows; use %use (path) here")
                module_name = named.strip()
                system_module = module_name.lower().endswith(".s")
                if system_module:
                    module_name = module_name[:-2]
                if not module_name.lower().endswith(".m"):
                    module_name += ".m"
                module_path = Path.home() / "rmy" / "rmybuild" / "modules"
                if system_module:
                    module_path /= "system"
                module_path /= module_name
            module_path = module_path.resolve()
            if module_path.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico"):
                self.imported_images[module_path] = self._load_image(module_path)
                return "\n" * match.group(0).count("\n")
            if module_path in seen:
                raise RmyError(f"circular module import: {module_path}")
            try:
                module_text = module_path.read_text(encoding="utf-8")
            except OSError as exc:
                raise RmyError(f"cannot load module '{module_path}': {exc}") from exc
            seen.add(module_path)
            if re.match(r"\s*(?:%code\b|\{)", module_text, re.I):
                module_text = self._extract_code(module_text)
            module_text = self._strip_comments(module_text)
            return self._expand_modules(module_text, seen)

        while pattern.search(text):
            text = pattern.sub(load, text)
        return text

    @staticmethod
    def _extract_code(source: str) -> str:
        match = re.fullmatch(r"\s*%code\s*(.*?)\s*%end\s*", source, re.S | re.I)
        if match:
            return match.group(1)
        stripped = source.strip()
        if stripped.startswith("{"):
            end = RmyInterpreter._matching_brace(stripped, 0)
            if end == len(stripped) - 1:
                return stripped[1:end]
            raise RmyError("Nothing may follow the closing } of a wrapped Rmy program")
        raise RmyError("Every Rmy file must use %code ... %end or one outer { ... } block")

    @staticmethod
    def _strip_comments(text: str) -> str:
        """Remove closed ~~ ... ~~ comments while preserving lines and quoted text."""
        result = list(text)
        position = 0
        quote: str | None = None
        comment_start: int | None = None
        while position < len(text):
            char = text[position]
            if comment_start is not None:
                if text.startswith("~~", position):
                    for index in range(comment_start, position + 2):
                        if result[index] != "\n":
                            result[index] = " "
                    comment_start = None
                    position += 2
                    continue
                position += 1
                continue
            if quote:
                if char == quote and (position == 0 or text[position - 1] != "\\"):
                    quote = None
                position += 1
                continue
            if char in "\"'":
                quote = char
                position += 1
                continue
            if text.startswith("~~", position):
                comment_start = position
                position += 2
                continue
            if text.startswith("//", position):
                line_end = text.find("\n", position)
                if line_end < 0:
                    line_end = len(text)
                for index in range(position, line_end):
                    result[index] = " "
                position = line_end
                continue
            position += 1
        if comment_start is not None:
            line = text.count("\n", 0, comment_start) + 1
            raise RmyError(f"Line {line}: comment opened with ~~ but was not closed")
        return "".join(result)

    def _extract_definitions(self, text: str) -> str:
        compact_declaration = re.compile(
            r"\bdefine\s+(public|private)\s+(int|float|string|bigint|bigdecimal|list)\s+"
            r"\(\s*(?:\^|\$)?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^?\s*\)\s*(\?)?\s+"
            r"(?![.{])(.+?);", re.I | re.S,
        )

        def declare_compact(match: re.Match) -> str:
            visibility, declared_type, name = match.group(1).lower(), match.group(2).lower(), match.group(3)
            nullable = match.group(4) is not None
            expression = match.group(5).strip()
            value = self._parse_list_literal(expression) if declared_type == "list" else self._coerce_type(self._value(expression), declared_type)
            if value is None and not nullable:
                raise RmyError("NullError: A variable cannot have a null value")
            self.variables[name] = value
            self.variable_types[name] = declared_type
            self.variable_visibility[name] = visibility
            self.variable_nullable[name] = nullable
            self.variable_fields[name] = dict(value) if declared_type == "list" else {"data": value}
            return "\n" * match.group(0).count("\n")

        text = compact_declaration.sub(declare_compact, text)
        short_declaration = re.compile(
            r"\bdefine\s+(public|private)\s+(int|float|string|bigint|bigdecimal|bin|list)(?:\s+(\d+))?\s+"
            r"\(\s*(?:\^|\$)?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^?\s*\)\s*(\?)?\s*\.",
            re.I,
        )

        def declare_zero(match: re.Match) -> str:
            visibility, declared_type = (item.lower() for item in match.groups()[:2])
            bits, name = match.group(3), match.group(4)
            nullable = match.group(5) is not None
            initial: Any = "" if declared_type == "string" else Decimal(0) if declared_type == "bigdecimal" else 0.0 if declared_type == "float" else 0
            if declared_type == "bin":
                width = int(bits or 1)
                initial = "0" * width
                self.variable_bin_bits[name] = width
            self.variables[name] = initial
            self.variable_types[name] = declared_type
            self.variable_visibility[name] = visibility
            self.variable_nullable[name] = nullable
            self.variable_fields[name] = {"data": initial}
            return "\n" * match.group(0).count("\n")

        text = short_declaration.sub(declare_zero, text)
        pattern = re.compile(
            r"\bdefine\s*(?:(?:(?:(public|private)\s+)?(int|float|string|bigint|bigdecimal|bin|list)?(?:\s+(\d+))?\s*)?"
            r"\(\s*(?:\^|\$)?([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^?\s*\)\s*(\?)?"
            r"|\[\s*([A-Za-z_]\w*)\s*\])\s*\{"
            r"|\b(?:define\s+(?:function\s+)?|function\s+)"
            r"([A-Za-z_]\w*)\s*\(([^)]*)\)\s*\{",
            re.I,
        )
        while True:
            match = pattern.search(text)
            if not match:
                return text
            end = self._matching_brace(text, match.end() - 1)
            content = text[match.end():end]
            visibility, declared_type, bin_bits, variable_name = match.group(1), match.group(2), match.group(3), match.group(4)
            nullable = match.group(5) is not None
            old_function, new_function, raw_params = match.group(6), match.group(7), match.group(8)
            function_name = old_function or new_function
            name = variable_name or function_name
            if variable_name is not None:
                fields: dict[str, Any] = {}
                for field in re.finditer(r"(?m)(?:^|;)\s*-([A-Za-z_]\w*)\s*=\s*(.*?)(?=;|$)", content.strip()):
                    field_name, expression = field.group(1), field.group(2).strip()
                    conditional = re.fullmatch(r"(.*?)@\((.*)\)", expression, re.S)
                    if conditional:
                        expression, condition = conditional.group(1).strip(), conditional.group(2).strip()
                        if not self._condition(condition):
                            continue
                    if field_name in fields and field_name.lower() in ("data", "val"):
                        continue
                    fields[field_name] = self._coerce_type(self._value(expression), declared_type)
                if not fields:
                    raise RmyError(f"Variable {name} needs -data=... or -val=...")
                if not nullable and any(value is None for value in fields.values()):
                    raise RmyError("NullError: A variable cannot have a null value")
                primary = fields.get("data", fields.get("val", next(iter(fields.values()))))
                if declared_type and declared_type.lower() == "bin":
                    width = int(bin_bits or len(str(primary)) or 1)
                    self.variable_bin_bits[name] = width
                    primary = self._coerce_binary(primary, width)
                    if "data" in fields:
                        fields["data"] = primary
                    if "val" in fields:
                        fields["val"] = primary
                self.variables[name] = primary
                self.variable_types[name] = (declared_type or self._infer_type(primary)).lower()
                self.variable_visibility[name] = (visibility or "public").lower()
                self.variable_nullable[name] = nullable
                self.variable_fields[name] = fields
            else:
                params = [] if old_function else [item.strip() for item in self._split_arguments(raw_params or "")]
                for index, param in enumerate(params):
                    positional = param == f"!{index}"
                    local = bool(re.fullmatch(r"\$(?:[A-Za-z_]\w*|\d+)", param))
                    if not positional and not local:
                        raise RmyError(f"Function {name} parameter {index + 1} must be !{index} or a local $name")
                code, labels = self._compile(content)
                self.functions[name] = RmyFunction(params, code, labels)
            text = text[:match.start()] + "\n" * text[match.start():end + 1].count("\n") + text[end + 1:]

    def _extract_updates(self, text: str) -> str:
        pattern = re.compile(r"\bupdate\s*\{", re.I)
        while True:
            match = pattern.search(text)
            if not match:
                return text
            end = self._matching_brace(text, match.end() - 1)
            content = text[match.end():end]
            self.update_blocks.append(self._compile(content))
            text = text[:match.start()] + "\n" * text[match.start():end + 1].count("\n") + text[end + 1:]

    @staticmethod
    def _infer_type(value: Any) -> str:
        if isinstance(value, bool):
            return "int"
        if isinstance(value, int):
            return "int"
        if isinstance(value, float):
            return "float"
        if isinstance(value, Decimal):
            return "bigdecimal"
        if isinstance(value, dict):
            return "list"
        return "string"

    @staticmethod
    def _coerce_type(value: Any, declared_type: str | None) -> Any:
        if value is None:
            return None
        if not declared_type:
            return value
        kind = declared_type.lower()
        try:
            if kind in ("int", "bigint"):
                return int(value)
            if kind == "float":
                return float(value)
            if kind == "bigdecimal":
                return Decimal(str(value))
            if kind == "string":
                return str(value)
            if kind == "list":
                if not isinstance(value, dict):
                    raise RmyError("list values must use [key:value,...]")
                return value
            if kind == "bin":
                text = str(value)
                if not re.fullmatch(r"[01]+", text):
                    raise RmyError("bin values may contain only 0 and 1")
                return text
        except (ValueError, TypeError, InvalidOperation) as exc:
            raise RmyError(f"cannot convert {value!r} to {kind}") from exc
        return value

    def _parse_list_literal(self, expression: str) -> dict[str, Any]:
        expression = expression.strip()
        wrapper = re.fullmatch(r"\\?string\s*\((.*)\)", expression, re.I | re.S)
        if wrapper:
            expression = wrapper.group(1).strip()
        if not (expression.startswith("[") and expression.endswith("]")):
            raise RmyError("list values must be enclosed in [ ... ]")
        content = expression[1:-1].strip()
        fields: dict[str, Any] = {}
        if not content:
            return fields
        for item in self._split_arguments(content):
            key, separator, raw_value = item.partition(":")
            if not separator:
                raise RmyError("each list item needs key:value")
            key = key.strip()
            if not re.fullmatch(r"(?:\d+|[A-Za-z_]\w*|&other)", key, re.I):
                raise RmyError(f"invalid list key '{key}'")
            fields[key] = self._value(raw_value.strip())
        return fields

    @staticmethod
    def _coerce_binary(value: Any, width: int) -> str:
        text = str(value).strip()
        if not re.fullmatch(r"[01]+", text):
            raise RmyError("bin values may contain only 0 and 1")
        if len(text) > width:
            raise RmyError(f"bin value is wider than its declared {width} bits")
        return text.zfill(width)

    def _coerce_variable(self, name: str, value: Any) -> Any:
        if self.variable_types.get(name) == "bin":
            return self._coerce_binary(value, self.variable_bin_bits.get(name, len(str(value))))
        return self._coerce_type(value, self.variable_types.get(name))

    @staticmethod
    def _matching_brace(text: str, start: int) -> int:
        depth, quote = 0, None
        for pos in range(start, len(text)):
            char = text[pos]
            if quote:
                if char == quote and text[pos - 1] != "\\":
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return pos
        raise RmyError("Missing closing }")

    def _compile(self, text: str) -> tuple[list[Instruction], dict[str, int]]:
        statements = self._statements(text)
        labels: dict[str, int] = {}
        code: list[Instruction] = []
        for statement, line in statements:
            label = re.fullmatch(r":?([A-Za-z_]\w*)\s*:", statement)
            if label:
                labels[label.group(1)] = len(code)
            else:
                code.append(Instruction(statement.strip(), line))
        return code, labels

    def _statements(self, text: str) -> list[tuple[str, int]]:
        result, start, depth, quote, line, start_line = [], 0, 0, None, 1, 1
        for i, char in enumerate(text):
            if quote:
                if char == quote and (i == 0 or text[i - 1] != "\\"):
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            elif (char == ";" and depth == 0) or (char == "\n" and depth == 0 and text[start:i].strip().endswith(":")):
                item = text[start:i].strip()
                if item:
                    result.append((item, start_line))
                start, start_line = i + 1, line + (char == "\n")
            if char == "\n":
                line += 1
                if depth == 0 and not text[start:i].strip():
                    start = i + 1
                    start_line = line
        tail = text[start:].strip()
        if tail:
            result.append((tail, start_line))
        merged: list[tuple[str, int]] = []
        position = 0
        while position < len(result):
            statement, statement_line = result[position]
            if re.match(r"(?is)^try\s*\{", statement):
                chain = [statement]
                position += 1
                while position < len(result) and re.match(r"(?is)^(?:except\b|yes\s*\{|finally\s*\{)", result[position][0]):
                    chain.append(result[position][0])
                    position += 1
                merged.append(("; ".join(chain), statement_line))
                continue
            if re.match(r"(?is)^\s*\(.*\)\s*\?\s*\{", statement):
                chain = [statement]
                position += 1
                if position < len(result) and re.match(r"(?is)^\s*:\s*\{", result[position][0]):
                    chain.append(result[position][0])
                    position += 1
                merged.append(("; ".join(chain), statement_line))
                continue
            merged.append((statement, statement_line))
            position += 1
        return merged

    def _execute(self, code: list[Instruction], labels: dict[str, int], force: bool = False) -> str:
        context = nullcontext() if force else self._execution_lock
        with context:
            return self._execute_locked(code, labels)

    def _execute_locked(self, code: list[Instruction], labels: dict[str, int]) -> str:
        pc, stack = 0, []
        while pc < len(code) and self.exit_code is None:
            ins = code[pc]
            try:
                action = self._instruction(ins.text)
            except Exception as exc:
                if isinstance(exc, RmyCatchableError):
                    raise
                if isinstance(exc, RmyError):
                    if str(exc).startswith("NullError:"):
                        raise
                    raise RmyError(f"Line {ins.line}: {exc}") from exc
                raise
            if action == "bk":
                if not stack:
                    return "bk"
                pc = stack.pop()
            elif isinstance(action, tuple) and action[0] == "jump":
                target, arguments = action[1], action[2]
                if target in self.functions:
                    outcome = self._call_function(target, arguments)
                    if outcome == "bk":
                        pass
                    pc += 1
                elif target in labels:
                    stack.append(pc + 1)
                    pc = labels[target]
                else:
                    raise RmyError(f"Line {ins.line}: unknown label or function '{target}'")
            else:
                pc += 1
        return "done"

    def _instruction(self, text: str):
        text = text.strip()
        sound_creation = re.fullmatch(r"\$?([A-Za-z_]\w*)\s*=\s*Create-Element\s+sound\s+(.+)", text, re.I | re.S)
        if sound_creation:
            name, location = sound_creation.groups()
            self.sounds[name] = self._load_sound(self._media_path(location))
            return None
        sound_play = re.fullmatch(r"sound\.play\s*\(\s*\$?([A-Za-z_]\w*)\s*\)", text, re.I)
        if sound_play:
            name = sound_play.group(1)
            if name not in self.sounds:
                raise RmyError(f"unknown sound '{name}'")
            self.sounds[name].play()
            return None
        if re.match(r"(?s)^\s*\(", text) and re.search(r"\)\s*\?\s*\{", text):
            condition, true_body, false_body = self._ternary_blocks(text)
            selected = true_body if self._condition(condition) else false_body
            if selected is not None:
                self._execute(*self._compile(selected))
            return None
        gs_tag = re.fullmatch(r"(?i)<gs\s*=\s*([A-Za-z_][A-Za-z0-9_.-]*)>\s*:", text)
        if gs_tag:
            self._active_gs_name = gs_tag.group(1)
            return None
        simple_call = re.fullmatch(r"(?i)(output\.text|page\.jump)\s*\((.*)\)", text, re.S)
        if simple_call:
            command, rest = simple_call.group(1).lower(), simple_call.group(2)
        else:
            command = ""
            rest = ""
        builtin_call = re.fullmatch(
            r"(?i)(window\.destroy|overlay\.destroy|self\.destroy|process\.create|process\.destroy|process\.capture|render)\s*(\(.*\))",
            text,
            re.S,
        )
        if command:
            pass
        elif builtin_call:
            command, rest = builtin_call.group(1), builtin_call.group(2)
        else:
            command, _, rest = text.partition(" ")
        command, rest = command.lower(), rest.strip()
        if command == "return":
            rest = self._consume_exit_flags(rest)
            value = self._value(rest)
            if isinstance(value, int) and 0 <= value <= 255:
                self.exit_code = value
            else:
                self.output(str(value))
        elif command == "output":
            if self._active_gs_name is None:
                raise RmyError("output requires an active <gs=name>: tag")
            self.gs_outputs[self._active_gs_name] = self._value(rest)
        elif command == "output.text":
            self._output_text(rest)
        elif command == "return.close":
            rest = self._consume_exit_flags(rest)
            value = self._value(rest) if rest else 0
            if not isinstance(value, int) or not 0 <= value <= 255:
                raise RmyError("return.close exit code must be from 0 to 255")
            self.exit_code = value
            self._close_windows()
        elif command in ("jump", "jmp"):
            target, arguments = self._parse_function_call(rest.lstrip(":"))
            return ("jump", target, arguments)
        elif command == "bk":
            return "bk"
        elif command == "run":
            source = str(self._value(rest)).strip()
            if source:
                self._execute(*self._compile(source))
        elif command == "setbin":
            self._set_binary(rest)
        elif command == "wait":
            self._wait_command(rest)
        elif command == "window":
            self._create_window(self._window_block(rest, "window"), overlay=False)
        elif command == "overlay":
            self._create_window(self._window_block(rest, "overlay"), overlay=True)
        elif command == "page":
            self._create_page(self._window_block(rest, "page"))
        elif command == "page.jump":
            self._page_jump(rest)
        elif command in ("window.destroy", "overlay.destroy"):
            match = re.fullmatch(r"\(\s*(.*?)\s*\)", rest, re.S)
            if not match:
                raise RmyError(f"{command} needs an ID")
            self._destroy_window(self._id_value(self._value(match.group(1))))
        elif command == "self.destroy":
            if rest not in ("", "()"):
                raise RmyError("self.destroy takes no arguments")
            self.exit_code = 0
            self._close_windows()
        elif command == "process.create":
            self._process_create(rest)
        elif command == "process.destroy":
            self._process_destroy(rest)
        elif command == "process.capture":
            self._process_capture(rest)
        elif command == "render":
            self._render_capture(rest)
        elif command == "start-server":
            self._start_server(rest)
        elif command == "create-server":
            self._create_server(rest)
        elif command == "read-server":
            self._read_server(rest)
        elif command == "create-element":
            self._create_element(rest)
        elif command == "modify-element":
            self._modify_element(rest)
        elif command == "activate-element":
            self._set_element_active(rest, True)
        elif command == "disable-element":
            self._set_element_active(rest, False)
        elif command == "text-box":
            self._create_text_box(rest)
        elif command == "text-customize":
            self._customize_text_box(rest)
        elif command == "change-setting":
            self._change_setting(rest)
        elif command == "try":
            self._try_command(rest)
        elif command == "if":
            for condition, body in self._conditional_chain(rest):
                if condition is None or self._condition(condition):
                    self._execute(*self._compile(body))
                    break
        elif command == "while":
            condition, body = self._condition_block(rest)
            guard = 0
            while self._condition(condition) and self.exit_code is None:
                self._execute(*self._compile(body))
                guard += 1
                if guard > 1_000_000:
                    raise RmyError("while loop exceeded safety limit")
        elif command == "update":
            raise RmyError("UPDATE blocks are declarations and run after window updates")
        elif command == "define":
            raise RmyError("definitions are declarations and cannot execute as ordinary statements")
        elif command == "function":
            raise RmyError("function declarations cannot execute as ordinary statements")
        elif self._looks_like_function_call(text):
            target, arguments = self._parse_function_call(text)
            if target not in self.functions:
                raise RmyError(f"unknown function '{target}'")
            self._call_function(target, arguments)
        elif "=" in text:
            name, value = text.split("=", 1)
            name = name.strip()
            indexed = re.fullmatch(r'''\$([A-Za-z_]\w*)\[\s*(?:["']([^"']+)["']|(-?\d+|-?[A-Za-z_&]\w*))\s*\]''', name)
            if indexed:
                variable, quoted_key, bare_key = indexed.groups()
                key = quoted_key if quoted_key is not None else bare_key
                if key.startswith("-") and not re.fullmatch(r"-\d+", key):
                    key = key[1:]
                local = self.local_scopes[-1] if self.local_scopes and variable in self.local_scopes[-1] else None
                target = local[variable] if local is not None else self.variables.get(variable)
                if not isinstance(target, dict):
                    raise RmyError(f"{variable} is not a list")
                if key not in target:
                    raise RmyError(f"unknown list index {variable}[{key!r}]")
                previous_protection = self._protect_private_reads
                self._protect_private_reads = not self._private_assignment_is_read_only(value)
                try:
                    new_value = self._value(value)
                finally:
                    self._protect_private_reads = previous_protection
                if new_value is None and not self.variable_nullable.get(variable, False):
                    raise RmyError("NullError: A variable cannot have a null value")
                target[key] = new_value
                for alias, stored in self.variables.items():
                    if stored is target:
                        self.variable_fields[alias][key] = new_value
                return None
            force_global = bool(re.fullmatch(r"<\$(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\d+)>", name))
            if force_global:
                name = name[2:-1]
            else:
                name = name.lstrip("$")
            if name.startswith("^") and name.endswith("^"):
                name = name[1:-1].strip()
            if not re.fullmatch(r"(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\d+)", name):
                raise RmyError("invalid assignment")
            expression = value.strip()
            previous_protection = self._protect_private_reads
            self._protect_private_reads = not self._private_assignment_is_read_only(expression)
            try:
                new_value = self._value(expression)
            finally:
                self._protect_private_reads = previous_protection
            is_local = bool(not force_global and self.local_scopes and name in self.local_scopes[-1])
            if new_value is None and not is_local and not self.variable_nullable.get(name, False):
                raise RmyError("NullError: A variable cannot have a null value")
            if is_local:
                self.local_scopes[-1][name] = new_value
            else:
                self.variables[name] = self._coerce_variable(name, new_value)
        elif re.fullmatch(r"\$[A-Za-z_]\w*\[[^\]]+\]", text):
            self._value(text)
        elif text:
            raise RmyError(f"unknown command '{command}'")

    @staticmethod
    def _looks_like_function_call(text: str) -> bool:
        return bool(re.fullmatch(r"[A-Za-z_]\w*\s*\(.*\)", text.strip(), re.S))

    def _parse_function_call(self, text: str) -> tuple[str, list[Any]]:
        call = re.fullmatch(r"([A-Za-z_]\w*)\s*\((.*)\)", text.strip(), re.S)
        if not call:
            return text.strip(), []
        return call.group(1), [self._value(argument) for argument in self._split_arguments(call.group(2))]

    def _call_function(self, name: str, arguments: list[Any]) -> str:
        function = self.functions[name]
        if len(arguments) != len(function.params):
            raise RmyError(f"Function {name} expects {len(function.params)} arguments, got {len(arguments)}")
        previous = self.call_arguments
        self.call_arguments = arguments
        scope = {parameter[1:]: value for parameter, value in zip(function.params, arguments) if parameter.startswith("$")}
        self.local_scopes.append(scope)
        try:
            return self._execute(function.code, function.labels)
        finally:
            self.local_scopes.pop()
            self.call_arguments = previous

    def _consume_exit_flags(self, text: str) -> str:
        remaining = text.rstrip()
        aliases = "|".join(re.escape(flag) for flag in sorted(self.EXIT_FLAG_ALIASES, key=len, reverse=True))
        while True:
            match = re.search(rf"(?i)(?:^|\s)({aliases})\s*$", remaining)
            if not match:
                break
            lowered = match.group(1).lower()
            if lowered != "-decoexe" or self.compiled:
                self.suppress_exit_code = True
            remaining = remaining[:match.start()].rstrip()
        return remaining

    @staticmethod
    def _block(rest: str, name: str) -> str:
        match = re.fullmatch(r"\s*\{(.*)\}\s*", rest, re.S)
        if not match:
            raise RmyError(f"{name} needs a {{ ... }} block")
        return match.group(1)

    def _window_block(self, rest: str, name: str) -> str:
        brace = rest.find("{")
        if brace < 0:
            raise RmyError(f"{name} needs a {{ ... }} block")
        prefix = rest[:brace].strip()
        if prefix:
            leftovers = self._consume_exit_flags(prefix)
            if leftovers:
                raise RmyError(f"unknown {name} flag: {leftovers}")
        return self._block(rest[brace:], name)

    def _condition_block(self, rest: str) -> tuple[str, str]:
        match = re.fullmatch(r"\s*\((.*?)\)\s*\{(.*)\}\s*", rest, re.S)
        if not match:
            raise RmyError("expected (condition) { commands; }")
        return match.group(1), match.group(2)

    def _conditional_chain(self, rest: str) -> list[tuple[str | None, str]]:
        branches: list[tuple[str | None, str]] = []
        position = 0
        first = True
        while position < len(rest):
            remaining = rest[position:].lstrip()
            position = len(rest) - len(remaining)
            if first:
                first = False
            else:
                keyword = re.match(r"(?i)(elseif|else\s+if|else)\b", remaining)
                if not keyword:
                    raise RmyError("expected elseif or else after if block")
                kind = keyword.group(1).lower().replace(" ", "")
                position += keyword.end()
                remaining = rest[position:].lstrip()
                position = len(rest) - len(remaining)
                if kind == "else":
                    if not remaining.startswith("{"):
                        raise RmyError("else needs a { ... } block")
                    end = self._matching_brace(rest, position)
                    branches.append((None, rest[position + 1:end]))
                    position = end + 1
                    if rest[position:].strip():
                        raise RmyError("nothing may follow an else block")
                    break
            if position >= len(rest) or rest[position] != "(":
                raise RmyError("if and elseif need a (condition)")
            condition_end = self._matching_delimiter(rest, position, "(", ")")
            condition = rest[position + 1:condition_end]
            block_start = condition_end + 1
            while block_start < len(rest) and rest[block_start].isspace():
                block_start += 1
            if block_start >= len(rest) or rest[block_start] != "{":
                raise RmyError("if and elseif need a { ... } block")
            block_end = self._matching_brace(rest, block_start)
            branches.append((condition, rest[block_start + 1:block_end]))
            position = block_end + 1
        return branches

    def _ternary_blocks(self, text: str) -> tuple[str, str, str | None]:
        """Parse `(condition) ? { true }; : { false };` branching syntax."""
        position = 0
        while position < len(text) and text[position].isspace():
            position += 1
        if position >= len(text) or text[position] != "(":
            raise RmyError("conditional ? syntax needs a parenthesized condition")
        condition_end = self._matching_delimiter(text, position, "(", ")")
        condition = text[position + 1:condition_end]
        position = condition_end + 1
        while position < len(text) and text[position].isspace(): position += 1
        if position >= len(text) or text[position] != "?":
            raise RmyError("conditional ? syntax needs ? after its condition")
        position += 1
        while position < len(text) and text[position].isspace(): position += 1
        if position >= len(text) or text[position] != "{":
            raise RmyError("conditional ? true branch needs a { ... } block")
        true_end = self._matching_brace(text, position)
        true_body = text[position + 1:true_end]
        position = true_end + 1
        while position < len(text) and (text[position].isspace() or text[position] == ";"): position += 1
        false_body: str | None = None
        if position < len(text):
            if text[position] != ":":
                raise RmyError("conditional ? branch must be followed by : { ... }")
            position += 1
            while position < len(text) and text[position].isspace(): position += 1
            if position >= len(text) or text[position] != "{":
                raise RmyError("conditional : false branch needs a { ... } block")
            false_end = self._matching_brace(text, position)
            false_body = text[position + 1:false_end]
            position = false_end + 1
            while position < len(text) and (text[position].isspace() or text[position] == ";"): position += 1
        if position != len(text):
            raise RmyError("nothing may follow a conditional ? : branch")
        return condition, true_body, false_body

    def _try_command(self, rest: str) -> None:
        rest = rest.strip()
        if not rest.startswith("{"):
            raise RmyError("try needs a { ... } block")
        try_end = self._matching_brace(rest, 0)
        try_body = rest[1:try_end]
        position = try_end + 1
        handlers: list[tuple[str, str]] = []
        yes_body: str | None = None
        finally_body: str | None = None
        while position < len(rest):
            while position < len(rest) and (rest[position].isspace() or rest[position] == ";"):
                position += 1
            if position >= len(rest):
                break
            clause = re.match(r"(?is)(except|yes|finally)\b", rest[position:])
            if not clause:
                raise RmyError("try may only be followed by except, yes, or finally")
            name = clause.group(1).lower()
            position += clause.end()
            while position < len(rest) and rest[position].isspace():
                position += 1
            error_type = ""
            if name == "except":
                type_match = re.match(r'''(?:"([^"]+)"|'([^']+)'|([^\s{]+))''', rest[position:])
                if not type_match:
                    raise RmyError("except needs an error type")
                error_type = next(item for item in type_match.groups() if item is not None)
                position += type_match.end()
                while position < len(rest) and rest[position].isspace():
                    position += 1
            if position >= len(rest) or rest[position] != "{":
                raise RmyError(f"{name} needs a {{ ... }} block")
            block_end = self._matching_brace(rest, position)
            body = rest[position + 1:block_end]
            position = block_end + 1
            if name == "except": handlers.append((error_type, body))
            elif name == "yes": yes_body = body
            else: finally_body = body

        caught: Exception | None = None
        handled = False
        previous_catch = self._catch_list_fallback
        self._catch_list_fallback = True
        try:
            try:
                self._execute(*self._compile(try_body))
            except RmyCatchableError as exc:
                caught = exc
                for error_type, body in handlers:
                    if error_type.lower() in (exc.error_type.lower(), "any"):
                        self._execute(*self._compile(body)); handled = True; break
            except RmyError as exc:
                caught = exc
                actual_type = type(exc).__name__
                for error_type, body in handlers:
                    if error_type.lower() in (actual_type.lower(), "rmyerror", "any"):
                        self._execute(*self._compile(body)); handled = True; break
            if caught is None and yes_body is not None:
                self._execute(*self._compile(yes_body))
        finally:
            self._catch_list_fallback = previous_catch
            if finally_body is not None:
                self._execute(*self._compile(finally_body))
        if caught is not None and not handled:
            raise caught

    def _output_text(self, arguments: str) -> None:
        segments: list[tuple[str, str, str]] = []
        for item in self._split_arguments(arguments):
            item = item.strip()
            if item.startswith("[") and item.endswith("]"):
                fields = self._split_arguments(item[1:-1])
                if len(fields) < 3:
                    raise RmyError("output.text segments need [color,style,text]")
                raw_color = fields[0].strip().strip("\"'")
                color = raw_color if raw_color.lower() == "default" or re.fullmatch(r"[0-9A-Fa-f]{6}(?:%\d{1,3})?", raw_color) else str(self._value(fields[0])).strip().strip("\"'")
                raw_style = fields[1].strip().strip("\"'")
                # Style masks are lexical bit fields, not decimal numbers.  Keeping
                # the source text means 0001 remains "italic" instead of becoming 1.
                style = raw_style if re.fullmatch(r"[01]{4}", raw_style) else str(self._value(fields[1])).strip().strip("\"'")
                if not re.fullmatch(r"[01]{4}", style):
                    raise RmyError("output.text style must be four bits: Strikethrough Underline Bold Italic")
                segments.append((color, style, str(self._value(fields[2]))))
            else:
                segments.append(("default", "0000", str(self._value(item))))
        if self.rich_output is not None:
            self.rich_output(segments)
        else:
            self.output("".join(text for _color, _style, text in segments))

    @staticmethod
    def _matching_delimiter(text: str, start: int, opening: str, closing: str) -> int:
        depth = 0
        quote: str | None = None
        for position in range(start, len(text)):
            char = text[position]
            if quote:
                if char == quote and (position == 0 or text[position - 1] != "\\"):
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == opening:
                depth += 1
            elif char == closing:
                depth -= 1
                if depth == 0:
                    return position
        raise RmyError(f"Missing closing {closing}")

    def _wait_command(self, rest: str) -> None:
        asynchronous = re.fullmatch(r"(?is)-w\s+(.+?)\s+(-f\s+)?\{(.*)\}", rest)
        if asynchronous:
            seconds = float(self._value(asynchronous.group(1).strip()))
            if seconds < 0:
                raise RmyError("wait duration cannot be negative")
            code, labels = self._compile(asynchronous.group(3))
            force = bool(asynchronous.group(2))

            def resume() -> None:
                try:
                    if self.exit_code is None:
                        self._execute(code, labels, force=force)
                        if self.windows:
                            self._refresh_windows()
                except Exception as exc:
                    self.warning(f"Rmy asynchronous error: {exc}")

            timer = threading.Timer(seconds, resume)
            timer.daemon = False
            self._timers.append(timer)
            timer.start()
            return
        blocking = re.fullmatch(r"(?is)-all\s+(.+)", rest)
        duration = blocking.group(1) if blocking else rest
        milliseconds = float(self._value(duration))
        if milliseconds < 0:
            raise RmyError("wait duration cannot be negative")
        time.sleep(milliseconds / 1000)

    def _set_binary(self, rest: str) -> None:
        tokens = self._tokens(rest)
        if len(tokens) != 3:
            raise RmyError("setbin needs a variable, one-based bit position, and 0 or 1")
        raw_name, raw_position, raw_bit = tokens
        name = raw_name.strip().lstrip("$").strip("^")
        if self.variable_types.get(name) != "bin":
            raise RmyError(f"{raw_name} is not a bin variable")
        position = int(self._value(raw_position))
        bit = str(self._value(raw_bit))
        value = str(self.variables[name])
        if bit not in ("0", "1"):
            raise RmyError("setbin bit must be 0 or 1")
        if position < 1 or position > len(value):
            raise RmyError(f"setbin position must be from 1 to {len(value)}")
        self.variables[name] = value[:position - 1] + bit + value[position:]
        primary = "data" if "data" in self.variable_fields.get(name, {}) else "val"
        self.variable_fields.setdefault(name, {})[primary] = self.variables[name]

    def _value(self, raw: str) -> Any:
        raw = raw.strip()
        global_reference = re.fullmatch(r"<\$((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\d+))>", raw)
        if global_reference:
            return self._read_global_variable(global_reference.group(1))
        local_reference = re.fullmatch(r"\$((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\d+))", raw)
        if local_reference and self.local_scopes and local_reference.group(1) in self.local_scopes[-1]:
            return self.local_scopes[-1][local_reference.group(1)]
        if raw.lower() == "get-time":
            return int(time.time())
        setting_call = re.fullmatch(r"(?i)get-setting\s*\((.*)\)", raw, re.S)
        if setting_call:
            return self._get_setting(str(self._value(setting_call.group(1))).strip())
        argument = re.fullmatch(r"!(\d+)", raw)
        if argument:
            index = int(argument.group(1))
            if index >= len(self.call_arguments):
                raise RmyError(f"function argument !{index} is unavailable")
            return self.call_arguments[index]
        if raw in self.KEY_ALIASES:
            return self.variables.get("0", "")
        if raw == "$1":
            return self.variables["1"]
        if raw == "$2":
            return self.variables["2"]
        if raw in ("$3", "$4", "$5", "$6"):
            return self.variables[raw[1:]]
        if raw == "$7":
            self._refresh_battery()
            return self.variables["7"]
        if raw.lower() in ("$1-v", "$1.v") or re.fullmatch(r"(?i)\$1\s+-v", raw):
            return platform.version()
        join_call = re.fullmatch(r"join\s*\((.*)\)", raw, re.I | re.S)
        if join_call:
            return "".join(str(self._value(item)) for item in self._split_arguments(join_call.group(1)))
        signed_call = re.fullmatch(r"(negative|positive)\s*\((.*)\)", raw, re.I | re.S)
        if signed_call:
            value = self._value(signed_call.group(2))
            if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
                raise RmyError(f"{signed_call.group(1).lower()} only accepts a number")
            magnitude = abs(value)
            return -magnitude if signed_call.group(1).lower() == "negative" else magnitude
        math_call = re.fullmatch(r"math\.(add|sub|multiply|div|pow|sqrt|abs)\s*\((.*)\)", raw, re.I | re.S)
        if not math_call:
            math_call = re.fullmatch(r"math\.(add|sub|multiply|div|pow|sqrt|abs)\s+(.+)", raw, re.I | re.S)
        if math_call:
            return self._math_value(math_call.group(1).lower(), math_call.group(2))
        modulo = re.fullmatch(r"(.+?)\s+%\s+(.+)", raw, re.S)
        if modulo:
            left, right = self._value(modulo.group(1)), self._value(modulo.group(2))
            try:
                return left % right
            except (TypeError, ZeroDivisionError) as exc:
                raise RmyError("modulo needs two numbers and a non-zero divisor") from exc
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] == "'":
            return bytes(raw[1:-1], "utf-8").decode("unicode_escape")
        reference = self._resolve_variable_reference(raw)
        if reference[0]:
            return reference[1]
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] == '"':
            value: Any = bytes(raw[1:-1], "utf-8").decode("unicode_escape")
        elif raw.lower() in ("true", "$true"):
            value = True
        elif raw.lower() in ("false", "$false"):
            value = False
        elif raw.lower() in ("none", "null", "$null"):
            value = None
        elif re.fullmatch(r"-?\d+", raw):
            value = int(raw)
        elif re.fullmatch(r"-?(?:\d+\.\d*|\.\d+)", raw):
            value = float(raw)
        elif re.fullmatch(r"\^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\^", raw):
            value = self._read_variable(raw[1:-1])
        elif raw.startswith("$") and re.fullmatch(r"\$[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", raw):
            value = self._read_variable(raw[1:])
        else:
            value = raw
        if isinstance(value, str):
            protect = lambda item: str(item).replace("$", "\ue000").replace("^", "\ue001")
            value = re.sub(r"<\$((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\d+))>", lambda m: protect(self._read_global_variable(m.group(1))), value)
            value = re.sub(r"@\{(.*?)\}", lambda m: protect(self._value(m.group(1))), value)
            value = value.replace("$1-v", protect(platform.version())).replace("$1.v", protect(platform.version()))
            value = value.replace("$1", protect(self._read_variable("1")))
            value = value.replace("$2", protect(self._read_variable("2")))
            value = value.replace("$3", protect(self._read_variable("3")))
            value = value.replace("$4", protect(self._read_variable("4")))
            value = value.replace("$5", protect(self._read_variable("5")))
            value = value.replace("$6", protect(self._read_variable("6")))
            self._refresh_battery()
            value = value.replace("$7", protect(self._read_variable("7")))
            value = re.sub(r"(?i)\$true\b", protect(True), value)
            value = re.sub(r"(?i)\$false\b", protect(False), value)
            value = re.sub(r"!(\d+)", lambda m: protect(self.call_arguments[int(m.group(1))]) if int(m.group(1)) < len(self.call_arguments) else m.group(0), value)
            value = self._replace_key_aliases(value, lambda: protect(self.variables.get("0", "")))
            value = self._replace_field_references(value)
            value = re.sub(r"\^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^", lambda m: protect(self._read_variable(m.group(1))), value)
            value = re.sub(r"\$([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)", lambda m: protect(self._read_variable(m.group(1))), value)
            value = self._command_substitute(value)
            value = value.replace("\ue000", "$").replace("\ue001", "^")
        return value

    def _read_variable(self, name: str) -> Any:
        if self.local_scopes and name in self.local_scopes[-1]:
            return self.local_scopes[-1][name]
        return self._read_global_variable(name)

    def _read_global_variable(self, name: str) -> Any:
        if name == "7":
            self._refresh_battery()
        elif name == "env.std":
            self._warn_env_access()
        if self._protect_private_reads and self.variable_visibility.get(name) == "private":
            return 0
        return self.variables.get(name, "")

    @staticmethod
    def _private_assignment_is_read_only(expression: str) -> bool:
        expression = expression.strip()
        plain_reference = re.fullmatch(
            r"(?:\^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\^|\$[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)",
            expression,
        )
        return bool(plain_reference or re.fullmatch(r"join\s*\(.*\)", expression, re.I | re.S))

    def _resolve_variable_reference(self, raw: str) -> tuple[bool, Any]:
        mixed = re.fullmatch(r"\$(7|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.mixed\[([A-Za-z]+)\]", raw)
        if mixed:
            name, port = mixed.groups()
            values = [0] if self._protect_private_reads and self.variable_visibility.get(name) == "private" else list(self.variable_fields.get(name, {}).values())
            if port.lower() in ("all", "any"):
                return True, [item for item in values if not isinstance(item, (float, Decimal))]
            if port.lower() == "string":
                return True, "".join(str(item) for item in values if isinstance(item, str))
            if port.lower() == "int":
                ints = [str(item) for item in values if isinstance(item, int) and not isinstance(item, bool)]
                return True, int("".join(ints)) if ints else 0
            raise RmyError(f"JoinTypeError: unsupported mixed port {port}")
        field = re.fullmatch(
            r'''\$(7|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\[\s*(?:["']([^"']+)["']|(-?\d+|-?[A-Za-z_&]\w*))\s*\](?:\.([A-Za-z]+))?''',
            raw,
        )
        if field:
            name, quoted_key, bare_key, kind = field.groups()
            key = quoted_key if quoted_key is not None else bare_key
            if key.startswith("-") and not re.fullmatch(r"-\d+", key): key = key[1:]
            if name == "7":
                self._refresh_battery()
            local_value = self.local_scopes[-1].get(name) if self.local_scopes else None
            fields = local_value if isinstance(local_value, dict) else self.variable_fields.get(name)
            if fields is None: raise RmyError(f"unknown field {name}[{key!r}]")
            if key not in fields:
                if "&other" not in fields: raise RmyError(f"unknown field {name}[{key!r}]")
                if self._catch_list_fallback: raise RmyCatchableError("&other.type", f"Given an index that's not part of var '{name}'.")
                key = "&other"
            if name == "env.std":
                self._warn_env_access(key)
            value = 0 if self._protect_private_reads and self.variable_visibility.get(name) == "private" else fields[key]
            return True, self._coerce_type(value, kind) if kind else value
        typed = re.fullmatch(r"\$(7|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.([A-Za-z]+)", raw)
        if typed and typed.group(1) in self.variables:
            name, kind = typed.groups()
            return True, self._coerce_type(self._read_variable(name), kind)
        return False, None

    def _replace_field_references(self, text: str) -> str:
        pattern = re.compile(
            r'\$(?:7|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.mixed\[[A-Za-z]+\]'
            r'''|\$(?:7|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\[\s*(?:["'][^"']+["']|-?\d+|-?[A-Za-z_&]\w*)\s*\](?:\.[A-Za-z]+)?'''
            r'|\$(?:7|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.(?:int|float|string|bigint|bigdecimal|bin)\b',
            re.I,
        )
        def replace(match: re.Match) -> str:
            found, value = self._resolve_variable_reference(match.group(0))
            return str(value).replace("$", "\ue000").replace("^", "\ue001") if found else match.group(0)
        return pattern.sub(replace, text)

    @staticmethod
    def _command_substitute(text: str) -> str:
        def run(match: re.Match) -> str:
            command = match.group(1).strip()
            if not command:
                return ""
            try:
                completed = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise RmyError(f"command substitution failed: {exc}") from exc
            if completed.returncode != 0:
                raise RmyError(f"command substitution exited with code {completed.returncode}")
            return completed.stdout.rstrip("\r\n")
        return re.sub(r"@\((.*?)\)!%", run, text, flags=re.S)

    def _replace_key_aliases(self, text: str, replacement) -> str:
        pattern = "|".join(re.escape(alias) for alias in self.KEY_ALIASES)
        return re.sub(pattern, lambda _match: replacement(), text)

    def _math_value(self, operation: str, arguments: str) -> int | float:
        tokens = self._split_arguments(arguments) if "," in arguments else self._tokens(arguments)
        expected = 1 if operation in ("sqrt", "abs") else 2
        if len(tokens) != expected:
            raise RmyError(f"math.{operation} expects {expected} number{'s' if expected != 1 else ''}")
        try:
            values = [float(self._value(token)) for token in tokens]
        except (TypeError, ValueError) as exc:
            raise RmyError(f"math.{operation} only accepts numbers") from exc
        if operation == "add":
            result = values[0] + values[1]
        elif operation == "sub":
            result = values[0] - values[1]
        elif operation == "multiply":
            result = values[0] * values[1]
        elif operation == "div":
            if values[1] == 0:
                raise RmyError("math.div cannot divide by zero")
            result = values[0] / values[1]
        elif operation == "pow":
            result = values[0] ** values[1]
        elif operation == "sqrt":
            if values[0] < 0:
                raise RmyError("math.sqrt cannot use a negative number")
            result = math.sqrt(values[0])
        else:
            result = abs(values[0])
        return int(result) if float(result).is_integer() else result

    @staticmethod
    def _split_arguments(arguments: str) -> list[str]:
        if not arguments.strip():
            return []
        result: list[str] = []
        start = 0
        depth = 0
        quote: str | None = None
        for index, char in enumerate(arguments):
            if quote:
                if char == quote and (index == 0 or arguments[index - 1] != "\\"):
                    quote = None
            elif char in "\"'":
                quote = char
            elif char in "([":
                depth += 1
            elif char in ")]":
                depth -= 1
            elif char == "," and depth == 0:
                result.append(arguments[start:index].strip())
                start = index + 1
        result.append(arguments[start:].strip())
        return result

    def _condition(self, expression: str) -> bool:
        expression = expression.strip()
        grouped_not = re.match(r"^!\s*\(", expression)
        if grouped_not:
            opening = expression.find("(", grouped_not.start())
            closing = self._matching_delimiter(expression, opening, "(", ")")
            if closing != len(expression) - 1:
                raise RmyError("nothing may follow a grouped ! condition")
            return not self._condition(expression[opening + 1:closing])
        while expression.startswith("(") and self._matching_delimiter(expression, 0, "(", ")") == len(expression) - 1:
            expression = expression[1:-1].strip()

        for operators, evaluator in (
            (("-or", "*"), any),
            (("-xor", "^"), lambda values: sum(bool(value) for value in values) == 1),
            (("-and", "&"), all),
        ):
            parts = self._split_condition_top_level(expression, operators)
            if len(parts) > 1:
                return bool(evaluator([self._condition(part) for part in parts]))

        unary = re.match(r"(?is)^\s*(?:-not\b|!(?!=|\d))\s*(.*)$", expression)
        if unary:
            return not self._condition(unary.group(1))

        comparison = self._find_condition_operator(
            expression,
            ("-contains", "-like", "-has", "-fs", "-f", "%%", "##", "!=", ">=", "=>", "<=", "=<", "-eq", "-ne", "-gt", "-ge", "-lt", "-le", ">", "<", "#", "%", ":", "|", "="),
        )
        if comparison:
            left_raw, operator, right_raw = comparison
            left, right = self._value(left_raw), self._value(right_raw)
            op = operator.lower()
            if op in ("-contains", "-like", "-has", "#"):
                return str(right) in str(left)
            if op in ("-fs", "%%", "##"):
                available, required = Counter(str(left)), Counter(str(right))
                return all(available[character] >= count for character, count in required.items())
            if op in ("-f", "%"):
                return any(character in str(left) for character in str(right))
            if op == "|":
                try:
                    return float(left) % float(right) == 0
                except (TypeError, ValueError, ZeroDivisionError) as exc:
                    raise RmyError("multiple-of needs two numbers and a non-zero divisor") from exc
            if op in ("-eq", ":", "="):
                return left == right
            if op in ("-ne", "!="):
                return left != right
            if op == "-gt" or op == ">":
                return left > right
            if op in ("-ge", ">=", "=>"):
                return left >= right
            if op in ("-lt", "<"):
                return left < right
            if op in ("-le", "<=", "=<"):
                return left <= right

        ops = {"-eq": "==", "-ne": "!=", "-gt": ">", "-ge": ">=", "-lt": "<", "-le": "<=", "-and": "and", "-or": "or", "-not": "not"}
        converted = expression
        for old, new in ops.items():
            converted = re.sub(rf"(?i)(?<!\w){re.escape(old)}(?!\w)", new, converted)
        converted = re.sub(r"(?i)\$true\b", "True", converted)
        converted = re.sub(r"(?i)\$false\b", "False", converted)
        converted = re.sub(r"<\$((?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*|\d+))>", lambda m: repr(self._read_global_variable(m.group(1))), converted)
        converted = converted.replace("$1-v", repr(platform.version())).replace("$1.v", repr(platform.version()))
        converted = converted.replace("$1", repr(self._read_variable("1")))
        converted = converted.replace("$2", repr(self._read_variable("2")))
        converted = converted.replace("$3", repr(self._read_variable("3")))
        converted = converted.replace("$4", repr(self._read_variable("4")))
        converted = converted.replace("$5", repr(self._read_variable("5")))
        converted = converted.replace("$6", repr(self._read_variable("6")))
        self._refresh_battery()
        converted = converted.replace("$7", repr(self._read_variable("7")))
        converted = self._replace_key_aliases(converted, lambda: repr(self.variables.get("0", "")))
        converted = re.sub(r"!(\d+)", lambda m: repr(self.call_arguments[int(m.group(1))]) if int(m.group(1)) < len(self.call_arguments) else "None", converted)
        converted = re.sub(r"\^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^", lambda m: repr(self.variables.get(m.group(1))), converted)
        converted = re.sub(r"\$([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)", lambda m: repr(self.variables.get(m.group(1))), converted)
        if re.search(r"[^\w\s'\".()=!<>+\-*/%:]", converted):
            raise RmyError("unsupported condition")
        try:
            return bool(eval(converted, {"__builtins__": {}}, {}))
        except Exception as exc:
            raise RmyError(f"bad condition: {expression}") from exc

    @staticmethod
    def _split_condition_top_level(expression: str, operators: tuple[str, ...]) -> list[str]:
        parts: list[str] = []
        start = depth = 0
        quote: str | None = None
        lower = expression.lower()
        position = 0
        ordered = sorted(operators, key=len, reverse=True)
        while position < len(expression):
            char = expression[position]
            if quote:
                if char == quote and (position == 0 or expression[position - 1] != "\\"):
                    quote = None
                position += 1
                continue
            if char in "\"'":
                quote = char
                position += 1
                continue
            if char == "^":
                variable = re.match(r"\^\^?[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\^(?:\.[A-Za-z_]\w*)?\^?", expression[position:])
                if variable:
                    position += variable.end()
                    continue
            if char == "(":
                depth += 1
                position += 1
                continue
            if char == ")":
                depth -= 1
                position += 1
                continue
            if depth == 0:
                matched = next((op for op in ordered if lower.startswith(op.lower(), position)), None)
                if matched:
                    if matched.startswith("-"):
                        before = expression[position - 1] if position else " "
                        after_pos = position + len(matched)
                        after = expression[after_pos] if after_pos < len(expression) else " "
                        if before.isalnum() or after.isalnum():
                            position += 1
                            continue
                    parts.append(expression[start:position].strip())
                    position += len(matched)
                    start = position
                    continue
            position += 1
        if parts:
            parts.append(expression[start:].strip())
        return parts or [expression]

    @staticmethod
    def _find_condition_operator(expression: str, operators: tuple[str, ...]) -> tuple[str, str, str] | None:
        for operator in sorted(operators, key=len, reverse=True):
            parts = RmyInterpreter._split_condition_top_level(expression, (operator,))
            if len(parts) == 2 and all(part != "" for part in parts):
                return parts[0], operator, parts[1]
        return None

    @staticmethod
    def _call_contents(rest: str, name: str) -> str:
        match = re.fullmatch(r"\(\s*(.*?)\s*\)", rest, re.S)
        if not match:
            raise RmyError(f"{name} needs parentheses")
        return match.group(1)

    @staticmethod
    def _id_value(value: Any) -> str:
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        identifier = str(value).strip().strip("<>").strip('"\'')
        if not identifier:
            raise RmyError("ID cannot be empty")
        return identifier

    def _register_element(self, state: dict[str, Any], kind: str, payload: Any) -> dict[str, Any]:
        local_id = len(state.setdefault("elements", []))
        if self._next_object_id >= 2**64:
            raise RmyError("maximum absolute object ID reached")
        element = {
            "local_id": local_id,
            "absolute_id": self._next_object_id,
            "kind": kind,
            "payload": payload,
            "active": True,
        }
        self._next_object_id += 1
        state["elements"].append(element)
        if isinstance(payload, dict):
            payload["element"] = element
        self._last_element = element
        return element

    def _element_from_reference(self, reference: str) -> tuple[dict[str, Any], dict[str, Any]]:
        matches = self._elements_from_reference(reference)
        if len(matches) != 1: raise RmyError("element reference must identify exactly one element")
        return matches[0]

    def _elements_from_reference(self, reference: str) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        raw = str(self._value(reference)).strip()
        if raw.lower().startswith("abs|"):
            try: absolute_id = int(raw[4:])
            except ValueError as exc: raise RmyError("abs| needs an absolute numeric object ID") from exc
            for _window, _options, state in self.windows:
                for element in state.get("elements", []):
                    if element.get("absolute_id") == absolute_id: return [(state, element)]
            raise RmyError(f"unknown absolute element ID '{absolute_id}'")
        if raw.lower().startswith("rel|"): raw = raw[4:]
        if ":" in raw:
            local_text, window_text = raw.split(":", 1)
            target = self._window_by_id(self._id_value(window_text))
        else:
            local_text = raw
            target = self.windows[-1] if self.windows else None
        if target is None:
            raise RmyError("element reference has no existing window")
        state = target[2]
        elements = state.get("elements", [])
        if local_text.lower() == "any": return [(state, element) for element in elements]
        try:
            local_id = int(local_text)
        except ValueError as exc:
            raise RmyError("element ID must be an integer, optionally followed by :windowID") from exc
        if local_id < 0 or local_id >= len(elements):
            raise RmyError(f"unknown element ID '{raw}'")
        return [(state, elements[local_id])]

    def _create_element(self, rest: str) -> None:
        kind, _, arguments = rest.strip().partition(" ")
        kind = kind.lower()
        if kind == "image":
            match = re.fullmatch(r'''\s*(\([^()]+\))\s+("[^"]+"|'[^']+'|\S+)\s+(\S+)\s*''', arguments, re.S)
            if not match:
                raise RmyError('Create-Element image needs (x y) "location" windowID')
            position, location, identifier = match.groups()
            path = self._media_path(location)
            if path not in self.imported_images:
                raise RmyError(f"image must first be imported with %use ({path})")
            target = self._window_by_id(self._id_value(self._value(identifier)))
            if target is None:
                raise RmyError("Create-Element image needs an existing destination window")
            drawing = {"kind": "image", "image": self.imported_images[path], "position": position}
            target[2]["drawings"].append(drawing)
            self._register_element(target[2], "image", drawing)
            self._refresh_windows()
            return
        if kind in ("window", "page", "overlay"):
            brace = arguments.find("{")
            identifier_text = arguments[:brace].strip() if brace >= 0 else arguments.strip()
            identifier = self._id_value(self._value(identifier_text))
            options = self._block(arguments[brace:], "Create-Element") if brace >= 0 else ""
            block = f"-id={identifier};\n{options}\n-windowend;"
            if kind == "page":
                self._create_page(block)
            else:
                self._create_window(block, overlay=kind == "overlay")
            return
        if kind not in ("shape", "box", "text"): raise RmyError("Create-Element supports window, shape, box, and text")
        def option(text: str, name: str) -> str | None:
            match = re.search(rf'''(?is)(?:^|\s)-{name}\s+("(?:\\.|[^"])*"|'(?:\\.|[^'])*'|.*?)(?=\s+-[A-Za-z]+\b|$)''', text)
            return match.group(1).strip() if match else None
        screen_id: str | None = None
        drawing: dict[str, Any]
        if kind in ("shape", "box"):
            point_matches = list(re.finditer(r"\(\s*[^()]+?\s+[^()]+?\s*\)", arguments))
            minimum = 2 if kind == "box" else 3
            if len(point_matches) < minimum: raise RmyError(f"Create-Element {kind} needs at least {minimum} points")
            suffix = arguments[point_matches[-1].end():].strip()
            prefix = suffix.split("-", 1)[0].strip()
            if prefix: screen_id = prefix.strip(":").strip()
            points = [match.group(0) for match in point_matches]
            if kind == "box":
                first_x, first_y = re.findall(r"[^()\s]+", points[0]); second_x, second_y = re.findall(r"[^()\s]+", points[1])
                points = [f"({first_x} {first_y})", f"({second_x} {first_y})", f"({second_x} {second_y})", f"({first_x} {second_y})"]
            drawing = {"kind":"shape", "points":" ".join(points), "fill":option(suffix,"fill") or "FFFFFF", "click":option(suffix,"click") or "none"}
        else:
            legacy_arguments = arguments
            legacy_target = re.search(r":\s*([^:\s]+)\s*$", legacy_arguments)
            if legacy_target:
                screen_id = legacy_target.group(1); legacy_arguments = legacy_arguments[:legacy_target.start()].strip()
            legacy = self._parenthesized_groups(legacy_arguments) if legacy_arguments.lstrip().startswith("(") else []
            if len(legacy) == 5:
                color, x, y, text_value, size = legacy
                drawing = {"kind":"text","color":color,"x":x,"y":y,"text":text_value,"size":size,"click":"none"}
            else:
                modern = re.match(r'''(?is)^\s*("(?:\\.|[^"])*"|'(?:\\.|[^'])*'|\S+)\s+\(\s*([^()\s]+)\s+([^()\s]+)\s*\)\s+("(?:\\.|[^"])*"|'(?:\\.|[^'])*'|\S+)\s+(\S+)(.*)$''', arguments)
                if not modern: raise RmyError('Create-Element text needs color (x y) "text" size')
                color, x, y, text_value, size, suffix = modern.groups()
                plain_suffix = suffix.split("-",1)[0].strip()
                if plain_suffix: screen_id = plain_suffix.strip(":").strip()
                drawing = {"kind":"text","color":color,"x":x,"y":y,"text":text_value,"size":size,"click":option(suffix,"click") or "none"}
        target = self._window_by_id(self._id_value(self._value(screen_id))) if screen_id else (self.windows[-1] if self.windows else None)
        if target is None:
            raise RmyError("Create-Element needs an existing destination window")
        state = target[2]
        state["drawings"].append(drawing)
        self._register_element(state, drawing["kind"], drawing)
        self._refresh_windows()

    def _media_path(self, location: str) -> Path:
        path = Path(os.path.expandvars(str(self._value(location)))).expanduser()
        if not path.is_absolute() and self.source_path:
            path = self.source_path.parent / path
        return path.resolve()

    @staticmethod
    def _load_image(path: Path):
        if Image is None:
            raise RmyError("image imports need Pillow")
        try:
            with Image.open(path) as image:
                return image.convert("RGBA")
        except (OSError, ValueError) as exc:
            raise RmyError(f"cannot load image '{path}': {exc}") from exc

    @staticmethod
    def _load_sound(path: Path):
        if not path.is_file():
            raise RmyError(f"sound file does not exist: {path}")
        try:
            import pygame.mixer as mixer
            if not mixer.get_init():
                mixer.init()
            return mixer.Sound(str(path))
        except Exception as exc:
            raise RmyError(f"cannot load sound '{path}' (requires pygame and an audio device): {exc}") from exc

    def _modify_element(self, rest: str) -> None:
        rest = rest.strip()
        click_action: str | None = None
        if rest.startswith("("):
            groups = self._parenthesized_groups(rest)
            if len(groups) not in (2, 3):
                raise RmyError("Modify-Element needs (id) (color) and optional (click)")
            reference, raw_value = groups[:2]
            if len(groups) == 3:
                click_action = groups[2].strip()
        else:
            reference, _, raw_value = rest.partition(" ")
            if not raw_value:
                raise RmyError("Modify-Element needs an element reference and value")
            modern = re.fullmatch(
                r'''\s*("(?:\\.|[^"])*"|'(?:\\.|[^'])*'|\S+)(?:\s+(.+?))?\s*''',
                raw_value,
                re.S,
            )
            if modern and modern.group(2):
                raw_value = modern.group(1)
                click_action = modern.group(2).strip()
        elements = self._elements_from_reference(reference)
        click_match = re.match(r"(?is)^-?click(?:\s*=\s*|\s+)(.+)$", raw_value.strip())
        if click_match:
            for _state, element in elements:
                if element["kind"] in ("shape", "text"): element["payload"]["click"] = click_match.group(1).strip()
            self._refresh_windows()
            return
        value = str(self._value(raw_value)).strip().strip("\"'")
        changed = False
        for _state, element in elements:
            payload = element["payload"]
            if element["kind"] == "shape": payload["fill"] = value; changed = True
            elif element["kind"] == "text": payload["color"] = value; changed = True
            elif element["kind"] == "textbox" and payload.get("widget"): payload["widget"].configure(fg=self._color(value)); changed = True
            if click_action is not None and element["kind"] in ("shape", "text"): payload["click"] = click_action
        if not changed: raise RmyError("Modify-Element found no recolorable elements")
        self._refresh_windows()

    def _set_element_active(self, rest: str, active: bool) -> None:
        reference = rest.strip()
        if reference.startswith("(") and reference.endswith(")"):
            reference = reference[1:-1].strip()
        affected_states: dict[int, dict[str, Any]] = {}
        for state, element in self._elements_from_reference(reference):
            element["active"] = active; affected_states[id(state)] = state
            widget = element["payload"].get("widget") if isinstance(element["payload"], dict) else None
            if widget:
                if active:
                    if "place" in element["payload"]: widget.place(**element["payload"]["place"])
                    else: widget.pack(**element["payload"].get("pack", {}))
                else:
                    if "place" in element["payload"]: widget.place_forget()
                    else: widget.pack_forget()
            elif element["kind"] == "window":
                state["window"].deiconify() if active else state["window"].withdraw()
        for state in affected_states.values(): self._draw_scene(state["canvas"], state)

    @staticmethod
    def _parenthesized_groups(text: str) -> list[str]:
        groups: list[str] = []
        position = 0
        while position < len(text):
            while position < len(text) and text[position].isspace():
                position += 1
            if position >= len(text):
                break
            if text[position] != "(":
                raise RmyError("expected parenthesized argument")
            end = RmyInterpreter._matching_delimiter(text, position, "(", ")")
            groups.append(text[position + 1:end].strip())
            position = end + 1
        return groups

    def _create_text_box(self, rest: str) -> None:
        groups = self._parenthesized_groups(rest)
        if len(groups) != 8:
            raise RmyError("Text-Box needs (input color) (x) (y) (default text) (default color) (size) (outline) (var)")
        if not self.windows:
            raise RmyError("Text-Box needs an existing window")
        state = self.windows[-1][2]
        input_color, x, y, default_text, default_color, size, outline, raw_var = groups
        variable = raw_var.strip().lstrip("$").strip("^")
        initial = str(self._value(default_text))
        entry = tk.Entry(
            state["window"],
            fg=self._color(self._value(default_color)),
            font=("Segoe UI", max(1, int(self._value(size)))),
            relief="solid" if bool(self._value(outline)) else "flat",
        )
        entry.insert(0, initial)
        placement = {"x": int(self._value(x)) * state["scale"], "y": int(self._value(y)) * state["scale"]}
        entry.place(**placement)
        payload = {
            "widget": entry, "place": placement, "variable": variable, "input_color": input_color,
            "default_text": initial, "customize": None,
        }
        self.variables[variable] = initial
        self.variable_types.setdefault(variable, "string")
        self.variable_visibility.setdefault(variable, "public")
        self.variable_nullable.setdefault(variable, False)
        self.variable_fields.setdefault(variable, {"data": initial})
        entry.bind("<FocusIn>", lambda _event, p=payload: self._textbox_focus(p))
        entry.bind("<KeyRelease>", lambda _event, p=payload: self._textbox_changed(p))
        self._register_element(state, "textbox", payload)

    def _textbox_focus(self, payload: dict[str, Any]) -> None:
        entry = payload["widget"]
        if entry.get() == payload["default_text"]:
            entry.delete(0, "end")
        entry.configure(fg=self._color(self._value(payload["input_color"])))

    def _textbox_changed(self, payload: dict[str, Any]) -> None:
        entry = payload["widget"]
        text = entry.get()
        rules = payload.get("customize")
        active = False
        if rules:
            blocked, allowed, blocked_strings, replacement, replace_any, inactive = rules
            if allowed.lower() != "text-any":
                text = "".join(character for character in text if character in allowed)
            if blocked.lower() != "string-nothing":
                text = "".join(replacement if character in blocked else character for character in text)
            for forbidden in blocked_strings:
                if forbidden in text:
                    text = text.replace(forbidden, replacement)
                    active = active or not inactive
            if text != entry.get():
                entry.delete(0, "end")
                entry.insert(0, text)
        variable = payload["variable"]
        self.variables[variable] = text
        self.variable_fields.setdefault(variable, {})["data"] = text
        self.variable_fields[variable]["active"] = active
        self.variable_fields[variable]["ya"] = (
            replace_any * len(text) if rules and replace_any.lower() not in ("string-nothing", "text-any", "") else text
        )

    def _customize_text_box(self, rest: str) -> None:
        groups = self._parenthesized_groups(rest)
        if len(groups) != 5:
            raise RmyError("Text-Customize needs (block) (allow) (block strings) (replacement) (replace any)")
        if not self._last_element or self._last_element["kind"] != "textbox":
            raise RmyError("Text-Customize must follow a Text-Box")
        block, allow, blocked_raw, replacement, replace_any = (str(self._value(item)) for item in groups)
        blocked_strings = re.findall(r"[\"'](.*?)[\"']", blocked_raw)
        inactive = replacement.endswith("?inactive")
        if inactive:
            replacement = replacement[:-9]
        self._last_element["payload"]["customize"] = (block, allow, blocked_strings, replacement, replace_any, inactive)

    def _start_server(self, rest: str) -> str:
        address = str(self._value(rest)).strip().strip("<>\"'")
        host, separator, port_text = address.rpartition(":")
        if not separator or not port_text.isdigit():
            host, port = address, 8080
        else:
            port = int(port_text)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(handler_self):
                body = b"Rmy server is running"
                handler_self.send_response(200)
                handler_self.send_header("Content-Type", "text/plain; charset=utf-8")
                handler_self.send_header("Content-Length", str(len(body)))
                handler_self.end_headers()
                handler_self.wfile.write(body)

            def log_message(handler_self, _format, *args):
                return

        try:
            server = socketserver.ThreadingTCPServer((host, port), Handler)
        except OSError as exc:
            raise RmyError(f"Start-Server could not bind {host}:{port}: {exc}") from exc
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=False)
        thread.start()
        self._servers.append(server)
        actual_host, actual_port = server.server_address[:2]
        reachable_host = "127.0.0.1" if actual_host in ("", "0.0.0.0", "::") else actual_host
        return f"http://{reachable_host}:{actual_port}/"

    @staticmethod
    def _server_variable_name(rest: str) -> str:
        raw = rest.strip()
        if raw.startswith("(") and raw.endswith(")"):
            raw = raw[1:-1].strip()
        name = raw.lstrip("$").strip("^")
        if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", name):
            raise RmyError("server command needs a variable name")
        return name

    def _create_server(self, rest: str) -> None:
        name = self._server_variable_name(rest)
        if name not in self.variables:
            raise RmyError(f"unknown variable '${name}'")
        address = str(self._read_variable(name))
        url = self._start_server(address)
        self.variables[name] = url
        self.variable_fields.setdefault(name, {})["address"] = url
        self.variable_fields[name].setdefault("data", "")

    def _read_server(self, rest: str) -> None:
        name = self._server_variable_name(rest)
        if name not in self.variables:
            raise RmyError(f"unknown variable '${name}'")
        url = str(self.variable_fields.get(name, {}).get("address", self.variables[name]))
        if not re.match(r"(?i)^https?://", url):
            url = "http://" + url
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                body = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
        except (OSError, urllib.error.URLError) as exc:
            raise RmyError(f"Read-Server could not read {url}: {exc}") from exc
        self.variable_fields.setdefault(name, {})["address"] = url
        self.variable_fields[name]["data"] = body
        self.output(body)

    def _get_setting(self, setting: str) -> Any:
        key = setting.strip().strip("\"'").lower().replace(" ", "_")
        if key == "brightness":
            return self._brightness_level()
        if key == "resolution":
            if self.root:
                return f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}"
            if sys.platform.startswith("win"):
                return f"{ctypes.windll.user32.GetSystemMetrics(0)}x{ctypes.windll.user32.GetSystemMetrics(1)}"
            return self._run_quiet(["system_profiler", "SPDisplaysDataType"]) if sys.platform == "darwin" else "unknown"
        if key == "apps_open":
            command = ["tasklist", "/FO", "CSV", "/NH"] if sys.platform.startswith("win") else ["ps", "-A", "-o", "comm="]
            return self._run_quiet(command)
        if key == "focus_app":
            if sys.platform.startswith("win"):
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                buffer = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buffer, length + 1)
                return buffer.value
            if sys.platform == "darwin":
                return self._run_quiet(["osascript", "-e", 'tell application "System Events" to get name of first process whose frontmost is true'])
            return self._run_quiet(["xdotool", "getwindowfocus", "getwindowname"])
        if key == "language":
            return locale.getlocale()[0] or "unknown"
        if key in ("time_format", "timeformat"):
            return self._time_format
        if key == "graphics":
            if sys.platform.startswith("win"):
                return self._run_quiet(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name"])
            return self._run_quiet(["system_profiler", "SPDisplaysDataType"]) if sys.platform == "darwin" else self._run_quiet(["sh", "-c", "lspci | grep -i 'vga\\|3d'"])
        if key == "storage":
            usage = shutil.disk_usage(Path.home())
            return usage.free
        if key == "ram":
            if sys.platform.startswith("win"):
                class MemoryStatus(ctypes.Structure):
                    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [(name, ctypes.c_ulonglong) for name in ("total", "available", "page_total", "page_available", "virtual_total", "virtual_available", "extended")]
                status = MemoryStatus()
                status.length = ctypes.sizeof(status)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
                return status.total
            return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) if hasattr(os, "sysconf") else -1
        if key.startswith("accessibility") or key in self._accessibility_settings:
            return self._accessibility_settings.get(key, False)
        raise RmyError(f"unknown setting '{setting}'")

    def _change_setting(self, rest: str) -> None:
        groups = self._parenthesized_groups(rest) if rest.lstrip().startswith("(") else self._tokens(rest)
        if len(groups) != 2:
            raise RmyError("Change-Setting needs (setting) (value)")
        setting = str(self._value(groups[0])).strip().strip("\"'")
        value = self._value(groups[1])
        key = setting.lower().replace(" ", "_")
        if key == "brightness":
            level = max(0, min(100, int(value)))
            if sys.platform.startswith("win"):
                command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{level})"]
            elif sys.platform.startswith("linux"):
                command = ["brightnessctl", "set", f"{level}%"]
            else:
                raise RmyError("Brightness cannot currently be changed on this operating system")
            if subprocess.run(command, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0).returncode != 0:
                raise RmyError("the operating system rejected the brightness change")
            return
        if key in ("time_format", "timeformat"):
            value = int(value)
            if value not in (12, 24):
                raise RmyError("Time format must be 12 or 24")
            self._time_format = value
            return
        if not (key.startswith("accessibility") or key in {"high_contrast", "screen_reader", "reduce_motion", "large_text", "color_filters"}):
            raise RmyError(f"setting '{setting}' cannot be changed")
        if not self._trusted_accessibility and not self._confirm_accessibility_change():
            return
        self._accessibility_settings[key] = value

    def _confirm_accessibility_change(self) -> bool:
        if self.root is None:
            self.root = tk.Tk()
            self.root.withdraw()
        overlay = tk.Toplevel(self.root)
        overlay.attributes("-fullscreen", True)
        overlay.attributes("-alpha", 0.5)
        overlay.configure(bg="black")
        overlay.attributes("-topmost", True)
        result = {"allowed": False}
        dialog = tk.Toplevel(overlay)
        dialog.title("Rmy accessibility warning")
        dialog.attributes("-topmost", True)
        tk.Label(dialog, text="An unknown app is trying to change an accessibility setting", padx=24, pady=20).pack()
        buttons = tk.Frame(dialog)
        buttons.pack(pady=(0, 16))

        def finish(allowed: bool, trusted: bool = False) -> None:
            result["allowed"] = allowed
            if trusted:
                self._trusted_accessibility = True
            dialog.destroy()
            overlay.destroy()

        tk.Button(buttons, text="Yes", command=lambda: finish(True)).pack(side="left", padx=5)
        tk.Button(buttons, text="No", command=lambda: finish(False)).pack(side="left", padx=5)
        tk.Button(buttons, text="More", command=lambda: trust.pack(pady=(0, 12))).pack(side="left", padx=5)
        trust = tk.Button(dialog, text="Trust this app", command=lambda: finish(True, True))
        dialog.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        dialog.grab_set()
        self.root.wait_window(dialog)
        return result["allowed"]

    @staticmethod
    def _process_name(value: Any) -> str:
        name = str(value).strip().strip("<>").strip('"\'')
        if not name:
            raise RmyError("process name cannot be empty")
        return name

    def _process_create(self, rest: str) -> None:
        arguments = self._split_arguments(self._call_contents(rest, "process.create"))
        if len(arguments) != 2:
            raise RmyError("process.create needs (process name, ID)")
        name = self._process_name(self._value(arguments[0]))
        identifier = self._id_value(self._value(arguments[1]))
        old = self.processes.get(identifier)
        if old and old[1].poll() is None:
            raise RmyError(f"process ID '{identifier}' is already running")
        try:
            process = subprocess.Popen([name])
        except OSError as exc:
            raise RmyError(f"could not start process '{name}': {exc}") from exc
        self.processes[identifier] = (name, process)

    def _process_destroy(self, rest: str) -> None:
        arguments = self._split_arguments(self._call_contents(rest, "process.destroy"))
        if len(arguments) == 1 and str(arguments[0]).strip().lower() in ("self", "rmy"):
            self.exit_code = 0
            self._close_windows()
            return
        if len(arguments) != 2:
            raise RmyError("process.destroy needs (process name, ID), (self), or (rmy)")
        requested_name = self._process_name(self._value(arguments[0]))
        identifier = self._id_value(self._value(arguments[1]))
        tracked = self.processes.get(identifier)
        if not tracked:
            raise RmyError(f"unknown process ID '{identifier}'")
        actual_name, process = tracked
        if Path(actual_name).name.lower() != Path(requested_name).name.lower():
            raise RmyError(f"process ID '{identifier}' belongs to '{actual_name}', not '{requested_name}'")
        if process.poll() is None:
            process.terminate()
        self.processes.pop(identifier, None)

    def _process_capture(self, rest: str) -> None:
        identifier = self._id_value(self._value(self._call_contents(rest, "process.capture")))
        tracked = self.processes.get(identifier)
        if not tracked or tracked[1].poll() is not None:
            raise RmyError(f"process ID '{identifier}' is not running")
        rect = self._process_window_rect(tracked[1].pid)
        if rect is None:
            raise RmyError(f"process ID '{identifier}' does not have a visible window yet")
        left, top, right, bottom = rect
        captured = self._grab_bbox(rect)
        state = self._create_window(
            f' -id="{identifier}"; -size ({right - left} {bottom - top}); -pos ({left} {top}); -windowend;',
            overlay=True,
        )
        state["drawings"].append({"kind": "image", "image": captured, "x": 0, "y": 0})
        state["window"].geometry(f"{right - left}x{bottom - top}{left:+d}{top:+d}")

    def _render_capture(self, rest: str) -> None:
        arguments = self._split_arguments(self._call_contents(rest, "render"))
        if len(arguments) != 2:
            raise RmyError("render needs a display.capture source and a destination")
        source = re.fullmatch(r"(?is)display\.capture\s+(.+)", arguments[0].strip())
        if not source:
            raise RmyError("render source must be display.capture")
        source_points, display_id = self._four_points_and_id(source.group(1), "display.capture")
        destination_points, window_id = self._four_points_and_id(arguments[1], "render destination")
        target = self._window_by_id(self._id_value(self._value(window_id)))
        if target is None:
            raise RmyError(f"unknown destination window ID '{self._id_value(self._value(window_id))}'")
        _win, _options, state = target
        drawing = {
            "kind": "capture", "source_points": source_points, "display_id": display_id,
            "destination_points": destination_points,
        }
        state["drawings"].append(drawing)
        self._register_element(state, "capture", drawing)

    @staticmethod
    def _four_points_and_id(text: str, name: str) -> tuple[list[str], str]:
        pair_pattern = re.compile(r"\(\s*[^()]+?\s+[^()]+?\s*\)")
        points = []
        position = 0
        for _ in range(4):
            match = pair_pattern.match(text, position)
            if not match:
                match = pair_pattern.search(text, position)
            if not match or text[position:match.start()].strip():
                raise RmyError(f"{name} needs four coordinate pairs followed by an ID")
            points.append(match.group(0))
            position = match.end()
        identifier = text[position:].strip()
        if not identifier:
            raise RmyError(f"{name} needs an ID after its four coordinate pairs")
        return points, identifier

    def _window_by_id(self, identifier: str):
        for entry in self.windows:
            if entry[2].get("id") == identifier:
                return entry
        return None

    def _destroy_window(self, identifier: str) -> None:
        entry = self._window_by_id(identifier)
        if entry is None:
            raise RmyError(f"unknown window ID '{identifier}'")
        win, _options, _state = entry
        self.windows.remove(entry)
        try:
            if win is self.root and self.windows:
                win.withdraw()
            elif win.winfo_exists():
                win.destroy()
        except tk.TclError:
            pass
        if not self.windows:
            try:
                if self.root and self.root.winfo_exists():
                    self.root.destroy()
            except tk.TclError:
                pass
            self.root = None

    @staticmethod
    def _process_window_rect(pid: int) -> tuple[int, int, int, int] | None:
        if not sys.platform.startswith("win"):
            raise RmyError("process.capture is currently available on Windows")
        found: list[tuple[int, int, int, int]] = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        @callback_type
        def callback(hwnd, _lparam):
            process_id = wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
            if process_id.value == pid and ctypes.windll.user32.IsWindowVisible(hwnd):
                rect = wintypes.RECT()
                if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)) and rect.right > rect.left and rect.bottom > rect.top:
                    found.append((rect.left, rect.top, rect.right, rect.bottom))
                    return False
            return True

        ctypes.windll.user32.EnumWindows(callback, 0)
        return found[0] if found else None

    def _create_window(self, block: str, overlay: bool = False) -> dict[str, Any]:
        options: dict[str, str] = {}
        buttons: list[tuple[str, str]] = []
        drawings: list[dict[str, Any]] = []
        current_button: str | None = None
        current_drawing: dict[str, Any] | None = None
        for part in self._window_parts(block):
            part = part.strip()
            if not part or part == "-windowend":
                continue
            found = re.match(r"-([A-Za-z]+)\s*(?:=\s*)?(.*)", part, re.S)
            if not found:
                continue
            key, value = found.group(1).lower(), found.group(2).strip()
            exit_flag = "-" + key
            if exit_flag in self.EXIT_FLAG_ALIASES:
                if exit_flag != "-decoexe" or self.compiled:
                    self.suppress_exit_code = True
                continue
            if key == "button":
                current_button = value
            elif key == "action" and current_button is not None:
                buttons.append((current_button, value))
                current_button = None
            elif key == "shape":
                current_drawing = {"kind": "shape", "points": value, "fill": "FFFFFF", "click": "none"}
                drawings.append(current_drawing)
            elif key == "fill" and current_drawing is not None:
                current_drawing["fill"] = value
            elif key == "text" and not value.startswith("=") and len(self._tokens(value)) >= 5:
                args = self._tokens(value)
                current_drawing = {
                    "kind": "text", "color": args[0], "x": args[1], "y": args[2],
                    "text": args[3], "size": args[4], "click": "none",
                }
                drawings.append(current_drawing)
            elif key == "click" and current_drawing is not None:
                current_drawing["click"] = value
            else:
                if value.startswith("="):
                    value = value[1:].strip()
                options[key] = value
        squit = self._option_flag(options, "squit", "q", "s")
        show_squit = self._option_flag(options, "showsquit", "ss", "sq", "qshowsquit", "qss", "qsq")
        scale = 10 if squit else 1
        size = self._pair(options.get("size", "(640 400)"), scale)
        position = self._pair(options["pos"], scale) if "pos" in options else None
        if "id" in options:
            window_id = self._id_value(self._value(options["id"]))
        else:
            while self._window_by_id(str(self._next_window_id)) is not None:
                self._next_window_id += 1
            window_id = str(self._next_window_id)
            self._next_window_id += 1
        if self._window_by_id(window_id) is not None:
            raise RmyError(f"window ID '{window_id}' is already in use")
        if self.root is None:
            self.root = tk.Tk()
            win: tk.Tk | tk.Toplevel = self.root
        else:
            win = tk.Toplevel(self.root)
        apply_rmy_icon(win)
        state: dict[str, Any] = {
            "buttons": buttons, "drawings": drawings, "scale": scale,
            "show_squit": show_squit, "hover": None, "overlay": overlay,
            "visible": True, "show_latched": False, "hide_at": None,
            "draggable": self._option_flag(options, "draggable"), "drag_origin": None,
            "id": window_id, "images": [], "elements": [],
        }
        self._register_element(state, "window", {"window_id": window_id})
        for drawing in drawings:
            self._register_element(state, drawing["kind"], drawing)
        win.title(str(self._value(options.get("title", '"Rmy"'))))
        if position:
            max_x = max(0, win.winfo_screenwidth() - int(size[0]))
            max_y = max(0, win.winfo_screenheight() - int(size[1]))
            position = (max(0, min(max_x, position[0])), max(0, min(max_y, position[1])))
        win.geometry(f"{int(size[0])}x{int(size[1])}" + (f"{int(position[0]):+d}{int(position[1]):+d}" if position else ""))
        if overlay:
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            opacity = int(self._value(options.get("opacity", "32767")))
            opacity = max(-32768, min(32767, opacity))
            win.attributes("-alpha", (opacity + 32768) / 65535)
            state["show"] = self._parse_show(options.get("show"))
        canvas = tk.Canvas(win, width=int(size[0]), height=int(size[1]), bg="white", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        state["canvas"] = canvas
        state["window"] = win
        key_action = options.get("key", "none")
        win.bind("<KeyPress>", lambda event, action=key_action: self._keyboard_key(event, action))
        win.after(50, canvas.focus_set)
        location = options.get("windowlocation")
        names: list[str] = []
        if location:
            names = re.findall(r"\^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^", location)
            if len(names) != 2:
                raise RmyError("-windowlocation needs two variables, such as ^mouseX^ ^mouseY^")
            self.variables.setdefault(names[0], 0)
            self.variables.setdefault(names[1], 0)
        canvas.bind("<Motion>", lambda event, n=names, s=state: self._mouse_location(event, n, s))
        canvas.bind("<ButtonPress-1>", lambda event, w=win, s=state: self._mouse_button(event, w, s, True), add="+")
        canvas.bind("<ButtonRelease-1>", lambda event, w=win, s=state: self._mouse_button(event, w, s, False), add="+")
        canvas.bind("<ButtonPress-3>", lambda event, s=state: self._mouse_right_button(event, s, True), add="+")
        canvas.bind("<ButtonRelease-3>", lambda event, s=state: self._mouse_right_button(event, s, False), add="+")
        canvas.bind("<B1-Motion>", lambda event, w=win, n=names, s=state: self._mouse_drag(event, w, n, s), add="+")
        if self._value(options.get("textbox", "false")):
            entry = tk.Entry(win, width=45)
            entry.pack(fill="x", padx=10, pady=8)
            self._register_element(state, "textbox", {"widget": entry, "pack": {"fill": "x", "padx": 10, "pady": 8}})
            action = options.get("txtaction", "none")
            if action.lower() != "none":
                entry.bind("<Return>", lambda _e, a=action: self._run_action(a))
        for caption, action in buttons:
            button = tk.Button(win, text=str(self._value(caption)), command=lambda a=action: self._run_action(a))
            button.pack(padx=20, pady=5)
            self._register_element(state, "button", {"widget": button, "pack": {"padx": 20, "pady": 5}})
        if not self._value(options.get("windowclose", "true")):
            win.protocol("WM_DELETE_WINDOW", lambda: None)
        win.resizable(bool(self._value(options.get("windowmaximize", "false"))), bool(self._value(options.get("windowmaximize", "false"))))
        self.windows.append((win, options, state))
        if overlay:
            self._update_overlay(win, state)
        return state

    def _create_page(self, block: str) -> dict[str, Any]:
        """Create an RS page using the normal window renderer."""
        state = self._create_window(block, overlay=False)
        state["page_number"] = len(self.pages) + 1
        self.pages.append(state)
        if len(self.pages) == 1:
            self.current_page = 1
        else:
            state["window"].withdraw()
            state["visible"] = False
        return state

    def _page_jump(self, destination: str) -> None:
        if not self.pages:
            raise RmyError("page.jump needs at least one page")
        raw = destination.strip()
        if raw.startswith("@{") and raw.endswith("}"):
            expression = raw[2:-1].strip()
            expression = re.sub(r"(?i)\bthis\b", str(self.current_page), expression)
            target = int(self._value(expression))
        elif raw.lower() == "this":
            target = self.current_page
        elif raw.lower() == "next":
            target = self.current_page + 1
        elif raw.lower() == "prev":
            target = self.current_page - 1
        else:
            target = int(self._value(raw))
        if target < 1 or target > len(self.pages):
            raise RmyError(f"page {target} does not exist")
        for page in self.pages:
            visible = page["page_number"] == target
            page["visible"] = visible
            if visible:
                page["window"].deiconify()
                page["window"].lift()
            else:
                page["window"].withdraw()
        self.current_page = target

    @staticmethod
    def _window_parts(block: str) -> list[str]:
        parts: list[str] = []
        start = 0
        quote: str | None = None
        for index, char in enumerate(block):
            if quote:
                if char == quote and (index == 0 or block[index - 1] != "\\"):
                    quote = None
            elif char in "\"'":
                quote = char
            elif char in ";\n":
                part = block[start:index].strip()
                if part:
                    parts.append(part)
                start = index + 1
        tail = block[start:].strip()
        if tail:
            parts.append(tail)
        return parts

    def _option_flag(self, options: dict[str, str], *names: str) -> bool:
        for name in names:
            if name in options:
                return True if not options[name] else bool(self._value(options[name]))
        return False

    def _pair(self, value: str, scale: int = 1) -> tuple[int, int]:
        expanded = str(self._value(value))
        match = re.fullmatch(r"\s*\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)\s*", expanded)
        if not match:
            raise RmyError(f"expected a coordinate pair, got {value}")
        return int(float(match.group(1)) * scale), int(float(match.group(2)) * scale)

    @staticmethod
    def _parse_show(value: str | None) -> tuple[str, str, str] | None:
        if value is None:
            return None
        parts = re.findall(r"\((.*?)\)", value)
        if len(parts) != 3:
            raise RmyError("-show needs (show condition) (milliseconds or 0) (hide condition)")
        return parts[0].strip(), parts[1].strip(), parts[2].strip()

    def _keyboard_key(self, event: tk.Event, action: str = "none") -> None:
        self.variables["0"] = event.keysym
        if event.keysym == self._last_key:
            self._key_repeat += 1
        else:
            self._last_key = event.keysym
            self._key_repeat = 0
        self.variables["2"] = f"{event.keysym}:{self._key_repeat}"

        if event.keysym == "Escape":
            self._escape_count += 1
        else:
            self._escape_count = 0
        state = int(getattr(event, "state", 0))
        ctrl_alt = bool(state & 0x4) and bool(state & (0x8 | 0x20000))
        expected = (("bar", True), ("backslash", True), ("Delete", False), ("BackSpace", False))
        key, needs_modifiers = expected[self._emergency_stage]
        if event.keysym == key and (ctrl_alt if needs_modifiers else True):
            self._emergency_stage += 1
        elif event.keysym not in ("Control_L", "Control_R", "Alt_L", "Alt_R"):
            self._emergency_stage = 0
        if self._escape_count >= 5 or self._emergency_stage >= len(expected):
            self.exit_code = 0
            self._close_windows()
            return
        if action.strip().lower() != "none":
            self._run_action(action)

    @staticmethod
    def _tokens(value: str) -> list[str]:
        try:
            return shlex.split(value, posix=True)
        except ValueError:
            return value.split()

    def _mouse_location(self, event: tk.Event, names: list[str], state: dict[str, Any]) -> None:
        scale = state.get("scale", 1)
        self.variables["4"] = self._coordinate_value(event.x / scale)
        self.variables["5"] = self._coordinate_value(event.y / scale)
        if len(names) == 2:
            self.variables[names[0]] = self.variables["4"]
            self.variables[names[1]] = self.variables["5"]
        state["hover"] = (event.x, event.y)

    @staticmethod
    def _coordinate_value(value: float) -> int | float:
        return int(value) if float(value).is_integer() else value

    def _mouse_button(self, event: tk.Event, win: tk.Tk | tk.Toplevel, state: dict[str, Any], pressed: bool) -> None:
        self.variables["3"] = 1 if pressed else 0
        self._mouse_location(event, [], state)
        if pressed and state.get("draggable"):
            state["drag_origin"] = (event.x_root, event.y_root, win.winfo_x(), win.winfo_y())
        elif not pressed:
            state["drag_origin"] = None

    def _mouse_right_button(self, event: tk.Event, state: dict[str, Any], pressed: bool) -> None:
        self.variables["6"] = 1 if pressed else 0
        self._mouse_location(event, [], state)

    def _mouse_drag(self, event: tk.Event, win: tk.Tk | tk.Toplevel, names: list[str], state: dict[str, Any]) -> None:
        self.variables["3"] = 1
        self._mouse_location(event, names, state)
        origin = state.get("drag_origin")
        if state.get("draggable") and origin:
            start_x, start_y, window_x, window_y = origin
            new_x = window_x + event.x_root - start_x
            new_y = window_y + event.y_root - start_y
            win.geometry(f"{new_x:+d}{new_y:+d}")

    @staticmethod
    def _color(value: Any) -> str:
        if isinstance(value, int) and 0 <= value <= 999999:
            value = f"{value:06d}"
        color = str(value).strip().strip('"\'')
        opacity = re.fullmatch(r"([0-9A-Fa-f]{6})%(\d{1,3})", color)
        if opacity:
            base = opacity.group(1)
            alpha = max(0, min(100, int(opacity.group(2)))) / 100
            channels = [int(base[index:index + 2], 16) for index in (0, 2, 4)]
            blended = [round(channel * alpha + 255 * (1 - alpha)) for channel in channels]
            return "#" + "".join(f"{channel:02X}" for channel in blended)
        if re.fullmatch(r"[0-9A-Fa-f]{6}", color):
            return "#" + color
        return color

    def _draw_scene(self, canvas: tk.Canvas, state: dict[str, Any]) -> None:
        canvas.delete("rmy-drawing")
        state["images"] = []
        scale = state["scale"]
        for drawing in state["drawings"]:
            if not drawing.get("element", {}).get("active", True):
                continue
            if drawing["kind"] == "shape":
                expanded = str(self._value(drawing["points"]))
                pairs = re.findall(r"\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)", expanded)
                if len(pairs) < 3:
                    continue
                coords = [float(number) * scale for pair in pairs for number in pair]
                item = canvas.create_polygon(
                    *coords, fill=self._color(self._value(drawing["fill"])), tags=("rmy-drawing",)
                )
            elif drawing["kind"] == "text":
                item = canvas.create_text(
                    float(self._value(drawing["x"])) * scale, float(self._value(drawing["y"])) * scale,
                    text=str(self._value(drawing["text"])),
                    fill=self._color(self._value(drawing["color"])),
                    font=("Segoe UI", max(1, int(self._value(drawing["size"])) * scale)),
                    anchor="nw", tags=("rmy-drawing",),
                )
            elif drawing["kind"] == "image":
                x, y = self._pair(drawing["position"], scale) if "position" in drawing else (drawing.get("x", 0), drawing.get("y", 0))
                item = self._canvas_image(canvas, state, drawing["image"], x, y)
            elif drawing["kind"] == "capture":
                item = self._draw_capture(canvas, state, drawing)
            else:
                continue
            action = str(drawing.get("click", "none")).strip()
            if action.lower() != "none":
                canvas.tag_bind(item, "<Button-1>", lambda _event, a=action: self._run_action(a))
        if state["show_squit"] and state["hover"]:
            x, y = state["hover"]
            qx, qy = int(x // 10), int(y // 10)
            left, top = qx * 10, qy * 10
            canvas.create_rectangle(left, top, left + 10, top + 10, outline="#FF00FF", width=2, tags=("rmy-drawing",))
            canvas.create_text(x + 12, y + 12, text=f"({qx} {qy})", fill="#FF00FF", anchor="nw", tags=("rmy-drawing",))

    def _canvas_image(self, canvas: tk.Canvas, state: dict[str, Any], image, x: int, y: int):
        if ImageTk is None:
            raise RmyError("screen capture needs Pillow")
        photo = ImageTk.PhotoImage(image, master=canvas)
        state["images"].append(photo)
        return canvas.create_image(x, y, image=photo, anchor="nw", tags=("rmy-drawing",))

    def _draw_capture(self, canvas: tk.Canvas, state: dict[str, Any], drawing: dict[str, Any]):
        source = [self._pair(point) for point in drawing["source_points"]]
        display_id = int(self._value(drawing["display_id"]))
        display_left, display_top, _display_right, _display_bottom = self._display_bounds(display_id)
        source_x = [point[0] + display_left for point in source]
        source_y = [point[1] + display_top for point in source]
        bbox = (min(source_x), min(source_y), max(source_x), max(source_y))
        if bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
            raise RmyError("display.capture coordinates must cover a non-empty area")
        captured = self._grab_bbox(bbox)
        destination = [self._pair(point, state["scale"]) for point in drawing["destination_points"]]
        destination_x = [point[0] for point in destination]
        destination_y = [point[1] for point in destination]
        left, top = min(destination_x), min(destination_y)
        width, height = max(destination_x) - left, max(destination_y) - top
        if width <= 0 or height <= 0:
            raise RmyError("render destination coordinates must cover a non-empty area")
        captured = captured.resize((width, height), Image.Resampling.BILINEAR)
        return self._canvas_image(canvas, state, captured, left, top)

    @staticmethod
    def _grab_bbox(bbox: tuple[int, int, int, int]):
        if ImageGrab is None:
            raise RmyError("screen capture needs Pillow")
        try:
            return ImageGrab.grab(bbox=bbox, all_screens=True)
        except Exception as exc:
            raise RmyError(f"screen capture failed: {exc}") from exc

    def _display_bounds(self, display_id: int) -> tuple[int, int, int, int]:
        if not sys.platform.startswith("win"):
            expected = 0 if self.variables.get("1") in (5, 6) else 1
            if display_id != expected or self.root is None:
                raise RmyError(f"unknown display ID '{display_id}'")
            return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

        monitors: list[tuple[bool, tuple[int, int, int, int]]] = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        @callback_type
        def callback(monitor, _hdc, _rect, _data):
            info = MonitorInfo()
            info.cbSize = ctypes.sizeof(MonitorInfo)
            if ctypes.windll.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                rect = info.rcMonitor
                monitors.append((bool(info.dwFlags & 1), (rect.left, rect.top, rect.right, rect.bottom)))
            return True

        ctypes.windll.user32.EnumDisplayMonitors(0, 0, callback, 0)
        monitors.sort(key=lambda item: (not item[0], item[1][0], item[1][1]))
        first_id = 0 if self.variables.get("1") in (5, 6) else 1
        index = display_id - first_id
        if index < 0 or index >= len(monitors):
            raise RmyError(f"unknown display ID '{display_id}'")
        return monitors[index][1]

    def _run_action(self, action: str) -> None:
        action = str(self._value(action)).strip()
        if action.startswith("[") and action.endswith("]"):
            action = action[1:-1].strip()
        try:
            if action in self.functions:
                self._call_function(action, [])
            elif self._looks_like_function_call(action):
                target, arguments = self._parse_function_call(action)
                if target not in self.functions:
                    raise RmyError(f"unknown function '{target}'")
                self._call_function(target, arguments)
            elif action.lower() != "none":
                self._execute(*self._compile(action))
            if self.exit_code is None:
                self._refresh_windows()
        except RmyError as exc:
            messagebox.showerror("Rmy error", str(exc))

    def _close_windows(self) -> None:
        for timer in self._timers:
            timer.cancel()
        self._timers.clear()
        for server in self._servers:
            server.shutdown()
            server.server_close()
        self._servers.clear()
        for win, _options, _state in list(self.windows):
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
        self.windows.clear()
        self.root = None

    def _refresh_windows(self) -> None:
        self._refresh_pending = False
        for win, options, state in list(self.windows):
            try:
                exists = win.winfo_exists()
            except tk.TclError:
                exists = False
            if not exists:
                continue
            win.title(str(self._value(options.get("title", '"Rmy"'))))
            if state.get("overlay"):
                self._update_overlay(win, state)
            self._draw_scene(state["canvas"], state)
        if self.update_blocks and not self._in_update and self.exit_code is None:
            self._in_update = True
            try:
                for code, labels in self.update_blocks:
                    self._execute(code, labels)
                    if self.exit_code is not None:
                        break
            finally:
                self._in_update = False
        if self.root and not self._refresh_pending:
            try:
                if self.root.winfo_exists():
                    self._refresh_pending = True
                    self.root.after(100, self._refresh_windows)
            except tk.TclError:
                self.root = None

    def _update_overlay(self, win: tk.Tk | tk.Toplevel, state: dict[str, Any]) -> None:
        show = state.get("show")
        if not show:
            return
        show_condition, duration, hide_condition = show
        should_show = self._condition(show_condition)
        if not should_show:
            state["show_latched"] = False
            if state["visible"] and state["hide_at"] is None:
                win.withdraw()
                state["visible"] = False
        if should_show and not state["visible"] and not state["show_latched"]:
            win.deiconify()
            state["visible"] = True
            state["show_latched"] = True
            milliseconds = float(self._value(duration))
            state["hide_at"] = time.monotonic() + milliseconds / 1000 if milliseconds > 0 else None
        elif should_show and state["visible"] and not state["show_latched"]:
            state["show_latched"] = True
            milliseconds = float(self._value(duration))
            state["hide_at"] = time.monotonic() + milliseconds / 1000 if milliseconds > 0 else None
        should_hide = False
        if state["visible"]:
            if state["hide_at"] is not None and time.monotonic() >= state["hide_at"]:
                should_hide = True
            elif float(self._value(duration)) == 0 and self._condition(hide_condition):
                should_hide = True
        if should_hide:
            win.withdraw()
            state["visible"] = False


class RmyApp(tk.Tk):
    CURSOR_COLORS = ("#FF3B30", "#1683FF", "#FFD60A", "#34C759")
    EDITOR_COLOR_DEFAULTS = {
        "background": "#FFFFFF", "foreground": "#1F2328",
        "keyword": "#005CC5", "directive": "#6F42C1", "variable": "#D73A49",
        "string": "#22863A", "number": "#B08800", "label": "#E36209",
        "boolean": "#735CDD", "comment": "#808080",
        "op_colon": "#24A148", "op_and": "#1683FF", "op_mod": "#B57EDC",
        "op_double_mod": "#7D3C98", "op_hashhash": "#F28C28",
        "op_grouped_not": "#FF3B30", "op_xor": "#C2185B",
        "op_or": "#FF4FB3", "op_not": "#FF3B30", "op_contains": "#D4A900",
        "error_foreground": "#FFFFFF", "error_background": "#D00000",
    }
    EDITOR_COLOR_LABELS = {
        "background": "Background", "foreground": "Normal text", "keyword": "Commands",
        "directive": "Directives", "variable": "Variables", "string": "Strings",
        "number": "Numbers", "label": "Labels", "boolean": "Booleans",
        "comment": "Comments", "op_colon": ": equality", "op_and": "& AND",
        "op_mod": "% filter/mod", "op_double_mod": "%% filter-all",
        "op_hashhash": "## filter-all", "op_grouped_not": "!() grouped NOT",
        "op_xor": "^ XOR", "op_or": "OR", "op_not": "NOT",
        "op_contains": "Contains", "error_foreground": "Error text",
        "error_background": "Error background",
    }

    def __init__(self):
        super().__init__()
        apply_rmy_icon(self)
        self.title("Rmy 0.22")
        self.geometry("800x600")
        self.editor_colors = self._load_editor_colors()
        toolbar = tk.Frame(self)
        toolbar.pack(fill="x", padx=8, pady=8)
        tk.Button(toolbar, text="Open", command=self.open_file).pack(side="left")
        tk.Button(toolbar, text="Save", command=self.save_file).pack(side="left", padx=6)
        tk.Button(toolbar, text="Run", command=self.run_code).pack(side="left", padx=6)
        tk.Button(toolbar, text="New Tab", command=self.new_tab).pack(side="left", padx=(12, 0))
        tk.Button(toolbar, text="Close Tab", command=self.close_tab).pack(side="left", padx=6)
        tk.Button(toolbar, text="Colors", command=self.open_color_editor).pack(side="left", padx=(12, 0))
        self._tab_states: dict[str, dict[str, Any]] = {}
        self._active_tab_id: str | None = None
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8)
        self.notebook.bind("<<NotebookTabChanged>>", self._tab_changed)
        self._create_editor_tab('%code\nreturn "Hello from Rmy!";\n%end\n')
        self.console = scrolledtext.ScrolledText(self, height=8, bg="#151515", fg="#eeeeee", font=("Consolas", 10))
        self.console.pack(fill="x", padx=8, pady=8)
        if sys.platform == "darwin":
            # Finder sends Open Document Apple Events to this Tcl command.
            self.createcommand("::tk::mac::OpenDocument", self._mac_open_documents)

    def _create_editor_tab(self, source: str = "", path: Path | None = None) -> str:
        frame = tk.Frame(self.notebook)
        gutter = tk.Canvas(frame, width=105, bg="#F3F3F3", highlightthickness=0)
        gutter.pack(side="left", fill="y")
        editor = scrolledtext.ScrolledText(
            frame, undo=True, font=("Consolas", 11),
            bg=self.editor_colors["background"], fg=self.editor_colors["foreground"],
            insertbackground=self.CURSOR_COLORS[0], insertwidth=2,
            selectbackground="#264F78", selectforeground="#FFFFFF",
        )
        editor.pack(side="left", fill="both", expand=True)
        label = path.name if path else "Untitled"
        self.notebook.add(frame, text=label)
        tab_id = str(frame)
        self._tab_states[tab_id] = {
            "frame": frame, "gutter": gutter, "editor": editor, "path": path,
            "multi_cursor_marks": [], "multi_cursor_widgets": [], "multi_cursor_counter": 0,
            "gutter_local_lines": set(), "highlight_job": None,
        }
        editor.insert("1.0", source)
        editor.edit_modified(False)
        editor.bind("<<Modified>>", self._editor_modified)
        editor.bind("<Control-Button-1>", self._add_cursor)
        editor.bind("<Button-1>", self._single_cursor_click, add="+")
        editor.bind("<KeyPress>", self._multi_cursor_keypress, add="+")
        editor.bind("<Control-s>", lambda _event: (self.save_file(), "break")[1])
        editor.bind("<Configure>", lambda _event: self.after_idle(self._redraw_editor_guides))
        editor.bind("<KeyRelease>", lambda _event: self.after_idle(self._redraw_editor_guides), add="+")
        editor.bind("<MouseWheel>", lambda _event: self.after_idle(self._redraw_editor_guides), add="+")
        gutter.bind("<Button-1>", self._gutter_click)
        editor.configure(yscrollcommand=lambda first, last, e=editor: (e.vbar.set(first, last), self.after_idle(self._redraw_editor_guides)))
        self.notebook.select(frame)
        self._activate_tab(tab_id)
        self._configure_highlighting()
        self._highlight_syntax()
        self._redraw_gutter()
        editor.focus_set()
        return tab_id

    def _save_active_tab_state(self) -> None:
        if self._active_tab_id and self._active_tab_id in self._tab_states:
            state = self._tab_states[self._active_tab_id]
            state.update(path=self.current_file, multi_cursor_marks=self._multi_cursor_marks,
                         multi_cursor_widgets=self._multi_cursor_widgets,
                         multi_cursor_counter=self._multi_cursor_counter,
                         gutter_local_lines=self._gutter_local_lines,
                         highlight_job=self._highlight_job)

    def _activate_tab(self, tab_id: str) -> None:
        if tab_id not in self._tab_states:
            return
        self._save_active_tab_state()
        state = self._tab_states[tab_id]
        self._active_tab_id = tab_id
        self.editor = state["editor"]
        self.gutter = state["gutter"]
        self.current_file = state["path"]
        self._multi_cursor_marks = state["multi_cursor_marks"]
        self._multi_cursor_widgets = state["multi_cursor_widgets"]
        self._multi_cursor_counter = state["multi_cursor_counter"]
        self._gutter_local_lines = state["gutter_local_lines"]
        self._highlight_job = state["highlight_job"]
        self.title(f"Rmy 0.22 — {self.current_file.name if self.current_file else 'Untitled'}")

    def _tab_changed(self, _event=None) -> None:
        selected = self.notebook.select()
        if selected:
            self._activate_tab(selected)
            self._configure_highlighting()
            self._highlight_syntax()
            self._redraw_editor_guides()

    def new_tab(self) -> None:
        self._create_editor_tab("%code\n\n%end\n")

    def close_tab(self) -> None:
        selected = self.notebook.select()
        if not selected:
            return
        if len(self.notebook.tabs()) == 1:
            self.editor.delete("1.0", "end")
            self.editor.insert("1.0", "%code\n\n%end\n")
            self.current_file = None
            self._tab_states[selected]["path"] = None
            self.notebook.tab(selected, text="Untitled")
            return
        state = self._tab_states.pop(selected)
        for widget in state["multi_cursor_widgets"]:
            widget.destroy()
        self.notebook.forget(selected)
        self._active_tab_id = None
        self._tab_changed()

    def _mac_open_documents(self, *paths: str) -> None:
        for path in paths:
            if str(path).lower().endswith((".rmy", ".rs")):
                self.load_file(Path(path))
                self.deiconify()
                self.lift()
                break

    @staticmethod
    def _editor_color_path() -> Path:
        return Path.home() / ".rmy" / "editor-colors.json"

    def _load_editor_colors(self) -> dict[str, str]:
        colors = dict(self.EDITOR_COLOR_DEFAULTS)
        try:
            saved = json.loads(self._editor_color_path().read_text(encoding="utf-8"))
            for key, value in saved.items():
                if key in colors and isinstance(value, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
                    colors[key] = value.upper()
        except (OSError, ValueError, TypeError):
            pass
        return colors

    def _save_editor_colors(self) -> None:
        path = self._editor_color_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.editor_colors, indent=2) + "\n", encoding="utf-8")

    def _apply_editor_colors(self) -> None:
        for state in self._tab_states.values():
            editor = state["editor"]
            editor.configure(
                bg=self.editor_colors["background"], fg=self.editor_colors["foreground"],
                insertbackground=self.editor_colors["foreground"],
            )
            for tag, color in self.editor_colors.items():
                if tag in ("background", "foreground", "error_foreground", "error_background"):
                    continue
                editor.tag_configure(tag, foreground=color)
            editor.tag_configure(
                "error", foreground=self.editor_colors["error_foreground"],
                background=self.editor_colors["error_background"],
            )
        self._highlight_syntax()

    def open_color_editor(self) -> None:
        dialog = tk.Toplevel(self)
        apply_rmy_icon(dialog)
        dialog.title("Rmy 0.22 Editor Colors")
        dialog.transient(self)
        dialog.resizable(False, True)
        body = tk.Frame(dialog, padx=12, pady=12)
        body.pack(fill="both", expand=True)

        def choose(key: str) -> None:
            _rgb, selected = colorchooser.askcolor(
                color=self.editor_colors[key], parent=dialog,
                title=f"Choose {self.EDITOR_COLOR_LABELS[key]} color",
            )
            if selected:
                self.editor_colors[key] = selected.upper()
                self._save_editor_colors()
                self._apply_editor_colors()
                rebuild()

        def reset() -> None:
            self.editor_colors = dict(self.EDITOR_COLOR_DEFAULTS)
            self._save_editor_colors()
            self._apply_editor_colors()
            rebuild()

        def rebuild() -> None:
            for child in body.winfo_children(): child.destroy()
            for row, (key, label) in enumerate(self.EDITOR_COLOR_LABELS.items()):
                tk.Label(body, text=label, anchor="w", width=22).grid(row=row, column=0, sticky="w", pady=2)
                tk.Button(
                    body, text=self.editor_colors[key], width=12,
                    bg=self.editor_colors[key],
                    fg="#000000" if sum(int(self.editor_colors[key][i:i + 2], 16) for i in (1, 3, 5)) > 380 else "#FFFFFF",
                    command=lambda selected_key=key: choose(selected_key),
                ).grid(row=row, column=1, sticky="ew", pady=2)
            tk.Button(body, text="Reset all colors", command=reset).grid(
                row=len(self.EDITOR_COLOR_LABELS), column=0, columnspan=2, sticky="ew", pady=(10, 0)
            )
        rebuild()

    def _configure_highlighting(self):
        self._apply_editor_colors()
        self.editor.tag_raise("comment")
        self.editor.tag_raise("string")
        self.editor.tag_raise("label")
        self.editor.tag_raise("error")

    def _editor_modified(self, _event=None):
        if not self.editor.edit_modified():
            return
        self.editor.edit_modified(False)
        if self._highlight_job is not None:
            self.after_cancel(self._highlight_job)
        self._highlight_job = self.after(80, self._highlight_syntax)
        self.after_idle(self._redraw_gutter)

    def _add_cursor(self, event: tk.Event) -> str:
        index = self.editor.index(f"@{event.x},{event.y}")
        existing = [self.editor.index(mark) for mark in self._multi_cursor_marks]
        if index not in existing and index != self.editor.index("insert"):
            name = f"rmy_multicursor_{self._multi_cursor_counter}"
            self._multi_cursor_counter += 1
            self.editor.mark_set(name, index)
            self.editor.mark_gravity(name, "right")
            self._multi_cursor_marks.append(name)
        self._draw_multi_cursors()
        return "break"

    def _single_cursor_click(self, _event: tk.Event) -> None:
        self.after_idle(self._clear_extra_cursors)

    def _clear_extra_cursors(self) -> None:
        for mark in self._multi_cursor_marks:
            self.editor.mark_unset(mark)
        self._multi_cursor_marks.clear()
        for cursor in self._multi_cursor_widgets:
            cursor.destroy()
        self._multi_cursor_widgets.clear()

    def _draw_multi_cursors(self) -> None:
        for cursor in self._multi_cursor_widgets:
            cursor.destroy()
        self._multi_cursor_widgets.clear()
        for number, mark in enumerate(self._multi_cursor_marks, start=1):
            bounds = self.editor.bbox(self.editor.index(mark))
            if bounds is None:
                continue
            x, y, _width, height = bounds
            color = self.CURSOR_COLORS[number % len(self.CURSOR_COLORS)]
            cursor = tk.Frame(self.editor, width=2, height=max(2, height), bg=color, bd=0, highlightthickness=0)
            cursor.place(x=x, y=y)
            cursor.lift()
            self._multi_cursor_widgets.append(cursor)

    def _redraw_editor_guides(self) -> None:
        self._redraw_gutter()
        self._draw_multi_cursors()
        self._draw_brace_guides()

    @staticmethod
    def _brace_guide_pairs(source: str) -> list[tuple[int, int]]:
        masked = re.sub(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|~~.*?(?:~~|$)|//[^\r\n]*''',
                        lambda m: "".join("\n" if c == "\n" else " " for c in m.group()), source, flags=re.S)
        stack, pairs = [], []
        for offset, char in enumerate(masked):
            if char == "{":
                stack.append(offset)
            elif char == "}" and stack:
                opening = stack.pop()
                line_start = masked.rfind("\n", 0, opening) + 1
                if not masked[line_start:opening].strip() and "\n" in masked[opening:offset]:
                    pairs.append((opening, offset))
        return pairs

    def _draw_brace_guides(self) -> None:
        editor = self.editor
        for widget in getattr(editor, "_brace_guides", []):
            widget.destroy()
        editor._brace_guides = []
        source = editor.get("1.0", "end-1c")
        for opening, closing in self._brace_guide_pairs(source):
            start = editor.bbox(f"1.0+{opening}c")
            end = editor.bbox(f"1.0+{closing}c")
            if start is None and end is None:
                continue
            bounds = start or end
            x = bounds[0] + bounds[2] // 2
            top = start[1] + start[3] if start else 0
            bottom = end[1] if end else editor.winfo_height()
            if bottom > top:
                guide = tk.Frame(editor, width=1, height=bottom-top,
                                 bg=self.editor_colors["comment"], bd=0)
                guide.place(x=x, y=top)
                editor._brace_guides.append(guide)

    def _multi_cursor_keypress(self, event: tk.Event):
        if not self._multi_cursor_marks or event.state & 0x4:
            return None
        indices = sorted((self.editor.index(mark) for mark in self._multi_cursor_marks), reverse=True)
        if event.keysym == "BackSpace":
            for index in indices:
                if self.editor.compare(index, ">", "1.0"):
                    self.editor.delete(f"{index}-1c", index)
        elif event.keysym == "Delete":
            for index in indices:
                self.editor.delete(index, f"{index}+1c")
        else:
            text = "\n" if event.keysym in ("Return", "KP_Enter") else "\t" if event.keysym == "Tab" else event.char
            if not text or ord(text[0]) < 32 and text not in ("\n", "\t"):
                return None
            for index in indices:
                self.editor.insert(index, text)
        self.after_idle(self._draw_multi_cursors)
        return None

    def _object_line_map(self) -> dict[int, tuple[int, str]]:
        result: dict[int, tuple[int, str]] = {}
        absolute = 0
        local = 0
        screen = "?"
        for line_number, line in enumerate(self.editor.get("1.0", "end-1c").splitlines(), 1):
            window = re.search(r"(?i)\bCreate-Element\s+window\s+([^;\s]+)|^\s*(?:window|overlay)\s*\{", line)
            if window:
                screen = window.group(1) if window.group(1) else str(local)
                local = 0
                result[line_number] = (absolute, f"0:{screen}")
                absolute += 1
                local = 1
                continue
            if re.search(r"(?i)^\s*(?:-shape|-text|-button|Text-Box\b|Create-Element\s+(?:shape|text)\b)", line):
                result[line_number] = (absolute, f"{local}:{screen}")
                absolute += 1
                local += 1
        return result

    def _redraw_gutter(self) -> None:
        if not hasattr(self, "gutter"):
            return
        self.gutter.delete("all")
        objects = self._object_line_map()
        line = int(self.editor.index("@0,0").split(".")[0])
        while True:
            info = self.editor.dlineinfo(f"{line}.0")
            if info is None:
                break
            y = info[1]
            self.gutter.create_text(4, y, anchor="nw", text=f"{line}:", fill="#666666", font=("Consolas", 10))
            if line in objects:
                absolute, local = objects[line]
                label = local if line in self._gutter_local_lines else str(absolute)
                self.gutter.create_text(48, y, anchor="nw", text=label, fill="#D35400", font=("Consolas", 10, "bold"))
            line += 1

    def _gutter_click(self, event: tk.Event) -> None:
        line = int(self.editor.index(f"@0,{event.y}").split(".")[0])
        if line in self._object_line_map():
            if line in self._gutter_local_lines:
                self._gutter_local_lines.remove(line)
            else:
                self._gutter_local_lines.add(line)
            self._redraw_gutter()

    def _add_regex_tag(self, tag: str, pattern: str, source: str, flags=0):
        for match in re.finditer(pattern, source, flags):
            self.editor.tag_add(tag, f"1.0+{match.start()}c", f"1.0+{match.end()}c")

    def _highlight_syntax(self):
        self._highlight_job = None
        source = self.editor.get("1.0", "end-1c")
        for tag in ("keyword", "directive", "variable", "string", "number", "label", "boolean", "comment", "op_colon", "op_and", "op_mod", "op_double_mod", "op_hashhash", "op_grouped_not", "op_xor", "op_or", "op_not", "op_contains", "error"):
            self.editor.tag_remove(tag, "1.0", "end")
        self._add_regex_tag("keyword", r"(?i)(?:%code|%end|%use|#!\s*init\s+env\.std|<gs\s*=\s*[A-Za-z_][A-Za-z0-9_.-]*>\s*:)|\b(?:return\.close|return|output(?:\.text)?|get-time|get-setting|change-setting|run|setbin|start-server|create-server|read-server|create-element|modify-element|activate-element|disable-element|text-box|text-customize|jump|jmp|bk|wait|window|overlay|page|page\.jump|update|try|except|yes|finally|if|elseif|else|while|define|function|public|private|int|float|string|list|any|bigint|bigdecimal|bin|render|negative|positive|(?:window|overlay|self|process)\.destroy|process\.(?:create|capture)|display\.capture|math\.(?:add|sub|multiply|div|pow|sqrt|abs))\b", source)
        self._add_regex_tag("directive", r"(?m)^\s*-[A-Za-z]+", source)
        self._add_regex_tag("keyword", r"(?i)\bsound\.play\b|\b(?:sound|image)\b", source)
        self._add_regex_tag("variable", r"\^[^\s;(){}\"']+\^|\$(?:[0-7](?:-v|\.v)?|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)", source)
        self._add_regex_tag("string", r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', source)
        self._add_regex_tag("number", r"(?<![\w])-(?:\d+(?:\.\d*)?|\.\d+)|(?<![\w])\d+(?:\.\d*)?(?![\w])|(?<![\w])\.\d+(?![\w])", source)
        self._add_regex_tag("label", r"(?m)^\s*[A-Za-z_]\w*:", source)
        self._add_regex_tag("boolean", r"(?i)(?:\$(?:true|false|null)|\bnull)\b", source)
        self._add_regex_tag("comment", r"~~.*?(?:~~|$)|//[^\r\n]*", source, re.S)
        self._add_regex_tag("op_colon", r"(?i)(?<!:)(?::|-eq\b|equals\b|==)(?!:)", source)
        self._add_regex_tag("op_and", r"(?i)(?<![\w-])(?:-and|and)(?![\w-])|&", source)
        self._add_regex_tag("op_double_mod", r"%%", source)
        self._add_regex_tag("op_hashhash", r"##", source)
        self._add_regex_tag("op_mod", r"(?<![%!])%(?![%A-Za-z])", source)
        self._add_regex_tag("op_grouped_not", r"!\s*(?=\()", source)
        self._add_regex_tag("op_xor", r"(?i)(?<!\^)(?:-xor\b|\^(?!\^?(?:[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\^))", source)
        self._add_regex_tag("op_or", r"(?i)(?<![\w-])(?:-or|or|\|)(?![\w-])", source)
        self._add_regex_tag("op_not", r"(?i)(?<![\w-])(?:-not|not|!)(?![\w-])", source)
        self._add_regex_tag("op_contains", r"(?i)(?<![\w-])(?:-contains|contains)(?![\w-])", source)
        if source.count("~~") % 2:
            start = source.rfind("~~")
            self.editor.tag_add("error", f"1.0+{start}c", "end-1c")
        directive_wrapper = bool(re.match(r"\s*(?:#!\s*init\s+env\.std[^\r\n]*[\r\n]+\s*)?%code\b", source, re.I))
        brace_source = re.sub(r"(?im)^\s*#!\s*init\s+env\.std[^\r\n]*[\r\n]*", "", source).strip()
        brace_wrapper = brace_source.startswith("{") and brace_source.endswith("}")
        if not directive_wrapper and not brace_wrapper:
            self.editor.tag_add("error", "1.0", "1.end")
        if directive_wrapper and not re.search(r"%end\s*$", source, re.I):
            self.editor.tag_add("error", "end-2l linestart", "end-1c")
        self._draw_brace_guides()

    def _mark_error_line(self, error: Exception):
        match = re.search(r"Line\s+(\d+)", str(error), re.I)
        if match:
            line = int(match.group(1)) + 1
            self.editor.tag_add("error", f"{line}.0", f"{line}.end")
            self.editor.see(f"{line}.0")

    def open_file(self):
        name = filedialog.askopenfilename(filetypes=[("Rmy and RS files", "*.rmy *.rs"), ("Rmy files", "*.rmy"), ("RS files", "*.rs"), ("All files", "*.*")])
        if name:
            self.load_file(Path(name))

    def save_file(self) -> None:
        path = self.current_file
        if path is None:
            selected = filedialog.asksaveasfilename(
                defaultextension=".rmy",
                filetypes=[("Rmy and RS files", "*.rmy *.rs"), ("Rmy files", "*.rmy"), ("RS files", "*.rs"), ("All files", "*.*")],
                parent=self,
            )
            if not selected:
                return
            path = Path(selected)
        try:
            path.write_text(self.editor.get("1.0", "end-1c"), encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Rmy Save Error", str(exc), parent=self)
            return
        self.current_file = path
        if self._active_tab_id:
            self._tab_states[self._active_tab_id]["path"] = path
            self.notebook.tab(self._active_tab_id, text=path.name)
        self.title(f"Rmy 0.22 — {path.name}")

    def load_file(self, path: Path) -> None:
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Rmy Error", str(exc), parent=self)
            return
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", source)
        self.current_file = path
        if self._active_tab_id:
            self._tab_states[self._active_tab_id]["path"] = path
            self.notebook.tab(self._active_tab_id, text=path.name)
        self.title(f"Rmy 0.22 — {path.name}")

    def _insert_rich_output(self, segments: list[tuple[str, str, str]]) -> None:
        """Render output.text masks in S/U/B/I order in the app console."""
        for color, style, value in segments:
            safe_color = "#eeeeee" if color.lower() == "default" else RmyInterpreter._color(color)
            tag = f"rich_{safe_color[1:]}_{style}"
            font_parts = []
            if style[2] == "1": font_parts.append("bold")
            if style[3] == "1": font_parts.append("italic")
            self.console.tag_configure(
                tag, foreground=safe_color,
                overstrike=style[0] == "1", underline=style[1] == "1",
                font=("Consolas", 10, " ".join(font_parts) or "normal"),
            )
            self.console.insert("end", value, tag)
        self.console.insert("end", "\n")

    def run_code(self):
        self.console.delete("1.0", "end")
        try:
            interpreter = RmyInterpreter(
                output=lambda value: self.console.insert("end", value + "\n"),
                warning=lambda value: messagebox.showwarning("Rmy warning", value, parent=self),
                rich_output=self._insert_rich_output,
            )
            interpreter.source_path = self.current_file
            code = interpreter.run(self.editor.get("1.0", "end"))
            if not interpreter.suppress_exit_code:
                self.console.insert("end", f"[Rmy Exited With Code {code}]\n")
        except Exception as exc:
            self.console.insert("end", f"Error: {exc}\n")
            self._mark_error_line(exc)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a .rmy/.rs file or open the Rmy 0.22 desktop runner")
    parser.add_argument("file", nargs="?", help="Rmy source file")
    args = parser.parse_args()
    if not args.file:
        RmyApp().mainloop()
        return 0
    try:
        return RmyInterpreter().run_file(args.file)
    except (OSError, RmyError) as exc:
        print(f"Rmy error: {exc}", file=sys.stderr)
        return 202


if __name__ == "__main__":
    raise SystemExit(main())
