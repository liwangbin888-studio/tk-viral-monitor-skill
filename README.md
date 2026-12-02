# TikTok 爆款拆解 Skill

**新成员从这里开始**：[完整流程指南：安装、拆解第一条视频、飞书交付与排错](docs/workflow.md)。内含可以直接发给 Codex 的任务指令。

[下载 Skill 安装包](https://github.com/liwangbin888-studio/tk-viral-monitor-skill/releases/latest/download/tk-viral-monitor.zip)，或将本仓库克隆到 ~/.codex/skills/tk-viral-monitor/，在新会话中调用 tk-viral-monitor。入口和调用示例见 [SKILL.md](SKILL.md)。

支持手动视频与工作台任务、榜单导出筛选、媒体证据提取、中文创意报告与飞书回写。分析和云端交付由运行此 Skill 的智能体按流程执行。首次使用需提供可访问的视频或文件，以及目标工作台。写飞书需要本机 lark-cli 和使用者对目标文档及表的权限。

运行 python -m unittest discover -s tests 检查发布窗口与转写质量规则。媒体依赖与命令见 [素材处理](references/media.md)。
