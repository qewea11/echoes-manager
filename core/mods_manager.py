"""Optional mods scanner, categorized listing, .disabled toggle, and mod presets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

CATEGORY_VISUAL = "Визуал и атмосфера"
CATEGORY_SOUND = "Звук"
CATEGORY_QOL = "Удобства и интерфейс (QoL)"
CATEGORY_MISC = "Особое / Прочее"
CATEGORY_FIXES = "Фиксы и патчи"
CATEGORY_BALANCE = "Облегчение геймплея (меняют баланс)"

MOD_CATEGORIES: list[str] = [
    CATEGORY_VISUAL,
    CATEGORY_SOUND,
    CATEGORY_QOL,
    CATEGORY_MISC,
    CATEGORY_FIXES,
    CATEGORY_BALANCE,
]


@dataclass(frozen=True)
class OptionalModSpec:
    pattern: str
    title: str
    description: str
    fps_impact: str  # "Лёгкий" | "Средний" | "Тяжёлый"
    category: str


# Strictly curated safe optional mods.
# Quest-critical / progression / worldgen mods (incl. Immersive-weathering, which has
# item tasks in config/ftbquests/quests/chapters/02_cozy_world.snbt) are intentionally excluded.
OPTIONAL_MODS: list[OptionalModSpec] = [
    # Визуал и атмосфера
    OptionalModSpec("grassiergrass", "Grassier Grass", "Объёмная 3D-трава на всех блоках.", "Тяжёлый", CATEGORY_VISUAL),
    OptionalModSpec("RyoamicLights", "RyoamicLights", "Динамическое освещение от факелов и предметов в руке.", "Средний", CATEGORY_VISUAL),
    OptionalModSpec("particlerain", "Particle Rain", "Объёмный дождь, снег и песчаные бури из частиц.", "Средний", CATEGORY_VISUAL),
    OptionalModSpec("SubtleEffects", "Subtle Effects", "Искры от костра, пар, падающие листья и мелкие эффекты.", "Средний", CATEGORY_VISUAL),
    OptionalModSpec("SnowRealMagic", "Snow! Real Magic!", "Объёмный снег вокруг заборов, травы и ступенек.", "Средний", CATEGORY_VISUAL),
    OptionalModSpec("swingingsigns", "Swinging Hanging Signs", "Физически качающиеся подвесные вывески.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("modelfix", "Model Gap Fix", "Убирает прозрачные щели между пикселями на моделях предметов.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("shulkerboxtooltip", "Shulker Box Tooltip", "Предпросмотр содержимого шалкеров в подсказке.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("appleskin", "AppleSkin", "Показывает восстановление сытости и насыщения у еды.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("LivingWind", "Living Wind", "Живые порывы ветра и движение частиц в мире.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("rustling_leaves", "Rustling Leaves", "Шуршание и движение листвы на ветру и при касании.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("footprintparticle", "FootprintParticle", "Следы от шагов на земле, песке и снегу.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("entity_model_features", "[EMF] Entity Model Features", "Кастомные модели мобов (нужен для Fresh Animations, вместе с ETF).", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("entity_texture_features", "[ETF] Entity Texture Features", "Кастомные текстуры мобов (нужен для Fresh Animations).", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("holdmyitems", "Hold My Items", "Живые 3D-анимации предметов в руках от первого лица (включать вместе с HMI Fix!).", "Средний", CATEGORY_VISUAL),
    OptionalModSpec("notenoughanimations", "Not Enough Animations", "Плавные анимации персонажа от третьего лица (еда, карта, лестницы).", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("CameraOverhaul", "CameraOverhaul", "Мягкий кинематографичный наклон камеры при беге и поворотах.", "Лёгкий", CATEGORY_VISUAL),
    OptionalModSpec("skinlayers3d", "3D Skin Layers", "Объёмный второй слой скинов игроков.", "Лёгкий", CATEGORY_VISUAL),
    # Звук
    OptionalModSpec("AmbientSounds", "AmbientSounds 6", "Атмосферные звуки природы, леса, пещер и океана.", "Лёгкий", CATEGORY_SOUND),
    OptionalModSpec("sound-physics-remastered", "Sound Physics Remastered", "Реалистичное эхо и отражение звука в пещерах.", "Средний", CATEGORY_SOUND),
    OptionalModSpec("PresenceFootsteps", "Presence Footsteps", "Детальные звуки шагов по разным материалам.", "Лёгкий", CATEGORY_SOUND),
    # Удобства и интерфейс (QoL)
    OptionalModSpec("AdvancementPlaques", "Advancement Plaques", "Красивые всплывающие таблички достижений.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("BetterAdvancements", "Better Advancements", "Удобное широкое окно достижений.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("BetterF3", "BetterF3", "Удобный цветной и читаемый экран отладки F3.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("BridgingMod", "Bridging Mod", "Удобное строительство мостов «в воздух» без шифта.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("chat_heads", "Chat Heads", "Отображение голов игроков рядом с сообщениями в чате.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("craftingtweaks", "Crafting Tweaks", "Кнопки поворота, баланса и очистки в верстаке.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("effortlessbuilding", "Effortless Building", "Быстрая стройка стенами, кубами и симметрией.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("enchdesc", "Enchantment Descriptions", "Понятные описания всех зачарований в подсказке.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("InventoryProfilesNext", "Inventory Profiles Next", "Автосортировка инвентаря и сундуков в один клик.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("MouseTweaks", "Mouse Tweaks", "Удобное перетаскивание предметов мышью в сундуках.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("trade-cycling", "Trade Cycling", "Переключение торгов жителей без поломки кафедры.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("trashslot", "TrashSlot", "Встроенная корзина прямо в инвентаре.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("zume", "Zume", "Плавный зум на клавишу C.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("Jade", "Jade", "Информативная подсказка о блоке или мобе под прицелом.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("xaerominimap", "Xaero's Minimap", "Миникарта с метками и отображением мобов.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("xaeroworldmap", "Xaero's World Map", "Полноэкранная карта исследованного мира.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("smoothswapping", "Smooth Swapping", "Предметы в инвентаре и сундуках плавно перелетают между слотами.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("smoothgui", "Smooth Gui", "Мягкое анимированное появление и закрытие окон и инвентаря.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("immersivehotbar", "Immersive Hotbar", "Плавные живые анимации хотбара.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("smooth_hover", "Smooth Hover", "Плавная анимация наведения курсора на слоты и кнопки.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("chatanimation", "Chat Animation", "Плавное выезжание сообщений в чате.", "Лёгкий", CATEGORY_QOL),
    OptionalModSpec("blur-neoforge", "Blur+", "Мягкое размытие фона за инвентарём и меню.", "Средний", CATEGORY_QOL),
    # Особое / Прочее
    OptionalModSpec("shadesbro", "Батя", "Самописный персонаж в тёмных очках.", "Лёгкий", CATEGORY_MISC),
    OptionalModSpec("NoChatReports", "No Chat Reports", "Отключает криптоподпись сообщений в чате.", "Лёгкий", CATEGORY_MISC),
    OptionalModSpec("WaystonesTeleportPets", "Waystones Teleport Pets", "Телепортирует прирученных питомцев вместе с игроком.", "Лёгкий", CATEGORY_MISC),
    OptionalModSpec("corpsecurioscompat", "Corpse x Curios Compat", "Сохраняет аксессуары Curios внутри трупа после смерти.", "Лёгкий", CATEGORY_MISC),
    # Фиксы и патчи
    OptionalModSpec("hmi-mowzie-fix", "HMI + Mowzie's Mobs Fix", "Фиксит конфликт Hold My Items и Mowzie's Mobs (включай, если включил Hold My Items).", "Лёгкий", CATEGORY_FIXES),
    # Облегчение геймплея (меняют баланс) — выключены во всех пресетах по умолчанию
    OptionalModSpec("FallingTree", "FallingTree", "Рубит всё дерево целиком при сломе одного блока. Меняет баланс (по умолчанию выкл).", "Лёгкий", CATEGORY_BALANCE),
    OptionalModSpec("Simple-Vein-Miner", "Simple Vein Miner", "Добывает всю жилу руды сразу. Меняет баланс (по умолчанию выкл).", "Лёгкий", CATEGORY_BALANCE),
]

# Patterns disabled by each preset (all other optional mods are enabled).
_BALANCE_DEFAULT_OFF: set[str] = {
    "FallingTree",
    "Simple-Vein-Miner",
}

_EXTRA_OPTIONAL_OFF: set[str] = {
    "LivingWind",
    "rustling_leaves",
    "footprintparticle",
    "entity_model_features",
    "entity_texture_features",
    "holdmyitems",
    "hmi-mowzie-fix",
    "notenoughanimations",
    "CameraOverhaul",
    "skinlayers3d",
    "smoothswapping",
    "smoothgui",
    "immersivehotbar",
    "smooth_hover",
    "chatanimation",
    "blur-neoforge",
}

MOD_PRESETS: dict[str, tuple[str, str, set[str]]] = {
    "max_fps": (
        "Максимум FPS",
        "Отключает тяжёлые визуальные и звуковые эффекты для максимальной плавности.",
        {
            "grassiergrass",
            "RyoamicLights",
            "particlerain",
            "SubtleEffects",
            "sound-physics-remastered",
            "SnowRealMagic",
            "swingingsigns",
            "AdvancementPlaques",
            "chat_heads",
            *_EXTRA_OPTIONAL_OFF,
            *_BALANCE_DEFAULT_OFF,
        },
    ),
    "balanced": (
        "Баланс (Рекомендуемый)",
        "Сохраняет атмосферу, динамический свет и удобство, отключая 3D-траву, объёмный снег и эхо-звук.",
        {
            "grassiergrass",
            "SnowRealMagic",
            "sound-physics-remastered",
            *_EXTRA_OPTIONAL_OFF,
            *_BALANCE_DEFAULT_OFF,
        },
    ),
    "max_atmosphere": (
        "Максимум Атмосферы",
        "Включает все безопасные визуальные, звуковые моды и патчи для максимального погружения.",
        {
            *_BALANCE_DEFAULT_OFF,
        },
    ),
}


@dataclass
class ModEntry:
    spec: OptionalModSpec
    file_path: Path | None
    enabled: bool

    @property
    def installed(self) -> bool:
        return self.file_path is not None

    @property
    def display_filename(self) -> str:
        return self.file_path.name if self.file_path else "Не найден в mods/"


def _match_mod_file(mods_dir: Path, pattern: str) -> Path | None:
    """Recursively find a .jar or .jar.disabled matching pattern (case-insensitive)."""
    if not mods_dir.exists():
        return None
    pat_low = pattern.lower()
    matches: list[Path] = []
    for path in mods_dir.rglob("*"):
        if not path.is_file():
            continue
        name_low = path.name.lower()
        if not (name_low.endswith(".jar") or name_low.endswith(".jar.disabled")):
            continue
        # Avoid Jade matching JadeAddons
        if pat_low == "jade" and "jadeaddons" in name_low:
            continue
        if pat_low in name_low:
            matches.append(path)
    if not matches:
        return None
    matches.sort(key=lambda p: (p.name.lower().endswith(".disabled"), len(p.name)))
    return matches[0]


def scan_optional_mods(mc_dir: Path) -> list[ModEntry]:
    """Scan .minecraft/mods/ recursively and return the status of all optional mods."""
    mods_dir = mc_dir / "mods"
    entries: list[ModEntry] = []
    for spec in OPTIONAL_MODS:
        found = _match_mod_file(mods_dir, spec.pattern)
        if found is None:
            entries.append(ModEntry(spec=spec, file_path=None, enabled=False))
        else:
            is_enabled = not found.name.lower().endswith(".disabled")
            entries.append(ModEntry(spec=spec, file_path=found, enabled=is_enabled))
    return entries


def set_mod_enabled(mod_path: Path, enabled: bool) -> Path:
    """Toggle a mod file between .jar and .jar.disabled."""
    if not mod_path.exists():
        raise FileNotFoundError(f"Файл мода не найден: {mod_path}")

    name = mod_path.name
    if enabled:
        if name.lower().endswith(".disabled"):
            new_name = name[: -len(".disabled")]
            target = mod_path.with_name(new_name)
            mod_path.rename(target)
            return target
        return mod_path

    if not name.lower().endswith(".disabled"):
        target = mod_path.with_name(name + ".disabled")
        mod_path.rename(target)
        return target
    return mod_path


# Optional mod pattern -> list of helper/compat mod patterns that should auto-sync or auto-install
HMI_FIX_PATTERN = "hmi-mowzie-fix"
HMI_PATTERN = "holdmyitems"
MOWZIE_PATTERN = "mowziesmobs"


def sync_hmi_mowzie_fix(mc_dir: Path) -> tuple[bool, str | None]:
    """Automatically enable/disable hmi-mowzie-fix based on Hold My Items + Mowzie's Mobs state.

    Returns (changed, message).
    """
    mods_dir = mc_dir / "mods"
    fix_path = _match_mod_file(mods_dir, HMI_FIX_PATTERN)
    if fix_path is None:
        return False, None

    hmi_path = _match_mod_file(mods_dir, HMI_PATTERN)
    mowzie_path = _match_mod_file(mods_dir, MOWZIE_PATTERN)
    hmi_on = hmi_path is not None and not hmi_path.name.lower().endswith(".disabled")
    mowzie_on = mowzie_path is not None and not mowzie_path.name.lower().endswith(".disabled")
    fix_on = not fix_path.name.lower().endswith(".disabled")

    should_enable = hmi_on and mowzie_on
    if fix_on == should_enable:
        return False, None

    new_path = set_mod_enabled(fix_path, should_enable)
    state = "автоматически включён" if should_enable else "автоматически выключен"
    return True, f"Фикс «HMI + Mowzie's Mobs Fix» {state} ({new_path.name})."


def detect_matching_mod_preset(entries: list[ModEntry]) -> str | None:
    """Return the preset key whose enabled/disabled pattern matches all installed mods, or None (Custom)."""
    installed = [e for e in entries if e.installed]
    if not installed:
        return None
    for preset_key, (_title, _desc, disabled_patterns) in MOD_PRESETS.items():
        disabled_low = {p.lower() for p in disabled_patterns}
        if all(e.enabled == (e.spec.pattern.lower() not in disabled_low) for e in installed):
            return preset_key
    return None


def apply_mod_preset(mc_dir: Path, preset_key: str) -> dict[str, int]:
    """Apply one of the 3 mod presets to all installed optional mods."""
    if preset_key not in MOD_PRESETS:
        raise ValueError(f"Неизвестный пресет модов: {preset_key}")

    _, _, disabled_patterns = MOD_PRESETS[preset_key]
    disabled_low = {p.lower() for p in disabled_patterns}

    entries = scan_optional_mods(mc_dir)
    stats = {"enabled": 0, "disabled": 0, "missing": 0, "changed": 0}
    for entry in entries:
        if entry.file_path is None:
            stats["missing"] += 1
            continue
        should_enable = entry.spec.pattern.lower() not in disabled_low
        if entry.enabled != should_enable:
            set_mod_enabled(entry.file_path, should_enable)
            stats["changed"] += 1
        if should_enable:
            stats["enabled"] += 1
        else:
            stats["disabled"] += 1
    return stats
