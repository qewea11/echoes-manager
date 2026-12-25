"""Self-updater for Echoes Manager via GitHub Releases (Linux + Windows)."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from core.launcher import GITHUB_TIMEOUT, USER_AGENT, download_file
from core.updater import normalize_repo_slug


@dataclass(frozen=True)
class ManagerReleaseInfo:
    tag: str
    name: str
    body: str
    asset_name: str
    download_url: str
    size: int
    published_at: str


def _parse_version(ver: str) -> tuple[int, ...]:
    cleaned = ver.strip().lstrip("vV")
    nums = re.findall(r"\d+", cleaned)
    if not nums:
        return (0,)
    return tuple(int(n) for n in nums[:4])


def is_newer_version(current: str, latest: str) -> bool:
    """Return True if semantic version `latest` is strictly newer than `current`."""
    cur_t = _parse_version(current)
    lat_t = _parse_version(latest)
    max_len = max(len(cur_t), len(lat_t))
    cur_padded = cur_t + (0,) * (max_len - len(cur_t))
    lat_padded = lat_t + (0,) * (max_len - len(lat_t))
    return lat_padded > cur_padded


def _select_platform_asset(assets: list[dict], *, target_platform: str | None = None) -> dict | None:
    plat = target_platform or sys.platform
    for asset in assets:
        name = str(asset.get("name", ""))
        low = name.lower()
        if any(bad in low for bad in (".sha", ".sig", ".asc", ".zip", ".tar", ".dmg")):
            continue
        if plat == "win32":
            if low.endswith(".exe") and "echoes" in low:
                return asset
        else:
            if not low.endswith(".exe") and "echoes" in low:
                return asset
    return None


def fetch_latest_manager_release(repo: str, *, target_platform: str | None = None) -> ManagerReleaseInfo | None:
    """Query GitHub Releases for the latest Echoes Manager binary for this OS.

    Returns None if no matching binary asset exists. Raises on HTTP/network errors.
    """
    slug = normalize_repo_slug(repo)
    url = f"https://api.github.com/repos/{slug}/releases/latest"
    resp = requests.get(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
        timeout=GITHUB_TIMEOUT,
    )
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    data = resp.json()

    assets = data.get("assets", [])
    best = _select_platform_asset(assets, target_platform=target_platform)
    if not best:
        return None

    return ManagerReleaseInfo(
        tag=str(data.get("tag_name", "")),
        name=str(data.get("name") or data.get("tag_name") or "Echoes Manager"),
        body=str(data.get("body") or "").strip(),
        asset_name=str(best["name"]),
        download_url=str(best["browser_download_url"]),
        size=int(best.get("size", 0)),
        published_at=str(data.get("published_at", "")),
    )


def download_and_apply_manager_update(
    rel: ManagerReleaseInfo,
    *,
    progress_cb: Callable[[int, int], None] | None = None,
    log_cb: Callable[[str], None] | None = None,
) -> tuple[str, Path]:
    """Download the new manager binary and stage self-replacement.

    Returns (mode, target_path) where mode is:
      - "restart": running as frozen binary; caller should quit Qt immediately so restart finishes.
      - "downloaded": running from source; file saved to ~/Downloads.
    """
    is_frozen = bool(getattr(sys, "frozen", False))
    if not is_frozen:
        dest = Path.home() / "Downloads" / rel.asset_name
        if log_cb:
            log_cb(f"Скачивание Echoes Manager {rel.tag} в {dest}…")
        download_file(rel.download_url, dest, progress_cb=progress_cb)
        if sys.platform != "win32":
            try:
                dest.chmod(dest.stat().st_mode | 0o111)
            except OSError:
                pass
        return "downloaded", dest

    current_exe = Path(sys.executable).resolve()
    staged = current_exe.with_name(f"{current_exe.stem}.update_tmp{current_exe.suffix}")
    if log_cb:
        log_cb(f"Скачивание Echoes Manager {rel.tag}…")
    download_file(rel.download_url, staged, progress_cb=progress_cb)

    if sys.platform == "win32":
        bat_path = Path(tempfile.gettempdir()) / "echoes_manager_self_update.bat"
        bat_script = (
            "@echo off\r\n"
            "ping 127.0.0.1 -n 3 > nul\r\n"
            f'move /Y "{staged}" "{current_exe}" > nul\r\n'
            f'start "" "{current_exe}"\r\n'
            'del "%~f0"\r\n'
        )
        bat_path.write_text(bat_script, encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen(["cmd", "/c", str(bat_path)], creationflags=flags, close_fds=True)
        return "restart", current_exe

    # Linux: atomic replace works even while the old binary is mapped in memory
    staged.chmod(staged.stat().st_mode | 0o111)
    os.replace(staged, current_exe)
    subprocess.Popen(
        [str(current_exe)],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    return "restart", current_exe
