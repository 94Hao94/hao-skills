---
name: doc-archive
description: Hao 的飞书文档归档规范。把定稿文档（Word、PPT、PDF 等）沉淀到飞书知识库时使用：一项目一库、两索引（内部文档/正式文档）挂载、导入在线版并上传原版附件且回验 MD5、回索引页目录登记、改动优先原地更新保持链接稳定。lark-cli 通用用法见 lark-wiki、lark-drive、lark-doc。
---

# 飞书文档归档规范（`doc-archive`）

本 skill 约束定稿文档向飞书知识库沉淀与同步的**库结构、附件规则、回验标准与链接稳定策略**。`lark-cli` 的基础参数、鉴权与高风险授权协议由 `lark-shared`、`lark-wiki`、`lark-drive`、`lark-doc` 负责，不在本 skill 重复。

## 知识库组织原则

1. **一项目一库**：每个项目建立一个团队知识库，库名与项目名一致。
2. **定稿必入库**：所有最终确定下来的文档（不只对外正式件，**内部研判/对照/成本文档同样入库**）都必须沉淀到库中，不以聊天记录或本地文件代替。
3. **两级索引结构（严禁直接挂在空间根）**：飞书知识库没有文件夹节点，顶层固定建两篇文档节点作为索引，所有文档挂入对应索引下：

| 索引节点 | 收录范围 | 禁止混入 |
|---|---|---|
| `一、内部文档` | 需求比对、功能核对、成本测算、内部研判、内部方案 | 对外报送件 |
| `二、正式文档` | 已定稿并对外报送或签署的合同、确认书、验收单、变更单、对外纪要 | 内部标记、内部结论、成本信息 |

4. **权限与可见性必配**：内部文档不得向甲方开放；同库内无法分权时拆分成两个知识空间。建库或加人后必须配置成员与可见性，否则链接发出去对方无法访问。
5. **每新增文档必回索引登记**：每个索引页内维护一张 `## 目录` 表（`文档 | 版本 | 日期 | 编号 | 说明`），每次新增或改名后必须回索引页更新对应行。

## 原版附件规则

飞书导入会丢失部分样式，且附件上传后只是**静态快照**（后续改正文不会同步更新附件）。不同文件类型按以下规则归档：

| 文件类型 | 归档做法 | 回验要求 |
|---|---|---|
| `.docx`（Word） | `drive +import --type docx` 导入 → `wiki +move` 挂到目标索引下 → 文末追加 `# 附件` / `## 附件一　Word 版原件` → `docs +media-insert --type file --file-view card` 上传原件 → 删掉卡在附件前的「（本文档正文完）」 | 用 `docs +media-download` 下载回验，确认字节数与 MD5 与本地一致 |
| `.pptx`（PPT） | 原则：**互通无损则不单挂，否则必须单挂**。当前飞书幻灯片导入/导出存在字体、动画、SmartArt 等转换损耗且内部不能嵌文件卡片，默认 `drive +import --type slides` + `wiki +move` 挂索引下，同时在同一索引节点下 `drive +upload --wiki-token` 上传原 `.pptx` 附件；待真实 PPT 导入导出验证无损后再放宽 | 核对在线幻灯片与原 `.pptx` 节点均挂在对应索引下 |
| `.pdf` / `.xlsx` 等 | 直接用 `drive +upload --wiki-token <索引 node_token>` 挂在对应索引下 | 核对索引下存在节点且大小一致 |

**每次重新生成并原地刷新正文后，必须重新上传原版附件并回验大小/MD5。**

## 链接稳定与单版本策略

- **优先原地更新，不重导**：重新导入会生成新 token 与新链接，导致已发出的链接失效。改字用 `str_replace`，改段用 `block_replace`，换附件删旧 `figure` 块再插新文件，改标题用 `drive files patch`。
- **一份文档只保留一个在线版本**：若结构大改确需重导，新节点挂好并回验后，经用户确认立即删除旧节点，并通知收件人链接变更，绝不允许新旧两份并存。

## 命令清单与脚本

- 经验证的 `lark-cli` 标准命令与原地修改速查：[references/commands.md](references/commands.md)
- 常见归档坑与处理：[references/pitfalls.md](references/pitfalls.md)
- 自动化归档脚本（支持 `--dry-run` 预览完整命令序列）：`bash skills/doc-archive/scripts/publish_lark.sh --help`

## 持续改进

使用中遇到新的飞书 CLI 限制、导入映射差异或归档步骤调整时：
1. 先将踩坑记录到当前宿主记忆（Claude 用 `agentmemory`，Codex 用 `EP`）。
2. 将可复用的归档规则（限 `SKILL.md` 与 `references/*.md`）用 `scripts/skill_evolution.py stage` 暂存为候选，并在 `aitodo` 的 `hao-skills` 项目记一条 `needs_me`。
3. 经用户明确批准后运行 `publish --approval` 立即生效到安装包（保留回滚快照），再用 `backport` 开分支回写 PR 到 `hao-skills`，合并后以 `check-sync` 核对一致（`scripts/` 变更仍走开发 PR 流程）。
