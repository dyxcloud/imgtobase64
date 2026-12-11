# 40 · 压缩层（size_reduce.py）

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 实测核对）
> 上游：[20-my-tool](20-my-tool.md)。下游：`lib/*.exe`、[50-image-mapping](50-image-mapping.md)（png 魔数）

## 决策树

```
compression(source, result, is_to_png=False, small=False)

├─ source 不存在 → FileNotFoundError("压缩时文件不存在…")
├─ paths.ensure_workspace()
├─ _stage_ascii(source, result)        # 非 ASCII 路径 → 临时 ASCII 名
├─ is_to_png = True
│   ├─ source 前 4 字节是 PNG 魔数
│   │        └─ pngquant(real_source → real_result)
│   └─ 否则
│            ├─ nconvert(real_source) → <real_result stem>_nconv.png
│            └─ pngquant(<nconv.png> → real_result)
└─ is_to_png = False
    ├─ 后缀 in CWEBP_DECODABLE → gif2webp(若 .gif) / cwebp
    └─ 否则（典型 .svg）→ nconvert → cwebp

finally: 删 intermediate 与所有 staged 临时文件
real_result != result 时 → shutil.copyfile 搬回调用方要的路径
最后：result 不存在或为 0 字节 → CompressionError
```

## 四条命令模板

全部 `subprocess.run(列表参数, cwd=LIB_DIR, capture_output=True, timeout=120)`，
**检查 returncode**，非 0 时把 stderr 前 400 字符带进异常。

| 工具 | 参数 | 说明 |
|---|---|---|
| cwebp | `-q 30 -m 6 -mt [-size 70000] <src> -o <dst>` | `small=True` 时 `-q 75` 且不加 `-size`；**`-size` 仅在源图大于 70000B 时才传** |
| gif2webp | `-mixed -q 30 -m 6 -mt <src> -o <dst>` | `small=True` 时 `-q 75` |
| nconvert | `-out png -o <dst> <src>` | **显式 `-o`**，不再靠推文件名 |
| pngquant | `--force --strip --ordered --speed 1 --quality 20-60 <src> -o <dst>` | `small=True` 时 `--quality 65-85` |

### ⚠️ `-size` 必须条件化（体积反而变大的元凶）

cwebp 的 `-size N` 语义是「尽量接近 N 字节」，**不是上限**。源图本身比 N 小时，
它会把结果**撑大**去凑目标。实测（同一 cwebp，只改是否传 `-size`）：

| 图片 | 源 | `-q30 -size 70000` | `-q30`（不传） |
|---|---:|---:|---:|
| 34KB 截图 | 34127B | **43080B（变大 26%）** | 12092B |
| 150KB 复杂图 | 150115B | 69394B | 74596B |
| 3KB 小图 | 3187B | 2276B | 1830B |

现在的实现：

```python
if target_bytes and os.path.getsize(source) > target_bytes:
    args += ["-size", str(target_bytes)]
```

即**只在源图大于目标体积时才传**。修复后三类图（小截图 30KB / 大截图 103KB / 复杂照片 153KB）
全部正常变小，无一变大。详见 `docs/image-lib-selection-report.md` §1.4。

质量常量集中在文件顶部：`WEBP_QUALITY=30` / `WEBP_TARGET_BYTES=70000` / `PNG_QUALITY="20-60"`，
小图档 `WEBP_QUALITY_SMALL=75` / `WEBP_TARGET_BYTES_SMALL=0` / `PNG_QUALITY_SMALL="65-85"`。

## 格式支持矩阵（实测，全绿）

| 输入 | 档位 1（webp） | 档位 2（png） |
|---|---|---|
| png / jpg / bmp / tif / webp / ico | ✅ cwebp | ✅ nconvert → pngquant |
| gif | ✅ gif2webp `-mixed` | ✅ nconvert 取首帧 → pngquant |
| svg | ✅ nconvert → cwebp | ✅ nconvert → pngquant |

master 上「svg/ico 选 webp 必失败」的问题已在 dev 修复：`CWEBP_DECODABLE` 集合外的一律先走 nconvert。

## 中文路径处理（本次新增）

`pngquant` 与部分版本的 `nconvert` 不接受非 ASCII 文件名。`_stage_ascii()` 的策略：

- 源路径含中文 → `shutil.copyfile` 到 `WORKSPACE/stage_in_<pid>_<seq><源后缀>`；
- 目标路径含中文 → 改写为 `WORKSPACE/stage_out_<pid>_<seq><目标后缀>`，成功后搬回。

判据是 `_has_non_ascii()`（`str(text).encode("ascii")` 抛 `UnicodeEncodeError`）。
实测中文目录 + 中文文件名三档位全通过。

## 依赖外部 DLL

`lib/vcomp120.dll` **不是冗余**：nconvert 缺它会以 `exit=3221225781`
（`0xC0000139 STATUS_ENTRYPOINT_NOT_FOUND`）失败。删之前务必跑 `tools/selfcheck.py`。

## nconvert 插件目录

`lib/plugins/` 是 nconvert 的解码插件，运行时靠 `cwd=LIB_DIR` 就近加载：

- NConvert 7.301 自带：`avif/heif/jpegxl/webp/x265/aom/dav1d/openjp2` 等 13 个 dll；
- 另需保留 master 时代的 rsvg 系列（`librsvg-2-2.dll`、`rsvg-convert.exe`、cairo/pango/glib 一整套）
  ——**svg 解码依赖它**。两套合并共 41 个文件，缺任一套会丢掉对应格式。

## 责任边界

| 谁 | 负责 |
|---|---|
| `size_reduce` | 保证产物存在且非空；清理自己的中间文件与 staged 临时文件 |
| 调用方 `my_tool` | 建目录、落盘源件、读取产物、删除源件与产物 |
| GUI | 只展示状态文本 |

改压缩参数 → 只动本文件顶部常量；**不要**在 `my_tool` 里再拼一份命令。
