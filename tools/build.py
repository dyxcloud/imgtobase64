"""打包脚本：跑 PyInstaller 并把产物整理成可直接分发的形态。

用法::

    python tools/build.py            # 打包 + 清理 + 自检
    python tools/build.py --no-check # 只打包，不跑 selfcheck

为什么需要这个脚本（而不是直接 ``pyinstaller imgtobase64.spec``）：

PyInstaller 的 onedir 流程会先在 ``build/<name>/`` 里生成一个**中间 exe**，
再由 COLLECT 阶段把它和 ``_internal/`` 一起复制到 ``dist/<name>/``。
中间 exe 旁边**没有** ``_internal/``，双击它必然报::

    Failed to load Python DLL
    ...\\build\\imgtobase64\\_internal\\python312.dll
    LoadLibrary: 找不到指定的模块。

这是 PyInstaller 的已知形态，不是本项目 bug，但极易误伤——用户看到
``build/imgtobase64/imgtobase64.exe`` 就以为是成品。

本脚本在打包成功后**删除**那个中间 exe（连同 build 目录里的散落文件），
让 ``build/`` 里不再有任何可被误双击的东西；真正的产物只有
``dist/imgtobase64/imgtobase64.exe``。
"""

import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC = REPO_ROOT / "imgtobase64.spec"
BUILD_DIR = REPO_ROOT / "build"
DIST_DIR = REPO_ROOT / "dist"
PRODUCT_NAME = "imgtobase64"
FINAL_EXE = DIST_DIR / PRODUCT_NAME / f"{PRODUCT_NAME}.exe"


def _run_pyinstaller() -> int:
    cmd = [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", str(SPEC)]
    print(f"[build] {' '.join(cmd)}")
    return subprocess.call(cmd, cwd=str(REPO_ROOT))


def _purge_intermediate_exe() -> None:
    """删掉 build/ 里的中间 exe，杜绝「双击错文件」。

    PyInstaller 每次都会重新生成它，所以删除是安全的——它只是
    COLLECT 阶段的输入副本，dist/ 里已有完整产物。
    """
    stale = BUILD_DIR / PRODUCT_NAME / f"{PRODUCT_NAME}.exe"
    if stale.is_file():
        stale.unlink()
        print(f"[build] 已删除中间产物（勿双击）：{stale.relative_to(REPO_ROOT)}")


def _verify_product() -> bool:
    """确认最终产物齐全：exe + _internal/lib 下的 4 个外部工具。"""
    if not FINAL_EXE.is_file():
        print(f"[build] 失败：找不到 {FINAL_EXE.relative_to(REPO_ROOT)}")
        return False

    lib_dir = DIST_DIR / PRODUCT_NAME / "_internal" / "lib"
    required = ("cwebp.exe", "gif2webp.exe", "nconvert.exe", "pngquant.exe")
    absent = [name for name in required if not (lib_dir / name).is_file()]
    if absent:
        print(f"[build] 失败：产物缺少外部工具 {', '.join(absent)}（应位于 {lib_dir}）")
        return False

    if not (lib_dir / "plugins").is_dir():
        print(f"[build] 警告：{lib_dir / 'plugins'} 不存在，svg 解码会失败")

    size_mb = FINAL_EXE.stat().st_size / (1024 * 1024)
    print(f"[build] 产物就绪：{FINAL_EXE.relative_to(REPO_ROOT)}（{size_mb:.1f} MB）")
    return True


def _run_selfcheck() -> bool:
    script = REPO_ROOT / "tools" / "selfcheck.py"
    print("[build] 运行全链路回归 selfcheck.py ...")
    code = subprocess.call([sys.executable, str(script)], cwd=str(REPO_ROOT))
    return code == 0


def _print_usage_notes() -> None:
    print(
        "\n"
        "运行方式（任意 CWD、任意目录、中文/空格路径均可）：\n"
        f"    {FINAL_EXE}\n"
        "\n"
        "便携模式：在 exe 同级新建一个名为 data 的空目录，\n"
        "配置与临时文件就会落到那里，整个文件夹可拷到 U 盘使用。\n"
        "\n"
        "分发时**整个 dist/imgtobase64/ 目录**一起拷贝，\n"
        "不要只拷 exe —— 它依赖同级的 _internal/。"
    )


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    skip_check = "--no-check" in argv

    code = _run_pyinstaller()
    if code != 0:
        print(f"[build] PyInstaller 失败，exit={code}")
        return code

    _purge_intermediate_exe()

    if not _verify_product():
        return 1

    if not skip_check and not _run_selfcheck():
        print("[build] 回归失败，产物不可发布")
        return 1

    _print_usage_notes()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
