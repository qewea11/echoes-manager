"""ZeroTier One status detection, VPN diagnostics, ping test, and co-op helpers."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from core.launcher import download_file

ZEROTIER_DOWNLOAD_PAGE = "https://www.zerotier.com/download/"
ZEROTIER_WINDOWS_MSI_URL = "https://download.zerotier.com/dist/ZeroTier%20One.msi"
ZEROTIER_LINUX_INSTALL_CMD = (
    "curl -s https://install.zerotier.com | sudo bash && "
    "sudo systemctl enable --now zerotier-one"
)
LINUX_LIST_NETWORKS_CMD = "sudo zerotier-cli listnetworks"
LINUX_UFW_FIX_CMD = "sudo ufw allow in on zt+"
WINDOWS_FIREWALL_FIX_CMD = (
    'Set-NetConnectionProfile -InterfaceAlias "ZeroTier*" -NetworkCategory Private; '
    'New-NetFirewallRule -DisplayName "Minecraft Java (ZeroTier)" -Direction Inbound '
    '-Program "*\\javaw.exe" -Action Allow -Profile Private,Public'
)

_VPN_IFACE_PATTERN = re.compile(r"^(happ-xray|tun\d*|wg\d*|ppp\d*|tap\d*)", re.IGNORECASE)


@dataclass(frozen=True)
class ZeroTierNetwork:
    network_id: str
    name: str
    status: str
    ips: list[str] = field(default_factory=list)


@dataclass
class ZeroTierStatus:
    os_name: str
    installed: bool
    service_status: str  # "active" | "inactive" | "unknown" | "not_installed"
    interfaces: list[str] = field(default_factory=list)
    ipv4_addresses: list[str] = field(default_factory=list)
    vpn_interfaces: list[str] = field(default_factory=list)
    networks: list[ZeroTierNetwork] = field(default_factory=list)
    permission_denied: bool = False
    summary: str = ""
    hint: str = ""

    @property
    def primary_ip(self) -> str:
        return self.ipv4_addresses[0] if self.ipv4_addresses else ""


def _decode_cmd_output(raw: bytes) -> str:
    """Decode subprocess bytes cleanly, fixing Russian Windows OEM (cp866) / cp1251 garbling."""
    if not raw:
        return ""
    if sys.platform == "win32":
        for enc in ("cp866", "utf-8", "cp1251"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("cp866", errors="replace")
    return raw.decode("utf-8", errors="replace")


def _run_cmd(args: list[str], timeout: int = 8) -> tuple[int, str, str]:
    kwargs: dict = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            **kwargs,
        )
        return proc.returncode, _decode_cmd_output(proc.stdout), _decode_cmd_output(proc.stderr)
    except FileNotFoundError:
        return 127, "", f"Команда не найдена: {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", "Превышено время ожидания команды."
    except Exception as exc:
        return 1, "", str(exc)


def parse_ip_addr_output(text: str) -> tuple[list[str], list[str], list[str]]:
    """Parse Linux `ip -4 addr` output into (zt_ifaces, zt_ipv4s, vpn_ifaces)."""
    zt_ifaces: list[str] = []
    zt_ips: list[str] = []
    vpn_ifaces: list[str] = []

    current_iface = ""
    for line in text.splitlines():
        header = re.match(r"^\d+:\s+([^:@\s]+)", line)
        if header:
            current_iface = header.group(1)
            if current_iface.lower().startswith("zt"):
                if current_iface not in zt_ifaces:
                    zt_ifaces.append(current_iface)
            if _VPN_IFACE_PATTERN.match(current_iface):
                if current_iface not in vpn_ifaces:
                    vpn_ifaces.append(current_iface)
            continue

        if current_iface.lower().startswith("zt"):
            m_ip = re.search(r"\binet\s+(\d+\.\d+\.\d+\.\d+)(?:/\d+)?", line)
            if m_ip:
                ip = m_ip.group(1)
                if ip not in zt_ips:
                    zt_ips.append(ip)

    return zt_ifaces, zt_ips, vpn_ifaces


def parse_ipconfig_output(text: str) -> tuple[list[str], list[str], list[str]]:
    """Parse Windows `ipconfig` output into (zt_ifaces, zt_ipv4s, vpn_ifaces)."""
    zt_ifaces: list[str] = []
    zt_ips: list[str] = []
    vpn_ifaces: list[str] = []

    current_adapter = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if line and not line.startswith((" ", "\t")) and line.endswith(":"):
            current_adapter = line[:-1].strip()
            low = current_adapter.lower()
            if "zerotier" in low and current_adapter not in zt_ifaces:
                zt_ifaces.append(current_adapter)
            elif any(tok in low for tok in ("wireguard", "openvpn", "tap-windows", "happ", "xray", "tun")):
                if current_adapter not in vpn_ifaces:
                    vpn_ifaces.append(current_adapter)
            continue

        if "zerotier" in current_adapter.lower():
            m_ip = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
            if m_ip and ("ipv4" in line.lower() or "ip-адрес" in line.lower() or "address" in line.lower()):
                ip = m_ip.group(1)
                if ip not in zt_ips:
                    zt_ips.append(ip)

    return zt_ifaces, zt_ips, vpn_ifaces


def _parse_listnetworks(output: str) -> list[ZeroTierNetwork]:
    nets: list[ZeroTierNetwork] = []
    for line in output.splitlines():
        stripped = line.strip()
        if not stripped or not stripped.startswith("200 listnetworks "):
            continue
        parts = stripped.split()
        # 200 listnetworks <nwid> <name> <mac> <status> <type> <dev> <ips>
        if len(parts) < 6 or parts[2] == "<nwid>":
            continue
        nwid = parts[2]
        name = parts[3]
        status = parts[5] if len(parts) > 5 else "UNKNOWN"
        ips: list[str] = []
        if len(parts) >= 9 and parts[8] != "-":
            for item in parts[8].split(","):
                ip = item.split("/")[0].strip()
                if re.match(r"^\d+\.\d+\.\d+\.\d+$", ip):
                    ips.append(ip)
        nets.append(ZeroTierNetwork(network_id=nwid, name=name, status=status, ips=ips))
    return nets


def detect_zerotier_status() -> ZeroTierStatus:
    """Detect ZeroTier One installation, service state, interfaces, IPs, and active VPNs."""
    os_name = "Windows" if sys.platform == "win32" else "Linux" if sys.platform.startswith("linux") else platform.system()
    cli = shutil.which("zerotier-cli")
    if not cli and sys.platform == "win32":
        for candidate in (
            Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "ZeroTier" / "One" / "zerotier-cli.bat",
            Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "ZeroTier" / "One" / "zerotier-cli.bat",
        ):
            if candidate.exists():
                cli = str(candidate)
                break

    installed = bool(cli)
    zt_ifaces: list[str] = []
    zt_ips: list[str] = []
    vpn_ifaces: list[str] = []
    service_status = "not_installed" if not installed else "unknown"
    networks: list[ZeroTierNetwork] = []
    permission_denied = False
    hint = ""

    if sys.platform == "win32":
        rc, out, _ = _run_cmd(["ipconfig"])
        if rc == 0:
            zt_ifaces, zt_ips, vpn_ifaces = parse_ipconfig_output(out)
        if installed:
            rc_s, out_s, _ = _run_cmd(["sc", "query", "ZeroTierOneService"])
            if rc_s == 0:
                if "RUNNING" in out_s:
                    service_status = "active"
                elif "STOPPED" in out_s:
                    service_status = "inactive"
    else:
        rc, out, _ = _run_cmd(["ip", "-4", "addr"])
        if rc == 0:
            zt_ifaces, zt_ips, vpn_ifaces = parse_ip_addr_output(out)
        if installed:
            rc_s, out_s, _ = _run_cmd(["systemctl", "is-active", "zerotier-one"])
            state = out_s.strip().lower()
            if state == "active":
                service_status = "active"
            elif state in ("inactive", "failed", "dead"):
                service_status = "inactive"
            elif zt_ifaces:
                service_status = "active"

    if cli:
        rc_n, out_n, err_n = _run_cmd([cli, "listnetworks"])
        combined = (out_n + "\n" + err_n).lower()
        if rc_n == 0:
            networks = _parse_listnetworks(out_n)
            for net in networks:
                for ip in net.ips:
                    if ip not in zt_ips:
                        zt_ips.append(ip)
        elif "authtoken" in combined or "permission denied" in combined or "access denied" in combined:
            permission_denied = True
            hint = LINUX_LIST_NETWORKS_CMD

    if not installed:
        summary = "ZeroTier One не установлен."
    elif zt_ips:
        if permission_denied:
            summary = f"Работает (IP найден: {zt_ips[0]})"
        else:
            summary = f"Подключён ({zt_ips[0]})"
    elif service_status == "active":
        summary = "Служба запущена, IP сети ещё не назначен."
    elif service_status == "inactive":
        summary = "Установлен, но служба остановлена."
    else:
        summary = "Установлен (статус службы неизвестен)."

    return ZeroTierStatus(
        os_name=os_name,
        installed=installed,
        service_status=service_status,
        interfaces=zt_ifaces,
        ipv4_addresses=zt_ips,
        vpn_interfaces=vpn_ifaces,
        networks=networks,
        permission_denied=permission_denied,
        summary=summary,
        hint=hint,
    )


def validate_network_id(network_id: str) -> str:
    cleaned = network_id.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{16}", cleaned):
        raise ValueError("Network ID должен состоять ровно из 16 шестнадцатеричных символов (0-9, a-f).")
    return cleaned


def join_zerotier_network(network_id: str) -> tuple[bool, str]:
    """Run zerotier-cli join <ID> (using pkexec on Linux if available)."""
    nwid = validate_network_id(network_id)
    if sys.platform == "win32":
        rc, out, err = _run_cmd(["zerotier-cli", "join", nwid], timeout=15)
        msg = (out or err).strip() or ("Команда выполнена." if rc == 0 else f"Код ошибки: {rc}")
        return rc == 0, msg

    if shutil.which("pkexec"):
        rc, out, err = _run_cmd(["pkexec", "zerotier-cli", "join", nwid], timeout=30)
        if rc == 0:
            return True, (out or "Успешно отправлен запрос на вход в сеть.").strip()
        return False, (
            f"Не удалось выполнить через pkexec: {(err or out).strip()}\n"
            f"Выполните в терминале вручную:\nsudo zerotier-cli join {nwid}"
        )

    return False, f"Выполните в терминале вручную:\nsudo zerotier-cli join {nwid}"


def set_zerotier_service_running(enable: bool) -> tuple[bool, str]:
    """Start or stop the ZeroTier One system service (cross-platform)."""
    action = "start" if enable else "stop"
    verb_ru = "запущена" if enable else "остановлена"
    if sys.platform == "win32":
        rc, out, err = _run_cmd(["net", action, "ZeroTierOneService"], timeout=20)
        msg = (out or err).strip()
        if rc == 0:
            return True, msg or f"Служба ZeroTier One {verb_ru}."
        return False, (
            f"Не удалось изменить состояние службы: {msg}\n"
            f"Запустите менеджер от имени администратора или выполните в PowerShell:\n"
            f"net {action} ZeroTierOneService"
        )

    if shutil.which("pkexec"):
        rc, out, err = _run_cmd(["pkexec", "systemctl", action, "zerotier-one"], timeout=30)
        if rc == 0:
            return True, f"Служба ZeroTier One {verb_ru}."
        return False, (
            f"Не удалось выполнить через pkexec: {(err or out).strip()}\n"
            f"Выполните в терминале вручную:\nsudo systemctl {action} zerotier-one"
        )

    return False, f"Выполните в терминале вручную:\nsudo systemctl {action} zerotier-one"


def run_linux_ufw_fix() -> tuple[bool, str]:
    if sys.platform == "win32":
        return False, WINDOWS_FIREWALL_FIX_CMD
    if shutil.which("pkexec"):
        rc, out, err = _run_cmd(["pkexec", "ufw", "allow", "in", "on", "zt+"], timeout=25)
        if rc == 0:
            return True, (out or "Правило UFW добавлено: allow in on zt+").strip()
        return False, f"Ошибка UFW: {(err or out).strip()}\nКоманда для терминала: {LINUX_UFW_FIX_CMD}"
    return False, f"Выполните в терминале: {LINUX_UFW_FIX_CMD}"


def download_and_launch_zerotier_windows() -> Path:
    dest = Path(tempfile.gettempdir()) / "ZeroTierOneInstaller.msi"
    download_file(ZEROTIER_WINDOWS_MSI_URL, dest)
    if sys.platform == "win32":
        os.startfile(str(dest))  # type: ignore[attr-defined]
    return dest


def ping_host(host: str, count: int = 3) -> tuple[bool, str]:
    """Ping a peer IP address and return (reachable, output)."""
    target = host.strip()
    if not target or not re.fullmatch(r"[0-9a-zA-Z.\-:]+", target):
        raise ValueError("Укажите корректный IP-адрес или хост.")
    cmd = ["ping", "-n", str(count), target] if sys.platform == "win32" else ["ping", "-c", str(count), "-W", "2", target]
    rc, out, err = _run_cmd(cmd, timeout=12)
    text = (out or err).strip()
    if rc == 0:
        return True, text
    hint = (
        "\n\nПодсказка: если пинг не проходит, проверьте:\n"
        "• оба игрока авторизованы на my.zerotier.com (галочка Auth)\n"
        "• выключен VPN (happ-xray / tun / wg), мешающий UDP 9993\n"
        "• разрешён трафик в брандмауэре Windows / UFW на zt+"
    )
    return False, text + hint


def detect_local_lan_ip() -> str:
    """Best-effort LAN IPv4 address fallback when ZeroTier isn't connected."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        return "127.0.0.1"
