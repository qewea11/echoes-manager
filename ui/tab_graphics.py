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
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.graphics_presets import (
    GRAPHICS_PRESETS,
    LEGENDARY_ATMOSPHERE_URL,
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
        self._preset_meta_labels: list[tuple[str, QLabel]] = []
        self._preset_desc_labels: list[tuple[str, QLabel]] = []
        self._active_preset_key: str = "balanced"
        self._preset_widgets: dict[str, tuple[QFrame, QLabel, QPushButton]] = {}
        self._build_ui()

    def _selected_shader_info(self) -> tuple[str, str]:
        """Return (shader_filename, short_display_name) currently picked in shader_combo."""
        if not hasattr(self, "shader_combo"):
            return "Mellow v3.5.1.zip", "Mellow"
        val = str(self.shader_combo.currentData() or "")
        low = val.lower()
        if not val:
            return "", "Выкл"
        if "bliss" in low:
            return val, "Bliss"
        if "mellow" in low:
            return val, "Mellow"
        if "makeup" in low:
            return val, "MakeUp"
        if "miniature" in low:
            return val, "Miniature"
        if "legendary" in low:
            return val, "Legendary"
        return val, val.replace(".zip", "")

    def _update_preset_cards_for_shader(self) -> None:
        shader_val, short_name = self._selected_shader_info()
        if hasattr(self, "presets_title_lbl"):
            hdr_shader = short_name if shader_val else "без шейдеров"
            self.presets_title_lbl.setText(f"Пресеты графики (Sodium + Iris + {hdr_shader} + Particle Rain)")

        desc_map = {
            "low": "Без шейдеров и лишних частиц — максимум кадров даже на слабой видеокарте.",
            "balanced": (
                f"Оптимальная чёткость с быстрым профилем шейдера {short_name} без просадок."
                if shader_val
                else "Оптимальная чёткость без шейдеров и лишней нагрузки."
            ),
            "pretty": (
                f"Пышная листва, облака, улучшенный дождь и сбалансированный {short_name}."
                if shader_val
                else "Пышная листва, облака и улучшенный дождь без шейдеров."
            ),
            "ultra": (
                f"Максимальная дальность, объёмные облака, густой дождь и {short_name} FANCY."
                if shader_val
                else "Максимальная дальность, объёмные облака и густой дождь без шейдеров."
            ),
        }
        preset_by_key = {p.key: p for p in GRAPHICS_PRESETS}
        for key, lbl in self._preset_desc_labels:
            lbl.setText(desc_map.get(key, preset_by_key[key].subtitle))
        for key, lbl in self._preset_meta_labels:
            p = preset_by_key[key]
            sh_txt = "Выкл" if (key == "low" or not shader_val) else shader_val
            lbl.setText(
                f"Дальность: {p.options['renderDistance']} · "
                f"Сим.: {p.options['simulationDistance']} · "
                f"Листва: {p.sodium_leaves} · "
                f"Шейдер: {sh_txt} · "
                f"Дождь: {p.particle_rain_density}"
            )

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)

        # 4 Graphics Preset Cards in a 2x2 grid
        self.presets_title_lbl = QLabel("Пресеты графики (Sodium + Iris + Mellow + Particle Rain)")
        self.presets_title_lbl.setObjectName("sectionTitle")
        root.addWidget(self.presets_title_lbl)

        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, preset in enumerate(GRAPHICS_PRESETS):
            card = QFrame()
            card.setObjectName("presetCard")
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            card.setMinimumHeight(168)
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
            self._preset_desc_labels.append((preset.key, lbl_d))

            shader_txt = preset.shader_pack or "Выкл"
            meta = QLabel(
                f"Дальность: {preset.options['renderDistance']} · "
                f"Сим.: {preset.options['simulationDistance']} · "
                f"Листва: {preset.sodium_leaves} · "
                f"Шейдер: {shader_txt} · "
                f"Дождь: {preset.particle_rain_density}"
            )
            meta.setStyleSheet("color: #6b768e; font-size: 11px;")
            meta.setWordWrap(True)
            self._preset_meta_labels.append((preset.key, meta))

            btn = QPushButton("Применить пресет")
            btn.clicked.connect(lambda _c=False, k=preset.key: self._apply_preset(k))

            cl.addWidget(lbl_t)
            cl.addWidget(lbl_d, 1)
            cl.addWidget(meta)
            cl.addWidget(btn)

            grid.addWidget(card, idx // 2, idx % 2)
            self._preset_widgets[preset.key] = (card, lbl_t, btn)
        self._refresh_preset_highlight()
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
        self.shader_combo.currentIndexChanged.connect(lambda _idx: self._update_preset_cards_for_shader())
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
            "C — зум · G — квесты (FTB Quests) · H — аксессуары (Curios) · Mouse4 — колесо Бати · Mouse5 — смена камеры · "
            "B / Alt+C — рюкзак · M/N/U/Z/Y/\\ — карта Xaero · R/V — магия (Iron's Spells) · J — голем · "
            "X / Alt+1/2/3 — Cataclysm · Alt+B/V — Deeper & Darker · Alt+Q — колчан · "
            "Alt+R (удерж.) / Alt+E / Ctrl+Z / Ctrl+Y — Effortless Building · "
            "Alt+J / Alt+M / Alt+K — Mebahel's RPG (журнал / карта / компаньоны) · "
            "K — история смертей (Corpse) · F6/F7/F8 — шейдеры Iris · F9 — Dungeon Configs · "
            "Ctrl+T — Apotheosis · Num6 — Trade Cycling"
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

        # Optional Resource Packs & Shaders Downloader Card
        opt_card = QFrame()
        opt_card.setObjectName("card")
        ol = QVBoxLayout(opt_card)
        ol.setContentsMargins(14, 12, 14, 12)
        ol.setSpacing(8)
        opt_hdr = QHBoxLayout()
        t_opt = QLabel("Дополнительные ресурспаки и шейдеры (по желанию)")
        t_opt.setObjectName("sectionTitle")
        opt_hdr.addWidget(t_opt, 1)
        self.btn_load_gfx_cat = QPushButton("Загрузить каталог")
        self.btn_load_gfx_cat.clicked.connect(self._load_gfx_catalog)
        opt_hdr.addWidget(self.btn_load_gfx_cat)
        ol.addLayout(opt_hdr)

        self.opt_gfx_box = QVBoxLayout()
        self.opt_gfx_box.setSpacing(6)
        hint_opt = QLabel("Нажмите «Загрузить каталог», чтобы докачать или удалить доп. шейдеры (MakeUp, Miniature) и ресурспаки (Faithful 64x, Better Leaves, Fresh Animations и др.).")
        hint_opt.setObjectName("mutedLabel")
        hint_opt.setWordWrap(True)
        self.opt_gfx_box.addWidget(hint_opt)
        ol.addLayout(self.opt_gfx_box)
        root.addWidget(opt_card)

        root.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def set_instance(self, instance_path: Path | None) -> None:
        self._instance_path = instance_path
        if instance_path is not None and not getattr(self, "_gfx_cat_auto_loaded", False):
            self._gfx_cat_auto_loaded = True
            self._load_gfx_catalog(silent=True)

    def _require_mc_dir(self) -> Path | None:
        if not self._instance_path or not self._instance_path.exists():
            QMessageBox.warning(self, "Инстанс не выбран", "Сначала выберите инстанс на вкладке «Главная».")
            return None
        return get_mc_dir(self._instance_path)

    def _refresh_preset_highlight(self) -> None:
        for key, (card, lbl_t, btn) in self._preset_widgets.items():
            active = key == self._active_preset_key
            lbl_t.setStyleSheet(
                f"font-weight: 700; font-size: 14px; color: {PALETTE['accent'] if active else PALETTE['text']};"
            )
            card.setStyleSheet(
                f"QFrame#presetCard {{ border: 1px solid {PALETTE['accent'] if active else PALETTE['border']}; }}"
            )
            btn.setObjectName("primaryBtn" if active else "")
            btn.setText("✓ Выбран" if active else "Применить пресет")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _apply_preset(self, preset_key: str) -> None:
        mc_dir = self._require_mc_dir()
        if not mc_dir:
            return
        try:
            touched = apply_graphics_preset(mc_dir, preset_key)
            self._active_preset_key = preset_key
            self._refresh_preset_highlight()
            # Keep user's currently selected shader pack (e.g. Bliss) for non-"low" presets
            shader_val, short_name = self._selected_shader_info()
            if preset_key != "low" and shader_val:
                apply_shader_choice(mc_dir, shader_val)
                if "config/iris.properties" not in touched:
                    touched.append("config/iris.properties")
                if "bliss" in shader_val.lower():
                    from core.graphics_presets import _update_bliss_config, get_graphics_preset

                    _update_bliss_config(mc_dir, get_graphics_preset(preset_key).mellow_profile)
            elif preset_key != "low" and not shader_val:
                apply_shader_choice(mc_dir, "")
            files_str = ", ".join(touched) if touched else "options.txt"
            self.status_message.emit(f"Графический пресет применён (шейдер: {short_name}; {files_str}).")
            QMessageBox.information(
                self,
                "Пресет применён",
                f"Настройки графики успешно обновлены (шейдер: {short_name})!\nИзменённые файлы: {files_str}",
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

    def _load_gfx_catalog(self, *, silent: bool = False) -> None:
        from PySide6.QtWidgets import QCheckBox, QProgressBar
        from core.config import DEFAULT_GITHUB_REPO
        from core.manifest_updater import fetch_manifest
        from core.optional_installer import (
            download_optional_item,
            is_user_downloaded,
            parse_optional_catalog,
            remove_optional_item,
        )
        from ui.workers import TaskWorker

        if not hasattr(self, "_workers"):
            self._workers = []
        worker = TaskWorker(fetch_manifest, DEFAULT_GITHUB_REPO)
        self._workers.append(worker)

        def _clear_layout(layout) -> None:
            while layout.count():
                item = layout.takeAt(0)
                w = item.widget()
                if w:
                    w.deleteLater()
                elif item.layout():
                    _clear_layout(item.layout())

        def _done(manifest):
            if worker in self._workers:
                self._workers.remove(worker)
            _clear_layout(self.opt_gfx_box)
            if manifest is None:
                lbl = QLabel("manifest.json пока не найден в репозитории.")
                lbl.setObjectName("mutedLabel")
                self.opt_gfx_box.addWidget(lbl)
                return
            items = [
                it for it in parse_optional_catalog({"optional_catalog": manifest.optional_catalog})
                if it.kind in ("resourcepack", "shaderpack")
            ]
            if not items:
                lbl = QLabel("Дополнительных ресурспаков и шейдеров в каталоге нет.")
                lbl.setObjectName("mutedLabel")
                self.opt_gfx_box.addWidget(lbl)
                return

            mc_dir = get_mc_dir(self._instance_path) if self._instance_path else None
            rp_items = [it for it in items if it.kind == "resourcepack"]
            sh_items = [it for it in items if it.kind == "shaderpack"]
            selected_cbs: list[tuple[QCheckBox, object]] = []

            bulk_row = QHBoxLayout()
            bulk_btn = QPushButton("Скачать выбранные (0)")
            bulk_btn.setObjectName("primaryBtn")
            bulk_btn.setEnabled(False)
            bulk_prog = QProgressBar()
            bulk_prog.setMaximumHeight(16)
            bulk_prog.setVisible(False)
            bulk_row.addWidget(bulk_btn)
            bulk_row.addWidget(bulk_prog, 1)
            self.opt_gfx_box.addLayout(bulk_row)

            def _update_bulk_btn() -> None:
                cnt = sum(1 for cb, _ in selected_cbs if cb.isChecked())
                bulk_btn.setText(f"Скачать выбранные ({cnt})")
                bulk_btn.setEnabled(cnt > 0)

            def _run_bulk_download() -> None:
                chosen = [it for cb, it in selected_cbs if cb.isChecked()]
                if not chosen or not self._instance_path:
                    return
                inst = self._instance_path
                bulk_btn.setEnabled(False)
                bulk_prog.setRange(0, len(chosen))
                bulk_prog.setValue(0)
                bulk_prog.setFormat("%v / %m (%p%)")
                bulk_prog.setVisible(True)

                def _bulk_task(log_cb=None, progress_cb=None):
                    for idx, it_obj in enumerate(chosen, start=1):
                        if log_cb:
                            log_cb(f"[{idx}/{len(chosen)}] Скачиваю {it_obj.title}…")
                        download_optional_item(inst, it_obj, log_cb=log_cb)
                        if progress_cb:
                            progress_cb(idx, len(chosen))
                    return len(chosen)

                wb = TaskWorker(_bulk_task, pass_callbacks=True)
                self._workers.append(wb)
                wb.progress_signal.connect(lambda c, t: (bulk_prog.setMaximum(max(1, t)), bulk_prog.setValue(c)))
                wb.log_signal.connect(self.status_message.emit)
                wb.done_signal.connect(lambda _n: (self._workers.remove(wb) if wb in self._workers else None, self._load_gfx_catalog()))
                wb.error_signal.connect(lambda e: (self._workers.remove(wb) if wb in self._workers else None, bulk_prog.setVisible(False), QMessageBox.warning(self, "Ошибка", e)))
                wb.start()

            bulk_btn.clicked.connect(_run_bulk_download)

            cols = QHBoxLayout()
            cols.setSpacing(12)

            def _build_col(title: str, col_items: list) -> QVBoxLayout:
                cl = QVBoxLayout()
                cl.setSpacing(6)
                hdr = QLabel(f"<b>{title} ({len(col_items)})</b>")
                hdr.setStyleSheet(f"color: {PALETTE['accent']}; font-size: 13px; padding-bottom: 2px;")
                cl.addWidget(hdr)
                if not col_items:
                    empty = QLabel("Нет доступных для докачки")
                    empty.setObjectName("mutedLabel")
                    cl.addWidget(empty)
                    cl.addStretch(1)
                    return cl
                for it in col_items:
                    row_w = QFrame()
                    row_w.setObjectName("modCard")
                    rl = QHBoxLayout(row_w)
                    rl.setContentsMargins(10, 6, 10, 6)
                    rl.setSpacing(8)

                    installed = False
                    if mc_dir:
                        sub = "shaderpacks" if it.kind == "shaderpack" else "resourcepacks"
                        installed = (mc_dir / sub / Path(it.file.path).name).is_file()

                    if not installed:
                        cb = QCheckBox()
                        cb.toggled.connect(lambda _c: _update_bulk_btn())
                        rl.addWidget(cb)
                        selected_cbs.append((cb, it))

                    mb = it.file.size / (1024 * 1024)
                    lbl = QLabel(f"<b>{it.title}</b> <span style='color:#6b768e;'>({mb:.1f} МБ)</span>")
                    lbl.setWordWrap(True)
                    rl.addWidget(lbl, 1)

                    if not installed:
                        btn = QPushButton("Скачать")
                        btn.setObjectName("primaryBtn")
                        def _dl(_c=False, item_obj=it):
                            if not self._instance_path:
                                return
                            w2 = TaskWorker(download_optional_item, self._instance_path, item_obj, pass_callbacks=True)
                            self._workers.append(w2)
                            w2.done_signal.connect(lambda _s: (self._workers.remove(w2) if w2 in self._workers else None, self._load_gfx_catalog()))
                            w2.error_signal.connect(lambda e: (self._workers.remove(w2) if w2 in self._workers else None, QMessageBox.warning(self, "Ошибка", e)))
                            w2.start()
                        btn.clicked.connect(_dl)
                        rl.addWidget(btn)
                    elif self._instance_path and is_user_downloaded(self._instance_path, it.key):
                        btn = QPushButton("Удалить")
                        btn.setObjectName("dangerBtn")
                        def _rm(_c=False, key_str=it.key):
                            if not self._instance_path:
                                return
                            remove_optional_item(self._instance_path, key_str)
                            self._load_gfx_catalog()
                        btn.clicked.connect(_rm)
                        rl.addWidget(btn)
                    else:
                        tag = QLabel("Установлен")
                        tag.setStyleSheet(f"color:{PALETTE['success']}; font-size:11px; font-weight:700;")
                        rl.addWidget(tag)
                    cl.addWidget(row_w)
                cl.addStretch(1)
                return cl

            sh_col = _build_col("Шейдеры", sh_items)
            # Add Legendary Atmosphere (CurseForge-only shader) cleanly inside the Shaders column
            la_row = QFrame()
            la_row.setObjectName("modCard")
            la_rl = QHBoxLayout(la_row)
            la_rl.setContentsMargins(10, 6, 10, 6)
            la_rl.setSpacing(8)
            la_lbl = QLabel("<b>Legendary Atmosphere</b> <span style='color:#6b768e;'>(CurseForge)</span>")
            la_lbl.setWordWrap(True)
            la_rl.addWidget(la_lbl, 1)
            la_btn = QPushButton("Открыть")
            la_btn.clicked.connect(lambda: __import__("webbrowser").open(LEGENDARY_ATMOSPHERE_URL))
            la_rl.addWidget(la_btn)
            sh_col.insertWidget(sh_col.count() - 1, la_row)

            cols.addLayout(_build_col("Ресурспаки", rp_items), 1)
            cols.addLayout(sh_col, 1)
            self.opt_gfx_box.addLayout(cols)

        def _err(err: str):
            if worker in self._workers:
                self._workers.remove(worker)
            if not silent:
                QMessageBox.warning(self, "Каталог", err)

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()
