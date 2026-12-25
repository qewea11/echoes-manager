"""Delta modpack updater via lightweight manifest.json (Modrinth CDN + GitHub raw)."""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

import requests

from core.launcher import GITHUB_TIMEOUT, USER_AGENT, download_file, get_mc_dir, read_instance_cfg
from core.updater import PROTECTED_MC_DIRS, _sanitize_instance_cfg_for_local_java, normalize_repo_slug


@dataclass(frozen=True)
class ManifestFile:
    path: str  # posix relative to instance root, e.g. ".minecraft/mods/Custom/foo.jar"
    sha1: str
    size: int
    source: str  # "modrinth" | "github"
    url: str


@dataclass(frozen=True)
class ManifestInfo:
    version: str
    pack_name: str
    repo: str
    branch: str
    generated_at: str
    managed_roots: list[str]
    files: list[ManifestFile]


@dataclass
class ManifestPlan:
    to_download: list[ManifestFile] = field(default_factory=list)
    to_remove: list[Path] = field(default_factory=list)
    unchanged: int = 0
    skipped_protected: int = 0
    download_bytes: int = 0


def compute_sha1(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_manifest(repo: str, branch: str = "main") -> ManifestInfo | None:
    """Fetch manifest.json from GitHub raw. Returns None on 404 (caller falls back to .zip)."""
    slug = normalize_repo_slug(repo)
    url = f"https://raw.githubusercontent.com/{slug}/{branch}/manifest.json"
    resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=GITHUB_TIMEOUT)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict) or "files" not in data:
        return None

    files: list[ManifestFile] = []
    for item in data.get("files", []):
        if not isinstance(item, dict):
            continue
        rel = str(item.get("path", "")).replace("\\", "/").lstrip("/")
        if not rel or ".." in PurePosixPath(rel).parts:
            continue
        files.append(
            ManifestFile(
                path=rel,
                sha1=str(item.get("sha1", "")).lower(),
                size=int(item.get("size", 0)),
                source=str(item.get("source", "github")),
                url=str(item.get("url", "")),
            )
        )

    return ManifestInfo(
        version=str(data.get("version", "latest")),
        pack_name=str(data.get("pack_name", "ECHOES OF THE REALM")),
        repo=slug,
        branch=branch,
        generated_at=str(data.get("generated_at", "")),
        managed_roots=[str(r).replace("\\", "/").rstrip("/") for r in data.get("managed_roots", [])],
        files=files,
    )


def _strip_disabled_suffix(rel_posix: str) -> str:
    low = rel_posix.lower()
    if low.endswith(".disabled"):
        return rel_posix[: -len(".disabled")]
    return rel_posix


def _is_protected_rel(rel_posix: str) -> bool:
    parts = [p.lower() for p in PurePosixPath(rel_posix).parts]
    if not parts:
        return True
    if parts[0] in (".minecraft", "minecraft") and len(parts) >= 2:
        return parts[1] in PROTECTED_MC_DIRS
    return parts[0] in PROTECTED_MC_DIRS


def _resolve_local_path(instance_path: Path, rel_posix: str) -> Path:
    parts = list(PurePosixPath(rel_posix).parts)
    if parts and parts[0].lower() in (".minecraft", "minecraft"):
        mc_dir = get_mc_dir(instance_path)
        return mc_dir.joinpath(*parts[1:])
    return instance_path.joinpath(*parts)


