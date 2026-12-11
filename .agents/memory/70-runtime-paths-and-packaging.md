# 70 · 运行时路径与打包

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 核对，含 master 对照）
> 跨模块横向主题：路径基准、工作目录、外部 exe 定位、PyInstaller。

## 一句话

**CWD 契约已经彻底消除。** 所有路径由 `src/paths.py` 用绝对路径算出：
源码运行取 `src/` 的上一级（仓库根），打包后取 `sys._MEIPASS`（onefile）
或 exe 同目录（onedir）。从任何目录启动都等价。

## src/paths.py 的四个常量

```python
BASE      = _resolve_base()        # 源码: Path(__file__).parent.parent
                                   # 打包: sys._MEIPASS 或 Path(sys.executable).parent
LIB_DIR   = BASE / "lib"
WORKSPACE = _resolve_workspace_root() / "wowrkspace"   # 历史拼写，勿改
RESULT_DIR= WORKSPACE / "result"
```

`_resolve_workspace_root()` 的优先级：

1. 环境变量 `IMGTOBASE64_WORKSPACE`（测试/便携部署用）；
2. `%LOCALAPPDATA%/imgtobase64`；
3. `~/.imgtobase64`（无 LOCALAPPDATA 时的兜底）。

**为什么放 `%LOCALAPPDATA%` 而不是仓库内**：打包后安装目录（`Program Files`）
通常不可写；放用户目录才能保证「双击就能用」。

## 懒创建

`paths.ensure_workspace()` 用 `RESULT_DIR.mkdir(parents=True, exist_ok=True)`，
**不再在 import 期建目录**。调用点：`my_tool._compress_and_encode` /
`my_tool.convert_url` / `size_reduce.compression`。

这样 `import src.my_tool` 在只读 CWD 下也不会崩。

## 分支对照

| | master | dev 原状 | dev 现在 |
|---|---|---|---|
| 工作目录 | `./wowrkspace/` | `../wowrkspace/` | `%LOCALAPPDATA%/imgtobase64/wowrkspace` |
| 工具目录 | `.\lib\` | `..\lib\` | `BASE/lib`（绝对） |
| 隐含要求 | CWD = 仓库根 | CWD = `bin/` | **无** |
| 入口 | `python guistarter.py` | `python bin/imgtobase64.py`（不可运行） | `python -m src.imgtobase64` |

## 打包（已落地并实测）

```bash
python -m PyInstaller --clean --noconfirm imgtobase64.spec
```

`imgtobase64.spec` 的关键点：

- **onedir 而不是 onefile**：`lib/` 有 40+ 个 dll，onefile 每次启动都要解包到临时目录，
  冷启动慢且更容易被杀软误报。onedir 下 `BASE` 取 exe 同目录，`lib/` 就在旁边。
- **用 `Tree(LIB_DIR, prefix="lib")` 把整个 `lib/` 挂进 `COLLECT`**。
  不要手写 `a.datas += [(src, dest), ...]` —— PyInstaller 6.x 的 TOC 需要三元组
  （`dest, src, typecode`），二元组会抛 `ValueError: not enough values to unpack`。
- `console=False`（GUI 程序）。自检需要控制台时临时改成 `console=True` 另存一份 spec。
- 产物结构：`dist/imgtobase64/imgtobase64.exe` + `_internal/lib/{cwebp,gif2webp,nconvert,pngquant}.exe`
  + `_internal/lib/plugins/`。

### 打包环境坑

`packaging >= 26` 会让 PyInstaller 6.x 导入即崩：
`ValueError: invalid literal for int() with base 10: ''`（`Version("0.dev0")` 解析问题）。
**装 `packaging<26`**。

## 三场景验收（改动路径逻辑后必跑）

| 场景 | 命令 | 期望 |
|---|---|---|
| 源码 / 任意 CWD | `cd /tmp && python <repo>/src/imgtobase64.py <图>` | 三档位全通 |
| 打包产物 / 干净目录 | `cp -r dist/imgtobase64 $TEMP/ && cd $TEMP && ./imgtobase64/imgtobase64.exe <图>` | 三档位全通 |
| 全量回归 | `python tools/selfcheck.py` | 34 项全绿 |

⚠️ **验证打包产物务必先复制到 `%TEMP%`**：`dist/` 在仓库内，可能继承
「低完整性级别」标记（见 [80 B-x1](80-known-issues.md)），
在标记目录里跑外部 exe 会被 Windows 强制完整性控制拒绝写盘，
造成「打包后压缩失败」的假象。

## 编码相关

| 现象 | 原因 | 处理 |
|---|---|---|
| 控制台中文变 `????` | PowerShell/cmd 代码页非 UTF-8 | 仅显示问题，不影响结果 |
| 中文路径压缩失败 | pngquant/nconvert 不接受非 ASCII 名 | `size_reduce._stage_ascii()` 复制成 ASCII 临时名 |
| base64 粘贴乱码 | `b64encode` 只处理字节 | 检查编辑器编码 |

真正需要小心的只有「传给外部 exe 的命令行」——这也是为什么全链路用列表传参。
