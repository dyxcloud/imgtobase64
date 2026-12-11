# 80 · 已知问题、技术债与分支风险

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 实测核对）
> 本文件是**带证据**的问题台账。修改任何一条前先读完「证据」列，避免把已修 bug 改回去。

## 0. 本轮已关闭的问题（2026-12-10）

dev 分支原本「按文档无法运行」，本轮逐条修复并实测验证，以下**全部已关闭**：

| 原编号 | 问题 | 修复 | 验证 |
|---|---|---|---|
| P0-1 | 入口不可运行（`import gui_starter` 找不到） | 新增 `src/imgtobase64.py` 真入口；`bin/imgtobase64.py` 改成转发壳（先补 `sys.path`） | `python bin/imgtobase64.py`、`python -m src.imgtobase64` 均可启动 |
| P0-1b | `src/` 无 `__init__.py`，靠隐式命名空间包 | 新增 `src/__init__.py`（`__version__ = "2.0.0"`） | PyInstaller 打包成功 |
| P0-2 | 相对路径把 CWD 硬绑定为 `bin/` | 新增 `src/paths.py`：`BASE`（源码 `__file__` / 打包 `sys._MEIPASS`）、`LIB_DIR`、`WORKSPACE`、`RESULT_DIR` | 任意 CWD 三档位全通；打包 exe 从 `/tmp` 启动全通 |
| P1-1 | 打包文档与结构不一致 | 新增 `imgtobase64.spec`（onedir + `Tree(lib)`） | 实际构建成功，`dist/imgtobase64/imgtobase64.exe` 可运行 |
| P1-2 | import 即建目录 | `paths.ensure_workspace()` 懒创建 | CWD 不可写时不再启动即崩 |
| P1-3 | 无 `requirements.txt` | 新增 `requirements-dev.txt`（Pillow/pyinstaller，运行时仍零依赖） | — |
| A1/A2 | `.jpeg` 必崩、大小写敏感 | `image_mapping` 补 `.jpeg`；`my_tool._base64_of_file` 用 `.suffix.lower()` + `.get()` 兜底 | `tools/selfcheck.py` 全格式覆盖 |
| A3 | svg/ico 选 webp 必失败 | `CWEBP_DECODABLE` 之外的先 nconvert 转 png | 实测 svg/ico webp 档通过 |
| A4 | 失败不清理临时文件 | `size_reduce` 用 `try/finally` 清 intermediate + staged | selfcheck「workspace 无残留」通过 |
| A5 | `shell=True` 拼路径 | 全部改列表传参 + `cwd=LIB_DIR` | 中文/空格路径实测通过 |
| A6 | 网络无超时、无 UA | `TIMEOUT_SECONDS=30`、`MAX_BYTES=50MB`、Chrome UA | — |
| A7 | UI 主线程做网络与压缩 | worker 跑 daemon 线程，主线程 `after(80)` 轮询队列 | 端到端异步测试通过 |
| A8 | `len(result)>50` 成功判据 | 改为按 `result` 真值判断，状态文本由 `my_tool` 返回 | — |
| A9 | URL 名双后缀 | `_infer_filename` 按「原后缀 > Content-Type > URL 中出现过的后缀 > .jpg」 | — |
| A10 | `file_headers` 死代码 | 已删（`image_mapping` 只留 `PNG_MAGIC`） | AST 扫描无引用 |
| A12 | `wowrkspace/` 未进 gitignore | 已确认在 `.gitignore:104` | — |
| — | 中文路径 png 档失败 | `_stage_ascii()` 复制成 ASCII 临时名 | 实测中文目录三档全通 |
| — | 死代码 `ps_control.py` / `add_to_clipboard` | 均已删除 | AST 扫描无引用 |

## A. 仍然存在的已知问题

