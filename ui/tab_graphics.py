"""Tab 3: Graphics Presets, Shaders, Resource Packs, and Zero-Conflict Keybinds."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.graphics_presets import (
    GRAPHICS_PRESETS,
    RESOURCE_PACK_BASES,
    SHADER_CHOICES,
    VERIFIED_KEYBINDS,
    apply_graphics_preset,
    apply_shader_choice,
    restore_verified_keybinds,
    switch_resource_pack_base,
)
from core.launcher import get_mc_dir
from ui.theme import PALETTE


class GraphicsTab(QWidget):
    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._instance_path: Path | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # 4 Graphics Preset Cards in a 2x2 grid
        t_presets = QLabel("Пресеты графики (Sodium + Iris + Mellow + Particle Rain)")
        t_presets.setObjectName("sectionTitle")
        root.addWidget(t_presets)

        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, preset in enumerate(GRAPHICS_PRESETS):
            card = QFrame()
            card.setObjectName("presetCard")
            card.setMinimumHeight(148)
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 14, 14, 14)
            cl.setSpacing(8)

            lbl_t = QLabel(preset.title)
            lbl_t.setStyleSheet(
                f"font-weight: 700; font-size: 14px; "
                f"color: {PALETTE['accent'] if preset.key == 'balanced' else PALETTE['text']};"
            )
            lbl_d = QLabel(preset.subtitle)
            lbl_d.setObjectName("mutedLabel")
            lbl_d.setWordWrap(True)
            lbl_d.setMinimumHeight(34)

            shader_txt = preset.shader_pack or "Выкл"
            meta = QLabel(
                f"Дальность: {preset.options['renderDistance']} · "
                f"Сим.: {preset.options['simulationDistance']} · "
                f"Листва: {preset.sodium_leaves} · "
                f"Шейдер: {shader_txt} · "
                f"Дождь: {preset.particle_rain_density}"
            )
            meta.setStyleSheet(f"color: #6b768e; font-size: 11px;")
            meta.setWordWrap(True)

            btn = QPushButton("Применить пресет")
            if preset.key == "balanced":
                btn.setObjectName("primaryBtn")
            btn.clicked.connect(lambda _c=False, k=preset.key: self._apply_preset(k))

            cl.addWidget(lbl_t)
            cl.addWidget(lbl_d, 1)
            cl.addWidget(meta)
            cl.addWidget(btn)

            grid.addWidget(card, idx // 2, idx % 2)
        root.addLayout(grid)

        # Shaders & Resource Packs Card
        sr_card = QFrame()
        sr_card.setObjectName("card")
        sr = QVBoxLayout(sr_card)
        sr.setContentsMargins(14, 14, 14, 14)
        sr.setSpacing(12)

        t_sr = QLabel("Шейдеры и базовый ресурспак")
        t_sr.setObjectName("sectionTitle")
        sr.addWidget(t_sr)

        row_sh = QHBoxLayout()
        row_sh.addWidget(QLabel("Шейдерпак:"))
        self.shader_combo = QComboBox()
        for value, label in SHADER_CHOICES:
            self.shader_combo.addItem(label, value)
        row_sh.addWidget(self.shader_combo, 1)
        btn_sh = QPushButton("Применить шейдер")
        btn_sh.clicked.connect(self._apply_shader)
        row_sh.addWidget(btn_sh)
        sr.addLayout(row_sh)

        row_rp = QHBoxLayout()
        row_rp.addWidget(QLabel("Базовый ресурспак:"))
        self.rp_combo = QComboBox()
        for value, label in RESOURCE_PACK_BASES:
            self.rp_combo.addItem(label, value)
        row_rp.addWidget(self.rp_combo, 1)
        btn_rp = QPushButton("Применить ресурспак")
        btn_rp.clicked.connect(self._apply_rp)
        row_rp.addWidget(btn_rp)
        sr.addLayout(row_rp)

        note = QLabel(
            "Оверлей-паки (Default-Dark-Mode, LowOnFire, Fancy Crops, Simple Grass Flowers, Small-Crosshair) "
            "всегда сохраняются без изменений."
        )
        note.setObjectName("mutedLabel")
        note.setWordWrap(True)
        sr.addWidget(note)
        root.addWidget(sr_card)

        # Keybinds Restore Card
        kb_card = QFrame()
        kb_card.setObjectName("card")
        kb = QHBoxLayout(kb_card)
        kb.setContentsMargins(14, 14, 14, 14)
        kb.setSpacing(12)

        info_col = QVBoxLayout()
        t_kb = QLabel("Раскладка управления без конфликтов")
        t_kb.setObjectName("sectionTitle")
        d_kb = QLabel(
            "C — зум · G — квесты · H — аксессуары · Mouse5 — камера · B / Alt+C — рюкзак · "
            "M/N/U/Z/Y/\\ — карта Xaero · R/V — магия · J — голем · X / Alt+1/2/3 — Cataclysm · "
            "Alt+B/V — Deeper & Darker · Alt+Q — колчан · Alt+R/E / Ctrl+Z/Y — Effortless Building · "
            "K — история смертей · F6/F7/F8 — Iris · F9 — Dungeon Configs · Ctrl+T — Apotheosis · Num6 — Trade Cycling"
        )
        d_kb.setObjectName("mutedLabel")
        d_kb.setWordWrap(True)
        info_col.addWidget(t_kb)
        info_col.addWidget(d_kb)
        kb.addLayout(info_col, 1)

        btn_kb = QPushButton("Восстановить удобные клавиши\n(0 конфликтов)")
        btn_kb.setObjectName("successBtn")
        btn_kb.setMinimumHeight(48)
        btn_kb.clicked.connect(self._restore_keybinds)
        kb.addWidget(btn_kb)
        root.addWidget(kb_card)

        root.addStretch(1)

    def set_instance(self, instance_path: Path | None) -> None:
        self._instance_path = instance_path

    def _require_mc_dir(self) -> Path | None:
        if not self._instance_path or not self._instance_path.exists():
            QMessageBox.warning(self, "Инстанс не выбран", "Сначала выберите инстанс на вкладке «Главная».")
            return None
        return get_mc_dir(self._instance_path)

    def _apply_preset(self, preset_key: str) -> None:
        mc_dir = self._require_mc_dir()
        if not mc_dir:
            return
        try:
            touched = apply_graphics_preset(mc_dir, preset_key)
            files_str = ", ".join(touched) if touched else "options.txt"
            self.status_message.emit(f"Графический пресет применён ({files_str}).")
            QMessageBox.information(
                self,
                "Пресет применён",
                f"Настройки графики успешно обновлены!\nИзменённые файлы: {files_str}",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    def _apply_shader(self) -> None:
        mc_dir = self._require_mc_dir()
        if not mc_dir:
            return
        shader = str(self.shader_combo.currentData() or "")
        ok = apply_shader_choice(mc_dir, shader)
        if not ok:
            QMessageBox.information(
                self,
                "Файл не найден",
                "config/iris.properties пока не создан. Запустите игру один раз или установите сборку.",
            )
            return
        label = shader if shader else "Выключены"
        self.status_message.emit(f"Шейдеры обновлены: {label}.")
        QMessageBox.information(self, "Готово", f"Настройка шейдеров обновлена: {label}")

    def _apply_rp(self) -> None:
        mc_dir = self._require_mc_dir()
        if not mc_dir:
            return
        base_key = str(self.rp_combo.currentData() or "vanilla")
        switch_resource_pack_base(mc_dir, base_key)
        label = self.rp_combo.currentText()
        self.status_message.emit(f"Базовый ресурспак переключён на: {label}.")
        QMessageBox.information(
            self,
            "Готово",
            f"Базовый ресурспак переключён на «{label}».\nОверлей-паки сохранены.",
        )

    def _restore_keybinds(self) -> None:
        mc_dir = self._require_mc_dir()
        if not mc_dir:
            return
        count = restore_verified_keybinds(mc_dir)
        self.status_message.emit(f"Восстановлено {count} привязок клавиш без конфликтов.")
        QMessageBox.information(
            self,
            "Клавиши восстановлены",
            f"Успешно записано {count} проверенных привязок клавиш в options.txt!",
        )
