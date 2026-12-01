# 素材准备与处理

使用 Python 3.10 以上版本。在独立虚拟环境中执行 python -m pip install -r requirements.txt。自动语音识别另装 openai-whisper，首次使用会下载所选模型。已有原生字幕时保留字幕及时间戳，并逐段和原声核对。

对手动提交作品，在工作目录创建 assets.ndjson，每行一个 JSON 对象，例如：

    {"video_id":"123456789","local_media_path":"/path/to/source.mp4","media_evidence_level":"A"}

A 为已核对的原片，B 为能复核播放位置的录屏。仅有网页或封面时用 C。录屏时间和原片播放时间须校准。以下命令从 skill 目录运行，使用自己的素材和输出路径：

    python scripts/media_analyzer.py --assets /path/to/assets.ndjson --output-dir /path/to/evidence --model small

先读 media-run.json 中每项警告，再看 frames.ndjson 和 transcripts.ndjson。抽帧能定位候选片段；撰稿时应回看动作和口播。转写质量检查发现重复、越界或背景音乐标签时，复听后再引用。

榜单导出另用 python scripts/pipeline.py --input INPUT --output-dir OUT --archive-dir ARCHIVE；输入和直接媒体下载器的参数见对应脚本 --help。特看与 FastMoss 分平台保留时间戳、店铺和商品身份，按视频 ID 交叉核验。窗口合格只表示收录资格。
