# 50 · 映射表（image_mapping.py）

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 核对）
> 消费者：[10-gui](10-gui.md)（文件对话框过滤器）、[30-downloader](30-downloader.md)（MIME→后缀）、
> [20-my-tool](20-my-tool.md)（后缀→data URI 头）、[40-size-reduce](40-size-reduce.md)（png 魔数）

本模块是**纯数据表**，无函数、无 I/O。全部风险都在「表与表之间不一致」。

## 四份数据

| 名称 | 形态 | 消费者 |
|---|---|---|
| `EXTENSIONS` | 10 项元组：`.jpg .jpeg .png .gif .ico .bmp .webp .tif .tiff .svg` | **唯一来源**，`SELECT_FILE_TYPES` 由它派生 |
| `SELECT_FILE_TYPES` | `";".join("*" + ext for ext in EXTENSIONS)` | GUI 的 `askopenfilename(filetypes=…)` |
| `CONTENT_TYPES` | MIME → 后缀（13 项） | downloader 推断扩展名 |
| `BASE64_HEADERS` | 后缀 → `data:image/…;base64,`（10 项） | `my_tool._base64_of_file` / `_base64_of_bytes` |
| `OUTPUT_FORMATS` | `{1: ".webp", 2: ".png"}` | `my_tool._compress_and_encode` |
| `PNG_MAGIC` | `"89504E47"`（大写） | `size_reduce.is_png_file` |

**`file_headers`（46 项魔数表）已删除**：全项目零引用，且表内前缀不等长、大小写混排，
一旦启用会互相吞（`D0CF11` / `D0CF11E0` 这类）。需要魔数嗅探时用 `PNG_MAGIC` 的模式。

## 历史崩溃点（已修复，勿回退）

master 上 `_base64_getheader` 是裸字典取值，未命中直接 `KeyError` 崩到 GUI。实测：

| 文件名 | master | 现在 |
|---|---|---|
| `probe.png` / `probe.tiff` | ✅ | ✅ |
| `probe.jpeg` | ❌ `KeyError: '.jpeg'`（表里漏了） | ✅ |
| `probe.JPG` / `.JPEG` / `.PNG` | ❌ `KeyError`（大小写敏感） | ✅ |

修法（已落地）：

```python
# my_tool._base64_of_file
suffix = Path(file_path).suffix.lower()          # ← 统一小写
header = image_mapping.BASE64_HEADERS.get(suffix)  # ← get 而非 []
if header is None:
    raise ConvertError(f"不支持的图片格式：{suffix or '(无后缀)'}")
```

`.jpeg` 也已补进 `BASE64_HEADERS`。

## 大小写约定（易错）

`PNG_MAGIC = "89504E47"` 是**大写**；`is_png_file()` 用 `head.hex().upper()` 后再比较，一致。
新增任何 hex 常量时：**表内大写、比较前 `.upper()`**。

## 修改清单（新增一种图片格式时）

1. `EXTENSIONS` 加 `.xxx`（`SELECT_FILE_TYPES` 自动跟随，GUI 才能选到）；
2. `BASE64_HEADERS` 加 `.xxx` 与正确的 MIME（否则 `ConvertError`）；
3. `CONTENT_TYPES` 加对应 MIME → `.xxx`（URL 下载才能推断对，非必需但应做）；
4. 确认该格式在压缩链路能走通：`CWEBP_DECODABLE` 之外的格式会自动走 nconvert 中转，
   但 nconvert 得真能读（看 `lib/Formats.txt` 或直接实测）；
5. 跑 `python tools/selfcheck.py`（`test_formats` 会对 `EXTENSIONS` 里的每种格式跑三档位）。
