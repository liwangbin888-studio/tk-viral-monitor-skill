# 飞书交付

使用用户配置的 `lark-cli`（默认 `--as user`）。Windows PowerShell 若拦截 `.ps1` 脚本，直接调用 `lark-cli.cmd`；`lark-cli` 要求 `@file` 与 `--file` 必须为当前工作目录下的相对路径，执行写操作前先 `cd` 到当前视频的工作目录（例如再传 `@./feishu/draft.xml`、`./evidence/VIDEO_ID/contact_sheet.jpg`）。

1. **解析坐标、读取表结构与查重**：用 `lark-cli base +url-resolve --url "<url>" --as user` 解析 `base_token` 与 `table_id`，执行 `lark-cli base +field-list --base-token BASE --table-id TABLE --as user > ./feishu/fields.json` 留存真实字段定义、类型与单选/多选选项。用 `base +record-get` 或 `+record-search` 按 `video_id` 或原视频链接查重：
   - 已有行：记录 `record_id` 与已有报告链接；已有报告需扩写时，先 `docs +fetch` 读取最新版再用 `docs +update` 局部修订。
   - 手动单链接直跑且表内无对应记录：建议先用 `base +record-upsert`（不传 `--record-id`，`任务状态` 先写 `"处理中"`）建占位行拿到 `record_id`，再建云文档以便写入双向记录链接与防重；或向用户确认新建后再写。
2. **校验 XML 并创建原生云文档**：编写 `./feishu/draft.xml`（无 BOM UTF-8），先运行本地门禁：
   `python scripts/delivery_validation.py check-xml --xml ./feishu/draft.xml --video-id VIDEO_ID`
   通过后执行 `lark-cli docs +create --doc-format xml --content @./feishu/draft.xml --as user`（需存放到团队共享文件夹或知识库节点时追加 `--parent-token TOKEN`；分享权限以本次用户授权为准）。**立即把返回保存为 `./feishu/doc_create_receipt.json`，结果不明确时先查再重试，严禁重复建档。**
3. **插入关键帧拼图并回读核验**：运行 `lark-cli docs +media-insert --doc DOC_ID --file ./evidence/VIDEO_ID/contact_sheet.jpg --selection-with-ellipsis "前三秒高光帧深拆" --align center --caption "原片关键帧拼图" --as user`；再用 `lark-cli docs +fetch --doc DOC_ID --detail with-ids --as user` 回读核验标题、视频 ID、`<img>` 块及分析正文完整无乱码。
4. **构造写表 JSON 并通过门禁**：只写存储字段，以字段 ID 或字段名为顶层键构造 `./feishu/record_payload.json`：单选（`multiple: false`，如 `任务状态`、`跟进结论`、`内容优先级`）必须传选项名字符串（如 `"已完成"`，**不要传数组**）；多选（如 `标签`）传字符串数组；不写入 `提交人`、`提交时间` 或其他只读/公式/附件字段；不自造 `fields.json` 之外的新选项。写表前**必须**通过门禁：
   `python scripts/delivery_validation.py check-record --payload ./feishu/record_payload.json --schema ./feishu/fields.json --video-id VIDEO_ID --doc-receipt ./feishu/doc_create_receipt.json`
5. **写回工作台并回读对照**：写回单条记录使用 `lark-cli base +record-upsert --base-token BASE --table-id TABLE --record-id RECORD_ID --json @./feishu/record_payload.json --as user`（仅新建记录时省略 `--record-id`；`+record-batch-update` 仅用于把同一份值批量覆盖多行，勿用于逐行写不同内容）。写完立即用 `base +record-get --format json --as user` 回读，核对 `ignored_fields` 为空以及视频 ID、报告链接、摘要、状态和选项完全一致。写表失败时保留已建文档，从回读记录开始重试。
