"""编排层：档位判断 → 落盘 → 调压缩 → base64 → 可选 md 包装。

对外只暴露两个函数，返回 ``(结果字符串, 状态文本)``：

- ``convert_file(source_path, mode, small_opt, with_md)``
- ``convert_url(url, mode, small_opt, with_md)``

``mode`` 是**输出格式**，由用户显式选择：

=====  ==========================================
mode   含义
=====  ==========================================
0      不压缩，原样转 base64
1      压缩至 webp
2      压缩至 png
=====  ==========================================

``small_opt`` 是**独立的画质档位开关**（GUI 上的「小于 60k 不压缩」），
它只影响压缩强度，**不再把 mode 改成 0**。这是 master 上最主要的语义冲突：

    master: if if_auto and size < 60k: index = 0   # 用户选的格式被静默吞掉

现在的行为：小图仍按用户选的格式输出，只是换用更保守的质量参数
（见 ``size_reduce.WEBP_QUALITY_SMALL`` / ``PNG_QUALITY_SMALL``）。

失败处理：压缩链路的任何异常都不再抛给 GUI 弹窗，而是返回
``("", 错误说明)``，由 GUI 写在按钮文本上。格式不匹配属于预期内的
「这个源做不了这个目标格式」，不该打断操作。
"""

import os
import time
from base64 import b64encode
from pathlib import Path

from src import downloader, image_mapping, paths, size_reduce

# 「小于这个体积就换用保守质量档位」的阈值
SMALL_FILE_THRESHOLD = 60 * 1024


class ConvertError(RuntimeError):
    """转换失败（含可预期的格式不匹配）。"""


def _base64_of_file(file_path):
    """读文件转 data URI；后缀缺失/未知时抛 ConvertError。"""
    suffix = Path(file_path).suffix.lower()
    header = image_mapping.BASE64_HEADERS.get(suffix)
    if header is None:
        raise ConvertError(f"不支持的图片格式：{suffix or '(无后缀)'}")
    with open(file_path, "rb") as handle:
        data = b64encode(handle.read()).decode("ascii")
    return header + data


def _base64_of_bytes(data, filename):
    suffix = Path(filename).suffix.lower()
    header = image_mapping.BASE64_HEADERS.get(suffix)
    if header is None:
        raise ConvertError(f"不支持的图片格式：{suffix or '(无后缀)'}")
    return header + b64encode(data).decode("ascii")


def _wrap_markdown(result_line, img_name, url=None):
    """按 GUI 的 md 开关包装；带 url 时套一层外链。"""
    if url is None:
        return f"![{img_name}]({result_line})"
    return f"[![{img_name}]({result_line})]({url})"


def _humanize(size_bytes):
    return f"{size_bytes / 1024.0:.2f}k"


def _should_relax_quality(small_opt, size_bytes):
    """是否换用保守质量档位（只放松质量，不改变格式）。"""
    return bool(small_opt) and size_bytes < SMALL_FILE_THRESHOLD


def _compress_and_encode(source_path, img_name, mode, small, with_md, url=None):
    """把已落盘的源文件压到目标格式再编码。调用方负责清理 source_path。"""
    target_suffix = image_mapping.OUTPUT_FORMATS[mode]
    is_to_png = mode == 2

    paths.ensure_workspace()
    # 唯一名：避免同一秒内两次转换互相覆盖
    result_path = paths.RESULT_DIR / (
        f"{Path(img_name).stem}_{time.time_ns()}{target_suffix}"
    )

    size_before = os.path.getsize(source_path)
    try:
        produced = size_reduce.compression(
            str(source_path), str(result_path), is_to_png, small
        )
        result_line = _base64_of_file(produced)
        status = (
            f"img_size {_humanize(size_before)} to {_humanize(os.path.getsize(produced))}"
        )
    finally:
        try:
            os.remove(result_path)
        except OSError:
            pass

    if with_md:
        result_line = _wrap_markdown(result_line, img_name, url)
    return result_line, status


def _convert(source_path, img_name, mode, small_opt, with_md, url=None, cleanup=()):
    """两条链路的公共实现。``cleanup`` 里的文件在结束时一定会被删除。"""
    try:
        if mode not in (0, 1, 2):
            raise ConvertError(f"未知的输出档位：{mode}")

        size_bytes = os.path.getsize(source_path)
        size_text = _humanize(size_bytes)

        if mode == 0:
            result_line = _base64_of_file(source_path)
            if with_md:
                result_line = _wrap_markdown(result_line, img_name, url)
            return result_line, f"nochange {size_text}"

        small = _should_relax_quality(small_opt, size_bytes)
        return _compress_and_encode(
            source_path, img_name, mode, small, with_md, url
        )
    finally:
        for path in cleanup:
            try:
                os.remove(path)
            except OSError:
                pass


def convert_file(source_path, mode=0, small_opt=1, with_md=0):
    """本地图片转换。

    :return: ``(结果字符串, 状态文本)``；失败时结果为空串
    """
    source_path = str(source_path)
    if not os.path.isfile(source_path):
        return "", f"文件不存在：{os.path.basename(source_path)}"

    img_name = os.path.basename(source_path)
    try:
        return _convert(source_path, img_name, mode, small_opt, with_md)
    except (ConvertError, size_reduce.CompressionError, OSError) as exc:
        return "", str(exc)


def convert_url(url, mode=0, small_opt=1, with_md=0):
    """网络图片转换。抓取后落盘到 workspace，转换完即删。

    :return: ``(结果字符串, 状态文本)``；失败时结果为空串
    """
    if mode not in (0, 1, 2):
        return "", f"未知的输出档位：{mode}"

    try:
        data, img_name = downloader.fetch(url)
    except downloader.DownloadError as exc:
        return "", str(exc)

    size_text = _humanize(len(data))
    if mode == 0:
        try:
            result_line = _base64_of_bytes(data, img_name)
        except ConvertError as exc:
            return "", str(exc)
        if with_md:
            result_line = _wrap_markdown(result_line, img_name, url)
        return result_line, f"nochange {size_text}"

    paths.ensure_workspace()
    source_path = paths.WORKSPACE / f"{time.time_ns()}_{img_name}"
    try:
        with open(source_path, "wb") as handle:
            handle.write(data)
        return _convert(
            str(source_path),
            img_name,
            mode,
            small_opt,
            with_md,
            url=url,
            cleanup=(str(source_path),),
        )
    except (ConvertError, size_reduce.CompressionError, OSError) as exc:
        return "", str(exc)


def main():
    """手工自检：三档位各转一次，打印结果长度与状态。"""
    import sys

    if len(sys.argv) < 2:
        print("用法：python -m src.my_tool <图片路径或URL>")
        return
    target = sys.argv[1]
    is_url = target.lower().startswith(("http://", "https://"))
    for mode in (0, 1, 2):
        if is_url:
            result, status = convert_url(target, mode, 1, 0)
        else:
            result, status = convert_file(target, mode, 1, 0)
        print(f"mode={mode} len={len(result)} status={status}")


if __name__ == "__main__":
    main()
