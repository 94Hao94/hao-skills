# 飞书归档常见坑

| 坑 | 现象 | 处理 |
|---|---|---|
| 「本文档正文完」卡在附件前 | `append` 之后附件出现在「正文完」后面，语义断层 | 先用 `docs +fetch --detail with-ids` 找出「正文完」段落 ID，再用 `docs +update --command block_delete` 删掉 |
| 正文改了但忘了重传附件 | 飞书在线版已是新版，但文末 `.docx` 卡片还是旧快照 | 附件是静态快照：每次正文改动都必须删旧 `figure` 块、重插新文件，并用 `docs +media-download` 比对 MD5 |
| 重导换了链接 | 每次删除重导都会生成新 `node_token` / `obj_token`，之前发在待办或群里的链接全失效 | 优先原地修改（`str_replace` / `block_replace` / `drive files patch`）；确实大改重导时，建好新节点后立刻删旧节点并通知收件人 |
| 盲目 `--command append` 登记索引 | 索引页 `## 目录` 表格后面通常还有「入库动作清单」，append 会把表格行加到页面末尾变成普通段落 | 先 `docs +fetch --detail with-ids` 拿表格末尾块 ID，在目录表格内部插行 |
| 建库或发链接后未配成员权限 | 链接发出去对方打不开或提示无权限 | 建库后立即检查成员与可见性；对内/对外无法在同一库分权时拆成两个知识空间 |
| PPT 只导入为飞书幻灯片未挂原件 | 飞书幻灯片对复杂字体/动画/SmartArt 转换有损，且页面内无法放附件卡片 | 按当前规范导入幻灯片的同时，在同一索引节点下 `drive +upload --wiki-token` 上传原 `.pptx` |
| 误把未验证的命令写进脚本 | 如调用不存在的 `drive +update-title` | 改标题使用已核实的 `lark-cli drive files patch` |
