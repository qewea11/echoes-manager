"""GitHub Releases modpack updater and safe zip installer."""

from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

import requests

from core.launcher import (
    DEFAULT_INSTANCE_NAME,
    GITHUB_TIMEOUT,
    USER_AGENT,
    download_file,
    get_mc_dir,
    read_instance_cfg,
    resolve_target_folder,
    write_instance_cfg,
)

# Folders inside .minecraft/ that must NEVER be touched, deleted, or overwritten.
PROTECTED_MC_DIRS = frozenset({"saves", "screenshots", "xaero", "journeymap"})

# Known modpack folders allowed to be extracted into .minecraft/.
MC_CONTENT_DIRS = frozenset(
    {
        "mods",
        "config",
        "defaultconfigs",
        "resourcepacks",
        "shaderpacks",
        "kubejs",
        "datapacks",
    }
)

# Root-level instance metadata files.
INSTANCE_ROOT_FILES = frozenset({"instance.cfg", "mmc-pack.json", "pack.toml", "icon.png"})


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    name: str
    body: str
    asset_name: str
    download_url: str
    size: int
    published_at: str


def normalize_repo_slug(repo_input: str) -> str:
    """Accept 'OWNER/REPO' or full GitHub URL and return 'OWNER/REPO'."""
    text = repo_input.strip().rstrip("/")
    for prefix in ("https://github.com/", "http://github.com/", "github.com/"):
        if text.lower().startswith(prefix):
            text = text[len(prefix) :]
    if text.endswith(".git"):
        text = text[:-4]
    parts = [p for p in text.split("/") if p]
    if len(parts) < 2:
        raise ValueError("Укажите репозиторий в формате OWNER/REPO (например, MyUser/echoes-of-the-realm).")
    return f"{parts[0]}/{parts[1]}"


def fetch_latest_release(repo: str) -> ReleaseInfo:
    """Check GitHub Releases API for the latest modpack .zip release."""
    slug = normalize_repo_slug(repo)
    url = f"https://api.github.com/repos/{slug}/releases/latest"
    resp = requests.get(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT},
        timeout=GITHUB_TIMEOUT,
    )
    if resp.status_code == 404:
        raise RuntimeError(
            f"Репозиторий «{slug}» или релиз не найден (404). Проверьте имя репозитория в настройках."
        )
    resp.raise_for_status()
    data = resp.json()

    assets = data.get("assets", [])
    zip_assets = [a for a in assets if str(a.get("name", "")).lower().endswith(".zip")]
    if not zip_assets:
        raise RuntimeError(f"В последнем релизе ({data.get('tag_name', '?')}) нет .zip-архива сборки.")

    # Prefer asset matching echoes / pack / modpack if multiple zips exist.
    def _rank(asset: dict) -> int:
        n = str(asset.get("name", "")).lower()
        score = 0
        if "echoes" in n:
            score += 30
        if "modpack" in n or "pack" in n:
            score += 10
        if "server" in n:
            score -= 20
        return score

    best = sorted(zip_assets, key=_rank, reverse=True)[0]
    return ReleaseInfo(
        tag=str(data.get("tag_name", "")),
        name=str(data.get("name") or data.get("tag_name") or "Release"),
        body=str(data.get("body") or "Описание изменений не указано.").strip(),
        asset_name=str(best["name"]),
        download_url=str(best["browser_download_url"]),
        size=int(best.get("size", 0)),
        published_at=str(data.get("published_at", "")),
    )


def _strip_single_wrapper(members: list[str]) -> str:
    """Detect if all non-empty entries share a single top-level wrapper directory."""
    top_levels: set[str] = set()
    for name in members:
        p = PurePosixPath(name)
        if not p.parts or p.parts[0] in ("", "."):
            continue
        # Only directories (entries with at least 2 parts) can be a wrapper directory
        if len(p.parts) < 2:
            return ""
        top_levels.add(p.parts[0])
    if len(top_levels) == 1:
        sole = next(iter(top_levels))
        if sole.lower() not in {".minecraft", "minecraft"} and sole.lower() not in MC_CONTENT_DIRS:
            return sole
    return ""


def _is_safe_path(base: Path, target: Path) -> bool:
    try:
        target.resolve().relative_to(base.resolve())
        return True
    except ValueError:
        return False


