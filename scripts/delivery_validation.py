"""Pure validation for candidate delivery and pre-write Feishu checks."""
from __future__ import annotations

import argparse
import datetime
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

READONLY_FIELD_TYPES = {
    'created_at',
    'updated_at',
    'created_by',
    'updated_by',
    'formula',
    'lookup',
    'auto_number',
    'attachment',
}
FORBIDDEN_FIELD_NAMES = {'提交人', '提交时间'}


def _unwrap_markdown_url(value: Any) -> str:
    text = str(value or '').strip()
    match = re.fullmatch(r'\[[^\]]*\]\((https?://[^)]+)\)', text)
    return match.group(1) if match else text


def tiktok_identity(value):
    parsed = urlparse(_unwrap_markdown_url(value))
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
    generated = {'任务名称', '中文分析报告', '账号名称', '视频链接', '任务状态', '完成时间', '日期 2', '失败原因', '提交人', '提交时间'}
    missing = names - generated - analysis['fields'].keys()
    if missing:
        raise ValueError(f'Missing required field decisions: {sorted(missing)}')
    unknown = set(analysis['fields']) - names
    if unknown:
        raise ValueError(f'Unknown analysis fields: {sorted(unknown)}')
    if FORBIDDEN_FIELD_NAMES & analysis['fields'].keys():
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
    actual = _unwrap_markdown_url(existing_url)
    if not expected or actual != expected:
        raise ValueError('Existing report differs from saved delivery; refusing to overwrite its link')


def extract_schema_fields(schema_obj: Any) -> list[dict[str, Any]]:
    """Extract normalized field definitions from a list or lark-cli field-list JSON envelope."""
    if isinstance(schema_obj, list):
        fields = schema_obj
    elif isinstance(schema_obj, dict):
        if isinstance(schema_obj.get('data'), dict) and isinstance(schema_obj['data'].get('fields'), list):
            fields = schema_obj['data']['fields']
        elif isinstance(schema_obj.get('fields'), list):
            fields = schema_obj['fields']
        else:
            raise ValueError('Invalid Base field schema: missing fields list')
    else:
        raise ValueError('Invalid Base field schema type')
    if not all(isinstance(f, dict) and ('name' in f or 'id' in f) for f in fields):
        raise ValueError('Invalid Base field definition entry')
    return fields


def validate_xml_draft(xml_text: str, video_id: str | None = None) -> dict[str, Any]:
    """Validate Feishu Docx XML well-formedness, single <title>, and optional video ID presence."""
    if not isinstance(xml_text, str) or not xml_text.strip():
        raise ValueError('XML draft is empty')
    try:
        root = ET.fromstring(f'<root>{xml_text}</root>')
    except ET.ParseError as exc:
        raise ValueError(f'Invalid XML draft: {exc}') from exc
    titles = root.findall('.//title')
    if len(titles) != 1:
        raise ValueError(f'Expected exactly one <title> element, found {len(titles)}')
    title_text = ''.join(titles[0].itertext()).strip()
    if not title_text:
        raise ValueError('<title> element must not be empty')
    if video_id is not None and str(video_id) not in xml_text:
        raise ValueError(f'Video ID {video_id} not found in XML draft')
    return {'ok': True, 'title': title_text, 'chars': len(xml_text)}


