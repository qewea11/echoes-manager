"""Application configuration persistence (config.json)."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APP_VERSION = "1.0.0"
DEFAULT_GITHUB_REPO = "qewea11/echoes-of-the-realm"
DEFAULT_MANAGER_REPO = "qewea11/echoes-manager"


def get_app_data_dir() -> Path:
    """Return a cross-platform directory for storing Echoes Manager settings."""
    if sys.platform == "win32":
        import os

        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "EchoesManager"
    return Path.home() / ".config" / "echoes-manager"


def get_config_path() -> Path:
    return get_app_data_dir() / "config.json"


def get_resource_path(relative_path: str) -> Path:
    """Resolve resource path both in dev and inside PyInstaller onefile bundle."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative_path


@dataclass
class AppConfig:
    """User-editable application settings."""

    github_repo: str = DEFAULT_GITHUB_REPO
    manager_repo: str = DEFAULT_MANAGER_REPO
    direct_zip_url: str = ""
    launcher_root: str = ""
    instance_path: str = ""
    installed_version: str = ""
    keep_options_txt: bool = False
    selected_java_path: str = ""
    selected_jvm_preset: str = "java25_g1"
    ram_mb: int = 8192
    extra: dict[str, Any] = field(default_factory=dict)

    def save(self, path: Path | None = None) -> Path:
        target = path or get_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return target

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = path or get_config_path()
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        valid_fields = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        return cls(**filtered)
