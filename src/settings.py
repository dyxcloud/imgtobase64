"""用户配置的持久化（目前只有代理设置）。

存放位置：``%LOCALAPPDATA%/imgtobase64/settings.json``（与 workspace **同级**，
不放进 workspace —— 那里是临时目录，随时可能被清空，配置不能跟着丢）。

为什么单独一个模块：GUI 要读写、downloader 要读，两边都不该各自持有状态。
配置只有一份，读写都走这里，避免出现「GUI 改了但 downloader 还在用旧值」。

设计要点：

- **坏文件不崩**：JSON 损坏 / 字段缺失 / 类型不对，一律回退默认值并继续跑。
  一个小工具没必要因为配置文件手改坏了就启动失败。
- **默认直连**：``mode="none"`` 即完全绕过代理（含系统代理），行为可预期。
- **环境变量最高优先级**：``IMGTOBASE64_PROXY`` 若存在则强制走手动代理，
  便于脚本/排障时不改配置文件也能验证。
"""

import copy
import json
import os

from src import paths

# 三种代理模式
PROXY_MODE_NONE = "none"      # 不使用代理（绕过系统代理）
PROXY_MODE_SYSTEM = "system"  # 跟随系统代理设置
PROXY_MODE_MANUAL = "manual"  # 手动填 ip + 端口

PROXY_MODES = (PROXY_MODE_NONE, PROXY_MODE_SYSTEM, PROXY_MODE_MANUAL)

PROXY_MODE_LABELS = {
    PROXY_MODE_NONE: "不使用代理（直连）",
    PROXY_MODE_SYSTEM: "使用系统代理",
    PROXY_MODE_MANUAL: "手动配置 IP + 端口",
}

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 7890

# 环境变量：存在即强制手动代理，优先于配置文件
PROXY_ENV = "IMGTOBASE64_PROXY"

_DEFAULT_SETTINGS = {
    "proxy": {
        "mode": PROXY_MODE_NONE,
        "host": DEFAULT_HOST,
        "port": DEFAULT_PORT,
    }
}


def default_settings():
    """返回一份默认配置的**深拷贝**，调用方随便改都不会污染模块常量。"""
    return copy.deepcopy(_DEFAULT_SETTINGS)


def _coerce_proxy(raw):
    """把任意来源的 proxy 字段收敛成合法结构（缺失/类型错就回默认）。"""
    base = default_settings()["proxy"]
    if not isinstance(raw, dict):
        return base

    mode = raw.get("mode")
    if mode not in PROXY_MODES:
        mode = base["mode"]

    host = raw.get("host")
    host = host.strip() if isinstance(host, str) and host.strip() else base["host"]

    port = raw.get("port")
    try:
        port = int(port)
    except (TypeError, ValueError):
        port = base["port"]
    if not 1 <= port <= 65535:
        port = base["port"]

    return {"mode": mode, "host": host, "port": port}


def load():
    """读配置。文件不存在或内容损坏时返回默认值，**永不抛异常**。"""
    target = paths.SETTINGS_FILE
    try:
        with open(target, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return default_settings()

    settings = default_settings()
    if isinstance(raw, dict):
        settings["proxy"] = _coerce_proxy(raw.get("proxy"))
    return settings


def save(settings):
    """原子写入配置：先写临时文件再替换，避免写一半断电留下坏 JSON。

    :return: 实际写入路径
    :raises OSError: 目录不可写
    """
    target = paths.SETTINGS_FILE
    target.parent.mkdir(parents=True, exist_ok=True)

    payload = default_settings()
    if isinstance(settings, dict):
        payload["proxy"] = _coerce_proxy(settings.get("proxy"))

    temp = target.with_suffix(target.suffix + ".tmp")
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, target)
    return target


def get_proxy():
    """当前生效的代理配置（已含环境变量覆盖）。"""
    config = load()["proxy"]
    override = os.environ.get(PROXY_ENV, "").strip()
    if override:
        host, port = _split_proxy_url(override)
        if host:
            return {"mode": PROXY_MODE_MANUAL, "host": host, "port": port,
                    "from_env": True}
    return config


def set_proxy(mode, host=DEFAULT_HOST, port=DEFAULT_PORT):
    """改代理配置并落盘，返回保存后的配置。"""
    settings = load()
    settings["proxy"] = _coerce_proxy({"mode": mode, "host": host, "port": port})
    save(settings)
    return settings["proxy"]


def _split_proxy_url(value):
    """``http://127.0.0.1:5782`` → ``("127.0.0.1", 5782)``；解析不出就回默认。"""
    text = value.strip()
    for prefix in ("http://", "https://", "socks5://", "socks4://"):
        if text.lower().startswith(prefix):
            text = text[len(prefix):]
            break
    text = text.rstrip("/")
    if not text:
        return DEFAULT_HOST, DEFAULT_PORT
    if ":" in text:
        host, _, port_text = text.rpartition(":")
        try:
            return host or DEFAULT_HOST, int(port_text)
        except ValueError:
            return text, DEFAULT_PORT
    return text, DEFAULT_PORT


def proxy_url(config=None):
    """手动模式的代理 URL 字符串；非手动模式返回空串。"""
    config = config or get_proxy()
    if config.get("mode") != PROXY_MODE_MANUAL:
        return ""
    return f"http://{config['host']}:{config['port']}"


def proxy_spec(config=None):
    """给 urllib 的 ProxyHandler 用的参数。

    - ``None`` → 交给 ``ProxyHandler()`` 走系统代理；
    - ``{}``   → 完全绕过代理；
    - ``{...}`` → 显式代理地址。
    """
    config = config or get_proxy()
    mode = config.get("mode")
    if mode == PROXY_MODE_SYSTEM:
        return None
    if mode == PROXY_MODE_MANUAL:
        url = proxy_url(config)
        return {"http": url, "https": url}
    return {}


def describe(config=None):
    """一句人类可读的代理状态，供 GUI 状态栏显示。"""
    config = config or get_proxy()
    mode = config.get("mode")
    if mode == PROXY_MODE_MANUAL:
        text = f"代理 {config['host']}:{config['port']}"
        return text + ("（环境变量）" if config.get("from_env") else "")
    if mode == PROXY_MODE_SYSTEM:
        return "系统代理"
    return "直连"


def validate(mode, host, port):
    """校验手动模式的输入，返回 ``(是否合法, 错误说明)``。"""
    if mode not in PROXY_MODES:
        return False, f"未知的代理模式：{mode}"
    if mode != PROXY_MODE_MANUAL:
        return True, ""

    host = (host or "").strip()
    if not host:
        return False, "请填写代理地址（如 127.0.0.1）"
    if any(ch.isspace() for ch in host):
        return False, "代理地址不能包含空格"
    if "://" in host:
        return False, "代理地址只填主机名或 IP，不要带 http://"

    try:
        port_number = int(str(port).strip())
    except (TypeError, ValueError):
        return False, "端口必须是数字"
    if not 1 <= port_number <= 65535:
        return False, "端口范围是 1-65535"

    return True, ""


def main():
    """手工自检：打印当前配置、切换三种模式并验证落盘。"""
    print(f"配置文件：{paths.SETTINGS_FILE}")
    print(f"当前：{describe()}")
    for mode in PROXY_MODES:
        set_proxy(mode, DEFAULT_HOST, DEFAULT_PORT)
        print(f"  {mode:7s} -> {describe()}")
    set_proxy(PROXY_MODE_NONE)
    print(f"已还原为：{describe()}")


if __name__ == "__main__":
    main()
