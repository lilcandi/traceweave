"""本机代理自动探测：解决"用户有代理但没在软件里配置"的问题。

实测背景（2026-12）：本机 Windows 系统代理为 127.0.0.1:10808（v2rayN/xray），
但项目默认 proxy="" 且 HTTP 层显式屏蔽系统代理，导致 nyaa/dmhy/bitsearch/
solid 等需要代理的源长期 0 贡献。本模块只读本机设置/扫本地端口，不上传任何
用户数据；探测结果只给 need_proxy=True 的源使用，直连源不受影响。
"""
from __future__ import annotations

import os
import socket
import urllib.parse

# 常见本地代理端口（命中即停，按出现频率排序）
_CANDIDATE_PORTS = (7890, 7897, 10809, 10808, 1080, 20171, 2080, 33210)


def _tcp_alive(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _windows_system_proxy() -> str:
    """读 Windows 当前用户的系统代理设置（ProxyEnable + ProxyServer）。"""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        try:
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
        finally:
            winreg.CloseKey(key)
        if not enabled or not server:
            return ""
        text = str(server).strip()
        # 形如 "socks=127.0.0.1:10808" 或 "http=127.0.0.1:7890;https=..."
        if "=" in text:
            for part in text.split(";"):
                if "=" in part:
                    scheme, addr = part.split("=", 1)
                    if scheme.strip().lower() in ("http", "https"):
                        text = addr.strip()
                        break
            else:
                text = text.split("=", 1)[-1]
        text = text.split(";")[0].strip()
        if "://" not in text:
            text = "http://" + text
        u = urllib.parse.urlparse(text)
        if u.hostname and u.port and _tcp_alive(u.hostname, u.port):
            return f"{u.scheme}://{u.hostname}:{u.port}"
    except Exception:
        pass
    return ""


def _env_proxy() -> str:
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        value = (os.environ.get(key) or "").strip()
        if not value:
            continue
        try:
            u = urllib.parse.urlparse(value if "://" in value else "http://" + value)
            if u.hostname and u.port and _tcp_alive(u.hostname, u.port):
                return f"{u.scheme or 'http'}://{u.hostname}:{u.port}"
        except Exception:
            continue
    return ""


def _scan_local_ports() -> str:
    for port in _CANDIDATE_PORTS:
        if _tcp_alive("127.0.0.1", port):
            return f"http://127.0.0.1:{port}"
    return ""


def detect_proxy() -> str:
    """按"系统代理 → 环境变量 → 本地常见端口"顺序探测，返回 proxy URL 或 ""。

    只做 TCP 连通探测（端口拒绝是即时返回），不访问任何外部服务，不携带用户数据。
    """
    for fn in (_windows_system_proxy, _env_proxy, _scan_local_ports):
        try:
            found = fn()
        except Exception:
            found = ""
        if found:
            return found
    return ""
