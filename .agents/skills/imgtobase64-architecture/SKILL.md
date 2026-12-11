---
name: imgtobase64-architecture
description: Use when working on the imgtobase64 repository — 改动或调试「图片转 base64」的 GUI、下载、压缩、打包流程；回答模块职责、调用链、路径约定；或排查「压缩结果不存在 / 找不到 cwebp / 中文路径 / 打包后不可用」这类问题时加载。给出模块地图、两条主链路、运行与验证配方，并按需路由到 .agents/memory 的分模块细节。
---

# imgtobase64 项目架构

Windows 桌面小工具：把**本地图片**或**图片 URL** 按用户选的格式压缩后转成 base64 data URI，
可选包一层 Markdown，并写入系统剪贴板。

形态：Python 3 + tkinter，**无第三方运行时依赖**；压缩能力全部来自仓库内 `lib/` 的 4 个外部 exe
（cwebp / gif2webp / nconvert / pngquant）+ `lib/plugins/` 解码插件。

## 30 秒地图

| 层 | 文件 | 一句话 |
|---|---|---|
| 入口 | [src/imgtobase64.py](../../../src/imgtobase64.py) | 无参启动 GUI，带参对同一目标跑三档位自检 |
| 兼容壳 | [bin/imgtobase64.py](../../../bin/imgtobase64.py) | 补 `sys.path` 后转发到真入口 |
| 路径 | [src/paths.py](../../../src/paths.py) | `BASE`/`LIB_DIR`/`WORKSPACE`/`RESULT_DIR`，消除 CWD 契约 |
| 界面 | [src/gui_starter.py](../../../src/gui_starter.py) | tkinter 窗口；worker 线程 + 队列，界面不冻 |
| 编排 | [src/my_tool.py](../../../src/my_tool.py) | `convert_file` / `convert_url`：选格式→落盘→压缩→base64→包 md |
| 抓取 | [src/downloader.py](../../../src/downloader.py) | urllib 抓 URL，私有 opener，文件名三级推断 |
| 压缩 | [src/size_reduce.py](../../../src/size_reduce.py) | 列表传参调 `lib/` 下的 exe，含中文路径中转 |
| 映射表 | [src/image_mapping.py](../../../src/image_mapping.py) | MIME→后缀、后缀→data URI 头、png 魔数 |
| 自检 | [tools/selfcheck.py](../../../tools/selfcheck.py) | 48 项全链路回归 |
| 打包 | [tools/build.py](../../../tools/build.py) | 打包 + 删中间产物 + 产物校验 + 回归（推荐入口） |

导入图（`my_tool` 与 `downloader` 有环，但导入期不互相求值，因此可运行）：

```
imgtobase64 ──► gui_starter ──► my_tool ──► downloader ──┐
                                  │  ▲                    │
                                  ├──► image_mapping ◄────┤
                                  ├──► size_reduce ───────┘
                                  └──► paths
```

## 两条主链路

**A. URL 输入** `gui_starter.do_trans` → `my_tool.convert_url`
`downloader.fetch`（私有 opener，默认绕过系统代理）→ 字节
→ `mode==0` 直接 b64 → 否则落盘 `WORKSPACE/` → `size_reduce.compression` → 读结果 b64 → 删临时文件
→ 可选 `_wrap_markdown` → 返回 `(结果串, 状态文本)` → GUI 按 `result` 真值判成功。

**B. 本地文件** `gui_starter.do_upload` → `my_tool.convert_file`
同上但跳过下载；源文件永不删除。中文路径由压缩层统一兜住，调用方无需特殊处理。

档位：`0` 不压缩 / `1` webp / `2` png。
`small_opt=1`（「小图轻压缩(<60k)」）**只放松质量参数，不改变格式** —— 这是与 master 最大的语义差异。

## 运行与验证

```bash
# 启动 GUI（任意 CWD 均可）
python -m src.imgtobase64
python bin/imgtobase64.py

# 无头自检：三档位各转一次
python -m src.imgtobase64 <图片路径或URL>

# 全量回归（48 项）
python tools/selfcheck.py
```

`tools/selfcheck.py` 覆盖：三档位 × 8 格式、小图档位、中文路径、任意 CWD、
不存在文件 / 坏 URL / 不可达域名、workspace 无残留。
需要 Pillow 造样本（仅测试用，见 `requirements-dev.txt`）。

打包：

```bash
# 推荐：打包 + 删 build/ 中间产物 + 产物校验 + 回归
python tools/build.py

# 只打包，跳过回归
python tools/build.py --no-check

# 裸打包（须自己记住 build/ 里的 exe 是中间产物，别双击）
python -m PyInstaller --clean --noconfirm imgtobase64.spec

# 产物验证（务必在干净目录跑）
cp -r dist/imgtobase64 "$TEMP/pkgtest" && cd "$TEMP" && ./pkgtest/imgtobase64.exe <图>
```

