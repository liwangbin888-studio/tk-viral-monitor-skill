"""Pure validation for candidate delivery; run before any cloud mutation."""
import datetime
import re
from urllib.parse import urlparse


def tiktok_identity(value):
    value = str(value or '')
    match = re.fullmatch(r'\[[^\]]*\]\((https?://[^)]+)\)', value)
    parsed = urlparse(match.group(1) if match else value)
    if (parsed.hostname or '').lower() not in ('www.tiktok.com', 'tiktok.com', 'm.tiktok.com'):
        raise ValueError('Expected a canonical TikTok content URL')
    path = re.fullmatch(r'/@[^/]+/(video|photo)/(\d+)/?', parsed.path)
    if not path:
        raise ValueError('TikTok URL has no exact content identity')
    return path.group(2)


def unique_binding(rows, video_id, label):
    matches = [row for row in rows if str(row.get('binding')) == video_id]
    if len(matches) != 1 or not matches[0].get('record_id'):
        raise ValueError(f'{label}: expected one binding for {video_id}')
    record_id = matches[0]['record_id']
    if sum(row.get('record_id') == record_id for row in rows) != 1:
        raise ValueError(f'{label}: record ID reused by multiple candidates')
    return matches[0]


def validate_delivery(analysis, products, plan, summary, schema):
    vid = str(analysis['video_id'])
    if not re.fullmatch(r'\d+', vid):
        raise ValueError('Invalid video ID')
    if analysis.get('quality_reviewed') is not True:
        raise ValueError('Unreviewed draft must never be published')
    matches = [row for row in products if str(row.get('video_id')) == vid]
    if len(matches) != 1:
        raise ValueError('Expected exactly one candidate for video ID')
    product = matches[0]
    for value in (analysis.get('video_url'), product.get('video_url')):
        if tiktok_identity(value) != vid:
            raise ValueError('Source and candidate video IDs differ')
    analyst = unique_binding(plan['analyst'], vid, 'analyst')
    monitor = unique_binding(plan['monitor'], vid, 'monitor')
    date = datetime.date.fromisoformat(summary['observation_date']).isoformat()
    names = {field['name'] for field in schema}
    generated = {'任务名称','中文分析报告','账号名称','视频链接','任务状态','完成时间','日期 2','失败原因','提交人','提交时间'}
    missing = names - generated - analysis['fields'].keys()
    if missing:
        raise ValueError(f'Missing required field decisions: {sorted(missing)}')
    unknown = set(analysis['fields']) - names
    if unknown:
        raise ValueError(f'Unknown analysis fields: {sorted(unknown)}')
    if {'提交人', '提交时间'} & analysis['fields'].keys():
        raise ValueError('Analysis must not overwrite submission identity or system time')
    for field in schema:
        value = analysis['fields'].get(field['name'])
        if field['type'] == 'select' and value is not None:
            options = {option['name'] for option in field.get('options', [])}
            values = [value] if isinstance(value, str) else value
            if not isinstance(values, list) or not set(values) <= options:
                raise ValueError(f'Invalid selection: {field["name"]}')
    return product, analyst, monitor, date


def validate_existing_report(existing_url, receipt):
    if not existing_url:
        return
    if not receipt:
        raise ValueError('Existing report must be reconciled before delivery')
    document = receipt.get('data', {}).get('document', {})
    expected = document.get('url')
    match = re.fullmatch(r'\[[^\]]*\]\((https?://[^)]+)\)', str(existing_url))
    actual = match.group(1) if match else str(existing_url)
    if not expected or actual != expected:
        raise ValueError('Existing report differs from saved delivery; refusing to overwrite its link')
