# 00 · 总览与时序

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 核对）
> 上游：无。下游：[10-gui](10-gui.md)、[20-my-tool](20-my-tool.md)、[30-downloader](30-downloader.md)、[40-size-reduce](40-size-reduce.md)、[50-image-mapping](50-image-mapping.md)、[70-paths](70-runtime-paths-and-packaging.md)

## 一句话模型

一个 tkinter 单窗口小工具：把「URL 或本地文件」的字节，按用户选的格式过一遍外部 exe 压缩，
再 base64 成 `data:image/…;base64,…`，可选包成 Markdown 链接，最终落到剪贴板。
无持久状态；磁盘痕迹只有 `%LOCALAPPDATA%/imgtobase64/wowrkspace`（转换后自动清空）。

## 组件关系

```
              ┌────────────────────────────────────┐
   用户操作 ─►│ guistarter.Application             │  主线程（tkinter 事件循环）
              │  do_upload / do_trans / do_copy    │
              └───────────┬────────────────────────┘
                          │ worker 线程（daemon）
                          │   ↓ queue
                          │ after(80) 轮询回主线程
              ┌───────────▼────────────────────────┐
              │ my_tool.convert_file / convert_url │  编排：档位 + 文件生命周期
              └──┬──────────┬───────────┬──────────┘
                 │          │           │
      ┌──────────▼──┐  ┌────▼────────┐  │
      │ downloader  │  │ size_reduce │  │
      │ urllib I/O  │  │ subprocess  │  │
      └──────────┬──┘  └────┬────────┘  │
                 │          │           │
                 └────┬─────┴───────────┘
                      ▼
              image_mapping（纯查表，无 I/O）
                      ▼
                  paths（绝对路径基准）
```

- 依赖是「调用」而非「数据流」：除 `my_tool` 外没有模块持有状态。
- `image_mapping` 被 3 个模块引用（my_tool 取 data URI 头、downloader 取 MIME 表、
  size_reduce 取 png 魔数）。
- `paths` 被 3 个模块引用（size_reduce 取 exe 路径与工作目录、my_tool 取结果目录、
  downloader 的 `__main__`）。

## 主链路 A：URL 输入

| # | 步骤 | 代码 | 失败表现 |
|---|---|---|---|
| 1 | 取 URL、读档位与两个勾选 | `gui_starter.do_trans` | 空串 → 按钮文本「请先填入图片URL」，不抛异常 |
| 2 | 抓取 + 推断文件名 | `downloader.fetch` | `DownloadError` → `("", 中文说明)` |
| 3 | 超限检查（`MAX_BYTES+1`） | 同上 | 「图片超过 50MB 上限」 |
| 4 | mode==0 → 直接 base64 | `my_tool.convert_url` | — |
| 5 | mode 1/2 → 落盘 `WORKSPACE/<ns>_<名>` | 同上 | 写入失败 → `OSError` → 中文说明 |
| 6 | 调外部 exe | `size_reduce.compression` | `CompressionError`（带 exit code + stderr） |
| 7 | 读产物 → base64 → 拼 data URI 头 | `my_tool._base64_of_file` | 未知后缀 → `ConvertError` |
| 8 | 删源文件与产物 | `_convert` 的 `finally` | **失败也删**，不留残留 |
| 9 | 可选包 md | `my_tool._wrap_markdown` | — |
| 10 | GUI 按 `result` 真值判定 → 写剪贴板 | `_apply_result` | 空串 → 「失败：…」 |

## 主链路 B：本地文件

与 A 的差异只有两处：

1. 没有下载步骤，`img_name = basename(source_path)`；
2. 源文件本身**永不删除**（用户文件），只删自己产生的临时文件与产物。

中文路径不再需要调用方特殊处理 —— `size_reduce._stage_ascii()` 在压缩层统一兜住。

## 全局副作用

| 位置 | 副作用 | 现状 |
|---|---|---|
| ~~`my_tool` 模块级 `makedirs`~~ | ~~import 即建目录~~ | ✅ 已改为 `paths.ensure_workspace()` 懒创建 |
| ~~`downloader` 模块级 `install_opener`~~ | ~~进程级关闭系统代理~~ | ✅ 已改为私有 `_OPENER`，且可用 `IMGTOBASE64_PROXY` 显式指定 |
| ~~`gui_starter.add_to_clipboard` 每次新建 Tk~~ | ~~窗口句柄泄漏~~ | ✅ 已删除该函数，实例复用 `self._clipboard` |

**现在 import 任何模块都没有副作用。**

## 线程与响应性

- 转换跑在 daemon worker 线程，主线程用 `after(80, _poll_worker)` 轮询队列，
  **窗口全程可响应**（master 会冻住，弱网可达 30s+）。
- `downloader.TIMEOUT_SECONDS = 30`，不会无限挂起。
- 无取消机制（B1 已知问题）：转换中再点按钮会被忽略（`self._worker.is_alive()` 检查）。

## 术语

| 词 | 含义 |
|---|---|
| 档位 / `mode` | `0` 不压缩、`1` webp、`2` png；来源是下拉框下标 |
| `small_opt` | 「小图轻压缩(<60k)」勾选；**只放松质量参数，不改变格式**（与 master 的 `ifauto` 语义不同） |
| `with_md` | 「md 格式」勾选，决定是否包 `![name](data:…)` |
| `wowrkspace` | 工作目录名，**拼写错误（多一个 w）是历史遗留**，改名会破坏老用户的目录约定 |
| `showlen` / 状态文本 | 返回给 GUI 的体积文案：`nochange 12.34k` 或 `img_size 100.00k to 42.10k` |
| `data URI 头` | `data:image/png;base64,` 这类前缀，由扩展名查 `BASE64_HEADERS` 得到 |
| `BASE` | 工具根目录（源码=仓库根，打包=`_MEIPASS` 或 exe 目录） |
