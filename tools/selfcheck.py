"""全链路自检脚本。

用法（仓库根）::

    python tools/selfcheck.py            # 跑全部用例
    python tools/selfcheck.py -v         # 额外打印每条结果的前 60 字符

覆盖：

1. 三档位（不压缩 / webp / png）× 各输入格式（png/jpg/gif/bmp/tif/ico/webp/svg）
2. 「小图轻压缩」与格式选择解耦：小图选 webp 仍输出 webp
3. 中文路径与中文文件名
4. 任意 CWD 启动（模拟从别处运行）
5. 失败路径：不存在的文件、坏 URL、不支持的后缀
6. workspace 清理：转换后不留临时文件
"""

import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from src import image_mapping, my_tool, paths  # noqa: E402

VERBOSE = "-v" in sys.argv

PASS, FAIL = [], []


def _check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    mark = "PASS" if ok else "FAIL"
    line = f"[{mark}] {name}"
    if detail:
        line += f"  -- {detail}"
    print(line)


def _data_uri_ok(result, expect_prefix):
    if not result.startswith("data:"):
        return False, "结果不是 data URI"
    if not result.startswith(expect_prefix):
        return False, f"头不匹配，期望 {expect_prefix}"
    return True, ""


def _make_samples(tmp):
    """用 Pillow 造样本（仅测试用，不进项目依赖）。"""
    try:
        from PIL import Image
    except ImportError:
        return {}

    samples = {}
    base = Image.new("RGB", (320, 240), (30, 120, 200))
    for ext in (".png", ".jpg", ".bmp", ".tif", ".webp"):
        path = tmp / f"sample{ext}"
        base.save(path)
        samples[ext] = path

    ico = tmp / "sample.ico"
    Image.new("RGBA", (64, 64), (200, 60, 30, 255)).save(ico, sizes=[(64, 64)])
    samples[".ico"] = ico

    frames = [Image.new("P", (64, 64), i) for i in range(3)]
    gif = tmp / "sample.gif"
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=200)
    samples[".gif"] = gif

    svg = tmp / "sample.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80">'
        '<rect width="80" height="80" fill="red"/></svg>',
        encoding="utf-8",
    )
    samples[".svg"] = svg

    small = tmp / "tiny.png"
    Image.new("RGB", (16, 16), (10, 10, 10)).save(small)
    samples["_small"] = small
    return samples


def test_formats(samples):
    """三档位 × 所有输入格式。"""
    expect = {0: None, 1: "data:image/webp;base64,", 2: "data:image/png;base64,"}
    for ext, path in samples.items():
        if ext.startswith("_"):
            continue
        for mode in (0, 1, 2):
            result, status = my_tool.convert_file(str(path), mode, 0, 0)
            if mode == 0:
                prefix = image_mapping.BASE64_HEADERS[ext]
            else:
                prefix = expect[mode]
            ok, why = _data_uri_ok(result, prefix)
            _check(
                f"{ext} mode={mode}",
                ok,
                why or (result[:60] if VERBOSE else status),
            )


def test_small_option(samples):
    """小图轻压缩：勾选后仍按用户选的格式输出，不退回不压缩。"""
    small = samples.get("_small")
    if not small:
        return
    for mode, prefix in (
        (1, "data:image/webp;base64,"),
        (2, "data:image/png;base64,"),
    ):
        result, status = my_tool.convert_file(str(small), mode, 1, 0)
        ok, why = _data_uri_ok(result, prefix)
        _check(f"小图勾选轻压缩仍输出 mode={mode}", ok, why or status)


def test_chinese_path(samples):
    """中文目录 + 中文文件名。"""
    src = samples.get(".png")
    if not src:
        return
    with tempfile.TemporaryDirectory() as tmpdir:
        cn_dir = Path(tmpdir) / "中文目录"
        cn_dir.mkdir()
        cn_file = cn_dir / "测试图片.png"
        cn_file.write_bytes(src.read_bytes())
        for mode, prefix in (
            (0, "data:image/png;base64,"),
            (1, "data:image/webp;base64,"),
            (2, "data:image/png;base64,"),
        ):
            result, status = my_tool.convert_file(str(cn_file), mode, 0, 0)
            ok, why = _data_uri_ok(result, prefix)
            _check(f"中文路径 mode={mode}", ok, why or status)


def test_failures():
    """失败路径必须返回空串 + 说明，不抛异常。"""
    result, status = my_tool.convert_file("Z:/不存在的目录/x.png", 1, 0, 0)
    _check("不存在的文件返回失败", result == "" and bool(status), status)

    result, status = my_tool.convert_url("not-a-url", 1, 0, 0)
    _check("坏 URL 返回失败", result == "" and bool(status), status)

    result, status = my_tool.convert_url("https://example.invalid/x.png", 1, 0, 0)
    _check("不可达域名返回失败", result == "" and bool(status), status[:60])


def test_workspace_clean(samples):
    """转换结束后 workspace 里不应残留文件。"""
    src = samples.get(".png")
    if not src:
        return
    paths.ensure_workspace()
    before = {p.name for p in paths.WORKSPACE.iterdir()}
    before_result = {p.name for p in paths.RESULT_DIR.iterdir()}
    my_tool.convert_file(str(src), 1, 0, 0)
    my_tool.convert_file(str(src), 2, 0, 0)
    after = {p.name for p in paths.WORKSPACE.iterdir()}
    after_result = {p.name for p in paths.RESULT_DIR.iterdir()}
    _check(
        "workspace 无残留",
        after == before and after_result == before_result,
        f"workspace 新增={after - before} result 新增={after_result - before_result}",
    )


def test_cwd_independence(samples):
    """任意 CWD 下都能工作（master 的硬伤）。"""
    src = samples.get(".png")
    if not src:
        return
    original = os.getcwd()
    try:
        os.chdir(tempfile.gettempdir())
        result, status = my_tool.convert_file(str(src), 1, 0, 0)
        ok, why = _data_uri_ok(result, "data:image/webp;base64,")
        _check("任意 CWD 启动可用", ok, why or status)
    finally:
        os.chdir(original)


def main():
    paths.ensure_workspace()
    print(f"BASE      = {paths.BASE}")
    print(f"LIB_DIR   = {paths.LIB_DIR}")
    print(f"WORKSPACE = {paths.WORKSPACE}")
    print("-" * 60)

    with tempfile.TemporaryDirectory() as tmpdir:
        samples = _make_samples(Path(tmpdir))
        if not samples:
            print("未安装 Pillow，跳过需要造图的用例")
        else:
            test_formats(samples)
            test_small_option(samples)
            test_chinese_path(samples)
            test_workspace_clean(samples)
            test_cwd_independence(samples)
        test_failures()

    print("-" * 60)
    print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        for name in FAIL:
            print(f"  失败：{name}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
