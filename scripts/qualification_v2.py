"""Evidence-only qualification by cumulative video views observed within 72h of publication."""
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re

POLICY = Path(__file__).resolve().parents[1] / 'config/monitoring-policy.json'

def active():
    return POLICY.is_file() and json.loads(POLICY.read_text(encoding='utf-8')).get('status') == 'confirmed'

def category_scope_issue(*categories):
    scope = json.loads(POLICY.read_text(encoding='utf-8')).get('category_scope', {})
    mixed_parents = {name.casefold() for name in scope.get('mixed_parent_categories', [])}
    excluded = [
        rf'\b{re.escape(term.casefold())}\b' if term.isascii() else re.escape(term)
        for term in scope.get('excluded_category_terms', [])
    ]
    levels = [
        level.strip().casefold()
        for category in categories if category
        for level in re.split(r'\s*[/＞>｜|]\s*', str(category))
        if level.strip()
    ]
    specific = [level for level in levels if level not in mixed_parents]
    if any(re.search(pattern, level) for level in specific for pattern in excluded):
        return '女士内衣不在监测范围'
    if mixed_parents.intersection(levels) and not set(specific).difference({'服饰', '服装', '女装', 'apparel', 'clothing', 'womenswear'}):
        return '综合类目，待核挂链商品具体子类目'
    return ''

def stamp(value):
    t = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('Snapshot timestamps require explicit timezone')
    return t.astimezone(timezone.utc)

def evaluate(row):
    result = {'version': 'publication-window-cumulative-v1', 'qualified': False, 'status': '待核', 'reason': '缺少发布后72小时内的真实累计播放快照', 'window_hours': 72, 'threshold': 50000, 'comparison': '>'}
    try:
        published = stamp(row['published_at'])
        vid = str(row.get('platform_video_id') or row.get('video_id') or '').removeprefix('tiktok:')
        if not vid:
            raise ValueError('Missing stable video identity')
        snapshots = row.get('view_snapshots', [])
        valid = []
        for s in snapshots:
            count = s.get('views')
            if (str(s.get('video_id', '')) != vid or not s.get('source') or not s.get('evidence_path')
                    or not Path(s['evidence_path']).is_file() or isinstance(count, bool)
                    or not isinstance(count, (int, float)) or not math.isfinite(count) or count < 0):
                continue
            captured_at = stamp(s['captured_at'])
            # The capture time is the observation time of a live page counter;
            # it is not represented as the platform's internal update timestamp.
            when = stamp(s.get('snapshot_at') or s['captured_at'])
            if when > captured_at:
                continue
            if published <= when <= published + timedelta(hours=72):
                valid.append((when, s))
        valid.sort(key=lambda pair: pair[0])
        qualifying = [(when, s) for when, s in valid if s['views'] > 50000]
        if qualifying:
            when, snapshot = qualifying[0]
            return {**result, 'qualified': True, 'status': '达标', 'reason': '发布后72小时内真实累计播放快照严格超过50000',
                    'source': snapshot['source'], 'snapshot': snapshot,
                    'elapsed_hours': (when - published).total_seconds() / 3600}
        if valid:
            result['reason'] = '发布后72小时内可核验快照均未显示累计播放严格超过50000'
    except (KeyError, ValueError, TypeError, OSError) as exc:
        result['reason'] = '证据无效: ' + str(exc)
    return result
