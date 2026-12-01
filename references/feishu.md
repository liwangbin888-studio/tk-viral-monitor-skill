# 飞书交付

使用用户配置的 lark-cli。运行时从用户给的工作台链接解析 Base 与 table 参数。通过当前用户身份读取视图与表结构，依实际字段名映射视频链接、任务状态、中文分析报告、拆解总结等字段。

1. 用 lark-cli base +record-get 按 record_id 回读单条，核对源视频 ID。保存已有报告链接。已有报告需要丰富时，通过 docs +fetch 读取最新版本，使用 docs +update 局部修订。
2. 新文档使用 docs +script 初始化并校验 XML 草稿。用 docs +create --doc-format xml --content @./draft.xml --as user 创建。把文档 ID 和 URL 立即记入本地任务回执。创建结果不明确时先核实现存文档，避免重复创建。
3. 用 docs +fetch --detail with-ids 回读标题、视频 ID、时间码、截图及分析正文。分享范围以本次用户授权为准。
4. 写表前再次检查源链接和现有报告。把稳定记录 ID、实际字段 ID 组成更新 JSON，结构为 {"update_records":{"RECORD_ID":{"REPORT_FIELD_ID":"DOCUMENT_URL","SUMMARY_FIELD_ID":"中文摘要","STATUS_FIELD_ID":["已完成"]}}}。仅在相应字段类型及状态选项匹配时使用该值。保留提交时间、提交人及他人新增内容。
5. 用 base +record-batch-update --base-token BASE --table-id TABLE --json @./update.json --as user 提交，再用 +record-get 回读。逐条对照视频 ID、报告链接、摘要和完成状态。写表失败时保留已有文档，重试从回读记录开始。
