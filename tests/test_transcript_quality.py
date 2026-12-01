import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from transcript_quality import audit_transcript

class TranscriptQualityTests(unittest.TestCase):
    def test_background_label_is_not_dialogue(self):
        r = audit_transcript([{'start': 0, 'end': 6.8, 'text': 'Music'}], 6.83)
        self.assertIn('no_reliable_speech_text', r['reasons'])
    def test_repetition_flags_review_without_claiming_hallucination(self):
        r = audit_transcript([{'start': i, 'end': i+1, 'text': 'I am starting to love it.'} for i in range(10)], 10)
        self.assertEqual(r['status'], 'needs_review')
        self.assertIn('high_repetition_requires_review', r['reasons'])
    def test_out_of_range_segment(self):
        r = audit_transcript([{'start': 13.78, 'end': 14.78, 'text': 'Example'}], 14.302)
        self.assertIn('timestamp_outside_media', r['reasons'])
    def test_normal_asr_still_requires_verification(self):
        r = audit_transcript([{'start': 0, 'end': 2, 'text': 'Check the back design.'}], 3)
        self.assertEqual(r['status'], 'unverified')
        self.assertFalse(r['can_quote_as_verified_speech'])

if __name__ == '__main__': unittest.main()
