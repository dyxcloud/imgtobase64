"""命令行入口。

用法::

    python -m src.imgtobase64              # 启动 GUI
    python bin/imgtobase64.py              # 同样启动 GUI
    python -m src.imgtobase64 <图片或URL>   # 无 GUI 自检：三档位各转一次

模块化入口的好处：不需要依赖「在仓库根目录运行」，也不需要
``sys.path`` 手工修补，PyInstaller 也能直接以模块为入口打包。
"""

import sys
from pathlib import Path


def _ensure_importable():
    """允许直接 ``python bin/imgtobase64.py`` 运行（把仓库根加入 sys.path）。"""
    repo_root = Path(__file__).resolve().parent.parent
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))


def main(argv=None):
    _ensure_importable()
    argv = list(sys.argv[1:] if argv is None else argv)

    if argv:
        from src import my_tool

        target = argv[0]
        is_url = target.lower().startswith(("http://", "https://"))
        for mode in (0, 1, 2):
            if is_url:
                result, status = my_tool.convert_url(target, mode, 1, 0)
            else:
                result, status = my_tool.convert_file(target, mode, 1, 0)
            print(f"mode={mode} len={len(result)} status={status}")
        return 0

    from src import gui_starter

    gui_starter.run_gui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
