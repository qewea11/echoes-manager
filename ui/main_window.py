"""Main application window for Echoes Manager."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QMainWindow,
    QStatusBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core import APP_NAME
from core.config import AppConfig, get_resource_path
from ui.tab_coop import CoopTab
from ui.tab_graphics import GraphicsTab
from ui.tab_home import HomeTab
from ui.tab_java import JavaTab
from ui.tab_mods import ModsTab


def get_app_icon_path() -> Path:
    if sys.platform == "win32":
        ico = get_resource_path("assets/icon.ico")
        if ico.exists():
            return ico
    return get_resource_path("assets/icon.png")


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig | None = None) -> None:
        super().__init__()
        self.config = config or AppConfig.load()

        self.setWindowTitle(APP_NAME)
        self.resize(1040, 760)
        self.setMinimumSize(880, 640)

        icon_path = get_app_icon_path()
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(10, 10, 10, 0)
        main_layout.setSpacing(0)

        # Clean top tab bar (no extra header strip)
        self.tabs = QTabWidget()
        self.tab_home = HomeTab(self.config)
        self.tab_mods = ModsTab()
        self.tab_graphics = GraphicsTab()
        self.tab_java = JavaTab(self.config)
        self.tab_coop = CoopTab(self.config)

        self.tabs.addTab(self.tab_home, "Главная / Обновление")
        self.tabs.addTab(self.tab_mods, "Моды и Пресеты")
        self.tabs.addTab(self.tab_graphics, "Графика и Клавиши")
        self.tabs.addTab(self.tab_java, "Java и Лаунчер")
        self.tabs.addTab(self.tab_coop, "Кооп и Сеть")
        main_layout.addWidget(self.tabs, 1)

        # Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Готов к работе.")

        # Cross-tab signals
        self.tab_home.instance_changed.connect(self._on_instance_changed)
        self.tab_home.launcher_changed.connect(self.tab_java.set_launcher_root)
        self.tab_coop.mods_synced.connect(self.tab_mods.refresh)

        for tab in (self.tab_home, self.tab_mods, self.tab_graphics, self.tab_java, self.tab_coop):
            tab.status_message.connect(self.status_bar.showMessage)

        # Sync initial selection
        self._on_instance_changed(self.tab_home.current_instance_path())
        self.tab_java.set_launcher_root(self.tab_home.current_launcher_root())

    def _on_instance_changed(self, instance_path: Path | None) -> None:
        self.tab_mods.set_instance(instance_path)
        self.tab_graphics.set_instance(instance_path)
        self.tab_java.set_instance(instance_path)
        self.tab_coop.set_instance(instance_path)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.tab_coop.shutdown()
        super().closeEvent(event)
