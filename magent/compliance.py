"""合规范围校验（v3.0 P0）：拦截暗网/内网地址，明确工具边界。

只做纯函数校验，不发起任何网络请求。
"""
from __future__ import annotations

import ipaddress
import re

_ONION = re.compile(r"\.onion(?::\d+)?(?:/|$)", re.I)
_LOCAL_HOST = re.compile(r"^(localhost|.*\.localhost)$", re.I)


def check_scope(url: str) -> tuple[bool, str]:
    """返回 (是否允许, 拒绝原因)。允许返回 (True, "")。"""
    text = (url or "").strip()
    if not text:
        return True, ""
    if _ONION.search(text):
        return False, "暗网 .onion 地址不在工具范围内"
    if text.lower().startswith(("tor://", "i2p://")):
        return False, "暗网协议不在工具范围内"
    # 提取主机名（简单解析，兼容带 scheme/不带 scheme）
    host = text
    if "://" in text:
        host = text.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
    elif "/" in text:
        host = text.split("/", 1)[0].split(":", 1)[0]
    if _LOCAL_HOST.match(host):
        return False, "本机 localhost 地址不在搜索范围内"
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False, "内网/保留地址不在搜索范围内"
    except ValueError:
        pass  # 普通域名，放行
    return True, ""
