# 从安装到交付第一份 TikTok 视频拆解报告

第一次使用，准备一条自己有权分析的短视频，最好同时有作品链接和原视频文件。在 Codex 里先跑通一份本地中文报告。要把结果交给飞书工作台时，再连接自己的飞书账号。

## 一、新设备安装

[下载 Skill 安装包](https://github.com/liwangbin888-studio/tk-viral-monitor-skill/releases/latest/download/tk-viral-monitor.zip)，将包内的 tk-viral-monitor 目录解压到 ~/.codex/skills/。也可以用下面的 Git 命令安装并获取更新。

可以把下面这段直接发给新设备上的 Codex：

> 请将 GitHub 仓库 liwangbin888-studio/tk-viral-monitor-skill 安装到我的 Codex 用户技能目录，目录名用 tk-viral-monitor。为它建立 Python 3.10 或更高版本的独立环境，安装 requirements.txt，运行仓库的单元测试，检查媒体分析脚本能否启动。告诉我实际通过了哪些检查。

也可以在 macOS 或 Linux 终端执行以下命令。请先安装 Git 和 Python 3.10+。

~~~bash
mkdir -p ~/.codex/skills
git clone https://github.com/liwangbin888-studio/tk-viral-monitor-skill.git ~/.codex/skills/tk-viral-monitor
cd ~/.codex/skills/tk-viral-monitor
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python scripts/media_analyzer.py --help
python scripts/delivery_validation.py --help
~~~

已有同名安装时，在该目录运行 `git status`，确认本地改动后用 `git pull --ff-only` 更新。Windows 用户也可让 Codex 按上面的安装指令完成操作；若本机同时装有 Python 3.14，建议显式用 `py -3.13 -m venv .venv` 建环境。若 PowerShell 默认 `Restricted` 策略拦截 `.ps1` 脚本，可跳过激活直接用 `.\.venv\Scripts\python.exe` 运行脚本，并用 `lark-cli.cmd` 替代 `lark-cli`。需要自动化语音识别时，在该虚拟环境运行 `python -m pip install openai-whisper`，首次使用所选模型需要下载权重；多模态环境也可直接用 `ffmpeg` 导出音频核听。素材文件放在独立工作目录中。

## 二、第一次拆一条视频

安装后打开新的 Codex 会话，附上视频文件，填入自己的链接，再发送：

> 用 tk-viral-monitor 拆解这条视频。作品链接是【粘贴链接】，附件是同一作品的原片。请先核对账号、视频 ID 和时长，再分析前三秒、完整时间轴和评论里的购买顾虑。给我一份本地中文报告，包含带时间码的截图、一版能拍的新版脚本和两个可对测的开头。能取得多少条有正文的评论就写多少条。请直接完成素材处理和撰稿。

有文件但没有作品链接，也可以先做画面与声音拆解，把来源和评论留作待补。只有链接时，先检查作品能否播放或取得同一原片。如果手头只有封面，补一份原片或可核验播放进度的录屏，再分析动作与节奏。

| 任务入口 | 谁来选片 | 需要先核对什么 |
| --- | --- | --- |
| 指定链接或本地视频 | 使用者已经选好 | 账号、作品 ID、文件对应关系。可用于各品类 |
| 飞书待拆解队列 | 按用户给的视图和条件筛选 | 提交日期、时区、状态、原链接与稳定记录 ID。逐条执行 |
| 女装榜单导出 | 按监测规则筛选候选 | 现行配置使用发布后 72 小时内带时间的累计播放快照，门槛为严格超过 50,000。保留平台、时间、店铺与商品依据。[监测配置](../config/monitoring-policy.json) |

## 三、素材如何成为一份可复核的报告

| 步骤 | 操作 | 完成时应当看到 |
| --- | --- | --- |
| 绑定来源 | 记录作品 URL、视频 ID、账号、时长、采集时间和商品信息。工作台任务另存记录 ID | 每个文件、评论样本和报告都能指回同一作品 |
| 抽帧与听写 | 原片标 A，可核对播放位置的录屏标 B，仅页面标 C。默认开头按约 0.5 秒取帧，随后按约 2 秒取帧。读原片实际时间码，回听声音 | 带时间码的截图、帧索引、已有字幕或经核对的转写，另列缺口 |
| 解析创意 | 找出首帧吸引物、第一句可听见的台词、商品露出、证明动作与结尾。指出哪句话是作者宣称，哪一项在画面中能验证 | 编导可以拖到原片相应秒数复核判断 |
| 整理评论 | 按评论 ID 去重，保留原话、译意、来源和样本分母。分别整理质疑、求证、购买问题和反例 | 每个重要顾虑对应一个拟补拍镜头。仅有评论数时注明缺少正文 |
| 创作与复核 | 写目标人群、核心卖点、吸引机制、分镜、英文或目标市场口播及中文意思。给两个只改一个变量的开头 | 一份可独立阅读的中文报告，以及编导能直接执行的脚本。[报告模板](../references/report-template.md) |

**怎样判断写得够具体？** 假设视频展示压缩袋，观众追问「明天会不会又鼓起来」。新版可以拍同一条被子入袋后的侧面厚度，贴上时间，次日同机位复测。报告应区分原片已经展示的效果、评论提出的疑问，以及这次建议补拍的实测。若尚未复测，脚本结尾留给真实读数。

### 想自己核对抽帧结果

按[素材处理说明](../references/media.md)建立 assets.ndjson，每行写入一条真实素材的 video_id、local_media_path 和 media_evidence_level。在安装目录、已激活的虚拟环境中运行：

~~~bash
python scripts/media_analyzer.py --assets /path/to/assets.ndjson --output-dir /path/to/evidence
~~~

把两个路径换成自己的文件与输出目录。先打开 media-run.json，核对每条素材的 keyframe_count、duration_seconds 和 warnings。再打开对应视频目录下的 contact_sheet.jpg，按 frames.ndjson 回到单帧。transcripts.ndjson 保存可用转写，segments.ndjson 提供结构候选。media-run.json 中的 completed 为 0 是脚本设计，它只负责提取素材；在当前 Codex 会话中继续执行报告模板，才会形成完整拆解。

## 四、需要飞书时怎样交付

GitHub 授权用于安装 Skill，飞书授权用于读工作台、建文档和写表。每位成员在设备上配置 lark-cli，用有目标工作台权限的飞书账号登录。先用 `lark-cli auth status`（Windows 受限 PowerShell 用 `lark-cli.cmd auth status`）确认用户身份，再让 Codex 只读检查一条记录和目标字段。遇到缺少权限的提示时，按实际需要授权。登录凭据留在本机。

**可以直接发给 Codex 的任务指令**

> 用 tk-viral-monitor 处理【飞书工作台链接】里【提交日期】、状态为「待拆解」的记录。先核对视频链接和记录 ID，逐条拆解。每条创建一份原生中文飞书文档并嵌入关键帧拼图，把文档链接和摘要写回对应记录，再回读核对。已有报告则沿用原文档补充。最后给我已完成、待补素材和写回失败的实际数量。

详细报告放在飞书文档，工作台保留链接、摘要和状态。使用 `lark-cli` 传递 `@file` / `--file` 时须先进入当前任务目录再传相对路径（团队协作可加 `--parent-token` 指定共享文件夹）。文档创建后先保存回执与 URL，再插入关键帧拼图并回读标题、视频 ID 和截图；写表前重新核对源链接、字段选项及记录 ID 并运行 `scripts/delivery_validation.py` 门禁，写入后立即回读该行确认无 `ignored_fields` 且内容完整。若云文档已生成而写表失败，沿用原 URL 继续写回即可。[飞书命令和字段映射](../references/feishu.md)

## 五、第一次交付的验收与排错

| 你看到的现象 | 下一步 |
| --- | --- |
| 新会话找不到 Skill | 确认用户技能目录下是 tk-viral-monitor/SKILL.md，解压时没有多嵌套一层；重新开会话再调用 |
| 缺少 av、PIL 或 numpy | 在安装目录激活创建的虚拟环境，再安装 requirements.txt；让 Codex 用同一个 Python 运行脚本 |
| Windows 报 `.ps1` 禁止运行或 `lark-cli` 报 `--file must be a relative path` | 直接用 `.\.venv\Scripts\python.exe` 和 `lark-cli.cmd`；先 `cd` 到当前视频工作目录，再传 `./...` 或 `@./...` 相对路径 |
| 有截图，台词为空或重复 | 检查原片有无可辨语音、Whisper 是否已装及 media-run.json 的警告。已有字幕可按原声核对；音乐和环境声按实际所听记录 |
| 有播放量，没有评论正文或成交数据 | 报告注明样本缺失与指标来源。把当前累计播放、窗口内快照、商品 GMV 和单视频成交分开 |
| 飞书报无权限或写错字段类型 | 检查登录身份、目标表编辑权限、实际字段 ID 及单选项。保留已建文档，修正后只重试未完成的步骤 |

交付前随机点开一张截图和一条引用评论，核实它们属于原作品。读新版脚本的第一镜和最后一镜，看结尾是否回答了开头的问题。云端任务最后从工作台打开报告，确认标题、视频 ID 和该行源链接一致。
