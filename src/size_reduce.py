"""外部压缩工具编排。

四个 exe 各司其职，本模块只负责**把参数拼成列表并调用**：

=============  ============================================  ==============================
工具            职责                                           触发条件
=============  ============================================  ==============================
``cwebp``      位图 → webp（有损）                            目标 webp，源能被 cwebp 解码
``gif2webp``   动图 → 动图 webp（``-mixed`` 保动画）           目标 webp，源是 gif
``pngquant``   png → 8bit 调色板 png（有损量化）               目标 png，源已是 png
``nconvert``   任意格式 → png（svg 的唯一通道，也做 webp 前置）  目标 png 且源非 png；或源是 svg 且目标 webp
=============  ============================================  ==============================

设计要点：

- **列表传参**，不经过 shell：中文路径、空格、引号都不再需要转义。
- ``cwd`` 显式设为 ``LIB_DIR``，让 nconvert 能就近找到 ``plugins/``（rsvg-convert 等）。
- 输出一律用 ``-o`` 显式指定，不再依赖工具推导文件名
  （原先 ``_convert`` 靠 ``xxx_1.png`` 猜名字，源文件名带 ``_1`` 时会拿错文件）。
- ``small=True`` 只**放松质量参数**，绝不改变输出格式——这是「小于 60k 不压缩」
  与「用户选了格式」之间的冲突修复点。
- 失败即抛异常并清理中间文件，不把临时文件留在磁盘上。
"""

import os
import shutil
from pathlib import Path
from subprocess import run

from src import image_mapping, paths

# 常规档位（大图）：把体积压到可用的下限
WEBP_QUALITY = 30
WEBP_TARGET_BYTES = 70000
PNG_QUALITY = "20-60"

# 小图档位（<60KB）：只降一点体积，尽量保画质
WEBP_QUALITY_SMALL = 75
WEBP_TARGET_BYTES_SMALL = 0  # 0 表示不施加体积上限
PNG_QUALITY_SMALL = "65-85"

# 注意 WEBP_TARGET_BYTES 只在**源图大于它**时才作为 cwebp 的 -size 传入。
# 无条件传 -size 会把小图撑大（cwebp 的 -size 语义是「尽量接近该字节数」），
# 详见 docs/image-lib-selection-report.md §1.4 与 _to_webp_direct 的注释。

# cwebp 能直接解码的输入后缀；其余（典型是 .svg）必须先经 nconvert 转 png
CWEBP_DECODABLE = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".ico", ".webp", ".ppm",
}


class CompressionError(RuntimeError):
    """外部工具执行失败或没有产出预期文件。"""


def _run(args, tool_name):
    """统一的外部进程调用；args 必须是列表。"""
    try:
        completed = run(
            args,
            cwd=str(paths.LIB_DIR),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=120,
        )
    except FileNotFoundError as exc:
        raise CompressionError(f"找不到外部工具 {tool_name}：{exc}") from exc
    except OSError as exc:
        raise CompressionError(f"启动 {tool_name} 失败：{exc}") from exc

    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise CompressionError(
            f"{tool_name} 执行失败（exit={completed.returncode}）：{detail[:400]}"
        )
    return completed


def _has_non_ascii(text):
    """路径里是否含非 ASCII 字符（中文目录/文件名）。"""
    try:
        str(text).encode("ascii")
        return False
    except UnicodeEncodeError:
        return True


def _stage_ascii(source, result):
    """把中文路径换成 workspace 下的 ASCII 临时路径。

    ``pngquant`` 与部分版本的 ``nconvert`` 不接受非 ASCII 文件名（会把
    路径按本地代码页截断后报「文件不存在」）。策略是：

    - 源路径含中文 → 复制成 ASCII 临时名作为输入；
    - 目标路径含中文 → 先写到 ASCII 临时名，成功后由调用方搬回原目标。

    :return: ``(real_source, real_result, cleanup)``，``cleanup`` 是待删文件列表
    """
    cleanup = []
    real_source = str(source)
    real_result = str(result)

    if _has_non_ascii(source):
        in_suffix = Path(source).suffix or ".bin"
        staged_in = paths.WORKSPACE / f"stage_in_{os.getpid()}_{_stage_ascii.seq}{in_suffix}"
        _stage_ascii.seq += 1
        shutil.copyfile(source, staged_in)
        cleanup.append(str(staged_in))
        real_source = str(staged_in)

    if _has_non_ascii(result):
        suffix = Path(result).suffix or ".bin"
        staged_out = paths.WORKSPACE / f"stage_out_{os.getpid()}_{_stage_ascii.seq}{suffix}"
        _stage_ascii.seq += 1
        real_result = str(staged_out)
        cleanup.append(str(staged_out))

    return real_source, real_result, cleanup


_stage_ascii.seq = 0


def _remove_quietly(*file_paths):
    for path in file_paths:
        if not path:
            continue
        try:
            os.remove(path)
        except OSError:
            pass


