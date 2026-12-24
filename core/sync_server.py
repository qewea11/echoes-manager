"""Lightweight direct P2P manifest sync server & diff engine (zero external deps)."""

from __future__ import annotations

import hmac
import json
import secrets
import string
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

import requests

from core.config import AppConfig
from core.graphics_presets import read_options_txt
from core.launcher import get_mc_dir
from core.mods_manager import set_mod_enabled

DEFAULT_SYNC_PORT = 47831
SYNC_TOKEN_ALPHABET = string.ascii_uppercase + string.digits
SYNC_REQUEST_TIMEOUT = 10


def generate_sync_token(length: int = 6) -> str:
    return "".join(secrets.choice(SYNC_TOKEN_ALPHABET) for _ in range(length))


def format_connection_code(ip: str, port: int, token: str) -> str:
    return f"{ip.strip()}:{int(port)}:{token.strip().upper()}"


def parse_connection_code(code: str) -> tuple[str, int, str]:
    raw = code.strip()
    parts = raw.rsplit(":", 2)
    if len(parts) != 3:
        raise ValueError("Неверный формат кода. Ожидается IP:PORT:TOKEN (например, 10.16.115.95:47831:A7K2M9).")
    ip, port_str, token = parts[0].strip(), parts[1].strip(), parts[2].strip()
    if not ip or not token:
        raise ValueError("IP и токен в коде подключения не могут быть пустыми.")
    try:
        port = int(port_str)
    except ValueError as exc:
        raise ValueError("Порт в коде подключения должен быть числом.") from exc
    if not (1 <= port <= 65535):
        raise ValueError("Порт должен быть в диапазоне 1..65535.")
    return ip, port, token


def _normalize_mod_key(rel_path: str) -> str:
    """Strip .disabled suffix for matching enabled/disabled mods cleanly."""
    if rel_path.lower().endswith(".disabled"):
        return rel_path[: -len(".disabled")]
    return rel_path


def _read_active_shader(mc_dir: Path) -> str:
    iris_path = mc_dir / "config" / "iris.properties"
    if not iris_path.exists():
        return ""
    enabled = False
    pack = ""
    for line in iris_path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k_clean = k.strip()
        v_clean = v.strip()
        if k_clean == "enableShaders":
            enabled = v_clean.lower() == "true"
        elif k_clean == "shaderPack":
            pack = v_clean
    return pack if enabled else ""


def _read_active_resource_packs(mc_dir: Path) -> list[str]:
    opts = read_options_txt(mc_dir / "options.txt")
    raw = opts.get("resourcePacks")
    if not raw:
        return []
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(x) for x in data]
    except json.JSONDecodeError:
        pass
    return []


def build_local_manifest(instance_path: Path | None, config: AppConfig) -> dict[str, Any]:
    """Build a JSON-serializable manifest of the current instance and safe manager preferences."""
    mods_enabled: list[str] = []
    mods_disabled: list[str] = []
    active_shader = ""
    active_rps: list[str] = []

    if instance_path and instance_path.exists():
        mc_dir = get_mc_dir(instance_path)
        mods_dir = mc_dir / "mods"
        if mods_dir.exists():
            for path in sorted(mods_dir.rglob("*")):
                if not path.is_file():
                    continue
                low = path.name.lower()
                rel = path.relative_to(mods_dir).as_posix()
                if low.endswith(".jar.disabled"):
                    mods_disabled.append(rel)
                elif low.endswith(".jar"):
                    mods_enabled.append(rel)
        active_shader = _read_active_shader(mc_dir)
        active_rps = _read_active_resource_packs(mc_dir)

    return {
        "pack_version": config.installed_version or "",
        "mods_enabled": mods_enabled,
        "mods_disabled": mods_disabled,
        "active_shader": active_shader,
        "active_resource_packs": active_rps,
        "manager_prefs": {
            "github_repo": config.github_repo,
            "selected_jvm_preset": config.selected_jvm_preset,
            "keep_options_txt": bool(config.keep_options_txt),
        },
    }


@dataclass
class ManifestDiff:
    only_on_peer: list[str] = field(default_factory=list)
    only_on_local: list[str] = field(default_factory=list)
    state_mismatches: list[tuple[str, bool, bool]] = field(default_factory=list)  # (mod_rel_jar, local_en, peer_en)
    other_diffs: list[str] = field(default_factory=list)
    peer_manifest: dict[str, Any] = field(default_factory=dict)

    @property
    def has_mod_diff(self) -> bool:
        return bool(self.only_on_peer or self.only_on_local or self.state_mismatches)


