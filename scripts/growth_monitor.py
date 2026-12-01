#!/usr/bin/env python3
"""Cross-platform video/shop growth monitoring for the daily pre-review run.

The monitor keeps source-specific snapshots intact. It matches videos by
platform video id first and normalized TikTok URL second, then computes D to
D+1 growth before the hard D+1 view threshold is applied by ``pipeline.py``.
Shop growth is computed from an explicit shop metric when an export provides
one. If no shop metric exists, the monitor records a low-confidence video-count
proxy instead of presenting it as a real GMV/order/follower metric.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from pipeline import int_or_none, normalize_url, parse_dt


VIDEO_ID_ALIASES = (
    "platform_video_id", "video_id", "videoId", "videoID", "视频 ID", "视频ID", "视频编号",
)
VIDEO_URL_ALIASES = (
    "video_url", "url", "videoUrl", "tkVideoUrl", "tiktokUrl", "tiktok_url",
    "itemUrl", "TikTok视频链接", "视频链接", "视频详情页",
)
SHOP_ID_ALIASES = (
    "shop_id", "shopId", "seller_id", "sellerId", "store_id", "storeId",
    "shop_code", "店铺ID", "店铺编号", "商家ID",
)
SHOP_NAME_ALIASES = (
    "shop", "shop_name", "shopName", "store_name", "storeName", "seller_name",
    "sellerName", "店铺", "关联店铺", "店铺名称", "商家名称",
)
VIEWS_ALIASES = (
    "views", "play_count", "playCount", "playCountTotal", "play_count_total",
    "播放量", "视频播放量", "播放数",
)
OBSERVED_ALIASES = (
    "observed_at", "snapshot_at", "snapshotTime", "observed_time", "collectTime",
    "数据抓取时间", "观察时间", "抓取时间",
)
PUBLISHED_ALIASES = (
    "published_at", "publish_time", "createTime", "videoCreateTime", "发布时间",
    "视频发布时间",
)
EXPLICIT_PREV_VIEWS_ALIASES = (
    "views_d", "viewsD", "play_count_d", "playCountD", "d_views", "D日播放量",
    "昨日播放量", "前一日播放量",
)
EXPLICIT_CURRENT_VIEWS_ALIASES = (
    "views_d1", "viewsD1", "play_count_d1", "playCountD1", "d1_views", "D+1播放量",
    "次日播放量", "观察日播放量",
)
EXPLICIT_GROWTH_ALIASES = (
    "views_growth", "view_growth", "play_count_growth", "playGrowth", "growth",
    "增长量", "播放增长", "播放量增长",
)
SHOP_METRIC_ALIASES = (
    "shop_metric", "shop_gmv", "shopGmv", "shop_gmv_total", "shop_sales",
    "shopSales", "shop_order_count", "shopOrderCount", "shop_orders", "shopOrders",
    "shop_followers", "shopFollowerCount", "shop_follower_count", "店铺GMV",
    "店铺销售额", "店铺订单数", "店铺销量", "店铺粉丝数",
)
SHOP_METRIC_GROUPS = {
    "GMV": ("shop_gmv", "shopGmv", "shop_gmv_total", "店铺GMV", "店铺销售额"),
    "订单": ("shop_order_count", "shopOrderCount", "shop_orders", "shopOrders", "店铺订单数"),
    "销量": ("shop_sales", "shopSales", "店铺销量"),
    "粉丝": ("shop_followers", "shopFollowerCount", "shop_follower_count", "店铺粉丝数"),
}


def first(row: dict[str, Any], aliases: Iterable[str], default: Any = "") -> Any:
    for name in aliases:
        if name in row and row[name] not in (None, ""):
            return row[name]
    return default


def read_source(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in {".jsonl", ".ndjson"}:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if suffix == ".json":
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else [value]
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as stream:
            return [dict(row) for row in csv.DictReader(stream)]
    raise ValueError(f"不支持的增长快照格式: {path.suffix}")


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(float(value)) else None
    text = str(value).strip().replace(",", "").replace("，", "")
    multiplier = 1.0
    if text.endswith("万"):
        multiplier, text = 10_000.0, text[:-1]
    elif text.endswith("亿"):
        multiplier, text = 100_000_000.0, text[:-1]
    elif text.lower().endswith("k"):
        multiplier, text = 1_000.0, text[:-1]
    elif text.lower().endswith("m"):
        multiplier, text = 1_000_000.0, text[:-1]
    try:
        value = float(text) * multiplier
        return value if math.isfinite(value) else None
    except ValueError:
        return None


def _clean_shop_name(value: Any) -> str:
    text = str(value or "").strip().lower()
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[\-_—–·•.,，。/\\|]+", "", text)
    return text


def video_key(row: dict[str, Any]) -> str:
    video_id = str(first(row, VIDEO_ID_ALIASES, "")).strip()
    if video_id:
        return f"id:{video_id}"
    url = normalize_url(str(first(row, VIDEO_URL_ALIASES, "")))
    if url:
        return f"url:{url}"
    return ""


def shop_key(row: dict[str, Any]) -> str:
    shop_id = str(first(row, SHOP_ID_ALIASES, "")).strip()
    if shop_id:
        return f"id:{shop_id}"
    name = _clean_shop_name(first(row, SHOP_NAME_ALIASES, ""))
    return f"name:{name}" if name else ""


def _date(value: Any) -> dt.date | None:
    if value in (None, ""):
        return None
    try:
        return parse_dt(value).date()
    except (TypeError, ValueError, OverflowError):
        return None


def normalize_snapshot_row(raw: dict[str, Any], source: str, default_observed_date: dt.date | None = None) -> dict[str, Any]:
    observed_raw = first(raw, OBSERVED_ALIASES, "")
    observed_date = _date(observed_raw) or default_observed_date
    views = int_or_none(first(raw, VIEWS_ALIASES, ""))
    previous_views = int_or_none(first(raw, EXPLICIT_PREV_VIEWS_ALIASES, ""))
    current_views = int_or_none(first(raw, EXPLICIT_CURRENT_VIEWS_ALIASES, ""))
    explicit_growth = _number(first(raw, EXPLICIT_GROWTH_ALIASES, ""))
    metric_raw = first(raw, SHOP_METRIC_ALIASES, "")
    metric = _number(metric_raw)
    return {
        "source": source,
        "video_key": video_key(raw),
        "platform_video_id": str(first(raw, VIDEO_ID_ALIASES, "")).strip(),
        "video_url": normalize_url(str(first(raw, VIDEO_URL_ALIASES, ""))),
        "shop_key": shop_key(raw),
        "shop_id": str(first(raw, SHOP_ID_ALIASES, "")).strip(),
        "shop_name": str(first(raw, SHOP_NAME_ALIASES, "")).strip(),
        "published_at": first(raw, PUBLISHED_ALIASES, ""),
        "observed_at": observed_raw,
        "observed_date": observed_date.isoformat() if observed_date else "",
        "views": views,
        "views_d": previous_views,
        "views_d1": current_views,
        "explicit_growth": explicit_growth,
        "shop_metric": metric,
        "shop_metrics": {name: _number(first(raw, aliases, "")) for name, aliases in SHOP_METRIC_GROUPS.items()},
        "raw": raw,
    }


def _snapshot_metric(row: dict[str, Any], current: bool) -> int | None:
    if current and row.get("views_d1") is not None:
        return row["views_d1"]
    if not current and row.get("views_d") is not None:
        return row["views_d"]
    return row.get("views")


def _growth(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
    current_views = _snapshot_metric(current, True)
    previous_views = _snapshot_metric(previous, False) if previous else None
    if previous_views is None and current.get("views_d") is not None:
        previous_views = current.get("views_d")
    if current_views is None:
        current_views = current.get("views")
    absolute = None
    rate = None
    per_day = None
    if current_views is not None and previous_views is not None:
        absolute = current_views - previous_views
        if previous_views > 0:
            rate = absolute / previous_views
        elapsed_days = 1.0
        if previous and previous.get("observed_at") and current.get("observed_at"):
            try:
                delta = parse_dt(current["observed_at"]) - parse_dt(previous["observed_at"])
                if delta.total_seconds() > 0:
                    elapsed_days = delta.total_seconds() / 86400
            except (TypeError, ValueError, OverflowError):
                pass
        per_day = absolute / elapsed_days
    elif current.get("explicit_growth") is not None:
        absolute = int(round(current["explicit_growth"]))
        per_day = absolute
    return {
        "views_d": previous_views,
        "views_d1": current_views,
        "views_growth_abs": absolute,
        "views_growth_rate": rate,
        "views_growth_per_day": per_day,
        "growth_status": "已计算" if absolute is not None else "缺少D快照",
    }


def _match_previous(current: dict[str, Any], previous_index: dict[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
    candidates = previous_index.get(current.get("video_key", ""), [])
    if not candidates:
        return None
    same_source = [item for item in candidates if item.get("source") == current.get("source")]
    return same_source[0] if same_source else candidates[0]


def _shop_growth(current: dict[str, Any], previous_rows: list[dict[str, Any]], current_rows: list[dict[str, Any]], policy: str = "strict") -> dict[str, Any]:
    key = current.get("shop_key", "")
    if not key:
        return {
            "shop_growth_status": "缺少店铺标识",
            "shop_growth_metric_source": "",
            "shop_growth_abs": None,
            "shop_growth_rate": None,
            "shop_growth_d": None,
            "shop_growth_d1": None,
        }
    prev = [row for row in previous_rows if row.get("shop_key") == key]
    cur = [row for row in current_rows if row.get("shop_key") == key]
    metric_name = ""
    prev_metric = cur_metric = None
    candidates = {}
    for name in SHOP_METRIC_GROUPS:
        before = next((row["shop_metrics"][name] for row in prev if row["shop_metrics"].get(name) is not None), None)
        after = next((row["shop_metrics"][name] for row in cur if row["shop_metrics"].get(name) is not None), None)
        if before is not None and after is not None:
            candidates[name] = {"d": before, "d1": after, "absolute": after - before,
                                "rate": (after - before) / before if before > 0 else None}
            if not metric_name:
                metric_name, prev_metric, cur_metric = name, before, after
    metric_source = "平台店铺指标"
    if prev_metric is None or cur_metric is None:
        if policy == "proxy":
            # This mode is explicit because the proxy is not a real shop metric.
            prev_metric = len(prev) if prev else None
            cur_metric = len(cur) if cur else None
            metric_source = "店铺上榜视频数代理"
        elif policy == "video-only":
            return {
                "shop_growth_status": "仅视频增长",
                "shop_growth_metric_source": "",
                "shop_growth_abs": None,
                "shop_growth_rate": None,
                "shop_growth_d": None,
                "shop_growth_d1": None,
            }
        else:
            return {
                "shop_growth_status": "待复核-缺少店铺指标",
                "shop_growth_metric_source": "",
                "shop_growth_abs": None,
                "shop_growth_rate": None,
                "shop_growth_d": None,
                "shop_growth_d1": None,
            }
    absolute = None
    rate = None
    if prev_metric is not None and cur_metric is not None:
        absolute = cur_metric - prev_metric
        if prev_metric > 0:
            rate = absolute / prev_metric
    return {
        "shop_growth_status": "已计算" if absolute is not None else "缺少D快照",
        "shop_growth_metric_source": metric_source,
        "shop_growth_metric_name": metric_name,
        "shop_growth_candidates": candidates,
        "shop_growth_abs": absolute,
        "shop_growth_rate": rate,
        "shop_growth_d": prev_metric,
        "shop_growth_d1": cur_metric,
    }


def enrich_rows(current_raw: list[dict[str, Any]], previous_raw: list[dict[str, Any]], source: str, observed_date: dt.date | None = None, shop_growth_policy: str = "strict") -> list[dict[str, Any]]:
    """Attach growth and cross-source verification fields to current rows.

    The returned rows are still source-specific. ``daily_pre_review.merge_rows``
    can combine duplicate videos afterward while retaining the snapshot list.
    """
    current = [normalize_snapshot_row(row, source, observed_date) for row in current_raw]
    previous = [normalize_snapshot_row(row, source, None) for row in previous_raw]
    previous_index: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in previous:
        if row.get("video_key"):
            previous_index[row["video_key"]].append(row)
    all_current = [item for item in current if item.get("video_key")]
    source_counts: dict[str, set[str]] = defaultdict(set)
    # This is filled by the caller when rows from both platforms are supplied;
    # single-source calls still get a valid, explicitly unverified result.
    for item in all_current:
        source_counts[item["video_key"]].add(item["source"])
    output: list[dict[str, Any]] = []
    for item in current:
        previous_item = _match_previous(item, previous_index)
        growth = _growth(previous_item, item)
        shop_growth = _shop_growth(item, previous, current, shop_growth_policy)
        row = dict(item["raw"])
        row.update({
            "views_d": growth["views_d"],
            "views_d1": growth["views_d1"],
            "views_growth_abs": growth["views_growth_abs"],
            "views_growth_rate": growth["views_growth_rate"],
            "views_growth_per_day": growth["views_growth_per_day"],
            "growth_status": growth["growth_status"],
            "shop_growth_abs": shop_growth["shop_growth_abs"],
            "shop_growth_rate": shop_growth["shop_growth_rate"],
            "shop_growth_d": shop_growth["shop_growth_d"],
            "shop_growth_d1": shop_growth["shop_growth_d1"],
            "shop_growth_status": shop_growth["shop_growth_status"],
            "shop_growth_metric_source": shop_growth["shop_growth_metric_source"],
            "shop_growth_metric_name": shop_growth.get("shop_growth_metric_name", ""),
            "growth_snapshot": {
                "source": source,
                "observed_date": item.get("observed_date"),
                "views_d": growth["views_d"],
                "views_d1": growth["views_d1"],
                "views_growth_abs": growth["views_growth_abs"],
                "views_growth_rate": growth["views_growth_rate"],
                "views_growth_per_day": growth["views_growth_per_day"],
                "shop_key": item.get("shop_key"),
                "shop_growth_abs": shop_growth["shop_growth_abs"],
                "shop_growth_rate": shop_growth["shop_growth_rate"],
                "shop_growth_status": shop_growth["shop_growth_status"],
                "shop_growth_metric_name": shop_growth.get("shop_growth_metric_name", ""),
                "shop_growth_candidates": shop_growth.get("shop_growth_candidates", {}),
            },
            "_growth_video_key": item.get("video_key"),
            "_growth_shop_key": item.get("shop_key"),
            "_growth_source": source,
        })
        output.append(row)
    return output


def add_cross_source_verification(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add cross-source video/shop checks after current platform rows are combined."""
    by_video: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_shop: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("_growth_video_key"):
            by_video[row["_growth_video_key"]].append(row)
        if row.get("_growth_shop_key"):
            by_shop[row["_growth_shop_key"]].append(row)
    for row in rows:
        video_rows = by_video.get(row.get("_growth_video_key", ""), [])
        shop_rows = by_shop.get(row.get("_growth_shop_key", ""), [])
        snapshot_entries = []
        for item in video_rows:
            snapshot_entries.extend(item.get("growth_snapshots") or [])
            if not item.get("growth_snapshots") and isinstance(item.get("growth_snapshot"), dict):
                snapshot_entries.append(item["growth_snapshot"])
        sources = sorted({str(item.get("source") or "") for item in snapshot_entries if item.get("source")})
        if not sources:
            sources = sorted({str(item.get("_growth_source") or item.get("source") or "") for item in video_rows if item.get("_growth_source") or item.get("source")})
        shop_snapshot_entries = []
        for item in shop_rows:
            shop_snapshot_entries.extend(item.get("growth_snapshots") or [])
            if not item.get("growth_snapshots") and isinstance(item.get("growth_snapshot"), dict):
                shop_snapshot_entries.append(item["growth_snapshot"])
        shop_snapshot_entries = [s for s in shop_snapshot_entries
                                 if s.get("shop_key") == row.get("_growth_shop_key")]
        shop_sources = sorted({str(item.get("source") or "") for item in shop_snapshot_entries if item.get("source")})
        if not shop_sources:
            shop_sources = sorted({str(item.get("_growth_source") or item.get("source") or "") for item in shop_rows if item.get("_growth_source") or item.get("source")})
        view_values = [int_or_none(item.get("views_d1") or item.get("views") or "") for item in snapshot_entries]
        view_values = [value for value in view_values if value is not None]
        row["cross_source_verified"] = len(sources) >= 2
        row["cross_source_sources"] = sources
        row["cross_source_view_delta"] = max(view_values) - min(view_values) if len(view_values) >= 2 else None
        # Keep baseline, current value and growth together from one source.
        # Taking a maximum independently for each would invent a trajectory.
        valid_snapshots = [s for s in snapshot_entries if s.get("views_d1") is not None]
        if valid_snapshots:
            primary = max(valid_snapshots, key=lambda s: s["views_d1"])
            for field in ("views_d", "views_d1", "views_growth_abs", "views_growth_rate", "views_growth_per_day"):
                row[field] = primary.get(field)
            row["growth_status"] = "已计算" if primary.get("views_growth_abs") is not None else "缺少D快照"
            row["growth_primary_source"] = primary.get("source")
        row["cross_source_shop_verified"] = False
        row["cross_source_shop_sources"] = shop_sources
        if len(shop_sources) >= 2:
            # Compare like-for-like metrics. Presence on two lists alone is
            # not corroboration of real shop growth. Orders and units differ.
            per_source = {}
            for snapshot in shop_snapshot_entries:
                per_source.setdefault(snapshot.get("source"), snapshot.get("shop_growth_candidates", {}))
            common = next((name for name in SHOP_METRIC_GROUPS
                           if all(name in metrics for metrics in per_source.values())), None)
            if common:
                values = [metrics[common] for metrics in per_source.values()]
                directions = {(v["absolute"] > 0) - (v["absolute"] < 0) for v in values}
                selected = max(values, key=lambda v: v["d1"])
                row.update({"shop_growth_metric_name": common, "shop_growth_d": selected["d"],
                            "shop_growth_d1": selected["d1"], "shop_growth_abs": selected["absolute"],
                            "shop_growth_rate": selected["rate"], "shop_growth_metric_source": "平台店铺指标"})
                row["cross_source_shop_verified"] = len(directions) == 1
                row["shop_growth_status"] = "已计算" if len(directions) == 1 else "待复核-跨平台增长趋势不一致"
            else:
                row.update({"shop_growth_status": "待复核-跨平台缺少同口径店铺指标",
                            "shop_growth_abs": None, "shop_growth_rate": None,
                            "shop_growth_d": None, "shop_growth_d1": None, "shop_growth_metric_name": ""})
        row["growth_confidence"] = (
            "高" if row["cross_source_verified"] and row["cross_source_shop_verified"] and row.get("growth_status") == "已计算" else
            "中" if row.get("growth_status") == "已计算" else
            "低"
        )
    return rows


def rank_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sort by verified D+1 speed first and assign a stable growth rank."""
    def key(row: dict[str, Any]) -> tuple[float, float, float, float]:
        verified = (2.0 if row.get("cross_source_verified") and row.get("cross_source_shop_verified")
                    else 1.0 if row.get("cross_source_verified") else 0.0)
        speed = row.get("views_growth_per_day")
        rate = row.get("views_growth_rate")
        views = row.get("views_d1") or row.get("views")
        return (verified, float(speed) if isinstance(speed, (int, float)) else -1.0,
                float(rate) if isinstance(rate, (int, float)) else -1.0,
                float(views) if isinstance(views, (int, float)) else -1.0)
    ordered = sorted(rows, key=key, reverse=True)
    for index, row in enumerate(ordered, start=1):
        row["growth_rank"] = index
    return ordered


__all__ = [
    "add_cross_source_verification", "enrich_rows", "rank_rows", "read_source",
    "normalize_snapshot_row", "video_key", "shop_key",
]
