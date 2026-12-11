# imgtobase64

把**本地图片**或**图片 URL** 按用户选的格式压缩后转成 base64 data URI，可选包 Markdown，并写入系统剪贴板。
Windows 桌面小工具，界面是 tkinter 单窗口，压缩全部依赖仓库内 `lib/` 的 4 个外部 exe + `lib/plugins/`。

- 技术栈：Python 3 + tkinter，**零第三方运行时依赖**
- 分支：`dev` 已完成完整工具链路开发并通过 48 项自检；`master` 为旧版

## 快速事实

| 项 | 值 |
|---|---|
| 入口 | `python -m src.imgtobase64`（或 `python bin/imgtobase64.py`），**任意 CWD 均可** |
| 自检 | `python -m src.imgtobase64 <图>` → 三档位各转一次 |
| 回归 | `python tools/selfcheck.py` → 48 项 |
| 工作目录 | `%LOCALAPPDATA%/imgtobase64/wowrkspace`（可用 `IMGTOBASE64_WORKSPACE` 覆盖），懒创建 |
| 外部工具 | `lib/cwebp.exe`、`gif2webp.exe`、`nconvert.exe`（+`plugins/`）、`pngquant.exe` |
| 产物 | 一段 `data:image/…;base64,…` 字符串 → 剪贴板 |
| 打包 | `python tools/build.py`（推荐，含删中间产物+校验+回归）；裸打包 `python -m PyInstaller --clean --noconfirm imgtobase64.spec` |

## 目录地图

```
src/imgtobase64.py   真入口：无参启动 GUI，带参跑三档位自检        → memory/00
bin/imgtobase64.py   兼容壳：补 sys.path 后转发
src/paths.py         BASE/LIB_DIR/WORKSPACE/RESULT_DIR + 懒创建    → memory/70
src/gui_starter.py   tkinter 界面；worker 线程 + 队列              → memory/10
src/my_tool.py       编排：mode/small_opt、落盘、压缩、base64、md  → memory/20
src/downloader.py    urllib 抓取、私有 opener、文件名三级推断      → memory/30
src/size_reduce.py   subprocess 列表传参调 4 个 exe，中文路径中转  → memory/40
src/image_mapping.py MIME/后缀/data URI 头/png 魔数 纯数据表       → memory/50
src/settings.py      代理配置持久化（settings.json，三种模式）      → memory/90
tools/selfcheck.py   48 项全链路回归（需 Pillow 造样本）
tools/build.py       打包 + 删中间产物 + 产物校验 + 回归（推荐打包入口）
lib/                 外部工具二进制（入库，勿随手删）
need_tools/          上述工具的原始安装包（仅存档）
.agents/             本项目的知识库（见「文档体系」）
```

依赖方向：`imgtobase64 → gui_starter → my_tool → {downloader, image_mapping, size_reduce}`，
外加 `size_reduce/my_tool/downloader → paths`；`my_tool ↔ downloader` 互相 import（合法，因导入期不互相求值）。

## 两条主链路

```
URL   → downloader.fetch            → convert_url  ─┐
文件  → filedialog 选路径            → convert_file ─┴→ mode(0/1/2) + small_opt
   → [压缩: cwebp|gif2webp|nconvert+pngquant] → b64encode → data URI → 可选 md → 剪贴板
```

`mode`：`0` 不压缩、`1` webp、`2` png（**用户显式选格式，不做自动识别**）。
`small_opt`：小图（<60KB）**只放松质量参数，不改变格式** —— 与 master 的 `ifauto` 语义不同。
细节见 [memory/00-overview](.agents/memory/00-overview.md)。

## 硬约束（动手前必须知道）

1. **禁止把路径写成相对 CWD**。一切走 `src/paths.py` 的 `BASE` / `LIB_DIR` / `WORKSPACE` / `RESULT_DIR`；
   新增外部工具调用用 `paths.tool("<name>.exe")`。