def validate_record_payload(
    payload: dict[str, Any],
    schema_obj: Any,
    *,
    video_id: str | None = None,
    doc_receipt: dict[str, Any] | None = None,
    existing_report_url: str | None = None,
    allow_new_multi_options: bool = False,
) -> dict[str, Any]:
    """Validate a Base upsert payload against table schema, select options, and doc receipt."""
    if not isinstance(payload, dict) or not payload:
        raise ValueError('Record payload must be a non-empty JSON object')
    fields = extract_schema_fields(schema_obj)
    field_map: dict[str, dict[str, Any]] = {}
    for field in fields:
        if field.get('id'):
            field_map[field['id']] = field
        if field.get('name'):
            field_map[field['name']] = field

    seen_canonical: set[str] = set()
    by_name: dict[str, Any] = {}
    for key, value in payload.items():
        field = field_map.get(key)
        if field is None:
            raise ValueError(f'Unknown Base field: {key}')
        canonical_key = field.get('id') or field.get('name') or key
        if canonical_key in seen_canonical:
            raise ValueError(f'Duplicate field reference (both ID and name provided): {field.get("name") or key}')
        seen_canonical.add(canonical_key)

        fname = field.get('name') or key
        ftype = field.get('type')
        if fname in FORBIDDEN_FIELD_NAMES or ftype in READONLY_FIELD_TYPES:
            raise ValueError(f'Readonly or forbidden field cannot be written: {fname}')

        if ftype == 'select':
            options = {opt['name'] for opt in field.get('options', []) if 'name' in opt}
            if field.get('multiple'):
                if value is not None:
                    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
                        raise ValueError(f'Multi-select field {fname} expects a list of strings')
                    if not allow_new_multi_options and not set(value) <= options:
                        raise ValueError(f'Invalid multi-select option(s) for {fname}: {sorted(set(value) - options)}')
            else:
                if value is not None:
                    if not isinstance(value, str):
                        raise ValueError(f'Single-select field {fname} expects a string, got {type(value).__name__}')
                    if value not in options:
                        raise ValueError(f'Invalid single-select option for {fname}: {value}')
        elif ftype == 'number':
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                raise ValueError(f'Number field {fname} expects a finite number')
        elif ftype == 'checkbox':
            if value is not None and not isinstance(value, bool):
                raise ValueError(f'Checkbox field {fname} expects a boolean')

        if field.get('name'):
            by_name[field['name']] = value

    resolved_vid: str | None = str(video_id) if video_id is not None else None
    video_url = by_name.get('视频链接')
    if video_url is not None and str(video_url).strip():
        parsed_vid = tiktok_identity(video_url)
        if video_id is not None and parsed_vid != str(video_id):
            raise ValueError(f'Video ID mismatch in 视频链接: expected {video_id}, got {parsed_vid}')
        resolved_vid = parsed_vid

    if existing_report_url:
        validate_existing_report(existing_report_url, doc_receipt)

    if doc_receipt is not None:
        expected_doc_url = doc_receipt.get('data', {}).get('document', {}).get('url')
        if not expected_doc_url:
            raise ValueError('Document receipt missing data.document.url')
        report_cell = by_name.get('中文分析报告')
        if not report_cell or not str(report_cell).strip():
            raise ValueError('Payload missing 中文分析报告 URL matching document receipt')
        actual_doc_url = _unwrap_markdown_url(report_cell)
        if actual_doc_url != expected_doc_url:
            raise ValueError(f'中文分析报告 URL mismatch: expected {expected_doc_url}, got {actual_doc_url}')

    return {'ok': True, 'checked_fields': len(payload), 'video_id': resolved_vid}


def _read_text(path: Path) -> str:
    return path.read_text(encoding='utf-8-sig')


def _read_json(path: Path) -> Any:
    return json.loads(_read_text(path))


def _emit(obj: dict[str, Any]) -> None:
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Pre-write validation gate for Feishu Docx XML and Base records.')
    sub = parser.add_subparsers(dest='command', required=True)

    p_xml = sub.add_parser('check-xml', help='Validate a Feishu Docx XML draft before docs +create')
    p_xml.add_argument('--xml', type=Path, required=True, help='Path to draft.xml')
    p_xml.add_argument('--video-id', default=None, help='Expected video ID that must appear in draft XML')

    p_rec = sub.add_parser('check-record', help='Validate a Base record payload before base +record-upsert')
    p_rec.add_argument('--payload', type=Path, required=True, help='Path to record_payload.json')
    p_rec.add_argument('--schema', type=Path, required=True, help='Path to field-list JSON file')
    p_rec.add_argument('--video-id', default=None, help='Expected TikTok video ID')
    p_rec.add_argument('--doc-receipt', type=Path, default=None, help='Path to docs +create JSON receipt')
    p_rec.add_argument('--existing-report-url', default=None, help='Existing report URL from table record, if any')
    p_rec.add_argument('--allow-new-multi-options', action='store_true', help='Allow multi-select tags not yet in schema')

    args = parser.parse_args(argv)
    try:
        if args.command == 'check-xml':
            res = validate_xml_draft(_read_text(args.xml), video_id=args.video_id)
            _emit(res)
            return 0
        if args.command == 'check-record':
            doc_receipt = _read_json(args.doc_receipt) if args.doc_receipt else None
            res = validate_record_payload(
                _read_json(args.payload),
                _read_json(args.schema),
                video_id=args.video_id,
                doc_receipt=doc_receipt,
                existing_report_url=args.existing_report_url,
                allow_new_multi_options=args.allow_new_multi_options,
            )
            _emit(res)
            return 0
        return 2
    except Exception as exc:
        _emit({'ok': False, 'error': str(exc)})
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
