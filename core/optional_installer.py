"""Download/remove optional mods, resource packs, and shaders on demand from manifest.json."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from core.launcher import download_file, get_mc_dir


USER_OPTIONALS_FILE = ".echoes_user_optionals.json"


@dataclass(frozen=True)
class OptionalAssetFile:
    path: str  # relative to instance root, e.g. ".minecraft/mods/Utility/blur-neoforge-6.3.1+1.21.1.jar"
    sha1: str
    size: int
    source: str
    url: str


@dataclass(frozen=True)
class OptionalCatalogItem:
    key: str  # pattern/id, e.g. "blur-neoforge", "Faithful 64x", "MakeUp-UltraFast"
    title: str
    kind: str  # "mod" | "resourcepack" | "shaderpack"
    file: OptionalAssetFile
    deps: list[OptionalAssetFile] = field(default_factory=list)


def _sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_target(instance_path: Path, rel_posix: str) -> Path:
    parts = [p for p in rel_posix.replace("\\", "/").split("/") if p]
    if parts and parts[0].lower() in (".minecraft", "minecraft"):
        return get_mc_dir(instance_path).joinpath(*parts[1:])
    return instance_path.joinpath(*parts)


def load_user_optionals(instance_path: Path) -> dict[str, dict]:
    """Load map of items installed via Echoes Manager's Download button."""
    p = instance_path / USER_OPTIONALS_FILE
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_user_optionals(instance_path: Path, data: dict[str, dict]) -> None:
    p = instance_path / USER_OPTIONALS_FILE
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def parse_optional_catalog(manifest_raw: dict) -> list[OptionalCatalogItem]:
    items: list[OptionalCatalogItem] = []
    for raw in manifest_raw.get("optional_catalog", []):
        if not isinstance(raw, dict) or "file" not in raw:
            continue
        f_raw = raw["file"]
        f_obj = OptionalAssetFile(
            path=str(f_raw.get("path", "")).replace("\\", "/"),
            sha1=str(f_raw.get("sha1", "")).lower(),
            size=int(f_raw.get("size", 0)),
            source=str(f_raw.get("source", "modrinth")),
            url=str(f_raw.get("url", "")),
        )
        deps: list[OptionalAssetFile] = []
        for d_raw in raw.get("deps", []):
            deps.append(
                OptionalAssetFile(
                    path=str(d_raw.get("path", "")).replace("\\", "/"),
                    sha1=str(d_raw.get("sha1", "")).lower(),
                    size=int(d_raw.get("size", 0)),
                    source=str(d_raw.get("source", "modrinth")),
                    url=str(d_raw.get("url", "")),
                )
            )
        items.append(
            OptionalCatalogItem(
                key=str(raw.get("key", "")),
                title=str(raw.get("title", raw.get("key", ""))),
                kind=str(raw.get("kind", "mod")),
                file=f_obj,
                deps=deps,
            )
        )
    return items


def _download_checked(asset: OptionalAssetFile, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    download_file(asset.url, tmp)
    if asset.sha1:
        actual = _sha1_file(tmp)
        if actual != asset.sha1:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"Ошибка SHA-1 для {dest.name}: ожидалось {asset.sha1[:10]}, получено {actual[:10]}.")
    shutil.move(str(tmp), str(dest))


def _enabled_path(rel_posix: str) -> str:
    return rel_posix[: -len(".disabled")] if rel_posix.lower().endswith(".disabled") else rel_posix


def download_optional_item(
    instance_path: Path,
    item: OptionalCatalogItem,
    *,
    log_cb: Callable[[str], None] | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """Download an optional mod/RP/shader (+ any missing dependencies) as enabled."""
    tracked = load_user_optionals(instance_path)
    downloaded_files: list[str] = []
    downloaded_deps: list[str] = []

    # 1. Install missing dependencies first
    for dep in item.deps:
        dep_rel = _enabled_path(dep.path)
        dep_dest = _resolve_target(instance_path, dep_rel)
        dep_disabled = dep_dest.with_name(dep_dest.name + ".disabled")
        if dep_dest.is_file():
            continue
        if dep_disabled.is_file():
            dep_disabled.rename(dep_dest)
            if log_cb:
                log_cb(f"Включена зависимость: {dep_dest.name}")
            downloaded_deps.append(dep_rel)
            continue
        if log_cb:
            log_cb(f"Скачиваю зависимость: {dep_dest.name}…")
        _download_checked(dep, dep_dest)
        downloaded_deps.append(dep_rel)

    # 2. Install main optional asset (enabled)
    main_rel = _enabled_path(item.file.path)
    main_dest = _resolve_target(instance_path, main_rel)
    if log_cb:
        log_cb(f"Скачиваю «{item.title}»: {main_dest.name}…")
    _download_checked(item.file, main_dest)
    downloaded_files.append(main_rel)

    # 3. Record in user optionals tracker so ONLY button-downloaded items can be uninstalled
    tracked[item.key.lower()] = {
        "key": item.key,
        "title": item.title,
        "kind": item.kind,
        "files": downloaded_files,
        "deps": downloaded_deps,
    }
    save_user_optionals(instance_path, tracked)

    # Auto-sync HMI + Mowzie's Mobs Fix if Hold My Items was just downloaded
    if item.kind == "mod":
        from core.mods_manager import sync_hmi_mowzie_fix

        changed, msg = sync_hmi_mowzie_fix(get_mc_dir(instance_path))
        if changed and msg and log_cb:
            log_cb(msg)

    return {"files": len(downloaded_files), "deps": len(downloaded_deps)}


def is_user_downloaded(instance_path: Path, key: str) -> bool:
    return key.lower() in load_user_optionals(instance_path)


def remove_optional_item(
    instance_path: Path,
    key: str,
    *,
    log_cb: Callable[[str], None] | None = None,
) -> dict[str, int]:
    """Remove an optional item (and unused deps) ONLY if it was downloaded via Echoes Manager."""
    tracked = load_user_optionals(instance_path)
    k_low = key.lower()
    if k_low not in tracked:
        raise ValueError("Удалять можно только те опциональные моды/паки, которые скачаны кнопкой в менеджере.")

    rec = tracked.pop(k_low)
    removed_files = 0
    removed_deps = 0

    for rel in rec.get("files", []):
        p = _resolve_target(instance_path, rel)
        for cand in (p, p.with_name(p.name + ".disabled")):
            if cand.is_file():
                cand.unlink(missing_ok=True)
                removed_files += 1
                if log_cb:
                    log_cb(f"Удалён файл: {cand.name}")

    # Collect deps still referenced by other tracked optional items
    still_needed: set[str] = set()
    for other in tracked.values():
        for d in other.get("deps", []):
            still_needed.add(d.lower())
        for f in other.get("files", []):
            still_needed.add(f.lower())

    for dep_rel in rec.get("deps", []):
        if dep_rel.lower() in still_needed:
            continue
        p = _resolve_target(instance_path, dep_rel)
        for cand in (p, p.with_name(p.name + ".disabled")):
            if cand.is_file():
                cand.unlink(missing_ok=True)
                removed_deps += 1
                if log_cb:
                    log_cb(f"Удалена неиспользуемая зависимость: {cand.name}")

    save_user_optionals(instance_path, tracked)

    if rec.get("kind") == "mod":
        from core.mods_manager import sync_hmi_mowzie_fix

        changed, msg = sync_hmi_mowzie_fix(get_mc_dir(instance_path))
        if changed and msg and log_cb:
            log_cb(msg)

    return {"files": removed_files, "deps": removed_deps}
