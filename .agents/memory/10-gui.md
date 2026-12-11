# 10 · GUI 层（gui_starter.py）

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-11 核对）
> 上游：[20-my-tool](20-my-tool.md)、[90-settings](90-settings.md)。本层只做「收集输入 → 调 my_tool → 展示/复制」。

## 控件结构（grid 两列）

| 行 | 控件 | 说明 |
|---|---|---|
| 0 | `Label 图片URL` + `Entry(data_url)` + `上传` + `转换` | Entry 是唯一横向拉伸的（`columnconfigure(1, weight=1)`） |
| 1 | `Label 输出格式` + `Combobox(mode_box)` + `小图轻压缩(<60k)` + `md格式` | 两个 Checkbutton 装在 `options` 子 Frame 里，右对齐 |
| 2 | `copy_button`（`textvariable=copy_text`） | 兼作**状态显示**：成功显示「点击复制（img_size …）」，失败显示「失败：…」 |
| 3 | `bottom` 子 Frame：左 `MODE_HELP` 灰字 + 右 `proxy_text` 状态 + `proxy_button` | **2026-12-11 新增代理入口** |

样式统一在 `_configure_style()`：`App.TButton` / `Copy.TButton` / `App.TCheckbutton` / `App.TCombobox`，
字体 `("微软雅黑", 9)`。master 的 `Command2/Command3` 错配已消失。

## 代理设置二级对话框（ProxyDialog，2026-12-11 新增）

`Toplevel` 子类，模态。签名 `ProxyDialog(master, on_saved=None)`，
保存成功后回调 `on_saved(config)`（主窗口用它刷新底部 `proxy_text`）。

| 元素 | 行为 |
|---|---|
| 三个 Radiobutton | 对应 `settings.PROXY_MODES`，标签取自 `settings.PROXY_MODE_LABELS` |
| 地址 / 端口 Entry | **仅 manual 模式可编辑**，其余模式 `state="disabled"`（`_sync_entry_state()`） |
| 错误行 `error_text` | 红字，校验失败时显示；切换模式即清空 |
| 保存 | `settings.validate()` → `settings.set_proxy()` → 回调 → `destroy()` |
| 取消 / Esc / 关窗口 | 直接 `destroy()`，**不写盘**，改动全部丢弃 |

四个实现要点：

1. **模态 `grab_set()` 必须延迟到窗口可见之后**（`self.after(50, self._grab)`）。
   在 `__init__` 里直接 `grab_set()` 在部分 Windows 主题下会抛 `TclError`。
2. **居中靠父窗口几何**：`_center_on_parent()` 用 `winfo_rootx/rooty/width/height` 算偏移，
   包在 `try/except` 里——居中是体验，不是功能，失败不该崩。
3. **环境变量覆盖时显示警告横幅**：`get_proxy()` 带 `from_env=True` 时提示
   「当前被 `IMGTOBASE64_PROXY` 强制覆盖，保存后仍需清除该变量才会生效」。
4. **非法输入不关窗**：校验失败只设 `error_text` 并 `return`，用户原地改即可。

## 异步转换链路（本次改造重点）

```
do_upload / do_trans
   └─ _run_convert(worker)
        ├─ 已有线程在跑 → 直接 return（防重入）
        ├─ 禁用两个按钮，按钮文本 = "making..."
        ├─ threading.Thread(target=target, daemon=True).start()
        │     target: 成功 → queue.put(("ok", worker()))
        │             异常 → queue.put(("crash", traceback.format_exc()))
        └─ after(80, _poll_worker)   # 主线程轮询
             ├─ Empty → after(80, _poll_worker) 继续等
             └─ 有值 → _apply_result(...) 或 messagebox，恢复按钮
```

**铁律**：tkinter 不是线程安全的。worker **只能**把数据丢进 `queue`，
绝不触碰任何控件；所有 `configure` / `set` / `messagebox` 都在主线程的 `_poll_worker` 里。

## 成功判据

不再用 `len(result) > 50`（master 的 A8 问题），而是：

```python
if result:   # my_tool 失败时返回 ""
    ...成功...
else:
    ...失败：{status}...
```

极小图（几十字节的 data URI）也能正确判定成功。

## 剪贴板

`_set_clipboard()` 复用 `self._clipboard` 这一个隐藏 `Tk`（懒创建，`withdraw()`）。
master 每次复制都新建 `Tk()`，连续复制会泄漏窗口句柄。
`add_to_clipboard()` 那个独立函数版接口全仓零引用，**已删除**。

## 回调清单

| 方法 | 触发 | 行为 |
|---|---|---|
| `do_upload` | 「上传」按钮 | `filedialog.askopenfilename`（filetypes 用 `image_mapping.SELECT_FILE_TYPES`）→ `my_tool.convert_file` |
| `do_trans` | 「转换」按钮 | 读 `data_url`，空则提示「请先填入图片URL」→ `my_tool.convert_url` |
| `do_copy` | 复制按钮 | 把 `self.result` 重新写入剪贴板，文本改「点击复制（已复制）」 |
| `do_proxy` | 「代理设置」按钮 | 打开 `ProxyDialog`，`on_saved` 回调里 `_refresh_proxy_text()` |

两个回调都读 `self._current_mode()`（`MODE_LABELS.index(combobox 值)`）与两个 `StringVar`（`"0"/"1"` → `int`）。

## 失败表现

| 情况 | 表现 |
|---|---|
| 可预期失败（格式不支持、URL 抓不到、压缩失败） | 按钮文本显示 `失败：<中文说明>`，**不弹窗** |
| 编程错误（真正意外） | 按钮文本 `失败：内部错误` + `messagebox` 显示 traceback |

## 启动

```python
def run_gui():
    root = Tk()
    try:
        Application(root).mainloop()
    finally:
        root.destroy()
```

由 `src/imgtobase64.py:main()` 在无参数时调用；`bin/imgtobase64.py` 是转发壳。
