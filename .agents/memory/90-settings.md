# 90 · 用户配置（settings.py）

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-11 核对）
> 上游：无（只依赖 [70-paths](70-runtime-paths-and-packaging.md)）。
> 下游：[30-downloader](30-downloader.md)（读代理）、[10-gui](10-gui.md)（读写代理）。

## 职责

整个项目**唯一**的用户配置存取点。目前只有代理一项，但结构预留了扩展空间
（`settings.json` 是字典，加新键不影响旧文件）。

## 文件位置

```
%LOCALAPPDATA%/imgtobase64/settings.json
```

即 `paths.SETTINGS_FILE`。**放在 workspace 同级，不在 workspace 内部**：
`wowrkspace` 是临时目录，转换完就被清空，配置不能跟着丢。

```json
{
  "proxy": {
    "mode": "none",
    "host": "127.0.0.1",
    "port": 7890
  }
}
```

## 三种代理模式

| 常量 | 值 | 含义 | `proxy_spec()` |
|---|---|---|---|
| `PROXY_MODE_NONE` | `"none"` | 不使用代理（绕过系统代理），**默认** | `{}` |
| `PROXY_MODE_SYSTEM` | `"system"` | 跟随系统代理设置 | `None` |
| `PROXY_MODE_MANUAL` | `"manual"` | 手动填 IP + 端口 | `{"http": url, "https": url}` |

## API

| 函数 | 作用 |
|---|---|
| `load()` | 读配置。文件缺失/JSON 损坏/字段类型错 → 回退默认，**永不抛异常** |
| `save(settings)` | 原子写入（临时文件 + `os.replace` + `fsync`），避免写一半断电留下坏 JSON |
| `default_settings()` | 默认配置的**深拷贝**，调用方随便改不污染模块常量 |
| `get_proxy()` | 当前生效配置（已含 `IMGTOBASE64_PROXY` 环境变量覆盖） |
| `set_proxy(mode, host, port)` | 改代理并落盘，返回保存后的配置 |
| `proxy_spec()` | 给 urllib `ProxyHandler` 用的参数（见上表） |
| `describe()` | 一句人类可读状态，GUI 底部显示 |
| `validate(mode, host, port)` | 校验输入，返回 `(是否合法, 错误说明)` |

## 健壮性设计（都有自检覆盖）

1. **坏文件不崩**：`{" this is not json` → 回退默认值继续跑。
   一个小工具不该因为配置文件手改坏了就启动失败。
2. **脏字段被收敛**：`{"mode": "manual", "host": 5, "port": "x"}` →
   `host` 回 `127.0.0.1`、`port` 回 `7890`。未知 `mode` 值同样回默认。
3. **端口越界拦截**：`70000`、`abc`、`0` 一律拒绝，范围 1–65535。
4. **地址不带协议**：`http://1.2.3.4` 被拦下并提示「只填主机名或 IP」。
5. **原子写**：先写 `.tmp` 再 `os.replace`，中途断电不会留下半个 JSON。

## 环境变量覆盖（最高优先级）

`IMGTOBASE64_PROXY` 若存在（如 `http://127.0.0.1:5782`），**强制** manual 模式，
无视配置文件。`get_proxy()` 返回的字典带 `"from_env": True`，`describe()` 会标注
「（环境变量）」，GUI 对话框里也会显示警告横幅。

用途：脚本化验证、临时排障时不改用户配置文件。

## 改配置要重启吗

**不用。** `downloader.build_opener()` 每次请求都重新读配置，
GUI 保存后立刻生效。这是刻意的设计——早期版本用模块级 `_OPENER` 缓存，
改了配置必须重启才生效。
