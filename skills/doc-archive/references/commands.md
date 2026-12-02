# 飞书归档标准命令参考

以下命令均基于本机已核验的 `lark-cli` 参数。执行真实写入或高风险删除前，遵守 `lark-shared` 授权协议。

## 1. 首次入库流程（`.docx`）

```bash
# 0) 确认用户登录态
lark-cli auth status --json --verify

# 1) 建库（仅项目首次）
lark-cli wiki +space-create --as user --name "<项目名>" --description "<说明>" --format json

# 2) 导入 .docx 为飞书在线文档（记录返回的 obj_token）
lark-cli drive +import --as user --file "output/<文件名>.docx" --type docx --name "<文档名>" --format json

# 3) 移入知识库目标索引节点下（直接挂到「一、内部文档」或「二、正式文档」下）
lark-cli wiki +move --as user --obj-type docx --obj-token "<obj_token>" \
  --target-space-id "<space_id>" --target-parent-token "<索引 node_token>" --format json
# 若遇到跨空间或权限限制可先移入空间根，再用 --node-token 移入目标父节点：
# lark-cli wiki +move --as user --obj-type docx --obj-token "<obj_token>" --target-space-id "<space_id>" --format json
# lark-cli wiki +move --as user --node-token "<new_node_token>" --target-parent-token "<索引 node_token>" --format json

# 4) 文末追加「附件」章节
lark-cli docs +update --as user --doc "<obj_token>" --command append --doc-format markdown \
  --content $'# 附件\n\n## 附件一　Word 版原件\n\n本附件与上文同源，供下载、批注与打印签署。'

# 5) 在文末插入原版 .docx 卡片（先阅读 lark-doc 的 media-insert 规范）
lark-cli docs +media-insert --as user --doc "<obj_token>" --type file \
  --file "output/<文件名>.docx" --file-view card --format json

# 6) 查看块 ID，删掉卡在附件前的「（本文档正文完）」并检查附件块 token
lark-cli docs +fetch --as user --doc "<obj_token>" --detail with-ids --format json
lark-cli docs +update --as user --doc "<obj_token>" --command block_delete --block-id "<block_id>"

# 7) 下载附件回验大小与 MD5
lark-cli docs +media-download --as user --token "<media_file_token>" --type media \
  --output "/tmp/verify_doc.docx" --overwrite --format json
```

## 2. `.pptx` 与其他原版文件归档

```bash
# PPT：先导入为飞书幻灯片并挂到索引下，再上传原 .pptx 到同一索引节点下
lark-cli drive +import --as user --file "output/<文件名>.pptx" --type slides --name "<文档名>" --format json
lark-cli wiki +move --as user --obj-type slides --obj-token "<slides_token>" \
  --target-space-id "<space_id>" --target-parent-token "<索引 node_token>" --format json
lark-cli drive +upload --as user --file "output/<文件名>.pptx" --name "<文件名>.pptx" \
  --wiki-token "<索引 node_token>" --format json

# PDF / Excel 等直接上传为索引子节点
lark-cli drive +upload --as user --file "output/<文件名>.pdf" --name "<文件名>.pdf" \
  --wiki-token "<索引 node_token>" --format json
```

## 3. 回索引页登记目录

> **注意**：许多索引页在 `## 目录` 表格之后还有 `## 入库动作清单` 等后续章节，**不要盲目对整篇文档用 `--command append`**，否则新行会落到表格外面。

先执行：

```bash
lark-cli docs +fetch --as user --doc "<索引页 obj_token>" --detail with-ids --format json
```

获取目录表格末尾一行的 `block_id` 后，按 `lark-doc` XML 表格行规范在目录表内插入一行（格式对应 `| [<文档名>](<wiki 链接>) | <版本> | <日期> | <编号> | <说明> |`）。

## 4. 链接稳定策略（原地改，不重导）

| 要改的内容 | 做法 |
|---|---|
| 局部文字/数值 | `lark-cli docs +update --as user --doc "<obj_token>" --command str_replace --pattern "旧" --content "新"` |
| 整段内容 | 先 `docs +fetch --detail with-ids` 查块 ID，再 `docs +update --command block_replace --block-id "<id>" --content '<p>…</p>'` |
| 更新附件快照 | 删旧 `figure` 块 → `docs +media-insert --type file --file-view card` → `docs +media-download` 回验 MD5 |
| 修改文档/节点标题 | `lark-cli drive files patch --as user --file-token "<token>" --type <docx\|wiki\|slides\|file> --data '{"new_title":"<新名>"}'` |
| 结构大改必须替换节点 | 新节点挂好并回验后，经用户确认执行 `lark-cli wiki +node-delete --as user --node-token "<旧 node_token>" --obj-type wiki --yes` 并通知收件人新链接 |
