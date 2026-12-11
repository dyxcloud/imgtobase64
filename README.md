## imgtobase64

将本地或网络图片压缩并转为 base64 图片链接（data URI），可选包一层 Markdown，并写入系统剪贴板。

Windows 桌面小工具，界面是 tkinter 单窗口，压缩全部依赖仓库内 `lib/` 的 4 个外部 exe。

### 运行

```bash
python -m src.imgtobase64          # 启动 GUI（推荐）
python bin/imgtobase64.py          # 等价的历史入口
python -m src.imgtobase64 a.png    # 无 GUI 自检：三档位各转一次
```

工作目录不再是「相对 CWD」，而是 `%LOCALAPPDATA%\imgtobase64\wowrkspace`（保留历史拼写），
因此**从任何目录启动都能正常工作**。需要改位置时设置环境变量 `IMGTOBASE64_WORKSPACE`。

### 支持的输入格式

`.jpg` `.jpeg` `.png` `.gif` `.ico` `.bmp` `.webp` `.tif` `.tiff` `.svg`

### 输出档位（由用户显式选择）

| 档位 | 含义 | 链路 |
|---|---|---|
| 不压缩 | 原样转 base64 | 无外部工具 |
| 压缩至 webp | 有损 webp | gif → `gif2webp`；其他 → `cwebp`；svg → `nconvert` → `cwebp` |
| 压缩至 png | 8bit 调色板 png | png → `pngquant`；其他 → `nconvert` → `pngquant` |

「小图轻压缩(<60k)」是**独立的画质开关**：勾选后小于 60KB 的图仍按你选的格式输出，
只是换用更保守的质量参数（webp q=75、png quality=65-85），不会偷偷把格式改成「不压缩」。

### 使用工具库

| 工具 | 版本 | 用途 |
|---|---|---|
| `lib/cwebp.exe` | libwebp 1.6.0 | 位图 → webp |
| `lib/gif2webp.exe` | libwebp 1.6.0 | 动图 → 动图 webp |
| `lib/pngquant.exe` | pngquant 2.17.0 | png → 8bit 调色板 png |
| `lib/nconvert.exe` | NConvert 7.301 (x64) | 任意格式 → png；svg 通道 |
| `lib/plugins/` | NConvert 7.301 + rsvg 2.40.16 | nconvert 的解码插件（含 svg） |

原始安装包存档在 `need_tools/`。

### 自检

```bash
python tools/selfcheck.py       # 48 项：三档位×8 格式、小图档位、中文路径、任意 CWD、失败路径、无残留、代理配置
```

### 打包

```bash
python tools/build.py          # 推荐：打包 + 删中间产物 + 产物校验 + 回归
python tools/build.py --no-check   # 只打包
```

入口在 `src/`，且必须携带 `lib/`。spec 已处理 `lib` 的打包路径：
运行时 `paths.BASE` 取 `sys._MEIPASS`（onefile）或 exe 同目录（onedir），
**不再用 `..\lib`**。

产物只有 `dist/imgtobase64/imgtobase64.exe`（整个 `dist/imgtobase64/` 目录一起分发）。
`build/imgtobase64/imgtobase64.exe` 是 PyInstaller 的中间副本，旁边没有 `_internal/`，
双击必报 `Failed to load Python DLL` —— `tools/build.py` 打包后会删掉它。

便携模式：在 exe 同级新建空目录 `data`，配置与临时文件就落到那里，
整个文件夹可拷到 U 盘或任意盘符使用。

## TODO

1. 转换参数可配置（质量、体积上限）