2. **`lib/vcomp120.dll` 不能删**。nconvert 缺它以 `exit=3221225781`（`0xC0000139`）失败。
   删任何 `lib/` 文件前先跑 `python tools/selfcheck.py`。
3. **`lib/plugins/` 是两套合并的**：NConvert 7.301 自带 13 个 dll + master 时代的 rsvg 系列
   （`librsvg-2-2.dll`、`rsvg-convert.exe`、cairo/pango/glib 一整套）。**svg 解码依赖 rsvg 那套**，
   别按「清理冗余」删掉。
4. **子进程一律列表传参**，禁止 `shell=True`；统一走 `size_reduce._run()`（带 `timeout=120` 与 returncode 检查）。
5. **tkinter 不是线程安全的**：worker 线程只能往 `queue` 丢数据，控件操作必须回主线程（`_poll_worker`）。
   **关窗一律走 `WM_DELETE_WINDOW → root.quit()`**，销毁交给 `finally: _safe_destroy(root)`；
   直接 `root.destroy()` 会二次销毁报 `TclError`，有隐藏剪贴板 Tk 时还会让 `mainloop()` 不返回。
   **`Application._clipboard` 永不显式销毁** —— 销毁它会把剪贴板内容清空，等于废掉核心功能。
6. **`convert_*` 返回值契约**是 `(结果字符串, 状态文本)`，失败返回 `("", 中文说明)` 且不抛异常；
   GUI 按 `result` 真值判成功（不是 `len(result)>50`）。
7. 改图片格式支持，必须同时改 `image_mapping.EXTENSIONS` 与 `BASE64_HEADERS`
   （`SELECT_FILE_TYPES` 由 `EXTENSIONS` 自动派生）。
8. **压缩失败必须自己清理中间文件**：`size_reduce.compression` 用 `try/finally` 收尾。

## 开发与验证

```bash
# 全量回归（48 项：三档位×8格式、小图档位、中文路径、任意 CWD、失败路径、无残留、代理配置）
python tools/selfcheck.py

# 单文件三档位
python -m src.imgtobase64 <图片路径或URL>
```

- 验证其他分支用**临时 worktree**，不要 `git checkout`：
  `git worktree add --detach "$TEMP/dev-wt" origin/dev` → 验证 → `git worktree remove --force "$TEMP/dev-wt"`
- 路径/打包类改动必须跑**三场景**：源码任意 CWD、打包产物在**干净目录**（见下）、selfcheck 全绿。
- ⚠️ **验证打包产物必须先 `cp -r dist/imgtobase64 "$TEMP/"`**：`dist/` 在仓库内可能继承
  「低完整性级别」标记（`icacls <目录> | findstr Mandatory` 出现 `Low Mandatory Level`），
  在标记目录里跑外部 exe 会被 Windows 强制完整性控制拒绝写盘，造成「打包后压缩失败」的**假象**。
- 系统环境：本机 PowerShell 执行策略禁止直接运行 `.ps1`（需 `powershell -ExecutionPolicy Bypass -File …`）；
  `packaging>=26` 会让 PyInstaller 6.x 导入即崩（`ValueError: invalid literal for int()`），装 `packaging<26`。

## 打包

```bash
python tools/build.py            # 推荐：打包 + 删中间产物 + 产物校验 + 回归
python tools/build.py --no-check # 只打包，跳过回归
python -m PyInstaller --clean --noconfirm imgtobase64.spec   # 裸打包（须自己忽略 build/）
```

⚠️ **`build/<name>/imgtobase64.exe` 是中间产物，双击必报 `Failed to load Python DLL`**——
它旁边没有 `_internal/`。只有 `dist/imgtobase64/imgtobase64.exe` 是成品。
`tools/build.py` 打包后会删掉那个中间 exe，从根上避免误双击。

