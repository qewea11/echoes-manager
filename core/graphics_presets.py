"""Graphics presets, shaders, resource packs, and zero-conflict keybinds manager."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class GraphicsPreset:
    key: str
    title: str
    subtitle: str
    options: dict[str, str]
    sodium_leaves: str  # "FAST" | "FANCY"
    shader_pack: str  # "" means OFF
    mellow_profile: str  # "off" | "ultra_fast" | "balanced" | "fancy"
    better_leaves: bool
    particle_rain_density: int


GRAPHICS_PRESETS: list[GraphicsPreset] = [
    GraphicsPreset(
        key="low",
        title="Слабый ПК / Максимум FPS",
        subtitle="Без шейдеров и лишних частиц — максимум кадров даже на слабой видеокарте.",
        options={
            "graphicsMode": "0",
            "renderDistance": "8",
            "simulationDistance": "5",
            "particles": "2",
            "renderClouds": '"false"',
            "biomeBlendRadius": "0",
            "maxFps": "260",
        },
        sodium_leaves="FAST",
        shader_pack="",
        mellow_profile="off",
        better_leaves=False,
        particle_rain_density=350,
    ),
    GraphicsPreset(
        key="balanced",
        title="Баланс",
        subtitle="Оптимальная чёткость с ультра-быстрым шейдером Mellow без просадок.",
        options={
            "graphicsMode": "0",
            "renderDistance": "10",
            "simulationDistance": "5",
            "particles": "2",
            "renderClouds": '"false"',
            "biomeBlendRadius": "0",
            "maxFps": "260",
        },
        sodium_leaves="FAST",
        shader_pack="Mellow v3.5.1.zip",
        mellow_profile="ultra_fast",
        better_leaves=False,
        particle_rain_density=550,
    ),
    GraphicsPreset(
        key="pretty",
        title="Красивый",
        subtitle="Пышная листва, облака, улучшенный дождь и сбалансированный Mellow.",
        options={
            "graphicsMode": "1",
            "renderDistance": "12",
            "simulationDistance": "6",
            "particles": "1",
            "renderClouds": '"fast"',
            "biomeBlendRadius": "1",
            "maxFps": "260",
        },
        sodium_leaves="FANCY",
        shader_pack="Mellow v3.5.1.zip",
        mellow_profile="balanced",
        better_leaves=True,
        particle_rain_density=900,
    ),
    GraphicsPreset(
        key="ultra",
        title="Ультра",
        subtitle="Максимальная дальность, объёмные облака, густой дождь и Mellow FANCY.",
        options={
            "graphicsMode": "1",
            "renderDistance": "14",
            "simulationDistance": "8",
            "particles": "0",
            "renderClouds": '"true"',
            "biomeBlendRadius": "2",
            "maxFps": "260",
        },
        sodium_leaves="FANCY",
        shader_pack="Mellow v3.5.1.zip",
        mellow_profile="fancy",
        better_leaves=True,
        particle_rain_density=1500,
    ),
]

SHADER_CHOICES: list[tuple[str, str]] = [
    ("Mellow v3.5.1.zip", "Mellow v3.5.1 (Рекомендуемый)"),
    ("Bliss_v2.1.2_(Chocapic13_Shaders_edit).zip", "Bliss v2.1.2 (Атмосферный)"),
    ("MakeUp-UltraFast-9.6b.zip", "MakeUp UltraFast 9.6b (Опц.)"),
    ("miniature-shader-2.19.zip", "Miniature Shader 2.19 (Опц.)"),
    ("Legendary Atmosphere.zip", "Legendary Atmosphere (Опц., CurseForge)"),
    ("", "Выключить шейдеры"),
]

LEGENDARY_ATMOSPHERE_URL = "https://www.curseforge.com/minecraft/shaders/legendary-atmosphere"

BLISS_PRESET_CONFIGS: dict[str, dict[str, str]] = {
    "off": {
        "shadowMapResolution": "1024",
        "shadowDistance": "64.0",
        "CLOUD_QUALITY": "0",
        "WATER_CAUSTICS": "false",
        "VOLUMETRIC_FOG": "false",
    },
    "ultra_fast": {
        "shadowMapResolution": "1024",
        "shadowDistance": "80.0",
        "CLOUD_QUALITY": "1",
        "WATER_CAUSTICS": "false",
        "VOLUMETRIC_FOG": "false",
    },
    "balanced": {
        "shadowMapResolution": "1536",
        "shadowDistance": "112.0",
        "CLOUD_QUALITY": "1",
        "WATER_CAUSTICS": "false",
        "VOLUMETRIC_FOG": "true",
    },
    "fancy": {
        "shadowMapResolution": "2048",
        "shadowDistance": "160.0",
        "CLOUD_QUALITY": "2",
        "WATER_CAUSTICS": "true",
        "VOLUMETRIC_FOG": "true",
    },
}

RESOURCE_PACK_BASES: list[tuple[str, str]] = [
    ("whimscape", "Whimscape"),
    ("faithful", "Faithful 64x"),
    ("vanilla", "Ванилла (без базового пака)"),
]

OVERLAY_PACK_KEYWORDS = (
    "default-dark-mode",
    "lowonfire",
    "fancy crops",
    "fancy_crops",
    "simple grass flowers",
    "simple_grass_flowers",
    "small-crosshair",
    "small_crosshair",
)

# Verified zero-conflict keybind map (written cleanly into options.txt)
VERIFIED_KEYBINDS: dict[str, str] = {
    # Zoom & UI
    "key_key.ok_zoomer.zoom": "key.keyboard.c",
    "key_key.zoomify.zoom": "key.keyboard.c",
    "key_key.ftbquests.quests": "key.keyboard.g",
    "key_key.curios.open.desc": "key.keyboard.h",
    "key_key.togglePerspective": "key.mouse.5",
    # Backpacks (Sophisticated Backpacks)
    "key_keybind.sophisticatedbackpacks.open_backpack": "key.keyboard.b",
    "key_keybind.sophisticatedbackpacks.inventory_interaction": "key.keyboard.c:ALT",
    # Xaero's World Map / Minimap
    "key_gui.xaero_open_map": "key.keyboard.m",
    "key_gui.xaero_new_waypoint": "key.keyboard.n",
    "key_gui.xaero_waypoints_key": "key.keyboard.u",
    "key_gui.xaero_zoom_in": "key.keyboard.z",
    "key_gui.xaero_minimap_settings": "key.keyboard.y",
    "key_gui.xaero_enlarge_map": "key.keyboard.backslash",
    # Spells (Iron's Spells) & Golem
    "key_key.irons_spellbooks.spell_wheel": "key.keyboard.r",
    "key_key.irons_spellbooks.cast": "key.keyboard.v",
    "key_key.modulargolems.open_golem": "key.keyboard.j",
    # Cataclysm abilities
    "key_key.cataclysm.ability": "key.keyboard.x",
    "key_key.cataclysm.helmet_ability": "key.keyboard.1:ALT",
    "key_key.cataclysm.chestplate_ability": "key.keyboard.2:ALT",
    "key_key.cataclysm.boots_ability": "key.keyboard.3:ALT",
    # Deeper & Darker
    "key_key.deeperdarker.boost": "key.keyboard.b:ALT",
    "key_key.deeperdarker.transmit": "key.keyboard.v:ALT",
    # Quiver
    "key_key.supplementaries.quiver": "key.keyboard.q:ALT",
    # Effortless Building
    "key_key.effortlessbuilding.open_radial_menu": "key.keyboard.r:ALT",
    "key_key.effortlessbuilding.open_modifiers_screen": "key.keyboard.e:ALT",
    "key_key.effortlessbuilding.undo.desc": "key.keyboard.z:CONTROL",
    "key_key.effortlessbuilding.redo.desc": "key.keyboard.y:CONTROL",
    # Mebahel's RPG Quests & Batya
    "key_key.mebahelrpgrquest.open_journal": "key.keyboard.j:ALT",
    "key_key.mebahelrpgrquest.open_quest_map": "key.keyboard.m:ALT",
    "key_key.mebahelrpgrquest.open_companions": "key.keyboard.k:ALT",
    "key_key.shadesbro.ability_wheel": "key.mouse.4",
    # Corpse / Iris / Dungeon Configs / Apotheosis / Trade Cycling
    "key_key.corpse.death_history": "key.keyboard.k",
    "key_iris.keybind.reload": "key.keyboard.f6",
    "key_iris.keybind.toggleShaders": "key.keyboard.f7",
    "key_iris.keybind.shaderPackSelection": "key.keyboard.f8",
    "key_key.dungeons_configs.open": "key.keyboard.f9",
    "key_key.apotheosis.open_world_tier_select": "key.keyboard.t:CONTROL",
    "key_key.trade_cycling.cycle_trades": "key.keyboard.keypad.6",
}


def get_graphics_preset(key: str) -> GraphicsPreset:
    for p in GRAPHICS_PRESETS:
        if p.key == key:
            return p
    return GRAPHICS_PRESETS[1]


def read_options_txt(options_path: Path) -> dict[str, str]:
    if not options_path.exists():
        return {}
    data: dict[str, str] = {}
    for line in options_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            data[k.strip()] = v.strip()
    return data


def update_options_txt(options_path: Path, updates: dict[str, str]) -> bool:
    """Safely update keys in options.txt while preserving order and unknown keys."""
    if not options_path.exists():
        options_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [f"{k}:{v}" for k, v in updates.items()]
        options_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return True

    lines = options_path.read_text(encoding="utf-8", errors="replace").splitlines()
    written: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        if ":" in line:
            k, _ = line.split(":", 1)
            k_strip = k.strip()
            if k_strip in updates:
                new_lines.append(f"{k_strip}:{updates[k_strip]}")
                written.add(k_strip)
                continue
        new_lines.append(line)

    for k, v in updates.items():
        if k not in written:
            new_lines.append(f"{k}:{v}")

    options_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return True


def _update_sodium_options(mc_dir: Path, leaves_quality: str) -> bool:
    sodium_path = mc_dir / "config" / "sodium-options.json"
    if not sodium_path.exists():
        return False
    try:
        data: dict[str, Any] = json.loads(sodium_path.read_text(encoding="utf-8"))
        quality = data.setdefault("quality", {})
        quality["leaves_quality"] = leaves_quality
        quality["weather_quality"] = "FAST" if leaves_quality == "FAST" else "FANCY"
        sodium_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return True
    except (OSError, json.JSONDecodeError):
        return False


def _update_iris_properties(mc_dir: Path, shader_pack: str) -> bool:
    iris_path = mc_dir / "config" / "iris.properties"
    if not iris_path.exists():
        return False
    enabled = "true" if shader_pack else "false"
    lines = iris_path.read_text(encoding="utf-8", errors="replace").splitlines()
    updates = {"enableShaders": enabled}
    if shader_pack:
        updates["shaderPack"] = shader_pack

    written: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if "=" in line and not stripped.startswith("#"):
            k, _ = line.split("=", 1)
            k_clean = k.strip()
            if k_clean in updates:
                new_lines.append(f"{k_clean}={updates[k_clean]}")
                written.add(k_clean)
                continue
        new_lines.append(line)

    for k, v in updates.items():
        if k not in written:
            new_lines.append(f"{k}={v}")

    iris_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return True


def _merge_properties_file(file_path: Path, updates: dict[str, str]) -> bool:
    """Merge key=value pairs into a .properties/.txt shader config without wiping other keys."""
    if not file_path.exists():
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            "\n".join(f"{k}={v}" for k, v in updates.items()) + "\n",
            encoding="utf-8",
        )
        return True

    lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines()
    written: set[str] = set()
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if "=" in line and not stripped.startswith("#"):
            k, _ = line.split("=", 1)
            k_clean = k.strip()
            if k_clean in updates:
                new_lines.append(f"{k_clean}={updates[k_clean]}")
                written.add(k_clean)
                continue
        new_lines.append(line)

    for k, v in updates.items():
        if k not in written:
            new_lines.append(f"{k}={v}")

    file_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return True


def _update_mellow_config(mc_dir: Path, profile: str) -> bool:
    mellow_txt = mc_dir / "shaderpacks" / "Mellow v3.5.1.zip.txt"
    if not mellow_txt.exists():
        return False

    profiles: dict[str, dict[str, str]] = {
        "off": {
            "shadowMapResolution": "512",
            "shadowDistance": "48.0",
            "CLOUDS_QUALITY": "0",
            "WATER_WAVE_STRENGTH": "0.5",
        },
        "ultra_fast": {
            "shadowMapResolution": "512",
            "shadowDistance": "48.0",
            "CLOUDS_QUALITY": "0",
            "WATER_WAVE_STRENGTH": "0.5",
        },
        "balanced": {
            "shadowMapResolution": "1024",
            "shadowDistance": "80.0",
            "CLOUDS_QUALITY": "1",
            "WATER_WAVE_STRENGTH": "0.8",
        },
        "fancy": {
            "shadowMapResolution": "2048",
            "shadowDistance": "128.0",
            "CLOUDS_QUALITY": "2",
            "WATER_WAVE_STRENGTH": "1.0",
        },
    }
    updates = profiles.get(profile)
    if not updates:
        return False
    return _merge_properties_file(mellow_txt, updates)


def _update_bliss_config(mc_dir: Path, profile: str) -> bool:
    """Merge performance/quality preset settings into Bliss*.zip.txt while preserving user keys."""
    sp_dir = mc_dir / "shaderpacks"
    if not sp_dir.exists():
        return False
    updates = BLISS_PRESET_CONFIGS.get(profile)
    if not updates:
        return False
    targets = sorted(sp_dir.glob("Bliss*.zip"))
    if not targets:
        return False
    touched = False
    for z in targets:
        if _merge_properties_file(sp_dir / f"{z.name}.txt", updates):
            touched = True
    return touched


def _update_complementary_config(mc_dir: Path, *, create_if_zip_present: bool = True) -> list[str]:
    """Kept for backward compatibility; no-op unless ComplementaryReimagined zip is present."""
    return []


def _update_particlerain(mc_dir: Path, density: int) -> bool:
    pr_path = mc_dir / "config" / "particlerain" / "config.json"
    if not pr_path.exists():
        return False
    try:
        data: dict[str, Any] = json.loads(pr_path.read_text(encoding="utf-8"))
        for key in ("particleDensity", "maxParticleAmount", "density"):
            if key in data:
                data[key] = density
        if "perf" in data and isinstance(data["perf"], dict):
            data["perf"]["maxParticleAmount"] = density
        elif "maxParticleAmount" not in data and "particleDensity" not in data and "density" not in data:
            data["maxParticleAmount"] = density
        pr_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return True
    except (OSError, json.JSONDecodeError):
        return False


def _update_moreculling(mc_dir: Path, better_leaves: bool) -> bool:
    mc_path = mc_dir / "config" / "moreculling.toml"
    if not mc_path.exists():
        return False
    text = mc_path.read_text(encoding="utf-8", errors="replace")
    mode = '"DEFAULT"' if better_leaves else '"DEPTH"'
    new_text, count = re.subn(
        r'(?m)^leavesCullingMode\s*=\s*".*?"',
        f"leavesCullingMode = {mode}",
        text,
    )
    if count > 0:
        mc_path.write_text(new_text, encoding="utf-8")
        return True
    return False


def _toggle_better_leaves_in_options(options_path: Path, enable: bool) -> None:
    if not options_path.exists():
        return
    opts = read_options_txt(options_path)
    raw = opts.get("resourcePacks")
    if not raw:
        return
    try:
        packs: list[str] = json.loads(raw)
    except json.JSONDecodeError:
        return

    filtered = [p for p in packs if "better-leaves" not in p.lower() and "betterleaves" not in p.lower()]
    if enable:
        rp_dir = options_path.parent / "resourcepacks"
        found_name = None
        if rp_dir.exists():
            for p in rp_dir.iterdir():
                low = p.name.lower()
                if "better-leaves" in low or "betterleaves" in low:
                    found_name = f"file/{p.name}"
                    break
        if found_name:
            filtered.append(found_name)
    update_options_txt(options_path, {"resourcePacks": json.dumps(filtered, ensure_ascii=False)})


def apply_sodium_cpu_threads(mc_dir: Path, *, cpu_threads_override: int | None = None) -> int:
    """Auto-tune Sodium chunk_builder_threads to half of logical CPU cores (clamped 2..12)."""
    import os

    sodium_path = mc_dir / "config" / "sodium-options.json"
    if not sodium_path.exists():
        return 0
    logical = cpu_threads_override if cpu_threads_override is not None else (os.cpu_count() or 4)
    recommended = max(2, min(logical // 2, 12))
    try:
        data: dict[str, Any] = json.loads(sodium_path.read_text(encoding="utf-8"))
        perf = data.setdefault("performance", {})
        perf["chunk_builder_threads"] = recommended
        sodium_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return recommended
    except (OSError, json.JSONDecodeError):
        return 0


def apply_graphics_preset(mc_dir: Path, preset_key: str) -> list[str]:
    """Apply one of the 4 graphics presets safely across existing config files."""
    preset = get_graphics_preset(preset_key)
    touched: list[str] = []

    options_path = mc_dir / "options.txt"
    opts_to_write = dict(preset.options)
    hz = detect_monitor_refresh_hz()
    if hz > 0:
        opts_to_write["maxFps"] = str(min(260, max(30, hz + 50)))
    if update_options_txt(options_path, opts_to_write):
        touched.append("options.txt")
    _toggle_better_leaves_in_options(options_path, preset.better_leaves)

    if _update_sodium_options(mc_dir, preset.sodium_leaves):
        apply_sodium_cpu_threads(mc_dir)
        touched.append("config/sodium-options.json")
    if _update_iris_properties(mc_dir, preset.shader_pack):
        touched.append("config/iris.properties")
    if _update_mellow_config(mc_dir, preset.mellow_profile):
        touched.append("shaderpacks/Mellow v3.5.1.zip.txt")
    if _update_bliss_config(mc_dir, preset.mellow_profile):
        touched.append("shaderpacks/Bliss*.zip.txt")
    if _update_particlerain(mc_dir, preset.particle_rain_density):
        touched.append("config/particlerain/config.json")
    if _update_moreculling(mc_dir, preset.better_leaves):
        touched.append("config/moreculling.toml")

    return touched


def apply_shader_choice(mc_dir: Path, shader_pack: str) -> bool:
    """Switch active shader pack in config/iris.properties (empty string disables shaders)."""
    resolved = shader_pack
    if shader_pack and "legendary" in shader_pack.lower():
        sp_dir = mc_dir / "shaderpacks"
        if sp_dir.is_dir():
            matches = sorted(sp_dir.glob("*Legendary*.zip")) + sorted(sp_dir.glob("*legendary*.zip"))
            if matches:
                resolved = matches[0].name
    ok = _update_iris_properties(mc_dir, resolved)
    if resolved and "bliss" in resolved.lower():
        _update_bliss_config(mc_dir, "ultra_fast")
    elif resolved and "mellow" in resolved.lower():
        _update_mellow_config(mc_dir, "ultra_fast")
    return ok


def switch_resource_pack_base(mc_dir: Path, base_key: str) -> bool:
    """Switch base pack (Whimscape / Faithful 64x / Vanilla) while keeping overlay packs intact."""
    options_path = mc_dir / "options.txt"
    opts = read_options_txt(options_path)
    raw = opts.get("resourcePacks", '["vanilla"]')
    try:
        current: list[str] = json.loads(raw)
    except json.JSONDecodeError:
        current = ["vanilla"]

    # Keep vanilla + all overlay packs (and Better-Leaves if currently enabled)
    preserved: list[str] = []
    for pack in current:
        low = pack.lower()
        if pack == "vanilla" or low == "mod_resources":
            continue
        if any(kw in low for kw in OVERLAY_PACK_KEYWORDS) or "better-leaves" in low or "betterleaves" in low:
            preserved.append(pack)
        elif "whimscape" not in low and "faithful" not in low:
            # Preserve any user-installed extra pack that isn't one of the switchable bases
            preserved.append(pack)

    new_list: list[str] = ["vanilla"]
    if base_key in ("whimscape", "faithful"):
        rp_dir = mc_dir / "resourcepacks"
        matched_entry: str | None = None
        if rp_dir.exists():
            for entry in sorted(rp_dir.iterdir()):
                low = entry.name.lower()
                if base_key == "whimscape" and "whimscape" in low:
                    matched_entry = f"file/{entry.name}"
                    break
                if base_key == "faithful" and "faithful" in low:
                    matched_entry = f"file/{entry.name}"
                    break
        if matched_entry is None:
            matched_entry = "file/Whimscape.zip" if base_key == "whimscape" else "file/Faithful 64x.zip"
        new_list.append(matched_entry)

    new_list.extend(preserved)
    return update_options_txt(options_path, {"resourcePacks": json.dumps(new_list, ensure_ascii=False)})


def restore_verified_keybinds(mc_dir: Path) -> int:
    """Write the verified zero-conflict keybind map into options.txt."""
    options_path = mc_dir / "options.txt"
    update_options_txt(options_path, VERIFIED_KEYBINDS)
    return len(VERIFIED_KEYBINDS)


def detect_monitor_refresh_hz() -> int:
    """Detect primary monitor refresh rate in Hz (cross-platform, returns 0 on failure)."""
    import subprocess
    import sys

    # 1. Try Qt primaryScreen() when a QGuiApplication is active
    try:
        from PySide6.QtGui import QGuiApplication

        app = QGuiApplication.instance()
        if app is not None:
            screen = app.primaryScreen()
            if screen is not None:
                rate = screen.refreshRate()
                if rate and rate >= 24:
                    return int(round(rate))
    except Exception:
        pass

    # 2. Windows fallback via Win32 EnumDisplaySettingsW
    if sys.platform == "win32":
        try:
            import ctypes

            class DEVMODEW(ctypes.Structure):
                _fields_ = [
                    ("dmDeviceName", ctypes.c_wchar * 32),
                    ("dmSpecVersion", ctypes.c_ushort),
                    ("dmDriverVersion", ctypes.c_ushort),
                    ("dmSize", ctypes.c_ushort),
                    ("dmDriverExtra", ctypes.c_ushort),
                    ("dmFields", ctypes.c_ulong),
                    ("dmPositionX", ctypes.c_long),
                    ("dmPositionY", ctypes.c_long),
                    ("dmDisplayOrientation", ctypes.c_ulong),
                    ("dmDisplayFixedOutput", ctypes.c_ulong),
                    ("dmColor", ctypes.c_short),
                    ("dmDuplex", ctypes.c_short),
                    ("dmYResolution", ctypes.c_short),
                    ("dmTTOption", ctypes.c_short),
                    ("dmCollate", ctypes.c_short),
                    ("dmFormName", ctypes.c_wchar * 32),
                    ("dmLogPixels", ctypes.c_ushort),
                    ("dmBitsPerPel", ctypes.c_ulong),
                    ("dmPelsWidth", ctypes.c_ulong),
                    ("dmPelsHeight", ctypes.c_ulong),
                    ("dmDisplayFlags", ctypes.c_ulong),
                    ("dmDisplayFrequency", ctypes.c_ulong),
                ]

            dm = DEVMODEW()
            dm.dmSize = ctypes.sizeof(DEVMODEW)
            ENUM_CURRENT_SETTINGS = -1
            if ctypes.windll.user32.EnumDisplaySettingsW(None, ENUM_CURRENT_SETTINGS, ctypes.byref(dm)):
                if dm.dmDisplayFrequency >= 24:
                    return int(dm.dmDisplayFrequency)
        except Exception:
            pass
        return 0

    # 3. Linux fallback via xrandr
    try:
        proc = subprocess.run(["xrandr", "--query"], capture_output=True, text=True, timeout=4)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                if "*" in line:
                    m = re.search(r"(\d+(?:\.\d+)?)\s*\*", line)
                    if m:
                        hz = int(round(float(m.group(1))))
                        if hz >= 24:
                            return hz
    except Exception:
        pass
    return 0


def apply_monitor_fps_cap(mc_dir: Path, *, offset: int = 50, hz_override: int | None = None) -> tuple[int, int]:
    """Set maxFps in options.txt to (monitor Hz + offset), rounded cleanly up to 260 (Unlimited).

    Returns (detected_hz, applied_max_fps). If detection fails, returns (0, 0) without modifying options.txt.
    """
    hz = hz_override if hz_override is not None else detect_monitor_refresh_hz()
    if hz <= 0:
        return 0, 0
    target = min(260, max(30, hz + offset))
    options_path = mc_dir / "options.txt"
    if options_path.exists():
        update_options_txt(options_path, {"maxFps": str(target)})
    else:
        options_path.parent.mkdir(parents=True, exist_ok=True)
        options_path.write_text(f"maxFps:{target}\n", encoding="utf-8")
    return hz, target
