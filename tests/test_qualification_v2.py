import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from qualification_v2 import evaluate

class PublicationWindowViewsTests(unittest.TestCase):
    def test_strict_threshold_and_72_hour_boundary(self):
        with tempfile.TemporaryDirectory() as d:
            evidence = Path(d) / 'fixture.txt'
            evidence.write_text('Synthetic test fixture only')
            published = '2026-11-02T00:00:00+08:00'
            for hours, views, expected in [(0, 50001, True), (24, 50001, True), (72, 50001, True),
                                            (24, 50000, False), (72, 50000, False), (72.01, 90000, False)]:
                with self.subTest(hours=hours, views=views):
                    t = (datetime.fromisoformat(published) + timedelta(hours=hours)).isoformat()
                    snap = dict(video_id='v', source='特看', views=views, captured_at=t, evidence_path=str(evidence))
                    row = dict(video_id='v', published_at=published, view_snapshots=[snap])
                    self.assertEqual(evaluate(row)['qualified'], expected)
            row['view_snapshots'][0]['evidence_path']='/does-not-exist'
            self.assertFalse(evaluate(row)['qualified'])

    def test_rejects_wrong_video_and_timezone_less_timestamps(self):
        common = dict(source='FastMoss', views=50001, captured_at='2026-11-02T12:00:00+08:00', evidence_path=__file__)
        row = dict(video_id='v', published_at='2026-11-02T00:00:00+08:00', view_snapshots=[{**common, 'video_id':'other'}])
        self.assertFalse(evaluate(row)['qualified'])
        row['view_snapshots'] = [{**common, 'video_id':'v', 'captured_at':'2026-11-02T12:00:00'}]
        self.assertFalse(evaluate(row)['qualified'])

if __name__=='__main__': unittest.main()
