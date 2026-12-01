#!/usr/bin/env python3
"""Stage-1 pipeline for TK fashion viral-video monitoring.

The pipeline is intentionally source-neutral: TeKan/Fastmos adapters can emit the
same JSONL contract, while the downstream filter, archive and analysis records
remain stable.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
import sys
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from qualification_v2 import active as growth_v2_active, category_scope_issue, evaluate as qualify_growth_v2

THRESHOLD = 50_000
LOCAL_TZ = timezone(timedelta(hours=8))
SOURCE_NAMES = {
    "tekan": "特看",
    "tabcut": "特看",
    "特看": "特看",
    "fastmos": "Fastmos",
    "fastmoss": "Fastmos",
    "fastmos.com": "Fastmos",
    "tk_internal": "TK 内部",
    "manual": "人工",
}


def parse_dt(value: Any) -> datetime:
    if value is None or value == "":
        raise ValueError("missing datetime")
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        # Tabcut and some FastMoss exports use Unix seconds or milliseconds.
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("invalid datetime")
        if abs(number) >= 100_000_000_000:
            number /= 1000
        dt = datetime.fromtimestamp(number, tz=timezone.utc)
    else:
        text = str(value).strip().replace("Z", "+00:00")
        if text.isdigit():
            number = float(text)
            if number >= 100_000_000_000:
                number /= 1000
            dt = datetime.fromtimestamp(number, tz=timezone.utc)
        else:
            text = text.replace("/", "-")
            dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL_TZ)
    return dt.astimezone(LOCAL_TZ)


def iso(dt: datetime) -> str:
    return dt.astimezone(LOCAL_TZ).isoformat(timespec="seconds")


def normalize_url(value: str) -> str:
    """Remove tracking query params while retaining the canonical video URL."""
    if not value:
        return ""
    p = urlsplit(value.strip())
    keep = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
            if k.lower() in {"item_id", "video_id", "lang", "region"}]
    path = p.path.rstrip("/")
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), path, urlencode(keep), ""))


def first(record: dict[str, Any], *names: str, default: Any = None) -> Any:
    for name in names:
        if name in record and record[name] not in (None, ""):
            return record[name]
    return default


def int_or_none(value: Any) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "").replace("，", "")
    # Platform exports often format large counts as 5.2万 / 1.3亿.
    unit = 1
    if text.endswith("万"):
        unit, text = 10_000, text[:-1]
    elif text.endswith("亿"):
        unit, text = 100_000_000, text[:-1]
    elif text.lower().endswith("k"):
        unit, text = 1_000, text[:-1]
    elif text.lower().endswith("m"):
        unit, text = 1_000_000, text[:-1]
    try:
        return int(float(text) * unit)
    except ValueError:
        digits = re.sub(r"[^0-9-]", "", text)
        return int(digits) if digits not in ("", "-") else None


def is_fashion_category(value: Any) -> bool:
    """Return whether a source category belongs to the requested fashion scope."""
    text = str(value or "").strip().lower()
    if not text:
        return True
    keywords = (
        "服饰", "服装", "女装", "男装", "童装", "鞋", "箱包", "包袋", "配饰", "内衣",
        "fashion", "apparel", "clothing", "womenswear", "menswear", "kidswear",
        "shoes", "footwear", "accessories", "bags",
    )
    return any(keyword in text for keyword in keywords)


def read_rows(path: Path) -> list[dict[str, Any]]:
    if path.suffix.lower() in {".json", ".jsonl", ".ndjson"}:
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return []
        if path.suffix.lower() == ".json":
            data = json.loads(text)
            return data if isinstance(data, list) else [data]
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as stream:
            return list(csv.DictReader(stream))
    raise ValueError(f"unsupported input format: {path.suffix}")


def stable_key(row: dict[str, Any]) -> str:
    platform_id = str(first(row, "platform_video_id", "video_id", "视频 ID", default="")).strip()
    if platform_id:
        return f"{str(first(row, 'platform', '平台', default='unknown')).lower()}:{platform_id}"
    url = normalize_url(str(first(row, "video_url", "url", "视频链接", default="")))
    if not url:
        raise ValueError("missing platform_video_id and video_url")
    return "url:" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]


def canonicalize(raw: dict[str, Any], run_at: datetime) -> dict[str, Any]:
    published = parse_dt(first(raw, "published_at", "publish_time", "createTime", "发布时间"))
    observed = parse_dt(first(raw, "observed_at", "snapshot_at", "snapshotTime", "观察时间", default=run_at))
    views = int_or_none(first(raw, "views", "views_d1", "viewsD1", "play_count_d1", "playCountD1", "play_count", "playCountTotal", "播放量", "D+1播放量", "次日播放量"))
    if views is None:
        raise ValueError("missing views")
    video_url = normalize_url(str(first(raw, "video_url", "url", "tkVideoUrl", "tiktokUrl", "视频链接", default="")))
    key = stable_key(raw)
    source_key = str(first(raw, "source", "数据来源", default="manual")).lower()
    source = SOURCE_NAMES.get(source_key, first(raw, "source", "数据来源", default="人工"))
    result = {
        "dedupe_key": key,
        "platform": str(first(raw, "platform", "平台", default="TikTok")),
        "platform_video_id": str(first(raw, "platform_video_id", "video_id", "videoId", "视频 ID", default="")),
        "video_url": video_url,
        "title": str(first(raw, "title", "videoDesc", "视频标题", default="")),
        "creator": str(first(raw, "creator", "authorNickname", "authorUniqueId", "达人账号", default="")),
        "shop": str(first(raw, "shop", "shopName", "关联店铺", default="")),
        "category": str(first(raw, "category", "itemTkLv1Name", "一级类目", default="服饰")),
        "subcategory": str(first(raw, "subcategory", "itemTkLv2Name", "itemTkLv3Name", "二级类目", default="")),
        "published_at": iso(published),
        "observation_date": observed.date().isoformat(),
        "observed_at": iso(observed),
        "views_d1": views,
        "likes": int_or_none(first(raw, "likes", "likeCountTotal", "点赞数")),
        "comments": int_or_none(first(raw, "comments", "commentCountTotal", "评论数")),
        "shares": int_or_none(first(raw, "shares", "shareCountTotal", "分享数")),
        "source": source,
        "source_url": str(first(raw, "source_url", "来源 URL", default=video_url)),
        "source_file": str(first(raw, "source_file", "原视频路径", default="")),
        "download_url": str(first(raw, "download_url", "原视频下载链接", default="")),
        "transcript": str(first(raw, "transcript", "转写", default="")),
        "segments": first(raw, "segments", "结构段落", default=[]),
        "captured_at": iso(run_at),
        "threshold": THRESHOLD,
    }
    # Keep the growth monitor's evidence in the normalized video record so the
    # review queue can sort and audit the decision without reopening exports.
    for field in (
        "view_snapshots", "tiktok_verification", "qualification_v2", "views_d", "views_growth_abs", "views_growth_rate", "views_growth_per_day",
        "growth_status", "shop_growth_abs", "shop_growth_rate", "shop_growth_d", "shop_growth_d1",
        "growth_primary_source",
        "shop_growth_status", "shop_growth_metric_source", "growth_snapshot", "growth_snapshots",
        "shop_growth_metric_name",
        "cross_source_verified", "cross_source_sources", "cross_source_view_delta",
        "cross_source_shop_verified", "cross_source_shop_sources", "growth_confidence", "growth_rank",
    ):
        if field in raw:
            result[field] = raw[field]
    return result


def suggest_tags(row: dict[str, Any]) -> list[str]:
    text = " ".join(str(row.get(k, "")) for k in ("title", "transcript"))
    mapping = {
        "显瘦": "结果先行", "遮肉": "结果先行", "对比": "试穿对比", "前后": "试穿对比",
        "优惠": "优惠稀缺", "折扣": "优惠稀缺", "点击": "CTA", "链接": "CTA",
        "细节": "细节展示", "面料": "细节展示", "评论": "证明/评论",
    }
    return sorted({v for k, v in mapping.items() if k in text})


def build_analysis(row: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    tags = suggest_tags(row)
    analysis = {
        "video_id": row["dedupe_key"],
        "platform_video_id": row["platform_video_id"],
        "analysis_status": "待复核" if row.get("transcript") or row.get("segments") else "未分析",
        "structure_tags": tags,
        "buy_point_summary": "",
        "sell_point_summary": "",
        "pain_point_summary": "",
        "evidence_timecodes": [],
        "review_required": True,
        "analysis_note": "需要根据转写、OCR、关键帧和商品页证据补全。",
    }
    segments: list[dict[str, Any]] = []
    for index, item in enumerate(row.get("segments") or [], start=1):
        if isinstance(item, str):
            item = {"text": item}
        segments.append({
            "video_id": row["dedupe_key"],
            "sequence": index,
            "start": item.get("start"),
            "end": item.get("end"),
            "stage": item.get("stage", "待复核"),
            "visual": item.get("visual", ""),
            "text": item.get("text", ""),
            "highlight": item.get("highlight", "中"),
            "evidence_status": "待复核",
        })
    concepts = []
    for kind in ("买点", "卖点", "痛点"):
        concepts.append({
            "analysis_name": f"{row['dedupe_key']}-{kind}",
            "video_id": row["dedupe_key"],
            "object": kind,
            "evidence": "",
            "timecode": "",
            "tags": [],
            "conclusion": "",
            "evidence_types": [],
            "confidence": "低",
            "human_confirmed": False,
        })
    return analysis, segments, concepts


def archive_source(row: dict[str, Any], archive_dir: Path, run_at: datetime) -> dict[str, Any]:
    source_file = row.get("source_file", "")
    asset = {
        "video_id": row["dedupe_key"],
        "file_name": "",
        "file_type": "原视频",
        "file_url": row.get("download_url") or row.get("video_url", ""),
        "file_hash": "",
        "file_size": None,
        "download_status": "待下载",
        "media_evidence_level": str(row.get("media_evidence_level") or "C").upper(),
        "media_source": row.get("media_source") or "页面链接",
        "local_media_path": "",
        "media_sha256": "",
        "visual_analysis_status": row.get("visual_analysis_status") or "待补素材",
        "missing_evidence": row.get("missing_evidence") or ["原片", "关键帧", "音频/字幕"],
        "download_error": "",
        "downloaded_at": "",
        "source_url": row.get("source_url", row.get("video_url", "")),
        "download_url": row.get("download_url", ""),
        "note": "仅有平台链接，等待下载适配器或人工上传。",
    }
    if not source_file:
        return asset
    source = Path(source_file).expanduser()
    if not source.exists() or not source.is_file():
        asset.update({"download_status": "失败", "download_error": f"本地文件不存在: {source}",
                      "note": f"本地文件不存在: {source}"})
        return asset
    archive_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    target = archive_dir / f"{digest[:16]}_{source.name}"
    if not target.exists():
        shutil.copy2(source, target)
    asset.update({
        "file_name": target.name,
        "file_url": str(target.resolve()),
        "file_hash": digest,
        "file_size": target.stat().st_size,
        "download_status": "成功",
        "media_evidence_level": str(row.get("media_evidence_level") or "A").upper(),
        "media_source": row.get("media_source") or "本地文件/达人精灵",
        "local_media_path": str(target.resolve()),
        "media_sha256": digest,
        "visual_analysis_status": "完整" if str(row.get("media_evidence_level") or "A").upper() == "A" else "部分完成",
        "missing_evidence": [] if str(row.get("media_evidence_level") or "A").upper() == "A" else ["原片下载文件"],
        "download_error": "",
        "downloaded_at": iso(run_at),
        "note": "本地文件归档成功。",
    })
    return asset


def write_ndjson(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def ingest(input_path: Path, output_dir: Path, archive_dir: Path) -> dict[str, Any]:
    run_at = datetime.now(LOCAL_TZ)
    rows = read_rows(input_path)
    videos: list[dict[str, Any]] = []
    assets: list[dict[str, Any]] = []
    analyses: list[dict[str, Any]] = []
    segments: list[dict[str, Any]] = []
    concepts: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(rows, start=1):
        try:
            row = canonicalize(raw, run_at)
            published_date = parse_dt(row["published_at"]).date()
            observed_date = datetime.fromisoformat(row["observation_date"]).date()
            if row.get("category") and not is_fashion_category(row.get("category")):
                raise ValueError(f"非服饰类目: {row.get('category') or row.get('subcategory')}")
            if growth_v2_active():
                category_issue = category_scope_issue(row.get("category"), row.get("subcategory"))
                if category_issue:
                    raise ValueError(category_issue)
                verdict = qualify_growth_v2(row)
                row['qualification_v2'] = verdict
                if not verdict['qualified']:
                    raise ValueError(verdict['reason'])
                if row.get("tiktok_verification", {}).get("status") != "verified":
                    raise ValueError("缺少TikTok原视频身份核验")
                row['publication_window_views'] = verdict['snapshot']['views']
                row['views_at_window'] = verdict['snapshot']['views']
                row['views_d1'] = None
            else:
                if observed_date != published_date + timedelta(days=1):
                    raise ValueError(f"观察日不是发布次日: {published_date} -> {observed_date}")
                if row["views_d1"] <= THRESHOLD:
                    raise ValueError(f"D+1 播放量未超过 {THRESHOLD}: {row['views_d1']}")
            if row["dedupe_key"] in seen:
                raise ValueError("重复视频")
            seen.add(row["dedupe_key"])
            row.update({
                "爆款判定": "达标",
                "原视频状态": "未抓取",
                "分析状态": "未分析",
                "结构标签": suggest_tags(row),
            })
            asset = archive_source(row, archive_dir, run_at)
            row["原视频状态"] = ("已抓取" if asset["download_status"] == "成功"
                              else "未抓取" if asset["download_status"] == "待下载"
                              else asset["download_status"])
            analysis, row_segments, row_concepts = build_analysis(row)
            videos.append(row)
            assets.append(asset)
            analyses.append(analysis)
            segments.extend(row_segments)
            concepts.extend(row_concepts)
        except Exception as exc:
            rejected.append({"row_number": index, "reason": str(exc), "raw": raw})
    output_dir.mkdir(parents=True, exist_ok=True)
    write_ndjson(output_dir / "videos.ndjson", videos)
    write_ndjson(output_dir / "assets.ndjson", assets)
    write_ndjson(output_dir / "analyses.ndjson", analyses)
    write_ndjson(output_dir / "segments.ndjson", segments)
    write_ndjson(output_dir / "pain_sell_buy.ndjson", concepts)
    write_ndjson(output_dir / "rejected.ndjson", rejected)
    run = {
        "run_id": run_at.strftime("%Y%m%d-%H%M%S"),
        "captured_at": iso(run_at),
        "source": (sorted({str(row.get("source", "人工")) for row in videos})[0]
                   if len({str(row.get("source", "人工")) for row in videos}) == 1 else "人工导入"),
        "query": "女装；发布时间后72小时内单视频累计播放严格>50000" if growth_v2_active() else "类目=服饰；观察日=D+1；D+1累计播放量>50000",
        "threshold": THRESHOLD,
        "input_count": len(rows),
        "qualified_count": len(videos),
        "rejected_count": len(rejected),
        "archive_success_count": sum(a["download_status"] == "成功" for a in assets),
        "analysis_ready_count": sum(a["analysis_status"] != "未分析" for a in analyses),
        "status": "完成" if not rejected else "部分完成",
    }
    (output_dir / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return run


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("--input", required=True, type=Path)
    p.add_argument("--output-dir", required=True, type=Path)
    p.add_argument("--archive-dir", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "ingest":
        run = ingest(args.input, args.output_dir, args.archive_dir)
        print(json.dumps(run, ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
