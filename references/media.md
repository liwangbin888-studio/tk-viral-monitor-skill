# 素材准备与处理

建议使用 Python 3.10–3.13 在技能目录建立独立虚拟环境（Windows 多版本环境建议显式用 `py -3.13 -m venv .venv` 避开 3.14 轮子兼容问题；PowerShell 受限执行策略下直接调用 `.\.venv\Scripts\python.exe`），并执行 `python -m pip install -r requirements.txt`。

对手动提交作品，在独立工作目录创建 `assets.ndjson`（**必须保存为无 BOM 的 UTF-8**），每行一个 JSON 对象，例如：

    {"video_id":"123456789","local_media_path":"/path/to/source.mp4","media_evidence_level":"A"}

A 为已核对的原片，B 为能复核播放位置的录屏；仅有网页或封面时用 C，录屏时间和原片播放时间须校准。公开作品页可在浏览器核对元数据与评论后（不绕过登录墙或验证码），若网页 UI 无原生下载按钮，可通过 `uv tool run yt-dlp --no-playlist --write-info-json -f "bv*+ba/b" --merge-output-format mp4 -o "<dir>/%(id)s.%(ext)s" "<url>"` 拉取公开原片归档为 A 级；无法拉取时请操作人补充原片或录屏。

以下命令从 skill 目录运行，使用自己的素材和输出路径：

    python scripts/media_analyzer.py --assets /path/to/assets.ndjson --output-dir /path/to/evidence --model small

先读 `media-run.json` 中每项警告，再看 `frames.ndjson` 和 `transcripts.ndjson`。抽帧能定位候选片段，撰稿时应直接回看关键帧与原片动作。

**音轨核对与语音识别**：
- 具备多模态音视频读取能力时，可用 `ffmpeg -y -i source.mp4 -vn -ac 1 -ar 16000 -b:a 64k audio.mp3` 导出音轨直接核听，并与平台原生/自动字幕交叉核对（能发现自动字幕纠偏掩盖的发音误读或口音失误）；
- 若使用纯文本环境或需要自动化带时间戳转写 JSON，须在 `.venv` 另装 `openai-whisper`（首次使用会下载所选模型）；已有原生字幕时保留字幕及时间戳并逐段核对，转写质量检查发现重复、越界或背景音乐标签时复听后再引用。

榜单导出另用 `python scripts/pipeline.py ingest --input INPUT --output-dir OUT --archive-dir ARCHIVE`；输入和直接媒体下载器的参数见对应脚本 `--help`。特看与 FastMoss 分平台保留时间戳、店铺和商品身份，按视频 ID 交叉核验；窗口合格只表示收录资格。