def diff_manifests(local: dict[str, Any], peer: dict[str, Any]) -> ManifestDiff:
    """Compare local and peer manifests into clean categorized differences."""
    local_map: dict[str, bool] = {}
    for p in local.get("mods_enabled", []):
        local_map[_normalize_mod_key(str(p))] = True
    for p in local.get("mods_disabled", []):
        local_map[_normalize_mod_key(str(p))] = False

    peer_map: dict[str, bool] = {}
    for p in peer.get("mods_enabled", []):
        peer_map[_normalize_mod_key(str(p))] = True
    for p in peer.get("mods_disabled", []):
        peer_map[_normalize_mod_key(str(p))] = False

    only_on_peer = sorted(k for k in peer_map if k not in local_map)
    only_on_local = sorted(k for k in local_map if k not in peer_map)
    state_mismatches = sorted(
        (k, local_map[k], peer_map[k])
        for k in local_map
        if k in peer_map and local_map[k] != peer_map[k]
    )

    other_diffs: list[str] = []
    l_ver = str(local.get("pack_version", "")) or "не указана"
    p_ver = str(peer.get("pack_version", "")) or "не указана"
    if l_ver != p_ver:
        other_diffs.append(f"Версия сборки: у вас «{l_ver}», у друга «{p_ver}»")

    l_sh = str(local.get("active_shader", "")) or "Выключен"
    p_sh = str(peer.get("active_shader", "")) or "Выключен"
    if l_sh != p_sh:
        other_diffs.append(f"Шейдер: у вас «{l_sh}», у друга «{p_sh}»")

    l_rp = list(local.get("active_resource_packs", []))
    p_rp = list(peer.get("active_resource_packs", []))
    if l_rp != p_rp:
        other_diffs.append(
            f"Ресурспаки отличаются (у вас: {len(l_rp)} шт., у друга: {len(p_rp)} шт.)"
        )

    l_prefs = local.get("manager_prefs", {})
    p_prefs = peer.get("manager_prefs", {})
    if l_prefs.get("github_repo") != p_prefs.get("github_repo"):
        other_diffs.append(
            f"GitHub-репозиторий: у вас «{l_prefs.get('github_repo', '')}», у друга «{p_prefs.get('github_repo', '')}»"
        )
    if l_prefs.get("selected_jvm_preset") != p_prefs.get("selected_jvm_preset"):
        other_diffs.append(
            f"JVM-пресет: у вас «{l_prefs.get('selected_jvm_preset', '')}», у друга «{p_prefs.get('selected_jvm_preset', '')}»"
        )

    return ManifestDiff(
        only_on_peer=only_on_peer,
        only_on_local=only_on_local,
        state_mismatches=state_mismatches,
        other_diffs=other_diffs,
        peer_manifest=peer,
    )


def sync_mod_states_from_peer(mc_dir: Path, diff: ManifestDiff) -> int:
    """Toggle .jar <-> .jar.disabled for mods present on both sides to match the peer."""
    mods_dir = mc_dir / "mods"
    changed = 0
    for rel_jar, _local_en, peer_en in diff.state_mismatches:
        enabled_path = mods_dir / rel_jar
        disabled_path = mods_dir / (rel_jar + ".disabled")
        target = disabled_path if (peer_en and disabled_path.exists()) else enabled_path
        if target.exists():
            set_mod_enabled(target, peer_en)
            changed += 1
    return changed


def sync_manager_prefs_from_peer(config: AppConfig, peer_manifest: dict[str, Any]) -> list[str]:
    """Sync ONLY safe manager prefs (NEVER touching saves/, launcher_root, instance_path, ram_mb, or java_path)."""
    prefs = peer_manifest.get("manager_prefs")
    if not isinstance(prefs, dict):
        return []
    updated: list[str] = []
    if "github_repo" in prefs and isinstance(prefs["github_repo"], str):
        config.github_repo = prefs["github_repo"].strip()
        updated.append("github_repo")
    if "selected_jvm_preset" in prefs and isinstance(prefs["selected_jvm_preset"], str):
        config.selected_jvm_preset = prefs["selected_jvm_preset"].strip()
        updated.append("selected_jvm_preset")
    if "keep_options_txt" in prefs and isinstance(prefs["keep_options_txt"], bool):
        config.keep_options_txt = prefs["keep_options_txt"]
        updated.append("keep_options_txt")
    config.save()
    return updated


def fetch_peer_manifest(connection_code: str) -> dict[str, Any]:
    """Fetch JSON manifest from a peer's Echoes Manager sync server."""
    ip, port, token = parse_connection_code(connection_code)
    url = f"http://{ip}:{port}/manifest"
    resp = requests.get(url, params={"token": token}, timeout=SYNC_REQUEST_TIMEOUT)
    if resp.status_code == 403:
        raise PermissionError("Доступ запрещён (403): неверный токен в коде подключения.")
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, dict):
        raise ValueError("Получен некорректный ответ от Echoes Manager друга.")
    return data


class SyncServer:
    """Lightweight background HTTP server serving the local manifest over ZeroTier / LAN."""

    def __init__(
        self,
        manifest_provider: Callable[[], dict[str, Any]],
        host: str = "0.0.0.0",
        port: int = DEFAULT_SYNC_PORT,
        token: str | None = None,
    ) -> None:
        self._manifest_provider = manifest_provider
        self.host = host
        self.requested_port = port
        self.port = port
        self.token = (token or generate_sync_token()).upper()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    def start(self) -> int:
        if self.is_running:
            return self.port

        expected_token = self.token
        provider = self._manifest_provider

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path != "/manifest":
                    self.send_response(404)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Not found"}).encode("utf-8"))
                    return

                qs = parse_qs(parsed.query)
                given_token = (qs.get("token", [""])[0] or "").strip().upper()
                if not given_token or not hmac.compare_digest(given_token, expected_token):
                    self.send_response(403)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Invalid token"}).encode("utf-8"))
                    return

                payload = json.dumps(provider(), ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Silence stderr request logs
                return

        self._server = ThreadingHTTPServer((self.host, self.requested_port), Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
