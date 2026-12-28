"""Delta modpack updater via lightweight manifest.json (Modrinth CDN + GitHub raw)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

import requests

from core.launcher import GITHUB_TIMEOUT, USER_AGENT, download_file, get_mc_dir, read_instance_cfg
from core.updater import (
    PROTECTED_MC_DIRS,
    _auto_tune_instance_on_first_install,
    _sanitize_instance_cfg_for_local_java,
    normalize_repo_slug,
)

TRACKED_STATE_FILENAME = ".echoes_manifest_files.json"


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
    optional_catalog: list[dict] = field(default_factory=list)
    notes: str = ""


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
        optional_catalog=list(data.get("optional_catalog", [])) if isinstance(data.get("optional_catalog"), list) else [],
        notes=str(data.get("notes", "")).strip(),
    )


def cleanup_stale_part_files(instance_path: Path) -> int:
    """Remove leftover interrupted-download *.part files inside the instance."""
    mc_dir = get_mc_dir(instance_path)
    removed = 0
    for sub in ("mods", "resourcepacks", "shaderpacks", "config"):
        base = mc_dir / sub
        if not base.is_dir():
            continue
        for p in base.rglob("*.part"):
            if p.is_file():
                try:
                    p.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
    return removed


def _strip_disabled_suffix(rel_posix: str) -> str:
    low = rel_posix.lower()
    if low.endswith(".disabled"):
        return rel_posix[: -len(".disabled")]
    return rel_posix


def _mod_stem(filename: str) -> str:
    """Extract normalized mod base name without .disabled/.jar, loader tags, or version numbers."""
    name = _strip_disabled_suffix(filename).lower()
    if name.endswith(".jar"):
        name = name[:-4]
    # Remove bracketed MC tags and split at first version token (e.g. -1.21.1, _v2.0, -neoforge-1.2)
    name = re.sub(r"\+mc\[[^\]]*\]", "", name)
    name = re.sub(r"[-_+](?:neo)?forge(?:[-_+]|$)", "-", name)
    name = re.sub(r"[-_+]fabric(?:[-_+]|$)", "-", name)
    name = re.sub(r"[-_+]mc\d+(?:\.\d+)*", "", name)
    m = re.match(r"^([a-z][a-z0-9_.\s]*?)[-_+]+v?\d+(?:\.\d+)*", name)
    if m:
        stem = m.group(1)
    else:
        stem = name
    return re.sub(r"[^a-z0-9]", "", stem)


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


def _load_tracked_paths(instance_path: Path) -> dict[str, str]:
    """Load mapping of lowercased base path -> original-case base path from previous manifest."""
    state_file = instance_path / TRACKED_STATE_FILENAME
    if not state_file.is_file():
        return {}
    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            result: dict[str, str] = {}
            for p in raw:
                orig = _strip_disabled_suffix(str(p).replace("\\", "/"))
                result[orig.lower()] = orig
            return result
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def _save_tracked_paths(instance_path: Path, managed_base_paths: set[str]) -> None:
    state_file = instance_path / TRACKED_STATE_FILENAME
    try:
        state_file.write_text(
            json.dumps(sorted(managed_base_paths), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def diff_manifest_against_instance(
    manifest: ManifestInfo,
    instance_path: Path,
    *,
    keep_options_txt: bool = False,
) -> ManifestPlan:
    """Compare manifest.json against local instance files using SHA-1.

    Respects existing user .jar <-> .jar.disabled toggles for identical mod hashes.
    Only marks files for removal if they belonged to the PREVIOUSLY installed manifest
    (so mods/resourcepacks/shaders added manually by the player are NEVER deleted).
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

        # Match either exact path, toggled .disabled variant, OR any file in same dir with identical SHA-1
        matched_local = False
        for candidate in (target, alt_target):
            if candidate.is_file():
                try:
                    if not entry.sha1 or compute_sha1(candidate) == entry.sha1:
                        matched_local = True
                        break
                except OSError:
                    continue

        if not matched_local and entry.sha1 and target.parent.is_dir():
            for existing in target.parent.iterdir():
                if not existing.is_file():
                    continue
                try:
                    if existing.stat().st_size == entry.size and compute_sha1(existing) == entry.sha1:
                        matched_local = True
                        break
                except OSError:
                    continue

        if matched_local:
            plan.unchanged += 1
        else:
            plan.to_download.append(entry)
            plan.download_bytes += max(0, entry.size)
            # If upgrading a mod to a newer version, replace its old .jar / .jar.disabled in the same folder
            if entry.path.lower().startswith(".minecraft/mods/") and target.name.lower().endswith((".jar", ".jar.disabled")):
                new_stem = _mod_stem(target.name)
                if len(new_stem) >= 3 and target.parent.is_dir():
                    for existing in target.parent.iterdir():
                        if not existing.is_file():
                            continue
                        if existing in (target, alt_target) or existing in plan.to_remove:
                            continue
                        if not existing.name.lower().endswith((".jar", ".jar.disabled")):
                            continue
                        if _mod_stem(existing.name) == new_stem:
                            plan.to_remove.append(existing)

    # Only remove files that were tracked by the PREVIOUS manifest AND are gone from the new one.
    # Manually installed user mods/resourcepacks/shaders are NEVER deleted!
    prev_tracked = _load_tracked_paths(instance_path)
    removed_keys = set(prev_tracked.keys()) - managed_base_paths
    for base_rel_low in sorted(removed_keys):
        if _is_protected_rel(base_rel_low):
            continue
        if not any(base_rel_low.startswith(r.lower() + "/") for r in manifest.managed_roots):
            continue
        orig_rel = prev_tracked[base_rel_low]
        candidate = _resolve_local_path(instance_path, orig_rel)
        for p in (candidate, candidate.with_name(candidate.name + ".disabled")):
            if p.is_file() and p not in plan.to_remove:
                plan.to_remove.append(p)
        parent = candidate.parent
        if parent.is_dir():
            target_name_low = candidate.name.lower()
            for child in parent.iterdir():
                if not child.is_file():
                    continue
                child_base = _strip_disabled_suffix(child.name).lower()
                if child_base == target_name_low and child not in plan.to_remove:
                    plan.to_remove.append(child)

    return plan


