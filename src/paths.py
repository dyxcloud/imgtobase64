"""运行时路径解析。

统一对外暴露 5 个常量，消除「路径相对 CWD」的隐式契约：

- ``BASE``          工具根目录。源码运行 = 仓库根；PyInstaller 打包 = ``sys._MEIPASS``。
- ``LIB_DIR``       外部 exe 目录，永远是 ``BASE/lib``。
- ``WORKSPACE``     临时工作目录，懒创建，不再在 import 期建目录。
- ``RESULT_DIR``    压缩产物目录，``WORKSPACE/result``。
- ``SETTINGS_FILE`` 用户配置文件，``<用户目录>/settings.json``。

workspace 保留 ``wowrkspace`` 的历史拼写（老用户目录/外部脚本可能依赖），
但位置从「CWD 相对」改为 ``%LOCALAPPDATA%/imgtobase64/``，
避免「换个目录启动就崩」和「打包后写入安装目录被拒」两类问题。

配置文件放在 workspace **同级**而不是内部：workspace 是临时目录，
随时可能被清空，用户配置不能跟着丢。
"""

import os
import sys
from pathlib import Path


def _resolve_base() -> Path:
    """工具根目录：打包后取解包目录，源码运行取 src/ 的上一级。"""
    if getattr(sys, "frozen", False):
        # PyInstaller onefile: 解包到 sys._MEIPASS；onedir: exe 同目录
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resolve_workspace_root() -> Path:
    """工作目录根。允许用环境变量覆盖，便于测试与便携部署。"""
    override = os.environ.get("IMGTOBASE64_WORKSPACE")
    if override:
        return Path(override).expanduser()
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "imgtobase64"
    return Path.home() / ".imgtobase64"


BASE = _resolve_base()
LIB_DIR = BASE / "lib"
WORKSPACE = _resolve_workspace_root() / "wowrkspace"  # 历史拼写，勿改
RESULT_DIR = WORKSPACE / "result"
SETTINGS_FILE = _resolve_workspace_root() / "settings.json"


def ensure_workspace() -> Path:
    """按需创建工作目录（幂等）。替代原先 import 期建目录的写法。"""
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    return WORKSPACE


def tool(name: str) -> str:
    """返回外部 exe 的绝对路径字符串；缺失时抛 FileNotFoundError。"""
    exe = LIB_DIR / name
    if not exe.is_file():
        raise FileNotFoundError(f"缺少外部工具 {name}，期望路径：{exe}")
    return str(exe)
