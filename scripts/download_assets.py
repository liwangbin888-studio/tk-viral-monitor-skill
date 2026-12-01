#!/usr/bin/env python3
"""Download direct media URLs exported by TeKan/Fastmos.

A page URL is not treated as a media URL. The exporter must provide a direct
`download_url` or the operator must supply a local file; this avoids marking a
page HTML response as an archived original video.
"""
from __future__ import annotations
import argparse, hashlib, json, mimetypes, urllib.request
from urllib.parse import urlparse
from datetime import datetime, timezone, timedelta
from pathlib import Path

LOCAL_TZ = timezone(timedelta(hours=8))

def read_ndjson(p):
    return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()]

def write_ndjson(p, rows):
    p.write_text(''.join(json.dumps(x, ensure_ascii=False)+'\n' for x in rows), encoding='utf-8')

def download(url, destination):
    request = urllib.request.Request(url, headers={'User-Agent':'TK-Viral-Monitor/0.1'})
    with urllib.request.urlopen(request, timeout=60) as response, destination.open('wb') as out:
        content_type = (response.headers.get('Content-Type') or '').lower()
        if any(value in content_type for value in ('text/html', 'application/json', 'text/plain')):
            raise RuntimeError(f'direct media URL 返回了非视频内容: {content_type}')
        digest = hashlib.sha256(); size = 0
        first_chunk = True
        while True:
            chunk = response.read(1024*1024)
            if not chunk: break
            if first_chunk and chunk.lstrip().lower().startswith((b'<!doctype html', b'<html', b'{')):
                raise RuntimeError('direct media URL 返回了网页或 JSON，而不是原视频')
            first_chunk = False
            out.write(chunk); digest.update(chunk); size += len(chunk)
    return digest.hexdigest(), size

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--videos', type=Path, required=True)
    ap.add_argument('--assets', type=Path, required=True)
    ap.add_argument('--archive-dir', type=Path, required=True)
    args=ap.parse_args()
    videos=read_ndjson(args.videos)
    existing={a.get('video_id'):a for a in read_ndjson(args.assets)} if args.assets.exists() else {}
    args.archive_dir.mkdir(parents=True, exist_ok=True)
    now=datetime.now(LOCAL_TZ).isoformat(timespec='seconds')
    for row in videos:
        vid=row.get('dedupe_key') or row.get('platform_video_id')
        asset=existing.get(vid, {'video_id':vid, 'file_type':'原视频'})
        url=row.get('download_url','')
        if not url:
            asset.update({'download_status': asset.get('download_status','待下载'),
                          'media_evidence_level': asset.get('media_evidence_level', 'C'),
                          'media_source': asset.get('media_source', '页面链接'),
                          'visual_analysis_status': asset.get('visual_analysis_status', '待补素材'),
                          'missing_evidence': asset.get('missing_evidence', ['原片', '关键帧', '音频/字幕']),
                          'download_error': asset.get('download_error', ''),
                          'note':'缺少 direct download_url；可改由达人精灵下载后登记本地文件。'})
            existing[vid]=asset; continue
        suffix=Path(urlparse(url).path).suffix or '.mp4'
        temp=args.archive_dir / (vid.replace(':','_') + '.part')
        try:
            digest,size=download(url,temp)
            final=args.archive_dir / f'{digest[:16]}{suffix}'
            temp.replace(final)
            asset.update({'file_name':final.name,'file_url':str(final.resolve()),'file_hash':digest,'file_size':size,
                          'download_status':'成功','downloaded_at':now,'source_url':row.get('video_url',url),'download_url':url,
                          'media_evidence_level':'A','media_source':'direct media URL','local_media_path':str(final.resolve()),
                          'media_sha256':digest,'visual_analysis_status':'完整','missing_evidence':[],'download_error':'',
                          'note':'direct media URL 下载成功。'})
        except Exception as exc:
            if temp.exists(): temp.unlink()
            asset.update({'download_status':'失败','source_url':row.get('video_url',url),'download_url':url,
                          'media_evidence_level':asset.get('media_evidence_level', 'C'),
                          'media_source':asset.get('media_source', 'direct media URL'),
                          'visual_analysis_status':asset.get('visual_analysis_status', '待补素材'),
                          'missing_evidence':asset.get('missing_evidence', ['原片', '关键帧', '音频/字幕']),
                          'download_error':str(exc),'note':str(exc)})
        existing[vid]=asset
    write_ndjson(args.assets, list(existing.values()))
    print(json.dumps({'ok':True,'count':len(existing),'success':sum(a.get('download_status')=='成功' for a in existing.values()),'failed':sum(a.get('download_status')=='失败' for a in existing.values())}, ensure_ascii=False, indent=2))

if __name__=='__main__': main()
