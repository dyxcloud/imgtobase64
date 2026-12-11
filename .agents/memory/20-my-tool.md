# 20 · 编排层（my_tool.py）

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 核对）
> 上游：[10-gui](10-gui.md)。下游：[30-downloader](30-downloader.md)、[40-size-reduce](40-size-reduce.md)、[50-image-mapping](50-image-mapping.md)、[70-paths](70-runtime-paths-and-packaging.md)

## 对外契约

```python
convert_file(source_path, mode=0, small_opt=1, with_md=0) -> (结果字符串, 状态文本)
convert_url(url,        mode=0, small_opt=1, with_md=0) -> (结果字符串, 状态文本)
```

- 成功：`(data URI 或 md 包装串, "img_size 0.68k to 0.08k")` / `"nochange 0.68k"`
- 失败：`("", "中文错误说明")` —— **不抛异常给 GUI**

## mode 与 small_opt 的语义（本轮修复的核心冲突）

| 参数 | 含义 | 取值 |
|---|---|---|
| `mode` | **输出格式**，用户显式选择 | 0 不压缩 / 1 webp / 2 png |
| `small_opt` | **独立画质开关**（GUI 的「小图轻压缩(<60k)」） | 0 / 1 |

master 的错误写法：

```python
if if_auto and size < 60k:
    index = 0        # 用户选的格式被静默吞掉
```

现在：小图**仍按用户选的格式输出**，只是换更保守的质量参数。
判据 `_should_relax_quality(small_opt, size_bytes)` = `bool(small_opt) and size < 60*1024`。

## 两条链路

### convert_file

```
文件不存在 → ("", "文件不存在：<basename>")
mode == 0 → _base64_of_file(源) [+ md] → "nochange <size>"
mode 1/2  → _compress_and_encode(...)
```

### convert_url

```
downloader.fetch(url)  → (bytes, 文件名)
mode == 0 → _base64_of_bytes(data, 文件名) [+ md]
mode 1/2  → 落盘到 WORKSPACE/<ns>_<文件名> → _convert(..., cleanup=(该路径,))
```

`cleanup` 里的文件在 `_convert` 的 `finally` 里删除，**失败也删**。

## _compress_and_encode

```python
target_suffix = image_mapping.OUTPUT_FORMATS[mode]        # 1→.webp 2→.png
result_path = RESULT_DIR / f"{stem}_{time.time_ns()}{target_suffix}"   # 唯一名
produced = size_reduce.compression(str(source_path), str(result_path), is_to_png, small)
result_line = _base64_of_file(produced)
finally: os.remove(result_path)     # 产物读完即删，不留垃圾
```

用 `time.time_ns()` 而不是秒级时间戳：同一秒内连续转两张同名的图不会互相覆盖。

## base64 与 md 包装

`_base64_of_file()` / `_base64_of_bytes()` 都先 `Path(name).suffix.lower()` 再查
`image_mapping.BASE64_HEADERS`，查不到抛 `ConvertError("不支持的图片格式：…")`。
（master 是裸 `dict[...]`，`.jpeg`/`.PNG` 直接 KeyError 崩到 GUI。）

`_wrap_markdown()`：

- 无 url → `![name](data:...)`
- 有 url → `[![name](data:...)](url)`（套一层外链）

## 错误处理

```python
except (ConvertError, size_reduce.CompressionError, OSError) as exc:
    return "", str(exc)
```

三类都收敛成「空结果 + 中文说明」，GUI 只负责显示。**格式不匹配属于预期情况**，
不该弹窗打断用户。
