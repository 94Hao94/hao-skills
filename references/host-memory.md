# 宿主记忆接入（EP）

外置记忆系统只有 Evolving Profile（EP）。路由规则以 [development-spec.md](development-spec.md) 第 1.4 节为准，
本文只记接入方式。agentmemory 已于 2026-12-16 停用并卸载。

| 宿主 | 接入 | 能力 |
| --- | --- | --- |
| Codex | EP 安装器提供的 `evolving_profile_controller` 与 hook | 自动记录、召回、来源回读 |
| Claude Code | 用户级 MCP `evolving_profile_writer` | 只有 `retain`，显式写入；上下文来自自带项目记忆和近期会话 |

## Claude Code

```sh
claude mcp add --transport http --scope user evolving_profile_writer \
  http://127.0.0.1:8888/mcp/personal-memory/
```

该端点除 `retain` 外还提供读取、修改和删除工具。在 `~/.claude/settings.json` 的 `permissions.deny`
里逐个加入 `mcp__evolving_profile_writer__<工具名>`，只留 `retain`。拒绝名单不会自动覆盖新工具：
**EP 升级后重新列出工具并补齐**。

写入约定：`tags` 用 `project:<仓库>`，`metadata.source` 为 `claude-code`，`document_id` 稳定唯一，
以免重复写入；不写密钥、原始对话或测试数据。

EP 官方说明不支持把 Codex 的 hook 复制给 Claude，因此 Claude 没有自动记录。
EP 不可用时如实报告未写入；自带项目记忆照常使用，但不能当作已写入 EP。

对照实验期间（2026-12-16 起），Claude 不读取 EP，只用自带项目记忆和近期会话，用来与使用 EP 的
Codex 比较。两边所用模型和客户端也不同，直接对比不能单独证明 EP 的作用；要得出这个结论，
须在同一宿主上比较开启与关闭 EP 召回的结果。