**只有 `dist/imgtobase64/imgtobase64.exe` 是成品**；`build/imgtobase64/imgtobase64.exe`
是 COLLECT 前的中间副本，旁边没有 `_internal/`，双击必报 `Failed to load Python DLL`。
`tools/build.py` 打包后会删掉它。

**分发**：整个 `dist/imgtobase64/` 目录一起拷，不能只拷 exe。
**便携模式**：exe 同级建空目录 `data`，配置与 workspace 就落那里，整个文件夹可拷走。

## 陷阱 Top 8

1. **`build/<name>/<name>.exe` 不是成品，双击必报 `Failed to load Python DLL`**——
   它旁边没有 `_internal/`。只认 `dist/<name>/`。`tools/build.py` 会自动删掉这个中间 exe。
2. **验证打包产物必须先复制到 `%TEMP%`**：`dist/` 在仓库内，可能带「低完整性级别」标记，
   在标记目录里跑外部 exe 会被 Windows 强制完整性控制拒绝写盘，造成「打包后压缩失败」的假象。
   判据：`icacls <目录> | findstr Mandatory`。修法：`icacls . /setintegritylevel Medium`（清父目录，
   直接改子目录会 `Access is denied`）→ `rm -rf dist build` → 重建。
3. **`lib/vcomp120.dll` 不能删**：nconvert 缺它以 `exit=3221225781` 失败。删前跑 selfcheck。
4. **`lib/plugins/` 是两套合并的**：NConvert 7.301 自带的 13 个 dll + master 时代的 rsvg 系列
   （`librsvg-2-2.dll`/`rsvg-convert.exe`/cairo/pango/glib 一整套，svg 解码依赖）。
   缺一套就丢一类格式，别「清理冗余」。
5. **PyInstaller 6.x 的 TOC 需要三元组**：`a.datas += [(src, dest)]` 会抛
   `ValueError: not enough values to unpack`。用 `Tree(LIB_DIR, prefix="lib")` 挂进 `COLLECT`。
6. **`packaging>=26` 会打断 PyInstaller**：`Version("0.dev0")` 解析抛 `ValueError`。装 `packaging<26`。
7. **tkinter 不是线程安全的**：worker 线程只能往 `queue` 丢数据，任何控件操作都必须回主线程
   （`_poll_worker`）。别在 worker 里 `configure`/`set`。
8. **代理默认关闭**：`downloader` 用 `ProxyHandler({})` 绕过系统代理。要抓国外图，
   设 `IMGTOBASE64_PROXY=http://127.0.0.1:<端口>`。

## 改动同步清单

- 新增图片格式 → 同时改 `image_mapping.EXTENSIONS` 与 `BASE64_HEADERS`（`SELECT_FILE_TYPES`
  由 `EXTENSIONS` 自动派生）；`CONTENT_TYPES` 只在 URL 抓取时用。
- 改压缩参数 → 只动 `size_reduce` 顶部常量，别在 `my_tool` 里复制一份。
- 改 `convert_*` 返回值 → GUI 只认 `(结果串, 状态文本)`，且按 `result` 真值判成功。
- 重命名模块/目录 → 检查 `paths.py` 的 `BASE` 深度、spec 的入口路径、README 三处。
- 分支/结构变更 → 同步 `.agents/memory/70-runtime-paths-and-packaging.md`。

## 细节在哪

| 想了解 | 读 |
|---|---|
| 全局时序、组件关系、术语 | [.agents/memory/00-overview.md](../../memory/00-overview.md) |
| GUI 控件、异步 worker、剪贴板 | [.agents/memory/10-gui.md](../../memory/10-gui.md) |
| mode/small_opt 语义、文件生命周期 | [.agents/memory/20-my-tool.md](../../memory/20-my-tool.md) |
| URL 抓取、代理、文件名推断 | [.agents/memory/30-downloader.md](../../memory/30-downloader.md) |
| 压缩决策树、命令模板、中文路径 | [.agents/memory/40-size-reduce.md](../../memory/40-size-reduce.md) |
| 三张映射表、png 魔数 | [.agents/memory/50-image-mapping.md](../../memory/50-image-mapping.md) |
| paths / 打包 / 编码约束 | [.agents/memory/70-runtime-paths-and-packaging.md](../../memory/70-runtime-paths-and-packaging.md) |
| 已关闭问题台账、环境侧坑 | [.agents/memory/80-known-issues.md](../../memory/80-known-issues.md) |