`imgtobase64.spec` 要点：**onedir**（onefile 每次启动解包 40+ dll，冷启动慢、易误报）；
用 `Tree(LIB_DIR, prefix="lib")` 挂进 `COLLECT`（PyInstaller 6.x 的 TOC 需要三元组，
手写 `(src, dest)` 二元组会抛 `ValueError: not enough values to unpack`）。
产物：`dist/imgtobase64/imgtobase64.exe` + `_internal/lib/`。
运行时 `paths.BASE` 取 `sys._MEIPASS`（onefile）或 exe 同目录（onedir），**不再用 `..\lib`**。

**分发**：整个 `dist/imgtobase64/` 目录一起拷贝，不能只拷 exe。
**便携模式**：在 exe 同级新建空目录 `data`，配置与临时文件就落到那里，
整个文件夹可拷到 U 盘/任意盘符使用（`paths.is_portable()` 可查）。
详见 [70](.agents/memory/70-runtime-paths-and-packaging.md)。

## 代码风格约定

- 中文注释/docstring 保留，不要「顺手翻译」；术语与 [00-overview 术语表](.agents/memory/00-overview.md#术语) 对齐。
- 每个可独立运行的文件提供 `main()` + `if __name__ == "__main__"`。
- 异常：用具体内置类型 + 可读中文消息；GUI 层捕获 `Exception` 并保留 `traceback.format_exc()`。
- 不新增第三方运行时依赖；确需引入时同时补 `requirements.txt` 并在本节登记
  （开发/打包依赖放 `requirements-dev.txt`）。

## 文档体系

| 层 | 位置 | 职责 | 何时读/写 |
|---|---|---|---|
| 约束与导航 | `AGENTS.md`（本文件） | 硬约束、目录地图、约定、决策记录 | **每个会话开始必读** |
| 架构技能 | [.agents/skills/imgtobase64-architecture/SKILL.md](.agents/skills/imgtobase64-architecture/SKILL.md) | 模块地图、运行/验证配方、陷阱 Top 7、路由表 | 任务涉及本仓库代码时加载 |
| 模块细节 | [.agents/memory/](.agents/memory/README.md) | 每模块一篇（GUI/编排/下载/压缩/映射 + 横向路径与问题台账） | 改动对应模块前定向阅读 |

分工原则：**本文件只写「必须遵守什么」**，SKILL 写「怎么快速上手」，memory 写「细节与证据」。同一事实只写一处，其它地方用链接。

## 代码开发项目知识沉淀协议

> 全球约定见 `~/.agents/AGENTS.md`，以下是本项目的落地做法。

1. **会话开始**：读本文件 → 判断任务领域 → 加载 `imgtobase64-architecture` 技能 → 按技能的「细节在哪」表只读相关 memory 篇，不要通读全部。
2. **会话中产生新决策/约定**：立即追加到本文末「决策记录」表格末尾（含日期、决策、理由、影响面）；若属于新领域的可复用流程（不止本项目），再新建 skill 到 `.agents/skills/`。
3. **改完代码**：更新对应 memory 篇的「适用版本」行与受影响小节；发现代码与文档冲突时以代码为准，并记一行到 [80-known-issues](.agents/memory/80-known-issues.md)。
4. **新增/删除模块**：同步四处——本文件目录地图、SKILL 的地图表与路由表、`memory/README.md` 清单、新增 `NN-<模块>.md`。
5. **skill 与 memory 的取舍**：能「被触发后照着做」的流程（运行、验证、排障顺序）→ skill；「这块代码为什么这样、哪里会坏」→ memory。

## 决策记录

| 日期 | 决策 | 理由 |
|---|---|---|
| 2026-12-09 | 知识库分三层：`AGENTS.md`（约束）/ `.agents/skills`（技能）/ `.agents/memory`（细节） | 对应全局沉淀协议；DSH 只自动加载 AGENTS.md，技能按描述触发，细节按需读，控制上下文预算 |
| 2026-12-09 | 保留 `wowrkspace` 的拼写错误 | 老用户目录与外部脚本可能依赖；改名收益低于破坏风险 |
| 2026-12-10 | **输出格式由用户按图片类型选，不做自动类型识别**：简单色块/图标 → png 档，复杂照片/动图 → webp 档 | 各格式优势区间明确（png 无损适合平涂，webp 有损适合渐变/动画）；自动识别（magic number 之外的启发式）收益低、误判成本高 |
| 2026-12-10 | **工具链保持现状**（cwebp/gif2webp/pngquant/nconvert），不引入 Pillow/ImageMagick/libvips 替代 | 4 个 exe 各司其职且体积小；Pillow 需第三方依赖（违反硬约束）、ImageMagick 20MB+、libvips 引入 DLL 地狱 |
| 2026-12-10 | **GUI 技术栈保持 tkinter**，不迁移 flet/CustomTkinter/wxPython/PySide6 | 单窗口 4 控件，tkinter 零依赖零体积；迁移收益（美观）低于成本（依赖/体积/打包） |
| 2026-12-10 | **工具链升级到最新稳定版**：libwebp 1.0.3→1.6.0、pngquant 2.12.0→2.17.0、NConvert 7.25→7.301 | 修复老版本 bug 与安全面；升级后 selfcheck 34 项全绿。升级方式见下「工具链升级配方」 |
| 2026-12-10 | **NConvert 插件目录采用「合并」而非「替换」** | 7.301 自带插件不含 svg 解码，svg 依赖 master 时代的 rsvg 系列；只替换会丢 svg 支持 |
| 2026-12-10 | **`lib/vcomp120.dll` 必须保留**（推翻 2026-12-10 早先「可删」的结论） | 删掉后 nconvert 以 `exit=3221225781`（`0xC0000139 STATUS_ENTRYPOINT_NOT_FOUND`）失败，selfcheck 9 项失败；恢复后全绿。早先「可删」的实测只覆盖了 pngquant/cwebp，漏了 nconvert |
| 2026-12-10 | **打包改用 onedir + spec 文件**，放弃 `pyinstaller -w imgtobase64.py` | 入口在 `src/` 且必须携带 `lib/`；onefile 每次启动解包 40+ dll 冷启动慢、易被杀软误报 |
| 2026-12-10 | **GUI 转换改后台线程 + `after()` 轮询队列** | master 在主线程做网络+压缩，弱网下窗口冻住 30s+（系统判「未响应」）；tkinter 非线程安全，故 worker 只投递数据 |
| 2026-12-10 | **`downloader` 代理改为「默认绕过 + 环境变量显式开启」**（`IMGTOBASE64_PROXY`） | 系统代理常导致 urllib `URLError` 或极慢；显式开关兼顾国内直连与翻墙抓图两种场景 |
| 2026-12-10 | 删除死代码：`src/ps_control.py`、`src/gui_starter.py add_to_clipboard`、`image_mapping.file_headers`、`my_tool` 中的 shutil 引用 | 全项目零引用（AST 扫描确认）；`ps_control` 还依赖未安装的 `pywinauto` |
| 2026-12-10 | 中文路径处理下沉到 `size_reduce._stage_ascii()` | master 只在 png 档位做临时名绕过且由调用方负责；下沉后两条链路统一兜住，调用方无需感知 |
| 2026-12-11 | **新增代理配置二级对话框**：主窗口底部「代理设置」按钮 → 模态 Toplevel，三选一（直连/系统代理/手动 IP+端口），持久化到 `%LOCALAPPDATA%/imgtobase64/settings.json` | 用户需要一个不改环境变量、不重启就能切代理的入口；配置文件放 workspace **同级**（workspace 是临时目录会被清空） |
| 2026-12-11 | **代理配置读写统一走 `src/settings.py`**，`downloader.build_opener()` 每次请求重新读配置 | 早期用模块级 `_OPENER` 缓存 + 环境变量，改配置必须重启；现在 GUI 保存后下一次转换立即生效 |
| 2026-12-11 | **`IMGTOBASE64_PROXY` 保留为最高优先级覆盖**（存在即强制 manual，`describe()` 标注「环境变量」） | 脚本化验证与临时排障时不改用户配置文件 |
| 2026-12-11 | **配置读取永不抛异常**：JSON 损坏/字段类型错/端口越界一律回退默认 | 小工具不该因为配置文件手改坏了就启动失败；已由 selfcheck 覆盖 |
| 2026-12-11 | **新增 `tools/build.py` 作为唯一推荐打包入口**，打包后自动删除 `build/<name>/imgtobase64.exe` | 用户双击了 build 里的中间产物，报 `Failed to load Python DLL`；删掉它从根上杜绝误双击，同时把「产物校验 + 回归」固化成脚本 |
| 2026-12-11 | **`LIB_DIR` 改为多候选回退**（`BASE/lib` → `exe/lib` → `exe/_internal/lib` → `exe.parent/lib`，以 `cwebp.exe` 为哨兵） | 用户手工搬动产物时摆法千奇百怪，硬编码单一位置会「换个摆法就崩」；用哨兵文件判定而非「目录存在」，因为半拷贝的空目录也算存在 |
| 2026-12-11 | **新增便携模式**：exe 同级存在 `data/` 目录时，配置与 workspace 全落那里 | 免安装工具要能塞 U 盘带走；不影响源码运行（`_exe_dir()` 在非 frozen 时返回 None） |
| 2026-12-11 | **GUI 启动做工具链预检**（`paths.missing_tools()`），缺失即弹中文警告 | 「只拷了 exe 没拷 `_internal/`」是最常见的分发错误；与其让用户点转换后看英文报错，不如启动就说清缺什么、在哪 |
| 2026-12-11 | **仓库根的低完整性标记用 `icacls . /setintegritylevel Medium` + 重建产物清除** | 标记向下继承，直接改 `dist/` 会 `Access is denied`；必须先清父目录再重建，否则「打包后压缩失败」的假象会一直复现 |
| 2026-12-11 | **`.gitignore` 放行手写的 `imgtobase64.spec`**（`!imgtobase64.spec`） | PyInstaller 段原有 `*.spec`，把 onedir 构建配置一并忽略了；实测 `git clone` 后新仓库没有 spec、`tools/build.py` 直接失败。放行行必须写在 `*.spec` **之后**才生效 |
| 2026-12-11 | **关窗用 `quit()` 而非 `destroy()`**，`_safe_destroy()` 吞 `TclError` | 点 × 时 Tk 已自行销毁 root，`finally` 再 destroy 就是二次销毁（打包成 `--windowed` 后弹「Unhandled exception」）；且隐藏剪贴板 Tk 存活时 destroy root 会让 mainloop 不返回、进程挂住 |
| 2026-12-11 | **隐藏剪贴板 Tk 永不显式销毁** | 实测销毁持有 selection 的 Tk 会清空剪贴板，而进程正常退出不会（Windows 剪贴板归系统）。工具的核心产出就是剪贴板内容，关窗丢数据不可接受 |

### 工具链升级配方

`lib/` 下的 exe 都从官方 release 包替换（原始包存 `need_tools/`）：

| 工具 | 来源 | 放入位置 |
|---|---|---|
| cwebp / gif2webp | libwebp `<ver>-windows-x64.zip` 的 `bin/` | `lib/cwebp.exe`、`lib/gif2webp.exe` |
| pngquant | pngquant-windows.zip 的 `pngquant/pngquant.exe` | `lib/pngquant.exe` |
| NConvert | `NConvert-win64.zip` 的 `NConvert/nconvert.exe` + `Formats.txt` | `lib/nconvert.exe`、`lib/Formats.txt` |
| NConvert 插件 | 同上 `NConvert/plugins/*.dll` | **复制进** `lib/plugins/`（不删旧的 rsvg 系列） |

升级后**必须**跑 `python tools/selfcheck.py`，48 项全绿才算完成。
