"""Tab 2: Categorized Optional Mods Toggles & 3 Mod Presets."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.config import DEFAULT_GITHUB_REPO
from core.launcher import get_mc_dir
from core.manifest_updater import fetch_manifest
from core.mods_manager import (
    CATEGORY_BALANCE,
    CATEGORY_FIXES,
    MOD_CATEGORIES,
    MOD_PRESETS,
    ModEntry,
    apply_mod_preset,
    detect_matching_mod_preset,
    scan_optional_mods,
    set_mod_enabled,
    sync_hmi_mowzie_fix,
)
from core.optional_installer import (
    OptionalCatalogItem,
    download_optional_item,
    is_user_downloaded,
    parse_optional_catalog,
    remove_optional_item,
)
from ui.theme import PALETTE
from ui.workers import TaskWorker


def _impact_color(impact: str) -> str:
    if impact == "Тяжёлый":
        return PALETTE["danger"]
    if impact == "Средний":
        return PALETTE["warning"]
    return PALETTE["success"]


class _CollapsibleCategory(QWidget):
    """Lightweight collapsible section header + cards container."""

    def __init__(
        self,
        title: str,
        count_text: str,
        accent_color: str | None = None,
        note: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._expanded = True
        self._title = title
        self._count_text = count_text
        color = accent_color or PALETTE["accent"]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 2)
        layout.setSpacing(6)

        self.toggle_btn = QPushButton(f"▾  {title} ({count_text})")
        self.toggle_btn.setStyleSheet(
            f"QPushButton {{"
            f"  text-align: left;"
            f"  background-color: {PALETTE['bg_card']};"
            f"  color: {color};"
            f"  border: 1px solid {PALETTE['border']};"
            f"  border-radius: 7px;"
            f"  padding: 7px 12px;"
            f"  font-weight: 700;"
            f"  font-size: 13px;"
            f"}}"
            f"QPushButton:hover {{ border-color: {color}; }}"
        )
        self.toggle_btn.clicked.connect(self._on_toggle)
        layout.addWidget(self.toggle_btn)

        self.body = QWidget()
        self.body.setObjectName("categoryBody")
        self.body.setStyleSheet("QWidget#categoryBody { background-color: transparent; }")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(4, 0, 0, 4)
        self.body_layout.setSpacing(6)
        if note:
            note_lbl = QLabel(note)
            note_lbl.setObjectName("mutedLabel")
            note_lbl.setWordWrap(True)
            note_lbl.setStyleSheet(f"color: {color}; font-size: 12px; padding: 0 4px 2px 4px;")
            self.body_layout.addWidget(note_lbl)
        layout.addWidget(self.body)

    def _on_toggle(self) -> None:
        self._expanded = not self._expanded
        self.body.setVisible(self._expanded)
        arrow = "▾" if self._expanded else "▸"
        self.toggle_btn.setText(f"{arrow}  {self._title} ({self._count_text})")

    def set_expanded(self, expanded: bool) -> None:
        if self._expanded != expanded:
            self._on_toggle()


class ModsTab(QWidget):
    status_message = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._instance_path: Path | None = None
        self._entries: list[ModEntry] = []
        self._sections: list[tuple[_CollapsibleCategory, list[tuple[str, QFrame]]]] = []
        self._catalog_mods: dict[str, OptionalCatalogItem] = {}
        self._workers: list[TaskWorker] = []
        self._active_preset_key: str | None = "balanced"
        self._preset_widgets: dict[str, tuple[QFrame, QLabel, QPushButton]] = {}
        self._selected_patterns: set[str] = set()
        self._last_clicked_pattern: str | None = None
        self._ordered_cards: list[tuple[ModEntry, QFrame]] = []
        self._catalog_auto_requested = False

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)

        # Top preset cards
        presets_hdr = QHBoxLayout()
        presets_label = QLabel("Быстрые пресеты опциональных модов")
        presets_label.setObjectName("sectionTitle")
        presets_hdr.addWidget(presets_label)
        presets_hdr.addStretch(1)
        self.active_preset_badge = QLabel("Текущий: —")
        self.active_preset_badge.setStyleSheet(
            f"color: {PALETTE['accent']}; border: 1px solid {PALETTE['border']}; "
            f"border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 700;"
        )
        presets_hdr.addWidget(self.active_preset_badge)
        root.addLayout(presets_hdr)

        protect_note = QLabel(
            "Сюжетные моды, квесты FTB Quests и генерация мира защищены. "
            "Совет: Ctrl/Shift + клик выделяет несколько модов, ПКМ — массово включить / выключить / скачать."
        )
        protect_note.setObjectName("mutedLabel")
        protect_note.setWordWrap(True)
        root.addWidget(protect_note)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(10)
        for key in ("max_fps", "balanced", "max_atmosphere"):
            title, desc, _ = MOD_PRESETS[key]
            card = QFrame()
            card.setObjectName("presetCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            cl.setSpacing(6)

            lbl_t = QLabel(title)
            lbl_d = QLabel(desc)
            lbl_d.setObjectName("mutedLabel")
            lbl_d.setWordWrap(True)

            btn = QPushButton("Применить")
            btn.clicked.connect(lambda _checked=False, k=key: self._apply_preset(k))

            cl.addWidget(lbl_t)
            cl.addWidget(lbl_d, 1)
            cl.addWidget(btn)
            preset_row.addWidget(card, 1)
            self._preset_widgets[key] = (card, lbl_t, btn)
        self._refresh_preset_highlight()
        root.addLayout(preset_row)

        # Search + Refresh toolbar
        toolbar = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по названию, описанию, категории или имени файла…")
        self.search_edit.textChanged.connect(self._filter_cards)
        toolbar.addWidget(self.search_edit, 1)

        self.summary_lbl = QLabel("Инстанс не выбран")
        self.summary_lbl.setObjectName("mutedLabel")
        toolbar.addWidget(self.summary_lbl)

        btn_catalog = QPushButton("Загрузить каталог")
        btn_catalog.setToolTip("Загрузить список доступных для докачки модов из manifest.json")
        btn_catalog.clicked.connect(self._load_catalog_from_manifest)
        toolbar.addWidget(btn_catalog)

        btn_refresh = QPushButton("Пересканировать")
        btn_refresh.clicked.connect(self.refresh)
        toolbar.addWidget(btn_refresh)
        root.addLayout(toolbar)

        self.bulk_progress = QProgressBar()
        self.bulk_progress.setRange(0, 100)
        self.bulk_progress.setValue(0)
        self.bulk_progress.setVisible(False)
        self.bulk_progress.setMaximumHeight(16)
        root.addWidget(self.bulk_progress)

        # Scrollable categorized list of optional mod cards
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch(1)
        self.scroll.setWidget(self.list_container)
        root.addWidget(self.scroll, 1)

    def set_instance(self, instance_path: Path | None) -> None:
        self._instance_path = instance_path
        self.refresh()
        if instance_path is not None and not self._catalog_auto_requested and not self._catalog_mods:
            self._catalog_auto_requested = True
            self._load_catalog_from_manifest(silent=True)

    def refresh(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._sections.clear()
        self._ordered_cards.clear()

        if not self._instance_path or not self._instance_path.exists():
            self.summary_lbl.setText("Инстанс не выбран")
            self.list_layout.addStretch(1)
            return

        mc_dir = get_mc_dir(self._instance_path)
        self._entries = scan_optional_mods(mc_dir)

        installed_count = sum(1 for e in self._entries if e.installed)
        enabled_count = sum(1 for e in self._entries if e.enabled)
        self.summary_lbl.setText(
            f"Найдено: {installed_count}/{len(self._entries)} · Включено: {enabled_count}"
        )

        for category in MOD_CATEGORIES:
            cat_entries = [e for e in self._entries if e.spec.category == category]
            if not cat_entries:
                continue
            cat_enabled = sum(1 for e in cat_entries if e.enabled)
            cat_installed = sum(1 for e in cat_entries if e.installed)
            if category == CATEGORY_BALANCE:
                section = _CollapsibleCategory(
                    category,
                    f"{cat_enabled}/{cat_installed}",
                    accent_color=PALETTE["warning"],
                    note="Эти моды упрощают выживание (рубка дерева целиком, добыча всей жилы руды). Они выключены во всех пресетах — включай вручную по желанию.",
                )
            elif category == CATEGORY_FIXES:
                section = _CollapsibleCategory(
                    category,
                    f"{cat_enabled}/{cat_installed}",
                    accent_color="#67b7ff",
                    note="Вспомогательные патчи совместимости между модами.",
                )
            else:
                section = _CollapsibleCategory(category, f"{cat_enabled}/{cat_installed}")
            cards_info: list[tuple[str, QFrame]] = []
            for entry in cat_entries:
                card = self._create_mod_card(entry)
                section.body_layout.addWidget(card)
                self._ordered_cards.append((entry, card))
                hay = (
                    f"{category} {entry.spec.title} {entry.spec.description} "
                    f"{entry.spec.pattern} {entry.display_filename}"
                ).lower()
                cards_info.append((hay, card))
            self.list_layout.addWidget(section)
            self._sections.append((section, cards_info))

        self.list_layout.addStretch(1)
        self._sync_active_preset_from_entries()
        self._filter_cards(self.search_edit.text())

    def _create_mod_card(self, entry: ModEntry) -> QFrame:
        card = QFrame()
        card.setObjectName("modCard")
        row = QHBoxLayout(card)
        row.setContentsMargins(12, 9, 12, 9)
        row.setSpacing(12)
        card.mousePressEvent = lambda ev, e=entry: self._on_card_mouse_press(ev, e)  # type: ignore[method-assign]

        cb = QCheckBox()
        cb.setChecked(entry.enabled)
        cb.setEnabled(entry.installed)
        cb.toggled.connect(lambda checked, e=entry: self._toggle_mod(e, checked))
        row.addWidget(cb)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        title_lbl = QLabel(entry.spec.title)
        title_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        desc_lbl = QLabel(entry.spec.description)
        desc_lbl.setObjectName("mutedLabel")
        file_lbl = QLabel(entry.display_filename)
        file_lbl.setStyleSheet("color: #6b768e; font-size: 11px;")
        info_col.addWidget(title_lbl)
        info_col.addWidget(desc_lbl)
        info_col.addWidget(file_lbl)
        row.addLayout(info_col, 1)

        badge_color = _impact_color(entry.spec.fps_impact)
        badge = QLabel(entry.spec.fps_impact)
        badge.setAlignment(Qt.AlignCenter)
        badge.setMinimumWidth(78)
        badge.setStyleSheet(
            f"color: {badge_color}; border: 1px solid {badge_color}; border-radius: 10px; "
            f"padding: 3px 10px; font-size: 11px; font-weight: 700; background-color: transparent;"
        )
        row.addWidget(badge)

        # Optional on-demand Download / Remove button
        pat_low = entry.spec.pattern.lower()
        if not entry.installed:
            cat_item = self._catalog_mods.get(pat_low)
            btn_dl = QPushButton("Скачать")
            btn_dl.setMinimumWidth(86)
            if cat_item is None:
                btn_dl.setEnabled(False)
                btn_dl.setToolTip("Нажмите «Загрузить каталог», чтобы получить ссылки на докачку.")
            else:
                btn_dl.setObjectName("primaryBtn")
                btn_dl.setStyleSheet(
                    f"QPushButton {{ background-color: {PALETTE['accent']}; color: #0f1117; "
                    f"border: 1px solid {PALETTE['accent']}; border-radius: 7px; font-weight: 700; padding: 6px 14px; }}"
                    f"QPushButton:hover {{ background-color: {PALETTE['accent_hover']}; }}"
                )
                btn_dl.setEnabled(True)
                btn_dl.clicked.connect(lambda _c=False, it=cat_item: self._download_mod(it))
            row.addWidget(btn_dl)
        elif self._instance_path and is_user_downloaded(self._instance_path, entry.spec.pattern):
            btn_rm = QPushButton("Удалить")
            btn_rm.setObjectName("dangerBtn")
            btn_rm.setMinimumWidth(86)
            btn_rm.clicked.connect(lambda _c=False, e=entry: self._remove_mod(e))
            row.addWidget(btn_rm)

        self._refresh_selection_styles()
        return card

    def _on_card_mouse_press(self, event, entry: ModEntry) -> None:
        pat = entry.spec.pattern.lower()
        mods = event.modifiers()
        if event.button() == Qt.RightButton:
            if pat not in self._selected_patterns:
                self._selected_patterns = {pat}
                self._last_clicked_pattern = pat
                self._refresh_selection_styles()
            self._show_selection_menu(event.globalPosition().toPoint())
            return

        if event.button() == Qt.LeftButton:
            visible_pats = [e.spec.pattern.lower() for e, c in self._ordered_cards if c.isVisible()]
            if mods & Qt.ShiftModifier and self._last_clicked_pattern in visible_pats and pat in visible_pats:
                i1 = visible_pats.index(self._last_clicked_pattern)
                i2 = visible_pats.index(pat)
                lo, hi = min(i1, i2), max(i1, i2)
                if not (mods & Qt.ControlModifier):
                    self._selected_patterns.clear()
                for p in visible_pats[lo : hi + 1]:
                    self._selected_patterns.add(p)
            elif mods & Qt.ControlModifier:
                if pat in self._selected_patterns:
                    self._selected_patterns.remove(pat)
                else:
                    self._selected_patterns.add(pat)
                self._last_clicked_pattern = pat
            else:
                self._selected_patterns = {pat}
                self._last_clicked_pattern = pat
            self._refresh_selection_styles()

    def _refresh_selection_styles(self) -> None:
        for entry, card in self._ordered_cards:
            is_sel = entry.spec.pattern.lower() in self._selected_patterns
            if is_sel:
                card.setStyleSheet(
                    f"QFrame#modCard {{ background-color: rgba(245, 176, 65, 0.10); "
                    f"border: 1px solid {PALETTE['accent']}; border-left: 3px solid {PALETTE['accent']}; border-radius: 8px; }}"
                )
            else:
                card.setStyleSheet("")

    def _selected_entries(self) -> list[ModEntry]:
        return [e for e, _ in self._ordered_cards if e.spec.pattern.lower() in self._selected_patterns]

    def _show_selection_menu(self, global_pos) -> None:
        selected = self._selected_entries()
        if not selected:
            return
        menu = QMenu(self)
        n = len(selected)
        header = menu.addAction(f"Выбрано модов: {n}")
        header.setEnabled(False)
        menu.addSeparator()

        to_enable = [e for e in selected if e.installed and not e.enabled]
        to_disable = [e for e in selected if e.installed and e.enabled]
        to_download = [e for e in selected if not e.installed]
        to_remove = [
            e for e in selected
            if e.installed and self._instance_path and is_user_downloaded(self._instance_path, e.spec.pattern)
        ]

        act_en = menu.addAction(f"Включить выбранные ({len(to_enable)})")
        act_en.setEnabled(bool(to_enable))
        act_dis = menu.addAction(f"Выключить выбранные ({len(to_disable)})")
        act_dis.setEnabled(bool(to_disable))
        act_dl = menu.addAction(f"Скачать выбранные ({len(to_download)})")
        act_dl.setEnabled(bool(to_download))
        act_rm = menu.addAction(f"Удалить выбранные ({len(to_remove)})")
        act_rm.setEnabled(bool(to_remove))
        menu.addSeparator()
        act_clr = menu.addAction("Снять выделение")

        chosen = menu.exec(global_pos)
        if chosen == act_en:
            self._bulk_toggle(to_enable, True)
        elif chosen == act_dis:
            self._bulk_toggle(to_disable, False)
        elif chosen == act_dl:
            self._download_missing_for_preset(to_download, f"выбранные ({len(to_download)})")
        elif chosen == act_rm:
            self._bulk_remove(to_remove)
        elif chosen == act_clr:
            self._selected_patterns.clear()
            self._refresh_selection_styles()

    def _bulk_toggle(self, entries: list[ModEntry], enable: bool) -> None:
        if not self._instance_path:
            return
        changed = 0
        for e in entries:
            if e.file_path:
                set_mod_enabled(e.file_path, enable)
                changed += 1
        sync_hmi_mowzie_fix(get_mc_dir(self._instance_path))
        self.refresh()
        verb = "Включено" if enable else "Выключено"
        self.status_message.emit(f"{verb} модов: {changed}.")

    def _bulk_remove(self, entries: list[ModEntry]) -> None:
        if not self._instance_path:
            return
        ans = QMessageBox.question(
            self,
            "Удалить выбранные моды?",
            f"Удалить {len(entries)} мод(ов) и их неиспользуемые зависимости?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        removed = 0
        for e in entries:
            try:
                remove_optional_item(self._instance_path, e.spec.pattern, log_cb=self.status_message.emit)
                removed += 1
            except Exception:
                pass
        self._selected_patterns.clear()
        self.refresh()
        QMessageBox.information(self, "Удалено", f"Удалено модов: {removed}.")

    def _filter_cards(self, text: str) -> None:
        query = text.strip().lower()
        for section, cards_info in self._sections:
            any_visible = False
            for hay, card in cards_info:
                visible = not query or query in hay
                card.setVisible(visible)
                if visible:
                    any_visible = True
            section.setVisible(any_visible)
            if query and any_visible:
                section.set_expanded(True)

    def _toggle_mod(self, entry: ModEntry, enabled: bool) -> None:
        if not entry.file_path:
            return
        try:
            new_path = set_mod_enabled(entry.file_path, enabled)
            entry.file_path = new_path
            entry.enabled = enabled
            state_txt = "включён" if enabled else "выключен"
            msg = f"Мод «{entry.spec.title}» {state_txt} ({new_path.name})."
            if self._instance_path:
                changed_fix, fix_msg = sync_hmi_mowzie_fix(get_mc_dir(self._instance_path))
                if changed_fix and fix_msg:
                    msg += f" {fix_msg}"
                    self.refresh()
                    self.status_message.emit(msg)
                    return
            self.status_message.emit(msg)
            enabled_count = sum(1 for e in self._entries if e.enabled)
            installed_count = sum(1 for e in self._entries if e.installed)
            self.summary_lbl.setText(
                f"Найдено: {installed_count}/{len(self._entries)} · Включено: {enabled_count}"
            )
            self._sync_active_preset_from_entries()
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка переключения мода", str(exc))
            self.refresh()

    def _load_catalog_from_manifest(self, *, silent: bool = False) -> None:
        worker = TaskWorker(fetch_manifest, DEFAULT_GITHUB_REPO)
        self._workers.append(worker)

        def _done(manifest):
            if worker in self._workers:
                self._workers.remove(worker)
            if manifest is None:
                if not silent:
                    QMessageBox.information(self, "Каталог", "manifest.json пока не найден в репозитории.")
                return
            items = parse_optional_catalog({"optional_catalog": manifest.optional_catalog})
            self._catalog_mods = {it.key.lower(): it for it in items if it.kind == "mod"}
            self.status_message.emit(f"Загружен каталог опциональных модов: {len(self._catalog_mods)} шт.")
            self.refresh()

        def _err(err: str):
            if worker in self._workers:
                self._workers.remove(worker)
            if not silent:
                QMessageBox.warning(self, "Каталог", f"Не удалось загрузить manifest.json: {err}")

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()

    def _download_mod(self, item: OptionalCatalogItem) -> None:
        if not self._instance_path:
            return
        worker = TaskWorker(download_optional_item, self._instance_path, item, pass_callbacks=True)
        self._workers.append(worker)
        worker.log_signal.connect(self.status_message.emit)

        def _done(stats):
            if worker in self._workers:
                self._workers.remove(worker)
            self.refresh()
            QMessageBox.information(
                self,
                "Мод скачан",
                f"«{item.title}» установлен!\nФайлов: {stats['files']}, зависимостей: {stats['deps']}.",
            )

        def _err(err: str):
            if worker in self._workers:
                self._workers.remove(worker)
            QMessageBox.warning(self, "Ошибка скачивания", err)

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()

    def _remove_mod(self, entry: ModEntry) -> None:
        if not self._instance_path:
            return
        ans = QMessageBox.question(
            self,
            "Удалить опциональный мод?",
            f"Удалить «{entry.spec.title}» и его неиспользуемые зависимости?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        try:
            stats = remove_optional_item(self._instance_path, entry.spec.pattern, log_cb=self.status_message.emit)
            self.refresh()
            QMessageBox.information(
                self,
                "Удалено",
                f"«{entry.spec.title}» удалён (файлов: {stats['files']}, зависимостей: {stats['deps']}).",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка удаления", str(exc))

    def _sync_active_preset_from_entries(self) -> None:
        if not self._entries:
            self._active_preset_key = None
        else:
            self._active_preset_key = detect_matching_mod_preset(self._entries)
        self._refresh_preset_highlight()

    def _refresh_preset_highlight(self) -> None:
        for key, (card, lbl_t, btn) in self._preset_widgets.items():
            active = key == self._active_preset_key
            lbl_t.setStyleSheet(
                f"font-weight: 700; font-size: 13px; color: {PALETTE['accent'] if active else PALETTE['text']};"
            )
            card.setStyleSheet(
                f"QFrame#presetCard {{ border: 1px solid {PALETTE['accent'] if active else PALETTE['border']}; }}"
            )
            btn.setObjectName("primaryBtn" if active else "")
            btn.setText("✓ Выбран" if active else "Применить")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if hasattr(self, "active_preset_badge"):
            if self._active_preset_key and self._active_preset_key in MOD_PRESETS:
                label = MOD_PRESETS[self._active_preset_key][0]
                color = PALETTE["accent"]
            elif self._entries:
                label = "Пользовательский пресет"
                color = "#67b7ff"
            else:
                label = "—"
                color = "#6b768e"
            self.active_preset_badge.setText(f"Текущий: {label}")
            self.active_preset_badge.setStyleSheet(
                f"color: {color}; border: 1px solid {color}; "
                f"border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 700;"
            )

    def _apply_preset(self, preset_key: str) -> None:
        if not self._instance_path or not self._instance_path.exists():
            QMessageBox.warning(self, "Инстанс не выбран", "Сначала выберите инстанс на вкладке «Главная».")
            return
        try:
            mc_dir = get_mc_dir(self._instance_path)
            stats = apply_mod_preset(mc_dir, preset_key)
            sync_hmi_mowzie_fix(mc_dir)
            self._active_preset_key = preset_key
            self._refresh_preset_highlight()
            title, _, disabled_patterns = MOD_PRESETS[preset_key]
            disabled_low = {p.lower() for p in disabled_patterns}
            self.refresh()

            # Find mods that this preset wants ENABLED but are not installed locally
            missing_for_preset = [
                e for e in self._entries
                if not e.installed and e.spec.pattern.lower() not in disabled_low
            ]
            if not missing_for_preset:
                msg = (
                    f"Пресет «{title}» применён!\n"
                    f"Включено: {stats['enabled']}, выключено: {stats['disabled']}, изменено файлов: {stats['changed']}."
                )
                self.status_message.emit(msg.replace("\n", " "))
                QMessageBox.information(self, "Пресет применён", msg)
                return

            names_preview = "\n".join(f"• {e.spec.title}" for e in missing_for_preset[:12])
            if len(missing_for_preset) > 12:
                names_preview += f"\n• …и ещё {len(missing_for_preset) - 12}"

            msg = (
                f"Пресет «{title}» применён к установленным модам "
                f"(включено: {stats['enabled']}, выключено: {stats['disabled']}, изменено: {stats['changed']}).\n\n"
                f"Не хватает {len(missing_for_preset)} мод(ов) для полного пресета:\n{names_preview}\n\n"
                f"Докачать недостающие моды прямо сейчас?"
            )
            self.status_message.emit(f"Пресет «{title}»: не хватает {len(missing_for_preset)} мод(ов).")
            ans = QMessageBox.question(
                self,
                f"Докачать моды для «{title}»?",
                msg,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ans == QMessageBox.Yes:
                self._download_missing_for_preset(missing_for_preset, title)
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка", str(exc))

    def _download_missing_for_preset(self, missing_entries: list[ModEntry], preset_title: str) -> None:
        if not self._instance_path:
            return
        inst = self._instance_path

        def _task(log_cb=None, progress_cb=None):
            if not self._catalog_mods:
                if log_cb:
                    log_cb("Загружаю каталог из manifest.json…")
                manifest = fetch_manifest(DEFAULT_GITHUB_REPO)
                if manifest is None:
                    raise RuntimeError("manifest.json не найден в репозитории.")
                items = parse_optional_catalog({"optional_catalog": manifest.optional_catalog})
                self._catalog_mods = {it.key.lower(): it for it in items if it.kind == "mod"}

            downloaded = 0
            deps_total = 0
            skipped: list[str] = []
            total_items = max(1, len(missing_entries))
            for idx, e in enumerate(missing_entries, start=1):
                if progress_cb:
                    progress_cb(idx - 1, total_items)
                if log_cb:
                    log_cb(f"[{idx}/{total_items}] Скачиваю {e.spec.title}…")
                cat_item = self._catalog_mods.get(e.spec.pattern.lower())
                if cat_item is None:
                    skipped.append(e.spec.title)
                    continue
                res = download_optional_item(inst, cat_item, log_cb=log_cb)
                downloaded += res["files"]
                deps_total += res["deps"]
                if progress_cb:
                    progress_cb(idx, total_items)
            sync_hmi_mowzie_fix(get_mc_dir(inst))
            return downloaded, deps_total, skipped

        worker = TaskWorker(_task, pass_callbacks=True)
        self._workers.append(worker)
        self.bulk_progress.setRange(0, max(1, len(missing_entries)))
        self.bulk_progress.setValue(0)
        self.bulk_progress.setFormat("%v / %m (%p%)")
        self.bulk_progress.setVisible(True)
        worker.progress_signal.connect(lambda c, t: (self.bulk_progress.setMaximum(max(1, t)), self.bulk_progress.setValue(c)))
        worker.log_signal.connect(self.status_message.emit)

        def _done(result):
            if worker in self._workers:
                self._workers.remove(worker)
            self.bulk_progress.setVisible(False)
            downloaded, deps_total, skipped = result
            self.refresh()
            summary = f"Для «{preset_title}» скачано модов: {downloaded}, зависимостей: {deps_total}."
            if skipped:
                summary += f"\nНе найдены в каталоге ({len(skipped)}): " + ", ".join(skipped[:8])
            self.status_message.emit(summary.replace("\n", " "))
            QMessageBox.information(self, "Готово", summary)

        def _err(err: str):
            if worker in self._workers:
                self._workers.remove(worker)
            self.bulk_progress.setVisible(False)
            QMessageBox.warning(self, "Ошибка докачки", err)

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()