def diff_manifest_against_instance(
    manifest: ManifestInfo,
    instance_path: Path,
    *,
    keep_options_txt: bool = False,
) -> ManifestPlan:
    """Compare manifest.json against local instance files using SHA-1.

    Respects existing user .jar <-> .jar.disabled toggles for identical mod hashes.
    Never touches saves/, screenshots/, xaero/, or journeymap/.
    """
    plan = ManifestPlan()
    managed_base_paths: set[str] = set()

    for entry in manifest.files:
        if _is_protected_rel(entry.path):
            plan.skipped_protected += 1
            continue

        rel_low = entry.path.lower()
        if keep_options_txt and rel_low in (".minecraft/options.txt", "minecraft/options.txt", "options.txt"):
            local_opt = _resolve_local_path(instance_path, entry.path)
            if local_opt.exists():
                plan.unchanged += 1
                continue

        base_rel = _strip_disabled_suffix(entry.path).lower()
        managed_base_paths.add(base_rel)

        target = _resolve_local_path(instance_path, entry.path)
        alt_target = (
            target.with_name(target.name[: -len(".disabled")])
            if target.name.lower().endswith(".disabled")
            else target.with_name(target.name + ".disabled")
        )

        # Match either exact path or toggled .disabled variant with identical SHA-1
        matched_local = False
        for candidate in (target, alt_target):
            if candidate.is_file():
                try:
                    if not entry.sha1 or compute_sha1(candidate) == entry.sha1:
                        matched_local = True
                        break
                except OSError:
                    continue

        if matched_local:
            plan.unchanged += 1
        else:
            plan.to_download.append(entry)
            plan.download_bytes += max(0, entry.size)

    # Identify obsolete files in managed_roots (e.g. removed mods)
    for root_rel in manifest.managed_roots:
        local_root = _resolve_local_path(instance_path, root_rel)
        if not local_root.is_dir():
            continue
        for p in sorted(local_root.rglob("*")):
            if not p.is_file():
                continue
            rel_inside = p.relative_to(local_root).as_posix()
            full_rel = f"{root_rel}/{rel_inside}"
            if _is_protected_rel(full_rel):
                continue
            # Do not delete shader user configs (.zip.txt) if not managed explicitly
            if root_rel.lower().endswith("shaderpacks") and p.name.lower().endswith(".zip.txt"):
                continue
            if _strip_disabled_suffix(full_rel).lower() not in managed_base_paths:
                plan.to_remove.append(p)

    return plan


def apply_manifest_update(
    manifest: ManifestInfo,
    instance_path: Path,
    *,
    keep_options_txt: bool = False,
    log_cb: Callable[[str], None] | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """Download only changed/missing files from manifest.json and clean removed mods."""
    instance_path.mkdir(parents=True, exist_ok=True)
    mc_dir = get_mc_dir(instance_path)
    mc_dir.mkdir(parents=True, exist_ok=True)

    existing_cfg = read_instance_cfg(instance_path / "instance.cfg")
    prev_java_path = existing_cfg.get("JavaPath", "").strip()

    plan = diff_manifest_against_instance(manifest, instance_path, keep_options_txt=keep_options_txt)
    if log_cb:
        mb = plan.download_bytes / (1024 * 1024)
        log_cb(
            f"План обновления {manifest.version}: скачать {len(plan.to_download)} ({mb:.1f} МБ), "
            f"без изменений {plan.unchanged}, удалить устаревших {len(plan.to_remove)}."
        )

    downloaded = 0
    total = len(plan.to_download)
    touched_instance_cfg = False

    for idx, entry in enumerate(plan.to_download, start=1):
        target = _resolve_local_path(instance_path, entry.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".part")
        if log_cb:
            log_cb(f"[{idx}/{total}] {entry.source}: {entry.path}")
        download_file(entry.url, tmp)

        # Verify SHA-1 integrity if provided
        if entry.sha1:
            actual = compute_sha1(tmp)
            if actual != entry.sha1:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(
                    f"Ошибка контрольной суммы для {entry.path}: ожидалось {entry.sha1[:10]}, получено {actual[:10]}."
                )

        # Remove opposite .disabled variant when replacing with updated version
        alt_target = (
            target.with_name(target.name[: -len(".disabled")])
            if target.name.lower().endswith(".disabled")
            else target.with_name(target.name + ".disabled")
        )
        if alt_target.exists():
            alt_target.unlink(missing_ok=True)

        shutil.move(str(tmp), str(target))
        downloaded += 1
        if target == instance_path / "instance.cfg":
            touched_instance_cfg = True
        if progress_cb:
            progress_cb(idx, total)

    removed = 0
    for old_file in plan.to_remove:
        try:
            old_file.unlink(missing_ok=True)
            removed += 1
            if log_cb:
                log_cb(f"Удалён устаревший файл: {old_file.name}")
        except OSError:
            pass

    if touched_instance_cfg:
        _sanitize_instance_cfg_for_local_java(instance_path / "instance.cfg", prev_java_path, log_cb=log_cb)

    try:
        from core.graphics_presets import apply_monitor_fps_cap

        hz, target_fps = apply_monitor_fps_cap(mc_dir, offset=50)
        if log_cb and hz > 0:
            cap_label = "Без лимита (260)" if target_fps >= 260 else str(target_fps)
            log_cb(f"Ограничение FPS в options.txt: {cap_label} (монитор {hz} Гц + 50).")
    except Exception:
        pass

    return {
        "downloaded": downloaded,
        "unchanged": plan.unchanged,
        "removed": removed,
        "skipped_protected": plan.skipped_protected,
    }
