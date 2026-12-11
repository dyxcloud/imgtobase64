# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。

构建::

    pyinstaller --clean --noconfirm imgtobase64.spec

产物: ``dist/imgtobase64/imgtobase64.exe``（onedir，推荐）。

为什么用 onedir 而不是 onefile：``lib/`` 里 40+ 个 dll（nconvert 插件）
在 onefile 模式下每次启动都要解包到临时目录，冷启动慢且杀软更容易误报。
onedir 下 ``paths.BASE`` 取 exe 同目录，``lib/`` 就在旁边，无需解包。

关键点：``lib/`` 必须整体打进 ``lib/lib``，且运行时通过
``src/paths.py:_resolve_base()`` 定位，绝不使用 ``..\\lib`` 这类相对 CWD 的路径。
"""

from pathlib import Path

REPO_ROOT = Path(SPECPATH).resolve()
LIB_DIR = REPO_ROOT / "lib"

a = Analysis(
    ["src/imgtobase64.py"],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # tkinter 之外无第三方运行时依赖；排除体积大户
    excludes=["pytest", "PIL", "numpy", "setuptools", "pip"],
    noarchive=False,
)

# 把 lib/ 整个目录（含 plugins/、etc/ 字体配置）挂到产物的 lib/ 下。
# 用 Tree 而不是手工 datas 元组：Tree 会递归并保留相对层级，
# 手工拼 (src, dest) 二元组在 PyInstaller 6.x 里类型不符（需要三元组）。
lib_tree = Tree(str(LIB_DIR), prefix="lib")

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="imgtobase64",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    lib_tree,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="imgtobase64",
)