def _sanitize_instance_cfg_for_local_java(
    cfg_path: Path,
    prev_java_path: str,
    log_cb: Callable[[str], None] | None = None,
) -> None:
    """Make an unpacked instance.cfg safe on machines running Java 21 or another OS.

    - Strips `-XX:+UseCompactObjectHeaders` (Java 24/25-only flag that crashes Java 21)
      unless the active local JavaPath explicitly points to Java 24+.
    - Preserves the user's previous existing JavaPath if the archive's JavaPath does not
      exist on this machine (e.g., a Linux `/usr/lib/jvm/...` path unpacked on Windows).
    """
    if not cfg_path.exists():
        return
    cfg = read_instance_cfg(cfg_path)
    updates: dict[str, str | int | bool] = {}

    incoming_java = cfg.get("JavaPath", "").strip()
    active_java = incoming_java
    if incoming_java and not Path(incoming_java).exists():
        if prev_java_path and Path(prev_java_path).exists():
            updates["JavaPath"] = prev_java_path
            active_java = prev_java_path
        else:
            updates["JavaPath"] = ""
            active_java = ""
            if log_cb:
                log_cb("Путь JavaPath из архива не найден на этом ПК — сброшен на автовыбор лаунчера.")

    jvm_args = cfg.get("JvmArgs", "")
    is_java24_plus = bool(re.search(r"(java|jdk|graalvm|temurin|corretto|zulu)[^/\\]*[-_/](2[4-9]|[3-9]\d)", active_java.lower()))
    if "UseCompactObjectHeaders" in jvm_args and not is_java24_plus:
        cleaned = re.sub(r"\s*-XX:\+UseCompactObjectHeaders\b", "", jvm_args)
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        # Preserve surrounding quotes if originally quoted
        updates["JvmArgs"] = cleaned
        if log_cb:
            log_cb("Убран флаг -XX:+UseCompactObjectHeaders (несовместим с Java 21).")

    if updates:
        write_instance_cfg(cfg_path, updates)


def _auto_tune_instance_on_first_install(
    instance_path: Path,
    log_cb: Callable[[str], None] | None = None,
) -> None:
    """Auto-configure RAM and JVM flags on a brand-new install (safe for existing users)."""
    cfg_path = instance_path / "instance.cfg"
    try:
        from core.java_manager import auto_tune_jvm

        cfg = read_instance_cfg(cfg_path)
        active_java = cfg.get("JavaPath", "").strip().lower()
        java_major = 25 if re.search(r"(java|jdk|graalvm|temurin|corretto|zulu)[^/\\]*[-_/](2[5-9]|[3-9]\d)", active_java) else 21
        tuned = auto_tune_jvm(java_major=java_major)
        write_instance_cfg(
            cfg_path,
            {
                "OverrideMemory": True,
                "MinMemAlloc": tuned.ram_mb,
                "MaxMemAlloc": tuned.ram_mb,
                "OverrideJavaArgs": True,
                "JvmArgs": f'"{tuned.jvm_args}"',
                "IgnoreJavaCompatibility": True,
            },
        )
        if log_cb:
            log_cb(
                f"Автонастройка Java выполнена: {tuned.ram_mb} МБ ОЗУ, профиль {tuned.jvm_preset_key} "
                f"(Java {java_major}, {tuned.cpu_cores} потоков CPU)."
            )
    except Exception:
        pass


