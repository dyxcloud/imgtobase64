"""运行时路径解析。

统一对外暴露 5 个常量，消除「路径相对 CWD」的隐式契约：

- ``BASE``          工具根目录。源码运行 = 仓库根；PyInstaller 打包 = ``sys._MEIPASS``。
- ``LIB_DIR``       外部 exe 目录，默认 ``BASE/lib``，带多候选回退。
- ``WORKSPACE``     临时工作目录，懒创建，不再在 import 期建目录。
- ``RESULT_DIR``    压缩产物目录，``WORKSPACE/result``。
- ``SETTINGS_FILE`` 用户配置文件，``<用户目录>/settings.json``。

workspace 保留 ``wowrkspace`` 的历史拼写（老用户目录/外部脚本可能依赖），
位置从「CWD 相对」改为 ``%LOCALAPPDATA%/imgtobase64/``，
避免「换个目录启动就崩」和「打包后写入安装目录被拒」两类问题。

**便携模式**：如果 exe 同级存在名为 ``data`` 的目录，则配置与 workspace
全部落到 ``<exe目录>/data/``，整个文件夹拷到任意位置都能用（U 盘、任意盘符、
中文/空格路径均可）。源码运行不受影响。

配置文件放在 workspace **同级**而不是内部：workspace 是临时目录，
随时可能被清空，用户配置不能跟着丢。
"""

import os
import sys
from pathlib import Path
from typing import List, Optional

#: 便携模式标记目录名（放在 exe 同级即启用）
PORTABLE_DIR_NAME = "data"

#: 外部工具必需文件，用于判定某个候选 lib 目录是否真的可用
_LIB_SENTINEL = "cwebp.exe"


def _exe_dir() -> Optional[Path]:
    """打包后 exe 所在目录；源码运行返回 None。"""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


def _resolve_base() -> Path:
    """工具根目录：打包后取解包目录，源码运行取 src/ 的上一级。"""
    if getattr(sys, "frozen", False):
        # PyInstaller onedir: sys._MEIPASS 指向 <exe目录>/_internal
        # PyInstaller onefile: 指向临时解包目录
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return _exe_dir()
    return Path(__file__).resolve().parent.parent


def _resolve_lib_dir() -> Path:
    """定位外部工具目录，按候选顺序取第一个真的含有 cwebp.exe 的。

    正常情况下就是 ``BASE/lib``（onedir 下即 ``_internal/lib``）。
    额外的候选是为了容忍两种手工部署方式：

    1. 把 ``_internal/lib`` 整个摊平到 exe 同级（``<exe>/lib``）；
    2. 把 ``lib`` 放在 exe 的上一级（``<exe>/../lib``）。

    全部落空时仍返回 ``BASE/lib``，让 ``tool()`` 报出可读的缺失路径。
    """
    candidates = [BASE / "lib"]

    exe_dir = _exe_dir()
    if exe_dir is not None:
        candidates += [
            exe_dir / "lib",
            exe_dir / "_internal" / "lib",
            exe_dir.parent / "lib",
        ]

    for candidate in candidates:
        if (candidate / _LIB_SENTINEL).is_file():
            return candidate
    return candidates[0]


def _portable_root() -> Optional[Path]:
    """便携模式根目录：exe 同级存在 ``data`` 目录时返回它。"""
    exe_dir = _exe_dir()
    if exe_dir is None:
        return None
    candidate = exe_dir / PORTABLE_DIR_NAME
    return candidate if candidate.is_dir() else None


def _resolve_workspace_root() -> Path:
    """工作目录根。优先级：环境变量 > 便携目录 > LOCALAPPDATA > 家目录。"""
    override = os.environ.get("IMGTOBASE64_WORKSPACE")
    if override:
        return Path(override).expanduser()

    portable = _portable_root()
    if portable is not None:
        return portable

    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / "imgtobase64"
    return Path.home() / ".imgtobase64"


BASE = _resolve_base()
LIB_DIR = _resolve_lib_dir()
WORKSPACE = _resolve_workspace_root() / "wowrkspace"  # 历史拼写，勿改
RESULT_DIR = WORKSPACE / "result"
SETTINGS_FILE = _resolve_workspace_root() / "settings.json"


def is_portable() -> bool:
    """当前是否处于便携模式（配置与临时文件都在 exe 同级 data/）。"""
    return _portable_root() is not None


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


def missing_tools() -> List[str]:
    """返回缺失的外部工具名列表（空列表 = 工具链完整）。

    GUI 启动时用它做一次性自检，避免用户点到「转换」才发现少了 dll/exe。
    """
    required = ("cwebp.exe", "gif2webp.exe", "nconvert.exe", "pngquant.exe")
    return [name for name in required if not (LIB_DIR / name).is_file()]


def main():
    """自检：打印所有解析结果与工具链完整性。"""
    print(f"BASE          = {BASE}")
    print(f"LIB_DIR       = {LIB_DIR}")
    print(f"WORKSPACE     = {WORKSPACE}")
    print(f"RESULT_DIR    = {RESULT_DIR}")
    print(f"SETTINGS_FILE = {SETTINGS_FILE}")
    print(f"portable      = {is_portable()}")

    absent = missing_tools()
    if absent:
        print(f"缺失工具：{', '.join(absent)}")
        return 1
    print("工具链完整")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