| # | 问题 | 位置 | 影响 | 备注 |
|---|---|---|---|---|
| B1 | GUI 转换期间无进度、不可取消 | `src/gui_starter.py` | 大图/慢网时只能等（但窗口不再假死） | 加进度条需要 `my_tool` 回调钩子，属功能增强 |
| B2 | ~~`-size 70000` 与 `-q 30` 同时给~~ | `src/size_reduce.py` | ~~小图被撑大 26%~~ | ✅ 已修：`-size` 仅在源图 > 70000B 时传（见 [40](40-size-reduce.md#-size-必须条件化体积反而变大的元凶)） |
| B3 | 代理默认关闭 | `src/downloader.py` | 抓国外图需显式设 `IMGTOBASE64_PROXY` | 有意为之：系统代理会污染抓图 |
| B4 | 输出格式靠用户选，不自动识别 | 设计决策 | 选错格式体积可能变大 | 见 AGENTS.md 决策记录 2026-12-10 |

## B. 环境侧坑（非代码 bug，但会让人误判）

### B-x1 工作区被标记为「低完整性级别」

**现象**：在仓库内某目录里直接跑 `lib/cwebp.exe`、`lib/nconvert.exe`，
报 `Error! Cannot open output file 'C:\...\Temp\xxx.webp'` / `Can't create file`，
但把同一个 exe 复制到 `%TEMP%` 下运行就完全正常。

**根因**：该目录被打上了 `Mandatory Label\Low Mandatory Level:(OI)(CI)(NW)`，
低完整性进程写入中完整性路径被强制拒绝（Windows 强制完整性控制）。
这是 DSH 沙箱工具留下的 ACL 痕迹，与项目代码无关。

**判据**：`icacls <目录> | findstr Mandatory` 出现 `Low Mandatory Level`。

**规避**：不要在被打标记的目录里直接执行外部 exe；用 `%TEMP%` 或重新克隆一份干净的仓库。

**修复（2026-12-11 实测）**：标记会**向下继承**，所以不能直接对子目录改：

```bash
icacls dist /setintegritylevel Medium      # ✗ Access is denied（已继承 Low）
icacls .    /setintegritylevel Medium      # ✓ 先清父目录
rm -rf dist build                          # 再删掉带标记的产物
python tools/build.py                      # 重建即无标记
```

根目录改成功后 `icacls .` 显示 `Mandatory Label\Medium Mandatory Level:(NW)`，
新 `dist/` 与其中 exe 均无 mandatory 标签，从仓库内直接运行三档位全通。

### B-x2 打包产物要放在干净目录验证

`dist/` 在仓库内，同样可能继承上述低完整性标记，导致「打包后压缩失败」的假象。
**验证打包产物时先 `cp -r dist/imgtobase64 %TEMP%/`**，再从 `%TEMP%` 启动。

（2026-12-11 起已用 `icacls . /setintegritylevel Medium` + 重建解决，但仍建议按
「干净目录」验证，因为它同时覆盖了「只拷了 exe 没拷 `_internal/`」这类真实分发错误。）

### B-x4 双击了 `build/` 里的中间 exe

**现象**：双击 `build/imgtobase64/imgtobase64.exe` 报
`Failed to load Python DLL ...\_internal\python312.dll` / `LoadLibrary: 找不到指定的模块。`

**根因**：`build/<name>/` 里的是 PyInstaller **中间产物**，旁边没有 `_internal/`。
真正的成品在 `dist/<name>/`。这是 PyInstaller 的固有流程，不是项目 bug。

**规避**：`tools/build.py` 打包成功后会自动删除这个中间 exe；
手工跑 `pyinstaller` 时要自己记住只看 `dist/`。

### B-x3 `packaging>=26` 会打断 PyInstaller

`packaging 26.x` 里 `Version("0.dev0")` 解析抛 `ValueError: invalid literal for int()`，
PyInstaller 6.x 导入即失败。**装 `packaging<26`**。

## C. 复核方法（可重复）

```bash
# 全量自检（34 项）
python tools/selfcheck.py

# 打包
python -m PyInstaller --clean --noconfirm imgtobase64.spec
cp -r dist/imgtobase64 "$TEMP/pkgtest" && cd "$TEMP" && ./pkgtest/imgtobase64.exe <某图片>
```

selfcheck 覆盖：三档位 × 8 格式、小图档位、中文路径、任意 CWD、
不存在文件 / 坏 URL / 不可达域名、workspace 无残留。
