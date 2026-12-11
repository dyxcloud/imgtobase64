# 30 · 下载层（downloader.py）

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-11 核对）
> 上游：[20-my-tool](20-my-tool.md)。下游：[50-image-mapping](50-image-mapping.md)、[90-settings](90-settings.md)

## 对外契约

```python
fetch(url) -> (bytes, 文件名)          # 唯一主用接口
fetch_to_file(url, directory) -> (路径, 文件名)   # 仅供 __main__ 手工自检
build_opener() -> OpenerDirector       # 按当前代理配置构造（每次请求都新建）
```

失败统一抛 `DownloadError`（`RuntimeError` 子类）。

## 代理策略（可配置，持久化）

代理配置**不在本模块持有**，全部委托给 [90-settings](90-settings.md)：

```python
def build_opener():
    spec = settings.proxy_spec()
    if spec is None:
        return request.build_opener()                    # 系统代理
    return request.build_opener(request.ProxyHandler(spec))  # {} = 直连，{...} = 手动
```

三种模式 → `proxy_spec()` 返回值：

| 模式 | `proxy_spec()` | opener 行为 |
|---|---|---|
| `none`（默认） | `{}` | `ProxyHandler({})` → **完全绕过**代理（含系统代理） |
| `system` | `None` | `build_opener()` 默认 → 读注册表/环境变量 |
| `manual` | `{"http": "http://IP:PORT", "https": 同}` | 显式走该代理 |

**关键设计：opener 不缓存成模块级常量。** 每次 `fetch()` 都调 `build_opener()`，
所以用户在 GUI 二级对话框里改完代理，下一次转换立刻生效，不需要重启。

> 早期写法是模块级 `_OPENER = _build_opener()` + 环境变量 `IMGTOBASE64_PROXY`，
> 只能靠环境变量切换且必须重启。现在环境变量仍然保留，作为**最高优先级覆盖**
> （存在即强制 manual，`describe()` 会标注「环境变量」），便于脚本与排障。

## 常量

| 名 | 值 | 作用 |
|---|---|---|
| `USER_AGENT` | Chrome/122 UA 串 | urllib 默认 UA 会被大量图床/CDN 403 |
| `TIMEOUT_SECONDS` | 30 | 弱网不再无限挂起 |
| `MAX_BYTES` | 50 MB | 读 `MAX_BYTES + 1` 判断超限，避免吃满内存 |

## 文件名推断（本轮重写）

原逻辑的正则 `r"\\\\?.*"` 实际是「可选反斜杠 + 任意内容」，会把整条路径截断；
且无条件追加后缀，`a.png` 变 `a.png.jpg`。

现在 `_infer_filename(url, content_type)` 顺序：

1. `parse.urlparse(url).path` 的 basename，`unquote` 后 `_sanitize_name()`；
2. 后缀已在 `image_mapping.EXTENSIONS` 里 → 直接用；
3. `Content-Type` 查 `CONTENT_TYPES` → 用映射后缀；
4. URL 里出现过某个已知后缀 → 用它；
5. 兜底 `.jpg`。

`_sanitize_name()` 取 `os.path.basename`，再用 `_ILLEGAL_NAME_CHARS`
（`[<>:"/\\|?*\x00-\x1f]`）替换成 `_`，防止 URL 里的路径分隔符逃出工作目录。

## 异常映射

| 捕获 | 转成 |
|---|---|
| `error.HTTPError` | `请求失败，HTTP {code}：{url}` |
| `error.URLError` | `网络不可达（{reason}）：{url}` |
| `TimeoutError` | `请求超时（30s）：{url}` |
| 响应为空 | `响应内容为空：{url}` |
| 超过 `MAX_BYTES` | `图片超过 50MB 上限，已放弃：{url}` |
| 非 http(s) | `只支持 http/https 链接：{url}` |

## 与 my_tool 的循环 import

`downloader` 在函数体内 `from src import paths`（仅 `__main__` 分支），
`my_tool` 在模块级 `from src import downloader`。因为导入期不互相求值，这是合法的；
但**新增模块级互相 import 会触发 `partially initialized module`**，别踩。
