#!/usr/bin/env python3
"""Extract transcript, keyframes and evidence-backed analysis candidates.

This stage deliberately emits candidates with evidence and confidence instead
of pretending that a heuristic is a final editorial judgement.
"""
from __future__ import annotations
import argparse, json, math, re, sys
from pathlib import Path
from typing import Any
from transcript_quality import audit_transcript

import av
import numpy as np
from PIL import Image, ImageDraw, ImageFont

try:
    import whisper
except Exception as exc:  # pragma: no cover
    whisper = None
    WHISPER_IMPORT_ERROR = exc
else:
    WHISPER_IMPORT_ERROR = None

ROOT = Path(__file__).resolve().parents[1]


def read_ndjson(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_ndjson(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def decode_audio(path: Path, target_rate: int = 16000) -> np.ndarray:
    chunks = []
    with av.open(str(path)) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            return np.zeros(0, dtype=np.float32)
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=target_rate)
        for frame in container.decode(stream):
            for output in resampler.resample(frame):
                chunks.append(output.to_ndarray().reshape(-1))
        for output in resampler.resample(None):
            chunks.append(output.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.float32) if chunks else np.zeros(0, dtype=np.float32)


def transcribe(path: Path, model_name: str, language: str | None = None) -> list[dict[str, Any]]:
    if whisper is None:
        raise RuntimeError(f"openai-whisper 未安装: {WHISPER_IMPORT_ERROR}")
    audio = decode_audio(path)
    if len(audio) == 0:
        return []
    model = whisper.load_model(model_name)
    result = model.transcribe(audio, language=language, task="transcribe", fp16=False,
                              verbose=False, condition_on_previous_text=True, temperature=0)
    return [{"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2),
             "text": s["text"].strip()} for s in result.get("segments", []) if s.get("text", "").strip()]


def extract_keyframes(path: Path, out_dir: Path, interval: float = 2.0, max_frames: int = 80) -> list[dict[str, Any]]:
    if interval <= 0 or max_frames < 7:
        raise ValueError("关键帧间隔必须大于 0，帧数上限至少为 7（保留前三秒）")
    container = av.open(str(path))
    stream = next((s for s in container.streams if s.type == "video"), None)
    if stream is None:
        container.close()
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    fps = float(stream.average_rate) if stream.average_rate else 25.0
    next_sample = 0.0
    frames: list[dict[str, Any]] = []
    for index, frame in enumerate(container.decode(stream)):
        seconds = float(frame.pts * frame.time_base) if frame.pts is not None else index / fps
        if len(frames) >= max_frames:
            break
        if seconds + 0.001 < next_sample:
            continue
        next_sample = next_sample + 0.5 if next_sample < 3 else next_sample + interval
        image = frame.to_image().convert("RGB")
        path_out = out_dir / f"frame_{len(frames)+1:03d}_{seconds:07.2f}s.jpg"
        image.save(path_out, quality=88)
        frames.append({"time": round(seconds, 2), "path": str(path_out.resolve())})
    if frames:
        make_contact_sheet(frames, out_dir / "contact_sheet.jpg")
    container.close()
    return frames


def make_contact_sheet(frames: list[dict[str, Any]], output: Path, columns: int = 4) -> None:
    thumbs = []
    for row in frames:
        image = Image.open(row["path"]).convert("RGB")
        image.thumbnail((320, 180))
        canvas = Image.new("RGB", (320, 210), "white")
        canvas.paste(image, ((320-image.width)//2, 0))
        draw = ImageDraw.Draw(canvas)
        draw.text((8, 186), f"{row['time']:.2f}s", fill="black")
        thumbs.append(canvas)
    rows = math.ceil(len(thumbs) / columns)
    sheet = Image.new("RGB", (columns*320, rows*210), "#eeeeee")
    for i, thumb in enumerate(thumbs):
        sheet.paste(thumb, ((i % columns)*320, (i // columns)*210))
    sheet.save(output, quality=90)


STAGE_RULES = [
    ("Hook", 0, 3, []),
    ("CTA", None, None, ["点击", "下单", "链接", "进店", "评论区", "关注"]),
    ("优惠/稀缺", None, None, ["优惠", "折扣", "便宜", "库存", "限时", "最后"]),
    ("演示/证明", None, None, ["对比", "试穿", "拉伸", "测试", "看一下", "评论", "订单"]),
    ("利益表达", None, None, ["显瘦", "遮肉", "舒服", "保暖", "透气", "方便", "不掉色"]),
    ("问题/场景", None, None, ["烦恼", "担心", "不会", "总是", "显胖", "太透", "难搭", "不知道"]),
    ("产品出现", None, None, ["面料", "版型", "尺码", "衣服", "外套", "裙", "裤", "上身"]),
]


def classify_stage(text: str, start: float, end: float, total: float) -> str:
    if start < 3:
        return "Hook"
    for stage, _, _, keywords in STAGE_RULES[1:]:
        if any(k in text for k in keywords):
            return stage
    if total and start > total * 0.86:
        return "结尾/循环"
    return "待复核"


def candidates(video_id: str, transcript: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    total = transcript[-1]["end"] if transcript else 0
    segments = []
    tags = set()
    for i, item in enumerate(transcript, 1):
        stage = classify_stage(item["text"], item["start"], item["end"], total)
        if stage != "待复核":
            tags.add({"Hook":"结果先行", "问题/场景":"问题场景", "演示/证明":"试穿对比",
                      "利益表达":"结果先行", "产品出现":"细节展示", "优惠/稀缺":"优惠稀缺",
                      "CTA":"CTA", "结尾/循环":"循环结尾"}.get(stage, "细节展示"))
        segments.append({"video_id": video_id, "sequence": i, "start": item["start"], "end": item["end"],
                         "stage": stage, "visual": "待从关键帧复核", "text": item["text"],
                         "highlight": "高" if stage in {"Hook", "CTA", "演示/证明"} else "中",
                         "evidence_status": "待复核"})
    keyword_groups = {
        "买点": ["显瘦", "遮肉", "舒服", "保暖", "透气", "优惠", "折扣", "便宜", "一衣多穿"],
        "卖点": ["面料", "版型", "尺码", "设计", "工艺", "防水", "弹力", "不掉色"],
        "痛点": ["显胖", "太透", "难搭", "担心", "烦恼", "不会", "不舒服", "尺码不准"],
    }
    concepts = []
    for kind, keywords in keyword_groups.items():
        hits = [item for item in transcript if any(k in item["text"] for k in keywords)]
        if hits:
            evidence = hits[0]
            matched = [k for k in keywords if k in evidence["text"]]
            concepts.append({"analysis_name": f"{video_id}-{kind}", "video_id": video_id, "object": kind,
                             "evidence": evidence["text"], "timecode": f"{evidence['start']:.2f}-{evidence['end']:.2f}s",
                             "tags": matched, "conclusion": "；".join(matched),
                             "evidence_types": ["口播"], "confidence": "中", "human_confirmed": False})
        else:
            concepts.append({"analysis_name": f"{video_id}-{kind}", "video_id": video_id, "object": kind,
                             "evidence": "", "timecode": "", "tags": [], "conclusion": "",
                             "evidence_types": [], "confidence": "低", "human_confirmed": False})
    return segments, concepts, sorted(tags)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", type=Path, required=True, help="pipeline 输出的 assets.ndjson")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--model", default="small")
    ap.add_argument("--language", default=None, help="省略时自动识别原片语言")
    ap.add_argument("--frame-interval", type=float, default=2.0)
    ap.add_argument("--max-frames", type=int, default=80)
    args = ap.parse_args()
    assets = read_ndjson(args.assets)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    all_transcripts, all_segments, all_concepts, all_frames = [], [], [], []
    summary = []
    model_loaded = False
    for asset in assets:
        path_value = asset.get("local_media_path") or asset.get("file_url")
        evidence_level = asset.get("media_evidence_level") or ("A" if asset.get("download_status") == "成功" else "C")
        if evidence_level not in {"A", "B"} or not path_value:
            summary.append({"video_id": asset.get("video_id"), "status": "跳过", "reason": asset.get("note", "缺少A/B级视觉证据")})
            continue
        path = Path(path_value)
        if not path.exists():
            summary.append({"video_id": asset.get("video_id"), "status": "失败", "reason": "归档路径不存在"})
            continue
        transcript, frames, warnings = [], [], []
        # Visual evidence survives even when audio recognition is unavailable.
        video_dir = args.output_dir / re.sub(r"[^\w.-]", "_", asset["video_id"])
        try:
            frames = extract_keyframes(path, video_dir, args.frame_interval, args.max_frames)
            with av.open(str(path)) as container:
                duration = float(container.duration / av.time_base) if container.duration else None
            for index, item in enumerate(frames, 1):
                all_frames.append({"video_id": asset["video_id"], "evidence_id": f"frame:{index}", **item})
        except Exception as exc:
            duration = None
            warnings.append(f"关键帧提取失败: {exc}")
        try:
            transcript = transcribe(path, args.model, args.language)
            model_loaded = True
            quality = audit_transcript(transcript, duration)
            video_dir.mkdir(parents=True, exist_ok=True)
            (video_dir / "asr-raw.json").write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
            (video_dir / "asr-quality.json").write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8")
            if quality["status"] == "needs_review":
                warnings.append("ASR待复核，未用于台词或买卖痛点提取: " + ",".join(quality["reasons"]))
                transcript = []
            for item in transcript:
                all_transcripts.append({"video_id": asset["video_id"], **item})
            segs, concepts, tags = candidates(asset["video_id"], transcript)
            all_segments.extend(segs)
            all_concepts.extend(concepts)
        except Exception as exc:
            tags = []
            warnings.append(f"转写失败: {exc}")
        summary.append({"video_id": asset["video_id"],
                        "status": "素材证据已提取" if frames else "失败",
                        "analysis_kind": "启发式候选，尚未执行内容拆解技能",
                        "transcript_count": len(transcript), "keyframe_count": len(frames),
                        "duration_seconds": duration, "structure_tags": tags, "warnings": warnings})
    write_ndjson(args.output_dir / "transcripts.ndjson", all_transcripts)
    write_ndjson(args.output_dir / "segments.ndjson", all_segments)
    write_ndjson(args.output_dir / "pain_sell_buy.ndjson", all_concepts)
    write_ndjson(args.output_dir / "frames.ndjson", all_frames)
    (args.output_dir / "media-run.json").write_text(json.dumps({
        "asset_count": len(assets), "evidence_extracted": sum(x["status"] == "素材证据已提取" for x in summary),
        "completed": 0,
        "failed": sum(x["status"] == "失败" for x in summary), "skipped": sum(x["status"] == "跳过" for x in summary),
        "model": args.model, "whisper_available": model_loaded or whisper is not None, "items": summary
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "items": summary}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
