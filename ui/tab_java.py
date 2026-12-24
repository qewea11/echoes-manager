"""Tab 4: RAM slider, Java detection/downloader, and JVM flags manager."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.config import AppConfig
from core.java_manager import (
    JVM_PRESETS,
    JavaInstallation,
    apply_java_to_instance,
    auto_tune_jvm,
    detect_java_installations,
    download_and_install_java,
    get_jvm_preset,
)
from core.launcher import get_system_ram_mb, read_instance_cfg, recommend_ram_mb
from ui.theme import PALETTE
from ui.workers import TaskWorker


class JavaTab(QWidget):
    status_message = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._instance_path: Path | None = None
        self._launcher_root: Path | None = None
        self._java_list: list[JavaInstallation] = []
        self._workers: list[TaskWorker] = []

        self._total_ram_mb = get_system_ram_mb()
        self._recommended_ram_mb = recommend_ram_mb(self._total_ram_mb)

        self._build_ui()
        self.refresh_java()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Card 1: RAM Slider
        ram_card = QFrame()
        ram_card.setObjectName("card")
        rc = QVBoxLayout(ram_card)
        rc.setContentsMargins(14, 14, 14, 14)
        rc.setSpacing(8)

        t_ram = QLabel("Выделение оперативной памяти (ОЗУ)")
        t_ram.setObjectName("sectionTitle")
        rc.addWidget(t_ram)

        total_gb = self._total_ram_mb / 1024.0
        rec_gb = self._recommended_ram_mb / 1024.0
        info_lbl = QLabel(
            f"Всего в системе: {total_gb:.1f} ГБ · Безопасная рекомендация для сборки: {rec_gb:.0f} ГБ"
        )
        info_lbl.setObjectName("mutedLabel")
        rc.addWidget(info_lbl)

        slider_row = QHBoxLayout()
        max_slider_mb = max(8192, min(32768, (self._total_ram_mb - 2048) // 512 * 512))
        self.ram_slider = QSlider(Qt.Horizontal)
        self.ram_slider.setMinimum(3072)
        self.ram_slider.setMaximum(max_slider_mb)
        self.ram_slider.setSingleStep(512)
        self.ram_slider.setPageStep(1024)
        initial_ram = max(3072, min(max_slider_mb, self.config.ram_mb or self._recommended_ram_mb))
        self.ram_slider.setValue(initial_ram)
        self.ram_slider.valueChanged.connect(self._on_ram_changed)
        slider_row.addWidget(self.ram_slider, 1)

        self.ram_value_lbl = QLabel()
        self.ram_value_lbl.setMinimumWidth(110)
        self.ram_value_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.ram_value_lbl.setStyleSheet(f"font-weight: 700; font-size: 15px; color: {PALETTE['accent']};")
        slider_row.addWidget(self.ram_value_lbl)

        btn_rec = QPushButton("Рекомендуемое")
        btn_rec.clicked.connect(lambda: self.ram_slider.setValue(self._recommended_ram_mb))
        slider_row.addWidget(btn_rec)

        rc.addLayout(slider_row)
        self._on_ram_changed(initial_ram)
        root.addWidget(ram_card)

        # Card 2: Java Selector & Downloader
        java_card = QFrame()
        java_card.setObjectName("card")
        jc = QVBoxLayout(java_card)
        jc.setContentsMargins(14, 14, 14, 14)
        jc.setSpacing(10)

        t_java = QLabel("Выбор и установка Java")
        t_java.setObjectName("sectionTitle")
        jc.addWidget(t_java)

        row_j = QHBoxLayout()
        self.java_combo = QComboBox()
        row_j.addWidget(self.java_combo, 1)
        btn_rescan = QPushButton("Обновить")
        btn_rescan.clicked.connect(self.refresh_java)
        row_j.addWidget(btn_rescan)
        btn_browse = QPushButton("Обзор…")
        btn_browse.clicked.connect(self._browse_java)
        row_j.addWidget(btn_browse)
        jc.addLayout(row_j)

        dl_row = QHBoxLayout()
        dl_row.addWidget(QLabel("Установить в лаунчер:"))
        self.vendor_combo = QComboBox()
        self.vendor_combo.addItem("Oracle GraalVM", "graalvm")
        self.vendor_combo.addItem("Eclipse Temurin", "temurin")
        self.vendor_combo.addItem("OpenJDK (Adoptium)", "openjdk")
        dl_row.addWidget(self.vendor_combo)

        self.ver_combo = QComboBox()
        self.ver_combo.addItem("Java 25 LTS", 25)
        self.ver_combo.addItem("Java 21 LTS", 21)
        dl_row.addWidget(self.ver_combo)

        self.btn_dl_java = QPushButton("Скачать и установить Java")
        self.btn_dl_java.clicked.connect(self._download_java)
        dl_row.addWidget(self.btn_dl_java)
        dl_row.addStretch(1)
        jc.addLayout(dl_row)

        self.dl_progress = QProgressBar()
        self.dl_progress.setRange(0, 100)
        self.dl_progress.setValue(0)
        jc.addWidget(self.dl_progress)

        root.addWidget(java_card)

        # Card 3: JVM Flags Preset
        jvm_card = QFrame()
        jvm_card.setObjectName("card")
        vc = QVBoxLayout(jvm_card)
        vc.setContentsMargins(14, 14, 14, 14)
        vc.setSpacing(8)

        t_jvm = QLabel("Аргументы JVM (оптимизация GC)")
        t_jvm.setObjectName("sectionTitle")
        vc.addWidget(t_jvm)

        self.jvm_combo = QComboBox()
        for preset in JVM_PRESETS:
            self.jvm_combo.addItem(preset.title, preset.key)
        self.jvm_combo.currentIndexChanged.connect(self._on_jvm_preset_changed)
        vc.addWidget(self.jvm_combo)

        self.jvm_desc_lbl = QLabel()
        self.jvm_desc_lbl.setObjectName("mutedLabel")
        self.jvm_desc_lbl.setWordWrap(True)
        vc.addWidget(self.jvm_desc_lbl)

        self.jvm_args_edit = QPlainTextEdit()
        self.jvm_args_edit.setMinimumHeight(88)
        vc.addWidget(self.jvm_args_edit)

        preset_idx = 0
        for i, p in enumerate(JVM_PRESETS):
            if p.key == self.config.selected_jvm_preset:
                preset_idx = i
                break
        self.jvm_combo.setCurrentIndex(preset_idx)
        self._on_jvm_preset_changed(preset_idx)

        root.addWidget(jvm_card, 1)

        # Auto-tune explanation banner (shown after clicking 🎯 Подобрать под мой ПК)
        self.autotune_card = QFrame()
        self.autotune_card.setObjectName("presetCard")
        al = QVBoxLayout(self.autotune_card)
        al.setContentsMargins(12, 10, 12, 10)
        al.setSpacing(4)
        at_title = QLabel("Результат автоподбора под ваш ПК")
        at_title.setStyleSheet(f"font-weight: 700; color: {PALETTE['success']}; font-size: 12px;")
        self.autotune_lbl = QLabel("")
        self.autotune_lbl.setObjectName("mutedLabel")
        self.autotune_lbl.setWordWrap(True)
        al.addWidget(at_title)
        al.addWidget(self.autotune_lbl)
        self.autotune_card.setVisible(False)
        root.addWidget(self.autotune_card)

        # Apply button row
        btn_row = QHBoxLayout()
        self.btn_autotune = QPushButton("🎯 Подобрать под мой ПК")
        self.btn_autotune.setObjectName("successBtn")
        self.btn_autotune.setMinimumHeight(40)
        self.btn_autotune.setMinimumWidth(220)
        self.btn_autotune.clicked.connect(self._auto_tune_pc)
        btn_row.addWidget(self.btn_autotune)
        btn_row.addStretch(1)
        self.btn_apply = QPushButton("Применить к инстансу")
        self.btn_apply.setObjectName("primaryBtn")
        self.btn_apply.setMinimumHeight(40)
        self.btn_apply.setMinimumWidth(220)
        self.btn_apply.clicked.connect(self._apply_to_instance)
        btn_row.addWidget(self.btn_apply)
        root.addLayout(btn_row)

    def _on_ram_changed(self, value_mb: int) -> None:
        snapped = round(value_mb / 512) * 512
        self.ram_value_lbl.setText(f"{snapped / 1024:.1f} ГБ ({snapped} МБ)")

    def _on_jvm_preset_changed(self, idx: int) -> None:
        key = str(self.jvm_combo.itemData(idx) or "java25_g1")
        preset = get_jvm_preset(key)
        self.jvm_desc_lbl.setText(preset.subtitle)
        self.jvm_args_edit.setPlainText(preset.args)

    def set_launcher_root(self, root: Path | None) -> None:
        self._launcher_root = root
        self.refresh_java()

    def set_instance(self, instance_path: Path | None) -> None:
        self._instance_path = instance_path
        if not instance_path or not instance_path.exists():
            return
        cfg = read_instance_cfg(instance_path / "instance.cfg")
        if "MaxMemAlloc" in cfg:
            try:
                val = int(cfg["MaxMemAlloc"])
                if self.ram_slider.minimum() <= val <= self.ram_slider.maximum():
                    self.ram_slider.setValue(val)
            except ValueError:
                pass
        if "JavaPath" in cfg and cfg["JavaPath"]:
            jp = cfg["JavaPath"]
            found_idx = -1
            for i in range(self.java_combo.count()):
                if str(self.java_combo.itemData(i)) == jp:
                    found_idx = i
                    break
            if found_idx >= 0:
                self.java_combo.setCurrentIndex(found_idx)
            else:
                self.java_combo.insertItem(0, f"Из instance.cfg [{jp}]", jp)
                self.java_combo.setCurrentIndex(0)

    def refresh_java(self) -> None:
        self._java_list = detect_java_installations(self._launcher_root)
        self.java_combo.clear()
        if not self._java_list:
            self.java_combo.addItem("Java не найдена (нажмите «Скачать и установить Java»)", "")
            return
        for info in self._java_list:
            self.java_combo.addItem(info.label, str(info.path))

        if self.config.selected_java_path:
            for i in range(self.java_combo.count()):
                if str(self.java_combo.itemData(i)) == self.config.selected_java_path:
                    self.java_combo.setCurrentIndex(i)
                    break

    def _browse_java(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Выберите исполняемый файл Java (java / java.exe)", str(Path.home())
        )
        if not file_path:
            return
        self.java_combo.insertItem(0, f"Выбрано вручную [{file_path}]", file_path)
        self.java_combo.setCurrentIndex(0)

    def _download_java(self) -> None:
        if not self._launcher_root:
            QMessageBox.warning(
                self,
                "Лаунчер не выбран",
                "Сначала выберите или укажите папку лаунчера (Freesm / Prism) на вкладке «Главная».",
            )
            return
        vendor = str(self.vendor_combo.currentData())
        ver = int(self.ver_combo.currentData())
        self.btn_dl_java.setEnabled(False)
        self.dl_progress.setValue(0)
        self.status_message.emit(f"Скачивание {vendor} {ver}…")

        worker = TaskWorker(
            download_and_install_java,
            vendor,
            ver,
            self._launcher_root,
            pass_callbacks=True,
        )
        self._workers.append(worker)
        worker.log_signal.connect(self.status_message.emit)
        worker.progress_signal.connect(
            lambda cur, tot: self.dl_progress.setValue(int(min(100, (cur * 100) / tot))) if tot > 0 else self.dl_progress.setRange(0, 0)
        )

        def _done(java_bin: Path):
            self.btn_dl_java.setEnabled(True)
            self.dl_progress.setRange(0, 100)
            self.dl_progress.setValue(100)
            self._workers.remove(worker)
            self.refresh_java()
            for i in range(self.java_combo.count()):
                if str(self.java_combo.itemData(i)) == str(java_bin):
                    self.java_combo.setCurrentIndex(i)
                    break
            QMessageBox.information(self, "Java установлена", f"JDK успешно установлен:\n{java_bin}")

        def _err(err: str):
            self.btn_dl_java.setEnabled(True)
            self.dl_progress.setRange(0, 100)
            self._workers.remove(worker)
            QMessageBox.warning(self, "Ошибка загрузки Java", err)

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()

    def _selected_java_major(self) -> int:
        selected_path = str(self.java_combo.currentData() or "")
        for info in self._java_list:
            if str(info.path) == selected_path and info.major > 0:
                return info.major
        if "25" in selected_path:
            return 25
        if "21" in selected_path:
            return 21
        return 25

    def _auto_tune_pc(self) -> None:
        major = self._selected_java_major()
        result = auto_tune_jvm(total_ram_mb=self._total_ram_mb, java_major=major)

        clamped_ram = max(self.ram_slider.minimum(), min(self.ram_slider.maximum(), result.ram_mb))
        self.ram_slider.setValue(clamped_ram)

        for i in range(self.jvm_combo.count()):
            if str(self.jvm_combo.itemData(i)) == result.jvm_preset_key:
                self.jvm_combo.blockSignals(True)
                self.jvm_combo.setCurrentIndex(i)
                self.jvm_combo.blockSignals(False)
                self.jvm_desc_lbl.setText(get_jvm_preset(result.jvm_preset_key).subtitle)
                break

        self.jvm_args_edit.setPlainText(result.jvm_args)
        self.autotune_lbl.setText(result.explanation)
        self.autotune_card.setVisible(True)
        self.status_message.emit(
            f"Автоподбор: {clamped_ram} МБ ОЗУ, G1HeapRegionSize={result.region_size}, Java {major}."
        )

    def _apply_to_instance(self) -> None:
        if not self._instance_path or not self._instance_path.exists():
            QMessageBox.warning(self, "Инстанс не выбран", "Сначала выберите инстанс на вкладке «Главная».")
            return
        ram_mb = round(self.ram_slider.value() / 512) * 512
        java_path = str(self.java_combo.currentData() or "")
        preset_key = str(self.jvm_combo.currentData() or "java25_g1")
        custom_args = self.jvm_args_edit.toPlainText().strip()

        try:
            apply_java_to_instance(
                self._instance_path,
                ram_mb=ram_mb,
                java_path=java_path,
                jvm_preset_key=preset_key,
                custom_jvm_args=custom_args,
            )
            self.config.ram_mb = ram_mb
            self.config.selected_java_path = java_path
            self.config.selected_jvm_preset = preset_key
            self.config.save()

            msg = f"Применено к instance.cfg: {ram_mb} МБ ОЗУ, пресет {preset_key}."
            self.status_message.emit(msg)
            QMessageBox.information(
                self,
                "Настройки сохранены",
                f"Параметры Java и памяти успешно записаны в instance.cfg!\n\nОЗУ: {ram_mb} МБ\nJava: {java_path or 'без изменений'}",
            )
        except Exception as exc:
            QMessageBox.warning(self, "Ошибка сохранения", str(exc))