def is_png_file(file_path):
    """读文件头判断是否真是 png（后缀不可信）。"""
    try:
        with open(file_path, "rb") as handle:
            head = handle.read(4)
    except OSError:
        return False
    return head.hex().upper().startswith(image_mapping.PNG_MAGIC)


def _to_png_via_nconvert(source, result):
    """任意格式 → png（svg 的唯一通道）。"""
    _run(
        [paths.tool("nconvert.exe"), "-out", "png", "-o", result, source],
        "nconvert",
    )


def _to_png_via_quant(source, result, small):
    """png → 量化 png。pngquant 只吃 png。"""
    _run(
        [
            paths.tool("pngquant.exe"),
            "--force",
            "--strip",
            "--ordered",
            "--speed", "1",
            "--quality", PNG_QUALITY_SMALL if small else PNG_QUALITY,
            source,
            "-o", result,
        ],
        "pngquant",
    )


def _to_webp_direct(source, result, small):
    """cwebp / gif2webp 直接编码。"""
    if Path(source).suffix.lower() == ".gif":
        args = [
            paths.tool("gif2webp.exe"),
            "-mixed",
            "-q", str(WEBP_QUALITY_SMALL if small else WEBP_QUALITY),
            "-m", "6",
            "-mt",
            source,
            "-o", result,
        ]
        _run(args, "gif2webp")
        return

    args = [
        paths.tool("cwebp.exe"),
        "-q", str(WEBP_QUALITY_SMALL if small else WEBP_QUALITY),
        "-m", "6",
        "-mt",
    ]
    target_bytes = WEBP_TARGET_BYTES_SMALL if small else WEBP_TARGET_BYTES
    # 只在源图已经大于目标体积时才给 -size：
    # cwebp 的 -size 是「尽量接近这个字节数」，源图本身比它小时会把结果**撑大**
    # （实测 3.1KB 的截图加 -size 70000 后输出 2.3KB，不加则是 1.8KB；
    #   34KB 截图加 -size 后 43KB，不加只有 12KB）。
    if target_bytes and os.path.getsize(source) > target_bytes:
        args += ["-size", str(target_bytes)]
    args += [source, "-o", result]
    _run(args, "cwebp")


def compression(source, result, is_to_png=False, small=False):
    """压缩入口。

    :param source: 源文件绝对路径
    :param result: 目标文件绝对路径（后缀由调用方按目标格式给出）
    :param is_to_png: True 走 png 链路，False 走 webp 链路
    :param small: True 时使用「小图」质量档位（只放松质量，不改格式）
    :return: 实际产出文件路径
    :raises CompressionError: 外部工具失败或无产出
    :raises FileNotFoundError: 源文件不存在
    """
    source = str(source)
    result = str(result)
    if not os.path.isfile(source):
        raise FileNotFoundError(f"压缩时文件不存在：{source}")

    parent = os.path.dirname(result)
    if parent:
        os.makedirs(parent, exist_ok=True)

    paths.ensure_workspace()
    suffix = Path(source).suffix.lower()
    intermediate = None
    staged = []
    real_source, real_result, staged = _stage_ascii(source, result)
    try:
        if is_to_png:
            if is_png_file(real_source):
                _to_png_via_quant(real_source, real_result, small)
            else:
                intermediate = str(Path(real_result).with_name(Path(real_result).stem + "_nconv.png"))
                _to_png_via_nconvert(real_source, intermediate)
                _to_png_via_quant(intermediate, real_result, small)
        else:
            if suffix in CWEBP_DECODABLE:
                _to_webp_direct(real_source, real_result, small)
            else:
                # svg 等 cwebp 解不了的输入：先转 png 再编码
                intermediate = str(Path(real_result).with_name(Path(real_result).stem + "_nconv.png"))
                _to_png_via_nconvert(real_source, intermediate)
                _to_webp_direct(intermediate, real_result, small)

        # 目标被替换成 ASCII 临时名时，产物搬回调用方要的路径
        if real_result != result:
            shutil.copyfile(real_result, result)
    finally:
        _remove_quietly(intermediate, *staged)

    if not os.path.isfile(result) or os.path.getsize(result) == 0:
        raise CompressionError(f"压缩结果不存在或为空：{result}")
    return result


def main():
    """手工自检：把指定图片压成 webp / png 各一份。"""
    import sys

    if len(sys.argv) < 2:
        print("用法：python -m src.size_reduce <图片路径>")
        return
    sample = os.path.abspath(sys.argv[1])
    paths.ensure_workspace()
    for is_png in (False, True):
        suffix = ".png" if is_png else ".webp"
        out = str(paths.RESULT_DIR / (Path(sample).stem + "_out" + suffix))
        compression(sample, out, is_png)
        print(f"{'png' if is_png else 'webp'}: {os.path.getsize(out)} bytes → {out}")
        _remove_quietly(out)


if __name__ == "__main__":
    main()