def apply_manifest_update(
    manifest: ManifestInfo,
    instance_path: Path,
    *,
    keep_options_txt: bool = False,
    monitor_hz_override: int | None = None,
    log_cb: Callable[[str], None] | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> dict[str, int]:
    """Download only changed/missing files from manifest.json and clean removed mods."""
    instance_path.mkdir(parents=True, exist_ok=True)
    mc_dir = get_mc_dir(instance_path)
    mc_dir.mkdir(parents=True, exist_ok=True)
    cleaned_parts = cleanup_stale_part_files(instance_path)
    if log_cb and cleaned_parts > 0:
        log_cb(f"Очищено недокачанных временных файлов (.part): {cleaned_parts}.")

    existing_cfg_path = instance_path / "instance.cfg"
    is_first_install = not existing_cfg_path.exists()
    existing_cfg = read_instance_cfg(existing_cfg_path)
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

    if total > 0:
        import threading
        from concurrent.futures import ThreadPoolExecutor, as_completed

        thread_local = threading.local()
        lock = threading.Lock()
        done_count = 0

        def _get_session() -> requests.Session:
            sess = getattr(thread_local, "session", None)
            if sess is None:
                sess = requests.Session()
                sess.headers.update({"User-Agent": USER_AGENT})
                thread_local.session = sess
            return sess

        def _download_one(entry: ManifestFile) -> tuple[ManifestFile, Path]:
            target = _resolve_local_path(instance_path, entry.path)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".part")

            last_err: Exception | None = None
            for attempt in range(1, 4):
                try:
                    sess = _get_session()
                    with sess.get(entry.url, stream=True, timeout=(15, 60)) as resp:
                        resp.raise_for_status()
                        with tmp.open("wb") as fh:
                            for chunk in resp.iter_content(chunk_size=256 * 1024):
                                if chunk:
                                    fh.write(chunk)
                    if entry.sha1:
                        actual = compute_sha1(tmp)
                        if actual != entry.sha1:
                            tmp.unlink(missing_ok=True)
                            raise RuntimeError(
                                f"Ошибка SHA-1 для {entry.path}: ожидалось {entry.sha1[:10]}, получено {actual[:10]}."
                            )
                    last_err = None
                    break
                except Exception as exc:
                    tmp.unlink(missing_ok=True)
                    last_err = exc
                    if attempt >= 3:
                        raise RuntimeError(f"Не удалось скачать {entry.path}: {last_err}") from last_err

            alt_target = (
                target.with_name(target.name[: -len(".disabled")])
                if target.name.lower().endswith(".disabled")
                else target.with_name(target.name + ".disabled")
            )
            if alt_target.exists():
                alt_target.unlink(missing_ok=True)
            shutil.move(str(tmp), str(target))
            return entry, target

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_download_one, entry) for entry in plan.to_download]
            for fut in as_completed(futures):
                entry, target = fut.result()
                with lock:
                    done_count += 1
                    downloaded += 1
                    if target == instance_path / "instance.cfg":
                        touched_instance_cfg = True
                    if log_cb and (done_count <= 20 or done_count % 25 == 0 or done_count == total or entry.size >= 5 * 1024 * 1024):
                        log_cb(f"[{done_count}/{total}] {entry.source}: {entry.path}")
                    if progress_cb:
                        progress_cb(done_count, total)

    removed = 0
    for old_file in plan.to_remove:
        try:
            old_file.unlink(missing_ok=True)
            removed += 1
            if log_cb:
                log_cb(f"Удалён устаревший файл: {old_file.name}")
        except OSError:
            pass

    # Save current manifest's managed paths (preserving original casing) so future updates only prune removed pack files
    current_managed = {
        _strip_disabled_suffix(entry.path)
        for entry in manifest.files
        if not _is_protected_rel(entry.path)
        and any(_strip_disabled_suffix(entry.path).lower().startswith(r.lower() + "/") for r in manifest.managed_roots)
    }
    _save_tracked_paths(instance_path, current_managed)

    if touched_instance_cfg:
        _sanitize_instance_cfg_for_local_java(instance_path / "instance.cfg", prev_java_path, log_cb=log_cb)
        if is_first_install:
            _auto_tune_instance_on_first_install(instance_path, log_cb=log_cb)

    try:
        from core.graphics_presets import apply_monitor_fps_cap, apply_sodium_cpu_threads

        hz, target_fps = apply_monitor_fps_cap(mc_dir, offset=50, hz_override=monitor_hz_override)
        if log_cb and hz > 0:
            cap_label = "Без лимита (260)" if target_fps >= 260 else str(target_fps)
            log_cb(f"Ограничение FPS в options.txt: {cap_label} (монитор {hz} Гц + 50).")
        threads = apply_sodium_cpu_threads(mc_dir)
        if log_cb and threads > 0:
            log_cb(f"Потоки Sodium (chunk_builder_threads): {threads}.")
    except Exception:
        pass

    return {
        "downloaded": downloaded,
        "unchanged": plan.unchanged,
        "removed": removed,
        "skipped_protected": plan.skipped_protected,
    }
