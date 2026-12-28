"""Tab 1: Home / Modpack Updater & Launcher Installer."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.config import APP_VERSION, AppConfig
from core.manifest_updater import (
    ManifestInfo,
    apply_manifest_update,
    diff_manifest_against_instance,
    fetch_manifest,
)
from core.self_update import (
    ManagerReleaseInfo,
    download_and_apply_manager_update,
    fetch_latest_manager_release,
    is_newer_version,
)
from core.launcher import (
    DEFAULT_INSTANCE_NAME,
    InstanceInfo,
    LauncherInfo,
    detect_launchers,
    download_file,
    fetch_latest_launcher_asset,
    find_instances,
    resolve_target_folder,
)
from core.updater import (
    ReleaseInfo,
    download_and_install_pack,
    fetch_latest_release,
    install_pack_from_zip,
)
from ui.workers import TaskWorker


class HomeTab(QWidget):
    instance_changed = Signal(object)  # emits Path | None
    launcher_changed = Signal(object)  # emits Path | None
    status_message = Signal(str)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._launchers: list[LauncherInfo] = []
        self._instances: list[InstanceInfo] = []
        self._latest_release: ReleaseInfo | None = None
        self._latest_manifest: ManifestInfo | None = None
        self._auto_install_after_check = False
        self._workers: list[TaskWorker] = []

        self._build_ui()
        self.refresh_launchers()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # Card 1: Launcher & Instance Selector
        inst_card = QFrame()
        inst_card.setObjectName("card")
        ic = QVBoxLayout(inst_card)
        ic.setContentsMargins(14, 14, 14, 14)
        ic.setSpacing(10)

        t1 = QLabel("Лаунчер и инстанс")
        t1.setObjectName("sectionTitle")
        ic.addWidget(t1)

        row_l = QHBoxLayout()
        row_l.addWidget(QLabel("Лаунчер:"))
        self.launcher_combo = QComboBox()
        self.launcher_combo.currentIndexChanged.connect(self._on_launcher_selected)
        row_l.addWidget(self.launcher_combo, 1)

        btn_rescan = QPushButton("Обновить поиск")
        btn_rescan.clicked.connect(self.refresh_launchers)
        row_l.addWidget(btn_rescan)

        btn_pick_folder = QPushButton("Выбрать папку…")
        btn_pick_folder.clicked.connect(self._pick_instance_folder)
        row_l.addWidget(btn_pick_folder)
        ic.addLayout(row_l)

        row_i = QHBoxLayout()
        row_i.addWidget(QLabel("Инстанс:"))
        self.instance_combo = QComboBox()
        self.instance_combo.currentIndexChanged.connect(self._on_instance_selected)
        row_i.addWidget(self.instance_combo, 1)

        btn_open_dir = QPushButton("Открыть папку")
        btn_open_dir.clicked.connect(self._open_instance_dir)
        row_i.addWidget(btn_open_dir)
        ic.addLayout(row_i)

        self.instance_path_label = QLabel("Инстанс не выбран")
        self.instance_path_label.setObjectName("mutedLabel")
        ic.addWidget(self.instance_path_label)

        root.addWidget(inst_card)

        # Card 2: GitHub Releases Updater
        upd_card = QFrame()
        upd_card.setObjectName("card")
        uc = QVBoxLayout(upd_card)
        uc.setContentsMargins(14, 14, 14, 14)
        uc.setSpacing(10)

        t2 = QLabel("Обновление сборки через GitHub Releases")
        t2.setObjectName("sectionTitle")
        uc.addWidget(t2)

        row_repo = QHBoxLayout()
        row_repo.addWidget(QLabel("GitHub-репозиторий:"))
        self.repo_edit = QLineEdit(self.config.github_repo)
        self.repo_edit.setPlaceholderText("qewea11/echoes-of-the-realm")
        self.repo_edit.editingFinished.connect(self._save_repo_settings)
        row_repo.addWidget(self.repo_edit, 1)

        self.btn_check = QPushButton("Проверить обновления")
        self.btn_check.clicked.connect(self._check_updates)
        row_repo.addWidget(self.btn_check)
        uc.addLayout(row_repo)

        row_ver = QHBoxLayout()
        self.installed_ver_lbl = QLabel(
            f"Установленная версия: {self.config.installed_version or 'неизвестна'}"
        )
        self.latest_ver_lbl = QLabel("Последняя версия: не проверялась")
        self.latest_ver_lbl.setObjectName("mutedLabel")
        row_ver.addWidget(self.installed_ver_lbl)
        row_ver.addSpacing(18)
        row_ver.addWidget(self.latest_ver_lbl, 1)
        uc.addLayout(row_ver)

        self.keep_options_cb = QCheckBox(
            "Сохранять мой текущий options.txt при обновлении (миры saves/, скриншоты и карты Xaero/JourneyMap защищены всегда)"
        )
        self.keep_options_cb.setChecked(self.config.keep_options_txt)
        self.keep_options_cb.toggled.connect(self._save_repo_settings)
        uc.addWidget(self.keep_options_cb)

        row_actions = QHBoxLayout()
        self.btn_install_release = QPushButton("Скачать и установить")
        self.btn_install_release.setObjectName("primaryBtn")
        self.btn_install_release.clicked.connect(self._install_from_release)
        row_actions.addWidget(self.btn_install_release)

        self.btn_launch_game = QPushButton("▶ Запустить сборку")
        self.btn_launch_game.setObjectName("successBtn")
        self.btn_launch_game.clicked.connect(self._launch_pack)
        row_actions.addWidget(self.btn_launch_game)

        self.btn_install_zip = QPushButton("Установить из .zip…")
        self.btn_install_zip.clicked.connect(self._install_from_local_zip)
        row_actions.addWidget(self.btn_install_zip)

        self.btn_install_url = QPushButton("По прямой ссылке…")
        self.btn_install_url.clicked.connect(self._install_from_direct_url)
        row_actions.addWidget(self.btn_install_url)
        row_actions.addStretch(1)
        uc.addLayout(row_actions)

        root.addWidget(upd_card)

        # Card 3: Launcher Installer Helper
        lnch_card = QFrame()
        lnch_card.setObjectName("card")
        lc = QHBoxLayout(lnch_card)
        lc.setContentsMargins(14, 12, 14, 12)
        lc.setSpacing(10)

        lbl_lnch = QLabel("Нет лаунчера? Скачать последнюю версию:")
        lbl_lnch.setObjectName("sectionTitle")
        lc.addWidget(lbl_lnch)
        lc.addStretch(1)

        self.btn_get_freesm = QPushButton("Установить Freesm Launcher")
        self.btn_get_freesm.clicked.connect(lambda: self._download_launcher("freesm"))
        lc.addWidget(self.btn_get_freesm)

        self.btn_get_prism = QPushButton("Установить Prism Launcher")
        self.btn_get_prism.clicked.connect(lambda: self._download_launcher("prism"))
        lc.addWidget(self.btn_get_prism)

        root.addWidget(lnch_card)

        # Progress & Live Log
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("%p%")
        root.addWidget(self.progress_bar)

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setPlaceholderText("Здесь будут отображаться журнал обновлений и список изменений релиза…")
        self.log_box.setMinimumHeight(130)
        root.addWidget(self.log_box, 1)

    def _log(self, message: str) -> None:
        self.log_box.appendPlainText(message)
        self.status_message.emit(message)

    def _set_busy(self, busy: bool) -> None:
        for btn in (
            self.btn_check,
            self.btn_install_release,
            self.btn_install_zip,
            self.btn_install_url,
            self.btn_get_freesm,
            self.btn_get_prism,
        ):
            btn.setEnabled(not busy)

    def _run_worker(self, worker: TaskWorker, on_done, on_error=None) -> None:
        self._workers.append(worker)
        worker.log_signal.connect(self._log)
        worker.progress_signal.connect(self._on_progress)

        def _cleanup_done(result):
            self._set_busy(False)
            if worker in self._workers:
                self._workers.remove(worker)
            on_done(result)

        def _cleanup_err(err: str):
            self._set_busy(False)
            if worker in self._workers:
                self._workers.remove(worker)
            self._log(f"Ошибка: {err}")
            if on_error:
                on_error(err)
            else:
                QMessageBox.warning(self, "Echoes Manager", err)

        worker.done_signal.connect(_cleanup_done)
        worker.error_signal.connect(_cleanup_err)
        self._set_busy(True)
        worker.start()

    def _on_progress(self, cur: int, total: int) -> None:
        if total > 0:
            pct = int(min(100, (cur * 100) / total))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(pct)
        else:
            self.progress_bar.setRange(0, 0)

    def _save_repo_settings(self) -> None:
        self.config.github_repo = self.repo_edit.text().strip()
        self.config.keep_options_txt = self.keep_options_cb.isChecked()
        self.config.save()

    def current_instance_path(self) -> Path | None:
        data = self.instance_combo.currentData()
        if isinstance(data, Path):
            return data
        return None

    def current_launcher_root(self) -> Path | None:
        data = self.launcher_combo.currentData()
        if isinstance(data, Path):
            return data
        return None

    def refresh_launchers(self) -> None:
        extra = [Path(self.config.launcher_root)] if self.config.launcher_root else None
        self._launchers = detect_launchers(extra_roots=extra)
        self.launcher_combo.blockSignals(True)
        self.launcher_combo.clear()

        if not self._launchers:
            self.launcher_combo.addItem("Лаунчер не найден автоматически", None)
        else:
            for ln in self._launchers:
                self.launcher_combo.addItem(f"{ln.name} ({ln.root})", ln.root)

        self.launcher_combo.blockSignals(False)
        if self._launchers:
            saved_idx = 0
            if self.config.launcher_root:
                for i, ln in enumerate(self._launchers):
                    if str(ln.root) == self.config.launcher_root:
                        saved_idx = i
                        break
            self.launcher_combo.setCurrentIndex(saved_idx)
            self._on_launcher_selected(saved_idx)
        else:
            self._populate_manual_saved_instance()

    def _populate_manual_saved_instance(self) -> None:
        self.instance_combo.clear()
        if self.config.instance_path and Path(self.config.instance_path).exists():
            p = Path(self.config.instance_path)
            self.instance_combo.addItem(f"{p.name} (выбран вручную)", p)
            self.instance_path_label.setText(str(p))
            self.instance_changed.emit(p)
        else:
            self.instance_combo.addItem("Инстансы не найдены", None)
            self.instance_path_label.setText("Выберите папку инстанса вручную или установите Freesm/Prism Launcher.")
            self.instance_changed.emit(None)

    def _on_launcher_selected(self, idx: int) -> None:
        root = self.launcher_combo.itemData(idx)
        if not isinstance(root, Path):
            self.launcher_changed.emit(None)
            self._populate_manual_saved_instance()
            return

        self.config.launcher_root = str(root)
        self.config.save()
        self.launcher_changed.emit(root)

        launcher = next((ln for ln in self._launchers if ln.root == root), None)
        self._instances = find_instances(launcher) if launcher else []

        self.instance_combo.blockSignals(True)
        self.instance_combo.clear()
        has_recommended = any(inst.is_recommended for inst in self._instances)
        if launcher is not None and not has_recommended:
            # Never auto-select an unrelated personal instance — offer our pack folder first!
            default_path = launcher.instances_dir / DEFAULT_INSTANCE_NAME
            self.instance_combo.addItem(f"★ {DEFAULT_INSTANCE_NAME} (создастся при установке)", default_path)
        for inst in self._instances:
            star = "★ " if inst.is_recommended else ""
            self.instance_combo.addItem(f"{star}{inst.name}", inst.path)
        self.instance_combo.blockSignals(False)

        if self.instance_combo.count() > 0:
            pick = 0
            if self.config.instance_path and has_recommended:
                for i in range(self.instance_combo.count()):
                    d = self.instance_combo.itemData(i)
                    if isinstance(d, Path) and str(d) == self.config.instance_path:
                        pick = i
                        break
            self.instance_combo.setCurrentIndex(pick)
            self._on_instance_selected(pick)
        elif launcher is not None:
            default_path = launcher.instances_dir / DEFAULT_INSTANCE_NAME
            self.instance_combo.blockSignals(True)
            self.instance_combo.clear()
            self.instance_combo.addItem(f"★ {DEFAULT_INSTANCE_NAME} (создастся при установке)", default_path)
            self.instance_combo.setCurrentIndex(0)
            self.instance_combo.blockSignals(False)
            self._on_instance_selected(0)
        else:
            self._populate_manual_saved_instance()

    def _on_instance_selected(self, idx: int) -> None:
        path = self.instance_combo.itemData(idx)
        if isinstance(path, Path):
            self.config.instance_path = str(path)
            self.config.save()
            self.instance_path_label.setText(f"Путь: {path}")
            if path.exists():
                try:
                    from core.manifest_updater import cleanup_stale_part_files

                    cleanup_stale_part_files(path)
                except Exception:
                    pass
            self.instance_changed.emit(path)
        else:
            self.instance_path_label.setText("Инстанс не выбран")
            self.instance_changed.emit(None)

    def _pick_instance_folder(self) -> None:
        start = self.config.launcher_root or self.config.instance_path or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Выберите папку лаунчера (FreesmLauncher), instances или конкретного инстанса",
            start,
        )
        if not chosen:
            return
        launcher_root, target_inst = resolve_target_folder(Path(chosen), DEFAULT_INSTANCE_NAME)

        if launcher_root is not None:
            self.config.launcher_root = str(launcher_root)
            self.config.instance_path = str(target_inst)
            self.config.save()
            self.refresh_launchers()
            # Ensure target_inst is selectable even if it doesn't exist on disk yet
            found_idx = -1
            for i in range(self.instance_combo.count()):
                d = self.instance_combo.itemData(i)
                if isinstance(d, Path) and d == target_inst:
                    found_idx = i
                    break
            if found_idx >= 0:
                self.instance_combo.setCurrentIndex(found_idx)
                self._on_instance_selected(found_idx)
            else:
                self.instance_combo.blockSignals(True)
                self.instance_combo.insertItem(0, f"★ {target_inst.name} (новая сборка)", target_inst)
                self.instance_combo.setCurrentIndex(0)
                self.instance_combo.blockSignals(False)
                self._on_instance_selected(0)
            self._log(f"Лаунчер: {launcher_root} → папка сборки: {target_inst}")
            return

        self.instance_combo.blockSignals(True)
        self.instance_combo.insertItem(0, f"★ {target_inst.name} (вручную)", target_inst)
        self.instance_combo.setCurrentIndex(0)
        self.instance_combo.blockSignals(False)
        self._on_instance_selected(0)
        self._log(f"Выбран инстанс вручную: {target_inst}")

    def _launch_pack(self) -> None:
        inst = self.current_instance_path()
        launcher_root = self.current_launcher_root()
        if not launcher_root:
            QMessageBox.information(self, "Лаунчер не найден", "Сначала выберите папку лаунчера.")
            return
        exe_candidates = (
            [launcher_root / "FreesmLauncher.exe", launcher_root / "PrismLauncher.exe", launcher_root / "freesmlauncher.exe", launcher_root / "prismlauncher.exe"]
            if sys.platform == "win32"
            else [
                Path.home() / "q" / "cheto" / "FreesmLauncher-Linux-x86_64.AppImage",
                launcher_root / "FreesmLauncher",
                launcher_root / "PrismLauncher",
            ]
        )
        exe = next((p for p in exe_candidates if p.is_file()), None)
        if exe is None:
            import shutil as _shutil

            which_cmd = _shutil.which("freesmlauncher") or _shutil.which("prismlauncher")
            if which_cmd:
                exe = Path(which_cmd)
        if exe is None:
            if sys.platform == "win32":
                os.startfile(str(launcher_root))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(launcher_root)])
            QMessageBox.information(
                self,
                "Запуск лаунчера",
                f"Исполняемый файл лаунчера не найден рядом с {launcher_root} — папка открыта вручную.",
            )
            return
        cmd = [str(exe)]
        if inst is not None and inst.exists():
            cmd.extend(["--launch", inst.name])
        subprocess.Popen(cmd, start_new_session=sys.platform != "win32")
        self._log(f"Запуск: {' '.join(cmd)}")

    def _open_instance_dir(self) -> None:
        path = self.current_instance_path()
        if not path or not path.exists():
            QMessageBox.information(self, "Echoes Manager", "Сначала выберите существующий инстанс.")
            return
        if sys.platform == "win32":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)])

    def _check_updates(self, *, auto_install: bool = False) -> None:
        self._save_repo_settings()
        repo = self.config.github_repo
        if not repo or repo.startswith("OWNER/"):
            QMessageBox.information(
                self,
                "Укажите репозиторий",
                "Укажите реальный GitHub-репозиторий сборки в формате OWNER/REPO (например, qewea11/echoes-of-the-realm).",
            )
            return
        self._latest_manifest = None
        self._latest_release = None
        self._auto_install_after_check = auto_install
        self._log(f"Проверка обновлений в {repo}…")

        def _check_task():
            try:
                manifest = fetch_manifest(repo)
                if manifest is not None:
                    return ("manifest", manifest)
            except Exception:
                pass
            return ("release", fetch_latest_release(repo))

        worker = TaskWorker(_check_task)
        self._run_worker(worker, self._on_update_checked)

    def _on_update_checked(self, result: tuple[str, object]) -> None:
        kind, payload = result
        if kind == "manifest":
            manifest = payload  # type: ignore[assignment]
            assert isinstance(manifest, ManifestInfo)
            self._latest_manifest = manifest
            inst = self.current_instance_path()
            if inst is not None:
                plan = diff_manifest_against_instance(
                    manifest, inst, keep_options_txt=self.keep_options_cb.isChecked()
                )
                mb = plan.download_bytes / (1024 * 1024)
                self.latest_ver_lbl.setText(
                    f"Последняя версия: {manifest.version} (дельта: {mb:.1f} МБ, файлов: {len(plan.to_download)})"
                )
                self._log(
                    f"Найден manifest.json {manifest.version}: скачать {len(plan.to_download)} файлов ({mb:.1f} МБ), "
                    f"без изменений {plan.unchanged}, удалить устаревших {len(plan.to_remove)}."
                )
            else:
                self.latest_ver_lbl.setText(f"Последняя версия: {manifest.version} (manifest)")
                self._log(f"Найден manifest.json {manifest.version} ({len(manifest.files)} файлов).")
            if manifest.notes:
                self._log("--- Что нового ---")
                self._log(manifest.notes)
                self._log("------------------")
            if self._auto_install_after_check:
                self._auto_install_after_check = False
                self._install_from_release()
            else:
                self._check_manager_self_update()
            return

        rel = payload  # type: ignore[assignment]
        assert isinstance(rel, ReleaseInfo)
        self._on_release_checked(rel)
        if self._auto_install_after_check:
            self._auto_install_after_check = False
            self._install_from_release()

    def _on_release_checked(self, rel: ReleaseInfo) -> None:
        self._latest_release = rel
        size_mb = rel.size / (1024 * 1024) if rel.size else 0
        self.latest_ver_lbl.setText(f"Последняя версия: {rel.tag} ({size_mb:.1f} МБ)")
        self._log(f"Найден релиз {rel.tag}: {rel.asset_name} ({size_mb:.1f} МБ)")
        self._log("--- Описание изменений ---")
        self._log(rel.body)
        self._log("--------------------------")
        self._check_manager_self_update()

    def _check_manager_self_update(self) -> None:
        mgr_repo = (self.config.manager_repo or "").strip()
        if not mgr_repo:
            return
        worker = TaskWorker(fetch_latest_manager_release, mgr_repo)
        self._workers.append(worker)

        def _done(mrel: ManagerReleaseInfo | None):
            if worker in self._workers:
                self._workers.remove(worker)
            if mrel is None:
                return
            if not is_newer_version(APP_VERSION, mrel.tag):
                self._log(f"Echoes Manager актуален ({APP_VERSION}).")
                return
            size_mb = mrel.size / (1024 * 1024) if mrel.size else 0
            self._log(f"Доступно обновление Echoes Manager: {APP_VERSION} → {mrel.tag} ({size_mb:.1f} МБ).")
            ans = QMessageBox.question(
                self,
                "Обновление Echoes Manager",
                f"Доступна новая версия менеджера: {mrel.tag} (установлена {APP_VERSION}).\n"
                f"Файл: {mrel.asset_name} ({size_mb:.1f} МБ)\n\n"
                f"Скачать и обновить сейчас?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ans == QMessageBox.Yes:
                self._apply_manager_update(mrel)

        def _err(err: str):
            if worker in self._workers:
                self._workers.remove(worker)
            self._log(f"Проверка обновления менеджера пропущена: {err}")

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()

    def _apply_manager_update(self, mrel: ManagerReleaseInfo) -> None:
        self.progress_bar.setValue(0)
        worker = TaskWorker(download_and_apply_manager_update, mrel, pass_callbacks=True)

        def _done(result: tuple[str, Path]):
            mode, target = result
            self.progress_bar.setValue(100)
            if mode == "restart":
                QMessageBox.information(
                    self,
                    "Обновление готово",
                    f"Echoes Manager {mrel.tag} скачан. Приложение сейчас перезапустится.",
                )
                QApplication.quit()
            else:
                QMessageBox.information(
                    self,
                    "Обновление скачано",
                    f"Менеджер запущен из исходников, поэтому бинарник сохранён в:\n{target}",
                )

        self._run_worker(worker, _done)

    def _ensure_target_instance(self) -> Path | None:
        path = self.current_instance_path()
        if path is not None:
            return path
        launcher_root = self.current_launcher_root()
        if launcher_root is not None:
            default_path = launcher_root / "instances" / DEFAULT_INSTANCE_NAME
            self.instance_combo.blockSignals(True)
            self.instance_combo.clear()
            self.instance_combo.addItem(f"★ {DEFAULT_INSTANCE_NAME} (создастся при установке)", default_path)
            self.instance_combo.setCurrentIndex(0)
            self.instance_combo.blockSignals(False)
            self._on_instance_selected(0)
            return default_path
        QMessageBox.warning(self, "Инстанс не выбран", "Сначала выберите папку лаунчера или инстанса вверху вкладки.")
        return None

    def _install_from_release(self) -> None:
        inst = self._ensure_target_instance()
        if not inst:
            return
        if self._latest_manifest is not None:
            manifest = self._latest_manifest
            self._save_repo_settings()
            self.progress_bar.setValue(0)
            # Detect monitor Hz on the main GUI thread so Qt primaryScreen() works reliably
            from core.graphics_presets import detect_monitor_refresh_hz

            detected_hz = detect_monitor_refresh_hz()
            worker = TaskWorker(
                apply_manifest_update,
                manifest,
                inst,
                keep_options_txt=self.keep_options_cb.isChecked(),
                monitor_hz_override=detected_hz if detected_hz > 0 else None,
                pass_callbacks=True,
            )

            def _done_manifest(stats: dict[str, int]):
                self.progress_bar.setValue(100)
                self.config.installed_version = manifest.version
                self.config.save()
                self.installed_ver_lbl.setText(f"Установленная версия: {manifest.version}")
                self.instance_changed.emit(inst)
                QMessageBox.information(
                    self,
                    "Готово",
                    f"Сборка {manifest.version} обновлена!\n"
                    f"Скачано: {stats['downloaded']}, без изменений: {stats['unchanged']}, удалено: {stats['removed']}.\n"
                    f"Миры saves/ не затронуты.",
                )

            self._run_worker(worker, _done_manifest)
            return

        if not self._latest_release:
            self._check_updates(auto_install=True)
            return
        rel = self._latest_release
        self._save_repo_settings()
        self.progress_bar.setValue(0)
        worker = TaskWorker(
            download_and_install_pack,
            rel.download_url,
            inst,
            keep_options_txt=self.keep_options_cb.isChecked(),
            pass_callbacks=True,
        )

        def _done(_stats):
            self.progress_bar.setValue(100)
            self.config.installed_version = rel.tag
            self.config.save()
            self.installed_ver_lbl.setText(f"Установленная версия: {rel.tag}")
            self.instance_changed.emit(inst)
            QMessageBox.information(self, "Готово", f"Сборка {rel.tag} успешно установлена!\nМиры saves/ не затронуты.")

        self._run_worker(worker, _done)

    def _install_from_local_zip(self) -> None:
        inst = self._ensure_target_instance()
        if not inst:
            return
        zip_file, _ = QFileDialog.getOpenFileName(
            self, "Выберите архив сборки (.zip)", str(Path.home()), "ZIP-архивы (*.zip)"
        )
        if not zip_file:
            return
        self._save_repo_settings()
        self.progress_bar.setValue(0)
        worker = TaskWorker(
            install_pack_from_zip,
            Path(zip_file),
            inst,
            keep_options_txt=self.keep_options_cb.isChecked(),
            pass_callbacks=True,
        )

        def _done(stats):
            self.progress_bar.setValue(100)
            self.instance_changed.emit(inst)
            QMessageBox.information(
                self,
                "Готово",
                f"Архив установлен! Извлечено файлов: {stats['extracted']}.\n"
                f"Защищено папок (saves/screenshots/xaero/journeymap): {stats['skipped_protected']}.",
            )

        self._run_worker(worker, _done)

    def _install_from_direct_url(self) -> None:
        inst = self._ensure_target_instance()
        if not inst:
            return
        from PySide6.QtWidgets import QInputDialog

        url, ok = QInputDialog.getText(
            self,
            "Прямая ссылка на .zip",
            "Вставьте прямую URL-ссылку на архив сборки:",
            text=self.config.direct_zip_url,
        )
        if not ok or not url.strip():
            return
        self.config.direct_zip_url = url.strip()
        self.config.save()
        self.progress_bar.setValue(0)
        worker = TaskWorker(
            download_and_install_pack,
            url.strip(),
            inst,
            keep_options_txt=self.keep_options_cb.isChecked(),
            pass_callbacks=True,
        )

        def _done(stats):
            self.progress_bar.setValue(100)
            self.instance_changed.emit(inst)
            QMessageBox.information(
                self,
                "Готово",
                f"Сборка скачана и установлена! Файлов: {stats['extracted']}.",
            )

        self._run_worker(worker, _done)

    def _download_launcher(self, which: str) -> None:
        dest_dir = Path.home() / "Downloads"
        dest_dir.mkdir(parents=True, exist_ok=True)
        label = "Prism Launcher" if which == "prism" else "Freesm Launcher"
        self._log(f"Ищу последний релиз {label} на GitHub…")

        def _task(log_cb=None, progress_cb=None):
            asset = fetch_latest_launcher_asset(which)
            if log_cb:
                log_cb(f"Скачиваю {asset.filename} ({asset.version})…")
            target = dest_dir / asset.filename
            download_file(asset.download_url, target, progress_cb=progress_cb)
            return target

        worker = TaskWorker(_task, pass_callbacks=True)

        def _done(target: Path):
            self.progress_bar.setValue(100)
            self._log(f"{label} сохранён: {target}")
            QMessageBox.information(
                self,
                f"{label} загружен",
                f"Файл сохранён в:\n{target}\n\nЗапустите его для установки или первого старта лаунчера.",
            )

        self._run_worker(worker, _done)
