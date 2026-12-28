"""Cross-platform launcher detection, instance.cfg editor, RAM probe, and installer."""

from __future__ import annotations

import os
import platform
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

GITHUB_TIMEOUT = 20
USER_AGENT = "EchoesManager/1.0"


@dataclass(frozen=True)
class LauncherInfo:
    name: str
    root: Path
    instances_dir: Path
    is_flatpak: bool = False


@dataclass(frozen=True)
class InstanceInfo:
    name: str
    path: Path
    mc_dir: Path
    launcher_name: str
    is_recommended: bool = False


@dataclass(frozen=True)
class LauncherAsset:
    launcher: str
    version: str
    filename: str
    download_url: str
    size: int


def get_system_ram_mb() -> int:
    """Detect total physical RAM in megabytes (zero external deps)."""
    if sys.platform == "win32":
        try:
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return max(2048, int(stat.ullTotalPhys // (1024 * 1024)))
        except Exception:
            pass
        return 8192

    # Linux / POSIX
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2:
                        kb = int(parts[1])
                        return max(2048, kb // 1024)
        except OSError:
            pass
    return 8192


def recommend_ram_mb(total_ram_mb: int) -> int:
    """Return a safe recommended Minecraft RAM allocation in MB."""
    total_gb = total_ram_mb / 1024.0
    if total_gb >= 30:
        return 10240
    if total_gb >= 20:
        return 8192
    if total_gb >= 14:
        return 8192
    if total_gb >= 10:
        return 6144
    return 4096


DEFAULT_INSTANCE_NAME = "Echoes of the Realm"


def _windows_drive_roots() -> list[Path]:
    """Return existing Windows drive roots (e.g., C:\\, D:\\, E:\\)."""
    roots: list[Path] = []
    for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = Path(f"{letter}:/")
        try:
            if root.exists():
                roots.append(root)
        except OSError:
            continue
    return roots


def _looks_like_launcher_root(path: Path) -> bool:
    """Return True if path looks like a FreesmLauncher / PrismLauncher root folder."""
    if not path.exists() or not path.is_dir():
        return False
    markers = (
        "instances",
        "freesmlauncher.exe",
        "prismlauncher.exe",
        "freesmlauncher.cfg",
        "prismlauncher.cfg",
        "accounts.json",
    )
    for m in markers:
        if (path / m).exists():
            return True
    name_low = path.name.lower()
    if "freesmlauncher" in name_low or "prismlauncher" in name_low:
        return True
    return False


def _scan_windows_drives_for_launchers(
    drives: list[Path],
    *,
    max_depth: int = 3,
    time_budget_sec: float = 2.5,
) -> list[tuple[str, Path, bool]]:
    """Fast, time-bounded scan across Windows drives for nested portable Freesm/Prism folders."""
    import time

    deadline = time.monotonic() + time_budget_sec
    skip_dirs = {
        "windows",
        "programdata",
        "$recycle.bin",
        "system volume information",
        "recovery",
        "perflogs",
        "msocache",
        "config.msi",
        "intel",
        "amd",
        "nvidia",
        "steamlibrary",
        "node_modules",
        ".git",
        "__pycache__",
        "temp",
        "cache",
        "winsxs",
        "system32",
        "syswow64",
    }

    found: list[tuple[str, Path, bool]] = []
    seen: set[Path] = set()

    def _walk(directory: Path, depth: int) -> None:
        if depth > max_depth or time.monotonic() > deadline:
            return
        try:
            entries = list(os.scandir(directory))
        except OSError:
            return
        for ent in entries:
            if time.monotonic() > deadline:
                return
            try:
                if not ent.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            name_low = ent.name.lower()
            if name_low in skip_dirs or name_low.startswith("."):
                continue
            p = Path(ent.path)
            if "freesmlauncher" in name_low or "freesm launcher" in name_low:
                if (p / "instances").is_dir() or (p / "freesmlauncher.exe").is_file() or (p / "FreesmLauncher.exe").is_file():
                    if p not in seen:
                        seen.add(p)
                        found.append(("Freesm Launcher", p, False))
                    continue
            if "prismlauncher" in name_low or "prism launcher" in name_low:
                if (p / "instances").is_dir() or (p / "prismlauncher.exe").is_file() or (p / "PrismLauncher.exe").is_file():
                    if p not in seen:
                        seen.add(p)
                        found.append(("Prism Launcher", p, False))
                    continue
            # Also catch renamed folders that directly contain FreesmLauncher.exe / PrismLauncher.exe + instances/
            if depth <= 2:
                try:
                    if (p / "instances").is_dir() and (
                        (p / "FreesmLauncher.exe").is_file() or (p / "freesmlauncher.exe").is_file()
                    ):
                        if p not in seen:
                            seen.add(p)
                            found.append(("Freesm Launcher", p, False))
                        continue
                    if (p / "instances").is_dir() and (
                        (p / "PrismLauncher.exe").is_file() or (p / "prismlauncher.exe").is_file()
                    ):
                        if p not in seen:
                            seen.add(p)
                            found.append(("Prism Launcher", p, False))
                        continue
                except OSError:
                    pass
            _walk(p, depth + 1)

    for drv in drives:
        if time.monotonic() > deadline:
            break
        _walk(drv, 0)
    return found


def _candidate_launcher_dirs() -> list[tuple[str, Path, bool]]:
    home = Path.home()
    candidates: list[tuple[str, Path, bool]] = []
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
        local_appdata = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        candidates.extend(
            [
                ("Freesm Launcher", appdata / "FreesmLauncher", False),
                ("Freesm Launcher", local_appdata / "FreesmLauncher", False),
                ("Prism Launcher", appdata / "PrismLauncher", False),
                ("Prism Launcher", local_appdata / "PrismLauncher", False),
            ]
        )
        # Check next to the running executable first (very common portable layout)
        folder_names = (
            ("Freesm Launcher", "FreesmLauncher"),
            ("Freesm Launcher", "Freesm Launcher"),
            ("Prism Launcher", "PrismLauncher"),
            ("Prism Launcher", "Prism Launcher"),
        )
        try:
            exe_dir = Path(sys.executable).resolve().parent
            for label, fname in folder_names:
                candidates.append((label, exe_dir / fname, False))
                candidates.append((label, exe_dir.parent / fname, False))
        except OSError:
            pass
        # Probe common parents on all drives (depth 0-1)
        drives = _windows_drive_roots()
        common_parents = ("", "Games", "Launchers", "Minecraft", "Programs", "Program Files", "Apps")
        for drive in drives:
            for parent in common_parents:
                base = drive / parent if parent else drive
                for label, fname in folder_names:
                    candidates.append((label, base / fname, False))
        # Fast bounded scan (depth <= 3) catches nested custom folders like D:\Antigraviti papka\Minetcraft\FreesmLauncher
        candidates.extend(_scan_windows_drives_for_launchers(drives, max_depth=3, time_budget_sec=2.5))
    else:
        candidates.extend(
            [
                ("Freesm Launcher", home / ".local" / "share" / "FreesmLauncher", False),
                (
                    "Freesm Launcher (Flatpak)",
                    home / ".var" / "app" / "org.freesmlauncher.FreesmLauncher" / "data" / "FreesmLauncher",
                    True,
                ),
                ("Prism Launcher", home / ".local" / "share" / "PrismLauncher", False),
                (
                    "Prism Launcher (Flatpak)",
                    home / ".var" / "app" / "org.prismlauncher.PrismLauncher" / "data" / "PrismLauncher",
                    True,
                ),
            ]
        )
    return candidates


def resolve_target_folder(chosen: Path, default_instance_name: str = DEFAULT_INSTANCE_NAME) -> tuple[Path | None, Path]:
    """Normalize a user-selected folder into (launcher_root_or_None, target_instance_path).

    Handles:
    - Launcher root (e.g. D:\\FreesmLauncher) -> uses recommended instance or instances/Echoes of the Realm
    - instances/ directory (e.g. D:\\FreesmLauncher\\instances) -> uses recommended instance or Echoes of the Realm
    - .minecraft/ directory inside an instance -> steps up to the instance folder
    - Actual instance folder -> returned as-is
    """
    path = chosen.expanduser()
    name_low = path.name.lower()

    if name_low == "instances":
        launcher_root = path.parent
        instances_dir = path
    elif name_low in (".minecraft", "minecraft"):
        if (path.parent / "instance.cfg").exists() or (path.parent / "mmc-pack.json").exists():
            inst = path.parent
            lroot = inst.parent.parent if inst.parent.name.lower() == "instances" else None
            return lroot, inst
        return None, path.parent
    elif (path / "instance.cfg").exists() or (path / "mmc-pack.json").exists():
        lroot = path.parent.parent if path.parent.name.lower() == "instances" else None
        return lroot, path
    elif (path / "instances").is_dir() or _looks_like_launcher_root(path):
        launcher_root = path
        instances_dir = path / "instances"
    else:
        lroot = path.parent.parent if path.parent.name.lower() == "instances" else None
        return lroot, path

    # Pick an existing recommended instance if present, otherwise create/use default pack folder
    if instances_dir.is_dir():
        existing = find_instances(
            LauncherInfo(name="", root=launcher_root, instances_dir=instances_dir)
        )
        for inst in existing:
            if inst.is_recommended:
                return launcher_root, inst.path
    return launcher_root, instances_dir / default_instance_name


def detect_launchers(extra_roots: list[Path] | None = None) -> list[LauncherInfo]:
    """Find installed Freesm / Prism launcher data directories."""
    found: list[LauncherInfo] = []
    seen: set[Path] = set()

    for name, root, is_flatpak in _candidate_launcher_dirs():
        resolved = root.expanduser()
        if resolved.exists() and resolved not in seen:
            seen.add(resolved)
            found.append(
                LauncherInfo(
                    name=name,
                    root=resolved,
                    instances_dir=resolved / "instances",
                    is_flatpak=is_flatpak,
                )
            )

    if extra_roots:
        for root in extra_roots:
            resolved = root.expanduser()
            if resolved.exists() and resolved not in seen:
                seen.add(resolved)
                label = (
                    "Freesm Launcher"
                    if "freesm" in resolved.name.lower()
                    else "Prism Launcher"
                    if "prism" in resolved.name.lower()
                    else f"Лаунчер ({resolved.name})"
                )
                found.append(
                    LauncherInfo(
                        name=label,
                        root=resolved,
                        instances_dir=resolved / "instances",
                        is_flatpak="var/app" in resolved.as_posix(),
                    )
                )
    return found


def get_mc_dir(instance_path: Path) -> Path:
    """Resolve the .minecraft / minecraft folder inside an instance directory."""
    dot_mc = instance_path / ".minecraft"
    plain_mc = instance_path / "minecraft"
    if dot_mc.exists():
        return dot_mc
    if plain_mc.exists():
        return plain_mc
    return dot_mc


def _is_recommended_instance(name: str, cfg: dict[str, str]) -> bool:
    haystack = f"{name} {cfg.get('name', '')}".lower()
    if "echoes" in haystack or "realm" in haystack:
        return True
    if "1.21.1" in haystack and "neoforge" in haystack:
        return True
    return False


def find_instances(launcher: LauncherInfo) -> list[InstanceInfo]:
    """List valid instances inside a launcher's instances/ directory."""
    instances_dir = launcher.instances_dir
    if not instances_dir.exists():
        return []

    results: list[InstanceInfo] = []
    for entry in sorted(instances_dir.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name.startswith(".") or entry.name.startswith("_"):
            continue
        cfg_file = entry / "instance.cfg"
        mc_dir = get_mc_dir(entry)
        if not cfg_file.exists() and not mc_dir.exists():
            continue
        cfg = read_instance_cfg(cfg_file)
        display_name = cfg.get("name", entry.name)
        recommended = _is_recommended_instance(entry.name, cfg)
        results.append(
            InstanceInfo(
                name=display_name,
                path=entry,
                mc_dir=mc_dir,
                launcher_name=launcher.name,
                is_recommended=recommended,
            )
        )

    results.sort(key=lambda inst: (not inst.is_recommended, inst.name.lower()))
    return results


def read_instance_cfg(cfg_path: Path) -> dict[str, str]:
    """Read key=value pairs from the [General] section of instance.cfg."""
    if not cfg_path.exists():
        return {}
    result: dict[str, str] = {}
    in_general = False
    has_sections = False
    try:
        lines = cfg_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}

    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            has_sections = True
            in_general = line.lower() == "[general]"
            continue
        if (in_general or not has_sections) and "=" in raw:
            key, val = raw.split("=", 1)
            result[key.strip()] = val.strip()
    return result


def write_instance_cfg(cfg_path: Path, updates: dict[str, str | int | bool]) -> None:
    """Safely update keys strictly inside [General] of instance.cfg, preserving all other keys."""
    formatted: dict[str, str] = {}
    for k, v in updates.items():
        if isinstance(v, bool):
            formatted[k] = "true" if v else "false"
        else:
            formatted[k] = str(v)

    if not cfg_path.exists():
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        out_lines = ["[General]"]
        for k, v in formatted.items():
            out_lines.append(f"{k}={v}")
        cfg_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
        return

    raw_text = cfg_path.read_text(encoding="utf-8", errors="replace")
    newline = "\r\n" if "\r\n" in raw_text else "\n"
    lines = raw_text.splitlines()

    general_start = -1
    general_end = len(lines)
    for idx, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if stripped.lower() == "[general]":
                general_start = idx
            elif general_start != -1:
                general_end = idx
                break

    if general_start == -1:
        # Insert [General] section at top while preserving existing content
        new_section = ["[General]"] + [f"{k}={v}" for k, v in formatted.items()] + [""]
        final_lines = new_section + lines
        cfg_path.write_text(newline.join(final_lines) + newline, encoding="utf-8")
        return

    written_keys: set[str] = set()
    updated_section: list[str] = [lines[general_start]]
    for raw in lines[general_start + 1 : general_end]:
        stripped = raw.strip()
        if "=" in raw and not stripped.startswith(("#", ";")):
            key, _ = raw.split("=", 1)
            key_clean = key.strip()
            if key_clean in formatted:
                updated_section.append(f"{key_clean}={formatted[key_clean]}")
                written_keys.add(key_clean)
                continue
        updated_section.append(raw)

    # Append missing keys cleanly before trailing blank lines inside [General]
    insert_at = len(updated_section)
    while insert_at > 1 and not updated_section[insert_at - 1].strip():
        insert_at -= 1
    missing = [f"{k}={v}" for k, v in formatted.items() if k not in written_keys]
    updated_section = updated_section[:insert_at] + missing + updated_section[insert_at:]

    final_lines = lines[:general_start] + updated_section + lines[general_end:]
    cfg_path.write_text(newline.join(final_lines) + newline, encoding="utf-8")


def _detect_os_arch_tokens() -> tuple[str, list[str]]:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        arch_tokens = ["x86_64", "amd64", "x64"]
    elif machine in ("aarch64", "arm64"):
        arch_tokens = ["arm64", "aarch64"]
    else:
        arch_tokens = [machine]
    os_name = "windows" if sys.platform == "win32" else "linux"
    return os_name, arch_tokens


def fetch_latest_launcher_asset(launcher: str = "freesm") -> LauncherAsset:
    """Query GitHub Releases for the latest Freesm Launcher or Prism Launcher asset."""
    key = launcher.lower().strip()
    if "prism" in key:
        repo = "PrismLauncher/PrismLauncher"
        label = "Prism Launcher"
    else:
        repo = "FreesmTeam/FreesmLauncher"
        label = "Freesm Launcher"

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    resp = requests.get(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
        timeout=GITHUB_TIMEOUT,
    )
    resp.raise_for_status()
    data = resp.json()
    version = str(data.get("tag_name", "latest"))
    assets = data.get("assets", [])

    os_name, arch_tokens = _detect_os_arch_tokens()

    def score_asset(asset: dict) -> int:
        name = str(asset.get("name", "")).lower()
        if any(bad in name for bad in (".sha", ".sig", ".asc", ".zsync", "debug", "qt5")):
            return -100
        score = 0
        if os_name == "windows":
            if "windows" not in name:
                return -100
            if name.endswith(".exe") and "setup" in name:
                score += 40
            elif name.endswith(".exe"):
                score += 30
            elif name.endswith(".zip") and "portable" in name:
                score += 25
            elif name.endswith(".zip"):
                score += 15
            if "msvc" in name:
                score += 5
        else:
            if "linux" not in name and not name.endswith(".appimage"):
                return -100
            if name.endswith(".appimage"):
                score += 40
            elif name.endswith(".tar.gz"):
                score += 20
            elif name.endswith(".flatpak"):
                score += 10
        if any(tok in name for tok in arch_tokens):
            score += 20
        elif re.search(r"(arm64|aarch64)", name) and "arm64" not in arch_tokens:
            score -= 50
        return score

    ranked = sorted(
        ((score_asset(a), a) for a in assets),
        key=lambda item: item[0],
        reverse=True,
    )
    if not ranked or ranked[0][0] <= 0:
        raise RuntimeError(
            f"Не найден подходящий установочный файл {label} для {os_name} ({platform.machine()})."
        )

    best = ranked[0][1]
    return LauncherAsset(
        launcher=label,
        version=version,
        filename=str(best["name"]),
        download_url=str(best["browser_download_url"]),
        size=int(best.get("size", 0)),
    )


def download_file(
    url: str,
    dest: Path,
    progress_cb: Callable[[int, int], None] | None = None,
) -> Path:
    """Stream-download a file with optional (downloaded_bytes, total_bytes) callback."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(
        url,
        stream=True,
        headers={"User-Agent": USER_AGENT},
        timeout=GITHUB_TIMEOUT,
    ) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length", 0))
        downloaded = 0
        with dest.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=128 * 1024):
                if not chunk:
                    continue
                fh.write(chunk)
                downloaded += len(chunk)
                if progress_cb:
                    progress_cb(downloaded, total)
    if sys.platform != "win32" and dest.suffix.lower() == ".appimage":
        try:
            dest.chmod(dest.stat().st_mode | 0o111)
        except OSError:
            pass
    return dest
