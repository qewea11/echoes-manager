"""Tab 5: Co-op & Network (Ely.by, ZeroTier One, Troubleshooter, P2P Sync)."""

from __future__ import annotations

import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.config import AppConfig
from core.coop_manager import (
    LINUX_LIST_NETWORKS_CMD,
    LINUX_UFW_FIX_CMD,
    WINDOWS_FIREWALL_FIX_CMD,
    ZEROTIER_DOWNLOAD_PAGE,
    ZEROTIER_LINUX_INSTALL_CMD,
    ZeroTierStatus,
    detect_local_lan_ip,
    detect_zerotier_status,
    download_and_launch_zerotier_windows,
    join_zerotier_network,
    ping_host,
    run_linux_ufw_fix,
    set_zerotier_service_running,
)
from core.launcher import get_mc_dir
from core.sync_server import (
    DEFAULT_SYNC_PORT,
    ManifestDiff,
    SyncServer,
    build_local_manifest,
    diff_manifests,
    fetch_peer_manifest,
    format_connection_code,
    sync_manager_prefs_from_peer,
    sync_mod_states_from_peer,
)
from ui.theme import PALETTE
from ui.workers import TaskWorker


class CoopTab(QWidget):
    status_message = Signal(str)
    mods_synced = Signal()

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._instance_path: Path | None = None
        self._zt_status: ZeroTierStatus | None = None
        self._sync_server: SyncServer | None = None
        self._last_diff: ManifestDiff | None = None
        self._workers: list[TaskWorker] = []

        self._build_ui()
        self.refresh_zerotier()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # 1. Ely.by Guide Card
        ely_card = QFrame()
        ely_card.setObjectName("card")
        el = QVBoxLayout(ely_card)
        el.setContentsMargins(14, 12, 14, 12)
        el.setSpacing(6)

        t_ely = QLabel("Ely.by — единые аккаунты и скины для коопа")
        t_ely.setObjectName("sectionTitle")
        el.addWidget(t_ely)

        ely_steps = QLabel(
            "1) Зарегистрируйтесь на <b>ely.by</b> и загрузите свой скин в личном кабинете.<br>"
            "2) В Freesm / Prism Launcher откройте: <b>Аккаунты → Управление → Добавить Ely.by</b> и войдите.<br>"
            "3) Оба игрока видят скины друг друга в игре без лицензии Microsoft."
        )
        ely_steps.setObjectName("mutedLabel")
        ely_steps.setWordWrap(True)
        el.addWidget(ely_steps)

        ely_row = QHBoxLayout()
        btn_ely = QPushButton("Открыть ely.by")
        btn_ely.clicked.connect(lambda: webbrowser.open("https://ely.by/"))
        ely_row.addWidget(btn_ely)
        ely_row.addStretch(1)
        el.addLayout(ely_row)
        root.addWidget(ely_card)

        # 2. ZeroTier One Card
        zt_card = QFrame()
        zt_card.setObjectName("card")
        zl = QVBoxLayout(zt_card)
        zl.setContentsMargins(14, 12, 14, 12)
        zl.setSpacing(8)

        t_zt = QLabel("ZeroTier One — виртуальная локальная сеть (кооп без проброса портов)")
        t_zt.setObjectName("sectionTitle")
        zl.addWidget(t_zt)

        self.zt_status_lbl = QLabel("Проверка ZeroTier One…")
        self.zt_status_lbl.setWordWrap(True)
        zl.addWidget(self.zt_status_lbl)

        self.zt_hint_lbl = QLabel("")
        self.zt_hint_lbl.setObjectName("mutedLabel")
        self.zt_hint_lbl.setWordWrap(True)
        self.zt_hint_lbl.setVisible(False)
        zl.addWidget(self.zt_hint_lbl)

        zt_btn_row = QHBoxLayout()
        self.btn_zt_toggle = QPushButton("Включить ZeroTier")
        self.btn_zt_toggle.setEnabled(False)
        self.btn_zt_toggle.clicked.connect(self._toggle_zerotier_service)
        zt_btn_row.addWidget(self.btn_zt_toggle)

        self.btn_zt_refresh = QPushButton("Обновить статус")
        self.btn_zt_refresh.clicked.connect(self.refresh_zerotier)
        zt_btn_row.addWidget(self.btn_zt_refresh)

        self.btn_zt_copy_ip = QPushButton("Копировать мой IP")
        self.btn_zt_copy_ip.clicked.connect(self._copy_my_ip)
        zt_btn_row.addWidget(self.btn_zt_copy_ip)

        self.btn_zt_install = QPushButton("Установить ZeroTier One")
        self.btn_zt_install.clicked.connect(self._install_zerotier)
        zt_btn_row.addWidget(self.btn_zt_install)

        btn_zt_dl = QPushButton("Сайт загрузки")
        btn_zt_dl.clicked.connect(lambda: webbrowser.open(ZEROTIER_DOWNLOAD_PAGE))
        zt_btn_row.addWidget(btn_zt_dl)
        zt_btn_row.addStretch(1)
        zl.addLayout(zt_btn_row)

        join_row = QHBoxLayout()
        join_row.addWidget(QLabel("Network ID:"))
        self.nwid_edit = QLineEdit()
        self.nwid_edit.setPlaceholderText("16 символов, например 8056c2e21c000001")
        join_row.addWidget(self.nwid_edit, 1)
        self.btn_zt_join = QPushButton("Подключиться")
        self.btn_zt_join.setObjectName("primaryBtn")
        self.btn_zt_join.clicked.connect(self._join_zerotier)
        join_row.addWidget(self.btn_zt_join)
        zl.addLayout(join_row)

        mc_guide = QLabel(
            "<b>Как зайти в Minecraft:</b> 1) Авторизуйте обоих игроков на <b>my.zerotier.com</b> (галочка Auth) → "
            "2) Хост: <b>Esc → Открыть для сети</b> (запомните порт) → "
            "3) Друг: <b>Сетевая игра → Прямое подключение → IP:PORT</b>."
        )
        mc_guide.setObjectName("mutedLabel")
        mc_guide.setWordWrap(True)
        zl.addWidget(mc_guide)
        root.addWidget(zt_card)

        # 3. Troubleshooter Card
        tr_card = QFrame()
        tr_card.setObjectName("card")
        tl = QVBoxLayout(tr_card)
        tl.setContentsMargins(14, 12, 14, 12)
        tl.setSpacing(8)

        t_tr = QLabel("Устранение проблем сети")
        t_tr.setObjectName("sectionTitle")
        tl.addWidget(t_tr)

        self.vpn_warn_lbl = QLabel("")
        self.vpn_warn_lbl.setWordWrap(True)
        self.vpn_warn_lbl.setStyleSheet(
            f"color: {PALETTE['warning']}; background-color: rgba(245, 176, 65, 0.10); "
            f"border: 1px solid {PALETTE['warning']}; border-radius: 6px; padding: 8px;"
        )
        self.vpn_warn_lbl.setVisible(False)
        tl.addWidget(self.vpn_warn_lbl)

        ping_row = QHBoxLayout()
        ping_row.addWidget(QLabel("Пинг IP друга:"))
        self.ping_edit = QLineEdit()
        self.ping_edit.setPlaceholderText("10.16.115.x")
        ping_row.addWidget(self.ping_edit, 1)
        self.btn_ping = QPushButton("Проверить пинг")
        self.btn_ping.clicked.connect(self._run_ping)
        ping_row.addWidget(self.btn_ping)
        tl.addLayout(ping_row)

        fix_row = QHBoxLayout()
        btn_win_fw = QPushButton("Копировать фикс Windows Firewall (PowerShell)")
        btn_win_fw.clicked.connect(
            lambda: self._copy_text(WINDOWS_FIREWALL_FIX_CMD, "PowerShell-команда для Windows Firewall скопирована!")
        )
        fix_row.addWidget(btn_win_fw)

        btn_ufw = QPushButton("Linux UFW: разрешить zt+")
        btn_ufw.clicked.connect(self._fix_linux_ufw)
        fix_row.addWidget(btn_ufw)

        btn_copy_list = QPushButton("Копировать listnetworks")
        btn_copy_list.clicked.connect(
            lambda: self._copy_text(LINUX_LIST_NETWORKS_CMD, "Команда скопирована: sudo zerotier-cli listnetworks")
        )
        fix_row.addWidget(btn_copy_list)
        fix_row.addStretch(1)
        tl.addLayout(fix_row)

        self.diag_log = QPlainTextEdit()
        self.diag_log.setReadOnly(True)
        self.diag_log.setMaximumHeight(95)
        self.diag_log.setPlaceholderText("Результаты пинга и диагностики сети…")
        tl.addWidget(self.diag_log)
        root.addWidget(tr_card)

        # 4. Direct P2P Echoes Manager Sync
        sync_row = QHBoxLayout()
        sync_row.setSpacing(10)

        # Left card: Host ("Мой код подключения")
        my_card = QFrame()
        my_card.setObjectName("presetCard")
        ml = QVBoxLayout(my_card)
        ml.setContentsMargins(12, 12, 12, 12)
        ml.setSpacing(8)

        t_my = QLabel("Мой код подключения (P2P)")
        t_my.setObjectName("sectionTitle")
        ml.addWidget(t_my)

        m_desc = QLabel(
            "Запускает локальный сервер манифеста без внешних сайтов. Передайте код другу для сравнения сборок."
        )
        m_desc.setObjectName("mutedLabel")
        m_desc.setWordWrap(True)
        ml.addWidget(m_desc)

        code_row = QHBoxLayout()
        self.my_code_edit = QLineEdit()
        self.my_code_edit.setReadOnly(True)
        self.my_code_edit.setPlaceholderText("Сервер остановлен")
        code_row.addWidget(self.my_code_edit, 1)
        btn_copy_code = QPushButton("Копировать")
        btn_copy_code.clicked.connect(
            lambda: self._copy_text(self.my_code_edit.text(), "Код подключения скопирован!")
            if self.my_code_edit.text().strip()
            else None
        )
        code_row.addWidget(btn_copy_code)
        ml.addLayout(code_row)

        self.btn_toggle_server = QPushButton("Запустить сервер синхронизации")
        self.btn_toggle_server.setObjectName("successBtn")
        self.btn_toggle_server.clicked.connect(self._toggle_sync_server)
        ml.addWidget(self.btn_toggle_server)
        sync_row.addWidget(my_card, 1)

        # Right card: Client ("Подключиться к другу")
        peer_card = QFrame()
        peer_card.setObjectName("presetCard")
        pl = QVBoxLayout(peer_card)
        pl.setContentsMargins(12, 12, 12, 12)
        pl.setSpacing(8)

        t_peer = QLabel("Подключиться к другу")
        t_peer.setObjectName("sectionTitle")
        pl.addWidget(t_peer)

        p_desc = QLabel("Вставьте код друга в формате IP:PORT:TOKEN, чтобы сравнить моды, шейдер и настройки.")
        p_desc.setObjectName("mutedLabel")
        p_desc.setWordWrap(True)
        pl.addWidget(p_desc)

        self.peer_code_edit = QLineEdit()
        self.peer_code_edit.setPlaceholderText("10.16.115.95:47831:A7K2M9")
        pl.addWidget(self.peer_code_edit)

        self.btn_compare = QPushButton("Сравнить с другом")
        self.btn_compare.setObjectName("primaryBtn")
        self.btn_compare.clicked.connect(self._compare_with_peer)
        pl.addWidget(self.btn_compare)
        sync_row.addWidget(peer_card, 1)

        root.addLayout(sync_row)

        # Diff & Sync Action Card
        diff_card = QFrame()
        diff_card.setObjectName("card")
        dl = QVBoxLayout(diff_card)
        dl.setContentsMargins(14, 12, 14, 12)
        dl.setSpacing(8)

        t_diff = QLabel("Результат сравнения и синхронизация")
        t_diff.setObjectName("sectionTitle")
        dl.addWidget(t_diff)

        self.diff_box = QPlainTextEdit()
        self.diff_box.setReadOnly(True)
        self.diff_box.setMinimumHeight(140)
        self.diff_box.setPlaceholderText("Нажмите «Сравнить с другом», чтобы увидеть отличия сборок…")
        dl.addWidget(self.diff_box)

        sync_actions = QHBoxLayout()
        self.btn_sync_mods = QPushButton("Синхронизировать вкл/выкл моды")
        self.btn_sync_mods.setEnabled(False)
        self.btn_sync_mods.clicked.connect(self._sync_mod_states)
        sync_actions.addWidget(self.btn_sync_mods)

        self.btn_sync_prefs = QPushButton("Синхронизировать настройки менеджера")
        self.btn_sync_prefs.setEnabled(False)
        self.btn_sync_prefs.clicked.connect(self._sync_manager_prefs)
        sync_actions.addWidget(self.btn_sync_prefs)
        sync_actions.addStretch(1)
        dl.addLayout(sync_actions)

        safe_note = QLabel(
            "Безопасность: синхронизация никогда не перезаписывает saves/, launcher_root, instance_path, ОЗУ или путь к Java."
        )
        safe_note.setObjectName("mutedLabel")
        safe_note.setWordWrap(True)
        dl.addWidget(safe_note)
        root.addWidget(diff_card)

        root.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)

    def set_instance(self, instance_path: Path | None) -> None:
        self._instance_path = instance_path

    def _copy_text(self, text: str, toast: str) -> None:
        QApplication.clipboard().setText(text)
        self.status_message.emit(toast)
        QMessageBox.information(self, "Скопировано", toast)

    def _run_worker(self, worker: TaskWorker, on_done, on_error=None) -> None:
        self._workers.append(worker)

        def _done(res):
            if worker in self._workers:
                self._workers.remove(worker)
            on_done(res)

        def _err(err: str):
            if worker in self._workers:
                self._workers.remove(worker)
            if on_error:
                on_error(err)
            else:
                QMessageBox.warning(self, "Кооп и Сеть", err)

        worker.done_signal.connect(_done)
        worker.error_signal.connect(_err)
        worker.start()

    def refresh_zerotier(self) -> None:
        self.btn_zt_refresh.setEnabled(False)
        worker = TaskWorker(detect_zerotier_status)

        def _done(st: ZeroTierStatus):
            self.btn_zt_refresh.setEnabled(True)
            self._zt_status = st
            color = PALETTE["success"] if st.primary_ip else (PALETTE["warning"] if st.installed else PALETTE["danger"])
            iface_txt = ", ".join(st.interfaces) if st.interfaces else "нет"
            ip_txt = ", ".join(st.ipv4_addresses) if st.ipv4_addresses else "не назначен"
            self.zt_status_lbl.setText(
                f"<b>ОС:</b> {st.os_name} · "
                f"<b>Статус:</b> <span style='color:{color};font-weight:700;'>{st.summary}</span><br>"
                f"<b>Служба:</b> {st.service_status} · <b>Интерфейс:</b> {iface_txt} · <b>IPv4:</b> {ip_txt}"
            )
            self.btn_zt_copy_ip.setEnabled(bool(st.primary_ip))
            self.btn_zt_toggle.setEnabled(st.installed)
            if not st.installed:
                self.btn_zt_toggle.setText("ZeroTier не установлен")
                self.btn_zt_toggle.setObjectName("")
            elif st.service_status == "active" or st.primary_ip:
                self.btn_zt_toggle.setText("Выключить ZeroTier")
                self.btn_zt_toggle.setObjectName("dangerBtn")
            else:
                self.btn_zt_toggle.setText("Включить ZeroTier")
                self.btn_zt_toggle.setObjectName("successBtn")
            self.btn_zt_toggle.style().unpolish(self.btn_zt_toggle)
            self.btn_zt_toggle.style().polish(self.btn_zt_toggle)

            if st.permission_denied and st.hint:
                self.zt_hint_lbl.setText(
                    f"Нет доступа к сокету zerotier-cli без sudo — это нормально для Linux. "
                    f"Для списка сетей в терминале используйте: <code>{st.hint}</code>"
                )
                self.zt_hint_lbl.setVisible(True)
            else:
                self.zt_hint_lbl.setVisible(False)

            if st.vpn_interfaces:
                vpns = ", ".join(st.vpn_interfaces)
                self.vpn_warn_lbl.setText(
                    f"⚠ Обнаружен активный VPN / туннель: <b>{vpns}</b>. "
                    f"VPN часто блокирует UDP-порт 9993 ZeroTier и мешает прямому подключению в Minecraft — "
                    f"попробуйте временно отключить VPN или добавить ZeroTier в исключения."
                )
                self.vpn_warn_lbl.setVisible(True)
            else:
                self.vpn_warn_lbl.setVisible(False)

            if self._sync_server and self._sync_server.is_running:
                self._update_my_code_display()

        self._run_worker(worker, _done, on_error=lambda e: (self.btn_zt_refresh.setEnabled(True), self.status_message.emit(e)))

    def _toggle_zerotier_service(self) -> None:
        if not self._zt_status or not self._zt_status.installed:
            return
        is_running = self._zt_status.service_status == "active" or bool(self._zt_status.primary_ip)
        target_enable = not is_running
        self.btn_zt_toggle.setEnabled(False)
        verb = "Запуск" if target_enable else "Остановка"
        self.status_message.emit(f"{verb} службы ZeroTier One…")
        worker = TaskWorker(lambda: set_zerotier_service_running(target_enable))

        def _done(res: tuple[bool, str]):
            ok, msg = res
            self.status_message.emit(msg.splitlines()[0])
            if not ok:
                QMessageBox.warning(self, "ZeroTier One", msg)
            self.refresh_zerotier()

        self._run_worker(
            worker,
            _done,
            on_error=lambda e: (self.btn_zt_toggle.setEnabled(True), QMessageBox.warning(self, "ZeroTier One", e)),
        )

    def _copy_my_ip(self) -> None:
        if self._zt_status and self._zt_status.primary_ip:
            self._copy_text(self._zt_status.primary_ip, f"ZeroTier IP скопирован: {self._zt_status.primary_ip}")
        else:
            QMessageBox.information(self, "IP не найден", "ZeroTier IP ещё не обнаружен. Проверьте статус подключения.")

    def _install_zerotier(self) -> None:
        if sys.platform == "win32":
            self.btn_zt_install.setEnabled(False)
            self.status_message.emit("Скачивание установщика ZeroTier One (.msi)…")
            worker = TaskWorker(download_and_launch_zerotier_windows)

            def _done(path: Path):
                self.btn_zt_install.setEnabled(True)
                QMessageBox.information(
                    self,
                    "Установщик запущен",
                    f"Файл сохранён и запущен:\n{path}\nПосле установки нажмите «Обновить статус».",
                )

            def _err(err: str):
                self.btn_zt_install.setEnabled(True)
                webbrowser.open(ZEROTIER_DOWNLOAD_PAGE)
                QMessageBox.warning(
                    self,
                    "Не удалось скачать .msi",
                    f"{err}\n\nОткрыта официальная страница загрузки ZeroTier One.",
                )

            self._run_worker(worker, _done, on_error=_err)
        else:
            self._copy_text(
                ZEROTIER_LINUX_INSTALL_CMD,
                "Команда установки ZeroTier One для Linux скопирована в буфер обмена!\n"
                "Вставьте её в терминал:\n" + ZEROTIER_LINUX_INSTALL_CMD,
            )

    def _join_zerotier(self) -> None:
        nwid = self.nwid_edit.text().strip()
        if not nwid:
            QMessageBox.information(self, "Network ID", "Введите 16-значный Network ID ZeroTier.")
            return
        self.btn_zt_join.setEnabled(False)
        worker = TaskWorker(join_zerotier_network, nwid)

        def _done(result: tuple[bool, str]):
            self.btn_zt_join.setEnabled(True)
            ok, msg = result
            self.diag_log.appendPlainText(msg)
            if ok:
                QMessageBox.information(self, "ZeroTier", f"{msg}\nТеперь подтвердите устройство на my.zerotier.com.")
                self.refresh_zerotier()
            else:
                QMessageBox.warning(self, "ZeroTier", msg)

        self._run_worker(worker, _done, on_error=lambda e: (self.btn_zt_join.setEnabled(True), QMessageBox.warning(self, "ZeroTier", e)))

    def _run_ping(self) -> None:
        target = self.ping_edit.text().strip()
        if not target:
            QMessageBox.information(self, "Пинг", "Введите IP-адрес друга (например, 10.16.115.42).")
            return
        self.btn_ping.setEnabled(False)
        self.diag_log.appendPlainText(f"> Пинг {target}…")
        worker = TaskWorker(ping_host, target, 3)

        def _done(result: tuple[bool, str]):
            self.btn_ping.setEnabled(True)
            ok, output = result
            self.diag_log.appendPlainText(output)
            self.status_message.emit(f"Пинг {target}: {'доступен' if ok else 'нет ответа'}.")

        self._run_worker(worker, _done, on_error=lambda e: (self.btn_ping.setEnabled(True), self.diag_log.appendPlainText(f"Ошибка: {e}")))

    def _fix_linux_ufw(self) -> None:
        if sys.platform == "win32":
            self._copy_text(WINDOWS_FIREWALL_FIX_CMD, "На Windows используйте эту PowerShell-команду для брандмауэра.")
            return
        worker = TaskWorker(run_linux_ufw_fix)

        def _done(result: tuple[bool, str]):
            ok, msg = result
            self.diag_log.appendPlainText(msg)
            if ok:
                QMessageBox.information(self, "UFW", msg)
            else:
                self._copy_text(LINUX_UFW_FIX_CMD, msg)

        self._run_worker(worker, _done)

    def _update_my_code_display(self) -> None:
        if not self._sync_server or not self._sync_server.is_running:
            self.my_code_edit.setText("")
            return
        ip = self._zt_status.primary_ip if (self._zt_status and self._zt_status.primary_ip) else detect_local_lan_ip()
        self.my_code_edit.setText(format_connection_code(ip, self._sync_server.port, self._sync_server.token))

    def _toggle_sync_server(self) -> None:
        if self._sync_server and self._sync_server.is_running:
            self._sync_server.stop()
            self._sync_server = None
            self.my_code_edit.setText("")
            self.btn_toggle_server.setText("Запустить сервер синхронизации")
            self.btn_toggle_server.setObjectName("successBtn")
            self.btn_toggle_server.style().unpolish(self.btn_toggle_server)
            self.btn_toggle_server.style().polish(self.btn_toggle_server)
            self.status_message.emit("Сервер синхронизации остановлен.")
            return

        try:
            self._sync_server = SyncServer(
                manifest_provider=lambda: build_local_manifest(self._instance_path, self.config),
                host="0.0.0.0",
                port=DEFAULT_SYNC_PORT,
            )
            self._sync_server.start()
            self._update_my_code_display()
            self.btn_toggle_server.setText("Остановить сервер")
            self.btn_toggle_server.setObjectName("dangerBtn")
            self.btn_toggle_server.style().unpolish(self.btn_toggle_server)
            self.btn_toggle_server.style().polish(self.btn_toggle_server)
            self.status_message.emit(f"P2P-сервер запущен: {self.my_code_edit.text()}")
        except Exception as exc:
            self._sync_server = None
            QMessageBox.warning(self, "Не удалось запустить сервер", str(exc))

    def _compare_with_peer(self) -> None:
        code = self.peer_code_edit.text().strip()
        if not code:
            QMessageBox.information(self, "Код подключения", "Введите код друга (IP:PORT:TOKEN).")
            return
        self.btn_compare.setEnabled(False)
        self.btn_sync_mods.setEnabled(False)
        self.btn_sync_prefs.setEnabled(False)
        self.status_message.emit("Запрашиваю манифест у друга…")

        worker = TaskWorker(fetch_peer_manifest, code)

        def _done(peer_manifest: dict):
            self.btn_compare.setEnabled(True)
            local_manifest = build_local_manifest(self._instance_path, self.config)
            diff = diff_manifests(local_manifest, peer_manifest)
            self._last_diff = diff
            self.diff_box.setPlainText(self._format_diff(diff))
            self.btn_sync_mods.setEnabled(bool(self._instance_path and diff.state_mismatches))
            self.btn_sync_prefs.setEnabled(True)
            self.status_message.emit("Сравнение с другом завершено.")

        def _err(err: str):
            self.btn_compare.setEnabled(True)
            self._last_diff = None
            self.diff_box.setPlainText(f"Ошибка подключения:\n{err}")
            QMessageBox.warning(self, "Ошибка сравнения", err)

        self._run_worker(worker, _done, on_error=_err)

    @staticmethod
    def _format_diff(diff: ManifestDiff) -> str:
        lines: list[str] = []
        if not diff.has_mod_diff and not diff.other_diffs:
            return "✅ Сборки и настройки полностью совпадают!"

        if diff.only_on_peer:
            lines.append(f"• Есть у друга, нет у меня ({len(diff.only_on_peer)}):")
            for m in diff.only_on_peer:
                lines.append(f"    + {m}")
            lines.append("")

        if diff.only_on_local:
            lines.append(f"• Есть у меня, нет у друга ({len(diff.only_on_local)}):")
            for m in diff.only_on_local:
                lines.append(f"    - {m}")
            lines.append("")

        if diff.state_mismatches:
            lines.append(f"• Разный статус (вкл/выкл .disabled) ({len(diff.state_mismatches)}):")
            for mod, l_en, p_en in diff.state_mismatches:
                l_txt = "ВКЛ" if l_en else "ВЫКЛ"
                p_txt = "ВКЛ" if p_en else "ВЫКЛ"
                lines.append(f"    ⇄ {mod}: у меня {l_txt} → у друга {p_txt}")
            lines.append("")

        if diff.other_diffs:
            lines.append("• Отличия по шейдеру / ресурспакам / версии:")
            for item in diff.other_diffs:
                lines.append(f"    * {item}")

        return "\n".join(lines).strip()

    def _sync_mod_states(self) -> None:
        if not self._last_diff or not self._instance_path:
            return
        mc_dir = get_mc_dir(self._instance_path)
        changed = sync_mod_states_from_peer(mc_dir, self._last_diff)
        self.mods_synced.emit()
        self.btn_sync_mods.setEnabled(False)
        msg = f"Синхронизировано переключений модов: {changed}."
        self.status_message.emit(msg)
        QMessageBox.information(self, "Готово", msg)

    def _sync_manager_prefs(self) -> None:
        if not self._last_diff:
            return
        updated = sync_manager_prefs_from_peer(self.config, self._last_diff.peer_manifest)
        msg = (
            f"Обновлены безопасные настройки менеджера: {', '.join(updated) or 'без изменений'}.\n"
            f"Папки saves/, путь к инстансу, ОЗУ и Java не затронуты."
        )
        self.status_message.emit(msg.replace("\n", " "))
        QMessageBox.information(self, "Настройки синхронизированы", msg)

    def shutdown(self) -> None:
        if self._sync_server and self._sync_server.is_running:
            self._sync_server.stop()
