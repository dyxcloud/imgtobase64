# memory — imgtobase64 详细逻辑

本目录是项目的**离线知识库**：记录「代码实际怎么跑」的细节，供人和 agent 在改代码前定向阅读。
它**不会**被自动加载——入口是根目录 [AGENTS.md](../../AGENTS.md) 与架构技能 [SKILL.md](../skills/imgtobase64-architecture/SKILL.md)，两者都指向这里。

> 适用版本：`dev @ 6bfce41 + 本次改造`（2026-12-10 实测核对）
> 历史问题与分支风险见 [80-known-issues.md](80-known-issues.md)。

## 读取顺序

1. 先看技能里的「30 秒地图」，确认改动落在哪一层；
2. 只读**涉及模块**的那一篇（每篇 40–90 行，单篇足够回答该模块问题）；
3. 跨模块（路径、打包、编码、清理）读 [70](70-runtime-paths-and-packaging.md)；
4. 动手前扫一眼 [80](80-known-issues.md)，避免踩已记录的坑或把已修 bug 改回去。

## 文件清单

| 文件 | 覆盖内容 | 何时读 |
|---|---|---|
| [00-overview.md](00-overview.md) | 组件关系、两条主链路时序、线程模型、术语 | 第一次接触本项目 |
| [10-gui.md](10-gui.md) | 控件布局、异步 worker 链路、剪贴板、成功判定 | 改界面、改交互、改复制行为 |
| [20-my-tool.md](20-my-tool.md) | mode/small_opt 语义、文件生命周期、返回值契约 | 改编排逻辑、加压缩档位 |
| [30-downloader.md](30-downloader.md) | 代理策略（三模式）、文件名推断、异常映射 | 改 URL 抓取、修文件名异常、调代理 |
| [40-size-reduce.md](40-size-reduce.md) | 压缩决策树、4 条命令模板、中文路径、插件目录 | 调压缩质量/体积、修压缩失败 |
| [50-image-mapping.md](50-image-mapping.md) | 三张映射表与新增格式的四处同步 | 加图片格式、修 data URI 头 |
| [70-runtime-paths-and-packaging.md](70-runtime-paths-and-packaging.md) | `paths.py` 常量、PyInstaller spec、三场景验收 | 打包、迁移目录、换分支 |
| [80-known-issues.md](80-known-issues.md) | 已关闭问题台账 + 仍存问题 + 环境侧坑（含证据） | 合并/重构/评审前 |
| [90-settings.md](90-settings.md) | `settings.json` 位置、三种代理模式、原子写、坏文件容错 | 改配置项、加新的持久化设置 |

> 原 `60-ps-control.md` 已删除：`src/ps_control.py` 整个文件在本次改造中移除（全仓零引用，
> 且依赖未安装的 `pywinauto`）。

## 维护规则

- **一处事实只写一次**：模块细节写在本目录；AGENTS.md 只放约束与导航；SKILL.md 只放地图、配方与陷阱。
- 每篇顶部保留「适用版本」行（分支 + commit + 核对日期），代码变更后顺手更新，避免读者按过期行为推理。
- 新增模块 → 新增一篇 `NN-<模块>.md`（`NN` 递增、两位数字），同时更新上面的清单、根 AGENTS.md 的目录地图、SKILL.md 的地图表与「细节在哪」表。
- 删除/重命名模块 → 先改三处导航，再删文件，避免留下死链。
- 发现「代码与文档不一致」时，以**代码**为准，先改文档并记一行到 [80-known-issues.md](80-known-issues.md)，不要默默改代码。
- 不记录可从代码秒读的信息（如函数签名全集）；只记录**为什么、什么时候会坏、改哪里会连带什么**。