def install_pack_from_zip(
    zip_path: Path,
    instance_path: Path,
    *,
    keep_options_txt: bool = False,
    log_cb: Callable[[str], None] | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """Safely extract a modpack zip into an instance while NEVER touching saves/screenshots/xaero/journeymap."""
    if not zip_path.exists():
        raise FileNotFoundError(f"Архив не найден: {zip_path}")

    # Safety guard: never unpack directly into a launcher root or instances/ directory
    if instance_path.name.lower() == "instances" or (instance_path / "instances").is_dir():
        _, redirected = resolve_target_folder(instance_path, DEFAULT_INSTANCE_NAME)
        if log_cb:
            log_cb(f"Создана/выбрана папка инстанса: {redirected}")
        instance_path = redirected

    instance_path.mkdir(parents=True, exist_ok=True)
    mc_dir = get_mc_dir(instance_path)
    mc_dir.mkdir(parents=True, exist_ok=True)

    existing_cfg_path = instance_path / "instance.cfg"
    is_first_install = not existing_cfg_path.exists()
    existing_cfg = read_instance_cfg(existing_cfg_path)
    prev_java_path = existing_cfg.get("JavaPath", "").strip()
    extracted_instance_cfg = False

    stats = {"extracted": 0, "skipped_protected": 0, "skipped_options": 0}

    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = [info for info in zf.infolist() if not info.is_dir()]
        names = [info.filename.replace("\\", "/") for info in infos]
        wrapper = _strip_single_wrapper(names)
        if log_cb:
            log_cb(f"Открыт архив {zip_path.name} ({len(infos)} файлов)...")
            if wrapper:
                log_cb(f"Обнаружена корневая папка в архиве: {wrapper}/")

        total = len(infos)
        for idx, info in enumerate(infos, start=1):
            raw_name = info.filename.replace("\\", "/")
            posix = PurePosixPath(raw_name)
            parts = list(posix.parts)
            if wrapper and parts and parts[0] == wrapper:
                parts = parts[1:]
            if not parts:
                continue

            # Ignore macOS junk / path traversal attempts
            if "__MACOSX" in parts or ".." in parts:
                continue

            top = parts[0]
            top_low = top.lower()

            target: Path | None = None

            if top_low in (".minecraft", "minecraft"):
                sub_parts = parts[1:]
                if not sub_parts:
                    continue
                if sub_parts[0].lower() in PROTECTED_MC_DIRS:
                    stats["skipped_protected"] += 1
                    continue
                if keep_options_txt and len(sub_parts) == 1 and sub_parts[0].lower() == "options.txt":
                    if (mc_dir / "options.txt").exists():
                        stats["skipped_options"] += 1
                        continue
                target = mc_dir.joinpath(*sub_parts)
                if not _is_safe_path(mc_dir, target):
                    continue
            elif top_low in PROTECTED_MC_DIRS:
                stats["skipped_protected"] += 1
                continue
            elif top_low in INSTANCE_ROOT_FILES and len(parts) == 1:
                target = instance_path / top
                if not _is_safe_path(instance_path, target):
                    continue
            elif top_low in MC_CONTENT_DIRS:
                target = mc_dir.joinpath(*parts)
                if not _is_safe_path(mc_dir, target):
                    continue
            elif len(parts) == 1 and top_low == "options.txt":
                if keep_options_txt and (mc_dir / "options.txt").exists():
                    stats["skipped_options"] += 1
                    continue
                target = mc_dir / "options.txt"
            else:
                # Place other top-level files/folders inside .minecraft safely unless protected
                target = mc_dir.joinpath(*parts)
                if not _is_safe_path(mc_dir, target):
                    continue

            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            stats["extracted"] += 1
            if target == instance_path / "instance.cfg":
                extracted_instance_cfg = True

            if progress_cb and (idx % 20 == 0 or idx == total):
                progress_cb(idx, total)

    if extracted_instance_cfg:
        _sanitize_instance_cfg_for_local_java(instance_path / "instance.cfg", prev_java_path, log_cb=log_cb)
        if is_first_install:
            _auto_tune_instance_on_first_install(instance_path, log_cb=log_cb)

    # Auto-set maxFps in options.txt to (monitor refresh rate + 50)
    try:
        from core.graphics_presets import apply_monitor_fps_cap

        hz, target_fps = apply_monitor_fps_cap(mc_dir, offset=50)
        if log_cb and hz > 0:
            cap_label = "Без лимита (260)" if target_fps >= 260 else str(target_fps)
            log_cb(f"Ограничение FPS в options.txt: {cap_label} (монитор {hz} Гц + 50).")
    except Exception:
        pass

    if log_cb:
        log_cb(
            f"Готово! Извлечено файлов: {stats['extracted']}. "
            f"Защищено (saves/screenshots/xaero/journeymap): {stats['skipped_protected']}."
        )
        if stats["skipped_options"]:
            log_cb("Существующий options.txt сохранён без изменений.")
    return stats


def download_and_install_pack(
    url: str,
    instance_path: Path,
    *,
    keep_options_txt: bool = False,
    log_cb: Callable[[str], None] | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """Download a modpack zip to a temp folder and extract it safely."""
    with tempfile.TemporaryDirectory(prefix="echoes_dl_") as tmp_dir:
        tmp_zip = Path(tmp_dir) / "modpack.zip"
        if log_cb:
            log_cb(f"Скачивание сборки: {url}")
        download_file(url, tmp_zip, progress_cb=progress_cb)
        if log_cb:
            log_cb("Скачивание завершено. Начинаю безопасную распаковку...")
        return install_pack_from_zip(
            tmp_zip,
            instance_path,
            keep_options_txt=keep_options_txt,
            log_cb=log_cb,
            progress_cb=progress_cb,
        )
