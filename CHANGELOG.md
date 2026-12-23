# 更新日志

本文件记录各版本的主要变化。版本号遵循 `X.Y.Z`，规则见[开发规范](references/development-spec.md)第六章。

## [0.2.0] - 2026-12-22

开发规范从 v2.0 升至 v2.6。

### 新增

- 多端项目的版本规则：`X.Y` 各端一致，`Z` 各端自增，共用一条版本分支 ([#20])
- 标签检查支持 `<端>-vX.Y.Z`，端名登记在 `.git-policy.json` 的 `clients` ([#20])
- `hao` 路由新增「前端 / UI 设计」 ([#15])

### 变更

- 版本分支长期保留，不再发版后删除；新任务只基于版本号最高的那条 ([#19])
- 新建任务分支前先确定目标版本，未指定时询问一次；项目还没有版本分支时也要问 ([#19]、[#20])
- 版本分支流成为默认流程，没有 `.git-policy.json` 的项目同样适用 ([#20])
- 写明任务分支的 PR 合回当前版本分支，以及版本分支之间如何同步 ([#21])
- Claude 改用专用工具显式写入 EP，仍不读取；上下文改用自带项目记忆和近期会话 ([#16]、[#17])
- 未配置固定验收器时，开发规范的修订由用户批准后发布 ([#17])
- 精简开发规范，启动核对按只读、修改、发布分级 ([#18])
- CodeGraph 配置只保留版本锁定，更新到 1.6.0 ([#16])

### 移除

- 停用 agentmemory，删除其采集、运行时补丁、看护和 CodeGraph 桥接代码 ([#16])
- 删除一次性的 CodeGraph 试点脚本 ([#16])

### 修复

- 消除规范中六处互相冲突、照做会卡住的规则 ([#17])

### 升级须知

- 更新安装包后，重新运行 `python3 scripts/install_dev_spec_bootstrap.py --host both --apply`，刷新宿主说明文件里的规范版本和摘要。
- 文件改名：`codegraph-agentmemory.json` 改为 `codegraph.json`，`references/codex-memory.md` 改为 `references/host-memory.md`。
- 项目登记 `clients` 后，标签检查不再接受不带端名的 `vX.Y.Z`。

## [0.1.0] - 2026-12-04

首个版本，当时没有打标签。以下按合并记录补写。

- `setup-dev-spec-memory`：个人开发执行规范 v2.0，由启动 hook 加载到 Codex 和 Claude Code，加载前校验安装包完整性 ([#2]、[#4])
- 规范的候选、验证、发布和回滚流程 ([#4])，文档类 skill 可经用户批准迭代并回写仓库 ([#12])
- `hao`：主 skill 与路由表 ([#8])；项目更名为 hao-skills ([#9])
- `doc-format`、`doc-delivery`、`doc-archive`：正式文档的格式、交付和飞书归档 ([#11])
- 统一的分支、提交和标签命名，附本地 hook 与 PR 检查 ([#4])
- 记忆统一使用 EP ([#13])

[0.2.0]: https://github.com/94Hao94/hao-skills/compare/34a9abb...v0.2.0
[0.1.0]: https://github.com/94Hao94/hao-skills/tree/34a9abb
[#2]: https://github.com/94Hao94/hao-skills/pull/2
[#4]: https://github.com/94Hao94/hao-skills/pull/4
[#8]: https://github.com/94Hao94/hao-skills/pull/8
[#9]: https://github.com/94Hao94/hao-skills/pull/9
[#11]: https://github.com/94Hao94/hao-skills/pull/11
[#12]: https://github.com/94Hao94/hao-skills/pull/12
[#13]: https://github.com/94Hao94/hao-skills/pull/13
[#15]: https://github.com/94Hao94/hao-skills/pull/15
[#16]: https://github.com/94Hao94/hao-skills/pull/16
[#17]: https://github.com/94Hao94/hao-skills/pull/17
[#18]: https://github.com/94Hao94/hao-skills/pull/18
[#19]: https://github.com/94Hao94/hao-skills/pull/19
[#20]: https://github.com/94Hao94/hao-skills/pull/20
[#21]: https://github.com/94Hao94/hao-skills/pull/21
