"""Java detection, downloader (Temurin / GraalVM / OpenJDK), and JVM preset manager."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from core.launcher import download_file, write_instance_cfg


@dataclass(frozen=True)
class JavaInstallation:
    path: Path
    version: str
    major: int
    vendor: str

    @property
    def label(self) -> str:
        return f"Java {self.major} ({self.version}) — {self.vendor} [{self.path}]"


@dataclass(frozen=True)
class JvmPreset:
    key: str
    title: str
    subtitle: str
    args: str


JVM_PRESETS: list[JvmPreset] = [
    JvmPreset(
        key="java25_g1",
        title="G1GC + CompactObjectHeaders (Java 25)",
        subtitle="Рекомендуется для Java 25 / GraalVM 25 — меньше расход памяти и ровный FPS.",
        args=(
            "-XX:+UseG1GC -XX:+UnlockExperimentalVMOptions -XX:+UseCompactObjectHeaders "
            "-XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=35 "
            "-XX:+DisableExplicitGC -XX:+AlwaysPreTouch "
            "-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 "
            "-XX:G1HeapRegionSize=8M -XX:G1ReservePercent=20 "
            "-XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCCountTarget=4 "
            "-XX:G1MixedGCLiveThresholdPercent=90 -XX:G1RSetUpdatingPauseTimePercent=5 "
            "-XX:SurvivorRatio=32 -XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1"
        ),
    ),
    JvmPreset(
        key="java21_aikar",
        title="Aikar G1GC + StringDeduplication (Java 21)",
        subtitle="Классический стабильный набор флагов для Java 21 LTS.",
        args=(
            "-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 "
            "-XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC -XX:+AlwaysPreTouch "
            "-XX:+UseStringDeduplication "
            "-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 "
            "-XX:G1HeapRegionSize=8M -XX:G1ReservePercent=20 "
            "-XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4 "
            "-XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCLiveThresholdPercent=90 "
            "-XX:G1RSetUpdatingPauseTimePercent=5 -XX:SurvivorRatio=32 "
            "-XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1"
        ),
    ),
    JvmPreset(
        key="zgc_gen",
        title="Generational ZGC (Java 21 / 25)",
        subtitle="Ультра-низкие паузы GC для систем с 16+ ГБ ОЗУ.",
        args=(
            "-XX:+UseZGC -XX:+ZGenerational -XX:+UnlockExperimentalVMOptions "
            "-XX:+DisableExplicitGC -XX:+AlwaysPreTouch -XX:+PerfDisableSharedMem"
        ),
    ),
]


def get_jvm_preset(key: str) -> JvmPreset:
    for preset in JVM_PRESETS:
        if preset.key == key:
            return preset
    return JVM_PRESETS[0]


@dataclass(frozen=True)
class AutoTuneResult:
    ram_mb: int
    total_ram_mb: int
    cpu_cores: int
    java_major: int
    jvm_preset_key: str
    jvm_args: str
    region_size: str
    explanation: str


def recommend_heap_for_pack_mb(total_ram_mb: int) -> int:
    """Return optimal Minecraft heap size in MB for the modded 1.21.1 pack."""
    total_gb = total_ram_mb / 1024.0
    if total_gb <= 8.5:
        return 4096
    if total_gb <= 12.5:
        return 6144
    if total_gb <= 16.5:
        return 8192
    if total_gb <= 24.5:
        return 10240
    return 12288


def auto_tune_jvm(
    *,
    total_ram_mb: int | None = None,
    cpu_cores: int | None = None,
    java_major: int = 25,
) -> AutoTuneResult:
    """Auto-detect PC hardware and build optimal RAM + JVM flags for Echoes Manager."""
    from core.launcher import get_system_ram_mb

    ram_total = total_ram_mb if total_ram_mb is not None else get_system_ram_mb()
    cores = cpu_cores if cpu_cores is not None else (os.cpu_count() or 4)
    heap_mb = recommend_heap_for_pack_mb(ram_total)
    region_size = "16M" if heap_mb > 8192 else "8M"
    total_gb = ram_total / 1024.0
    heap_gb = heap_mb / 1024.0

    if java_major >= 25:
        preset_key = "java25_g1"
        args = (
            f"-XX:+UseG1GC -XX:+UnlockExperimentalVMOptions -XX:+UseCompactObjectHeaders "
            f"-XX:+UseStringDeduplication -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=35 "
            f"-XX:+DisableExplicitGC -XX:+AlwaysPreTouch "
            f"-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 "
            f"-XX:G1HeapRegionSize={region_size} -XX:G1ReservePercent=20 "
            f"-XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCCountTarget=4 "
            f"-XX:G1MixedGCLiveThresholdPercent=90 -XX:G1RSetUpdatingPauseTimePercent=5 "
            f"-XX:SurvivorRatio=32 -XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1"
        )
        gc_note = "Java 25 → G1GC + CompactObjectHeaders + StringDeduplication + Aikar tuning"
    else:
        preset_key = "java21_aikar"
        args = (
            f"-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 "
            f"-XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC -XX:+AlwaysPreTouch "
            f"-XX:+UseStringDeduplication "
            f"-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 "
            f"-XX:G1HeapRegionSize={region_size} -XX:G1ReservePercent=20 "
            f"-XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4 "
            f"-XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCLiveThresholdPercent=90 "
            f"-XX:G1RSetUpdatingPauseTimePercent=5 -XX:SurvivorRatio=32 "
            f"-XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1"
        )
        gc_note = f"Java {java_major or 21} → Aikar G1GC + StringDeduplication + AlwaysPreTouch"

    coop_hint = " (для хостинга коопа можно вручную поднять до 16 ГБ)" if total_gb >= 30 else ""
    explanation = (
        f"Обнаружено: {total_gb:.1f} ГБ ОЗУ · {cores} потоков CPU · Java {java_major}.\n"
        f"Выбрано: {heap_gb:.0f} ГБ ({heap_mb} МБ){coop_hint}, G1HeapRegionSize={region_size}.\n"
        f"Профиль: {gc_note}."
    )
    return AutoTuneResult(
        ram_mb=heap_mb,
        total_ram_mb=ram_total,
        cpu_cores=cores,
        java_major=java_major,
        jvm_preset_key=preset_key,
        jvm_args=args,
        region_size=region_size,
        explanation=explanation,
    )


def _java_binary_name() -> str:
    return "java.exe" if sys.platform == "win32" else "java"


def _probe_java(java_bin: Path) -> JavaInstallation | None:
    if not java_bin.exists() or not java_bin.is_file():
        return None
    try:
        kwargs: dict = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [str(java_bin), "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            **kwargs,
        )
        output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    except Exception:
        return None

    ver_match = re.search(r'version\s+"([^"]+)"', output)
    version = ver_match.group(1) if ver_match else "unknown"
    major_match = re.match(r"(\d+)", version)
    major = int(major_match.group(1)) if major_match else 0
    if version.startswith("1.") and len(version.split(".")) > 1:
        try:
            major = int(version.split(".")[1])
        except ValueError:
            pass

    low = output.lower()
    if "graalvm" in low:
        vendor = "Oracle GraalVM"
    elif "temurin" in low or "adoptium" in low:
        vendor = "Eclipse Temurin"
    elif "corretto" in low:
        vendor = "Amazon Corretto"
    elif "zulu" in low:
        vendor = "Azul Zulu"
    elif "microsoft" in low:
        vendor = "Microsoft OpenJDK"
    elif "openjdk" in low:
        vendor = "OpenJDK"
    elif "oracle" in low:
        vendor = "Oracle Java"
    else:
        vendor = "Java"

    return JavaInstallation(
        path=java_bin.resolve(),
        version=version,
        major=major,
        vendor=vendor,
    )


def detect_java_installations(launcher_root: Path | None = None) -> list[JavaInstallation]:
    """Scan common system and launcher directories for Java installations."""
    exe = _java_binary_name()
    candidates: list[Path] = []

    which_java = shutil.which("java")
    if which_java:
        candidates.append(Path(which_java))

    search_roots: list[Path] = []
    if launcher_root:
        search_roots.append(launcher_root / "java")

    if sys.platform == "win32":
        for env_key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            val = os.environ.get(env_key)
            if not val:
                continue
            base = Path(val)
            for sub in ("Java", "Eclipse Adoptium", "GraalVM", "Microsoft", "Zulu"):
                search_roots.append(base / sub)
    else:
        search_roots.extend(
            [
                Path("/usr/lib/jvm"),
                Path("/opt/java"),
                Path.home() / ".local" / "share" / "FreesmLauncher" / "java",
                Path.home() / ".local" / "share" / "PrismLauncher" / "java",
                Path.home() / ".sdkman" / "candidates" / "java",
            ]
        )

    for root in search_roots:
        if not root.exists():
            continue
        direct = root / "bin" / exe
        if direct.exists():
            candidates.append(direct)
        try:
            for child in root.iterdir():
                if not child.is_dir():
                    continue
                bin_path = child / "bin" / exe
                if bin_path.exists():
                    candidates.append(bin_path)
                # Nested jdk-* folder (macOS / some archives)
                nested = child / "Contents" / "Home" / "bin" / exe
                if nested.exists():
                    candidates.append(nested)
        except OSError:
            continue

    found: list[JavaInstallation] = []
    seen: set[Path] = set()
    for cand in candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            resolved = cand
        if resolved in seen:
            continue
        seen.add(resolved)
        info = _probe_java(resolved)
        if info:
            found.append(info)

    found.sort(key=lambda j: (j.major, "graalvm" in j.vendor.lower()), reverse=True)
    return found


def get_java_download_url(vendor: str, major_version: int) -> tuple[str, str]:
    """Build official download URL and archive extension for Temurin / GraalVM / OpenJDK."""
    os_tok = "windows" if sys.platform == "win32" else "linux"
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        arch_tok = "x64"
    elif machine in ("aarch64", "arm64"):
        arch_tok = "aarch64"
    else:
        arch_tok = "x64"

    vendor_low = vendor.lower()
    ext = "zip" if os_tok == "windows" else "tar.gz"

    if "graal" in vendor_low:
        # Official Oracle GraalVM latest archive URLs
        if major_version == 21:
            return (
                f"https://download.oracle.com/graalvm/21/latest/graalvm-jdk-21_{os_tok}-{arch_tok}_bin.{ext}",
                ext,
            )
        return (
            f"https://download.oracle.com/graalvm/25/latest/graalvm-jdk-25_{os_tok}-{arch_tok}_bin.{ext}",
            ext,
        )

    # Eclipse Temurin / OpenJDK via Adoptium v3 API
    return (
        f"https://api.adoptium.net/v3/binary/latest/{major_version}/ga/{os_tok}/{arch_tok}/jdk/hotspot/normal/eclipse",
        ext,
    )


def download_and_install_java(
    vendor: str,
    major_version: int,
    launcher_root: Path,
    *,
    log_cb: Callable[[str], None] | None = None,
    progress_cb: Callable[[int, int], None] | None = None,
) -> Path:
    """Download and extract a JDK directly into launcher_root/java/, returning the java binary path."""
    url, ext = get_java_download_url(vendor, major_version)
    java_dir = launcher_root / "java"
    java_dir.mkdir(parents=True, exist_ok=True)

    if log_cb:
        log_cb(f"Скачиваю {vendor} {major_version} в {java_dir}...")

    with tempfile.TemporaryDirectory(prefix="echoes_java_") as tmp_dir:
        archive_path = Path(tmp_dir) / f"jdk.{ext}"
        download_file(url, archive_path, progress_cb=progress_cb)
        if log_cb:
            log_cb("Архив загружен. Распаковка JDK...")

        extract_tmp = Path(tmp_dir) / "extracted"
        extract_tmp.mkdir(parents=True, exist_ok=True)
        if ext == "zip":
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(extract_tmp)
        else:
            with tarfile.open(archive_path, "r:gz") as tf:
                tf.extractall(extract_tmp)

        top_dirs = [p for p in extract_tmp.iterdir() if p.is_dir()]
        src_root = top_dirs[0] if len(top_dirs) == 1 else extract_tmp

        vendor_slug = "graalvm" if "graal" in vendor.lower() else "temurin" if "temurin" in vendor.lower() else "openjdk"
        dest_dir = java_dir / f"{vendor_slug}-{major_version}"
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.move(str(src_root), str(dest_dir))

    java_bin = dest_dir / "bin" / _java_binary_name()
    if sys.platform != "win32" and java_bin.exists():
        java_bin.chmod(java_bin.stat().st_mode | 0o111)

    if log_cb:
        log_cb(f"Java установлена: {java_bin}")
    return java_bin


def apply_java_to_instance(
    instance_path: Path,
    *,
    ram_mb: int,
    java_path: str = "",
    jvm_preset_key: str = "java25_g1",
    custom_jvm_args: str | None = None,
) -> None:
    """Write memory, Java path, and JVM flags cleanly into instance.cfg [General]."""
    preset = get_jvm_preset(jvm_preset_key)
    jvm_args = (custom_jvm_args if custom_jvm_args is not None else preset.args).strip()

    updates: dict[str, str | int | bool] = {
        "OverrideMemory": True,
        "MinMemAlloc": max(2048, int(ram_mb)),
        "MaxMemAlloc": max(2048, int(ram_mb)),
        "OverrideJavaArgs": True,
        "JvmArgs": jvm_args,
        "IgnoreJavaCompatibility": True,
    }
    if java_path.strip():
        updates["OverrideJavaLocation"] = True
        updates["JavaPath"] = java_path.strip()

    write_instance_cfg(instance_path / "instance.cfg", updates)
