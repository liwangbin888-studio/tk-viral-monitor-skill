"""Flag suspect ASR for review; flags never prove what was actually spoken."""
from collections import Counter
import re


def audit_transcript(segments, duration):
    reasons = []
    lines = [re.sub(r'[^\w]+', ' ', str(s.get('text', '')).lower()).strip() for s in segments]
    nonempty = [s for s in lines if s]
    if not nonempty or all(s in {'music', 'applause', 'silence', 'background music'} for s in nonempty):
        reasons.append('no_reliable_speech_text')
    if len(nonempty) >= 5:
        count = Counter(nonempty).most_common(1)[0][1]
        if count >= 5 and count / len(nonempty) >= 0.6:
            reasons.append('high_repetition_requires_review')
    for s in segments:
        start, end = float(s['start']), float(s['end'])
        if start < 0 or end < start or (duration is not None and end > duration + 0.25):
            reasons.append('timestamp_outside_media')
            break
    return {'status': 'needs_review' if reasons else 'unverified',
            'reasons': reasons, 'can_quote_as_verified_speech': False,
            'segment_count': len(segments), 'duration_seconds': duration}
