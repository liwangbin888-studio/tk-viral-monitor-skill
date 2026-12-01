import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import delivery_validation as dv


SAMPLE_SCHEMA = {
    'ok': True,
    'data': {
        'fields': [
            {'id': 'fldTitle', 'name': '任务名称', 'type': 'text'},
            {'id': 'fldUrl', 'name': '视频链接', 'type': 'text'},
            {'id': 'fldReport', 'name': '中文分析报告', 'type': 'text'},
            {'id': 'fldViews', 'name': '播放量', 'type': 'number'},
            {
                'id': 'fldStatus',
                'name': '任务状态',
                'type': 'select',
                'multiple': False,
                'options': [{'name': '待拆解'}, {'name': '处理中'}, {'name': '已完成'}],
            },
            {
                'id': 'fldTags',
                'name': '标签',
                'type': 'select',
                'multiple': True,
                'options': [{'name': '脚本拆解'}, {'name': 'TikTok'}],
            },
            {'id': 'fldCreatedAt', 'name': '提交时间', 'type': 'created_at'},
            {'id': 'fldSubmitter', 'name': '提交人', 'type': 'user'},
            {'id': 'fldFormula', 'name': '衍生指标', 'type': 'formula'},
        ]
    },
}

SAMPLE_DOC_RECEIPT = {
    'ok': True,
    'data': {
        'document': {
            'document_id': 'doc123',
            'url': 'https://example.feishu.cn/docx/doc123',
        }
    },
}


class DeliveryValidationTests(unittest.TestCase):
    def test_validate_xml_draft(self):
        xml = '<title>测试拆解</title><h1>核查信息</h1><p>视频 ID 7712782052986326302</p>'
        res = dv.validate_xml_draft(xml, video_id='7712782052986326302')
        self.assertTrue(res['ok'])
        self.assertEqual(res['title'], '测试拆解')

        with self.assertRaises(ValueError):
            dv.validate_xml_draft('<title>坏掉的标签</p>')
        with self.assertRaises(ValueError):
            dv.validate_xml_draft('<h1>无标题</h1>')
        with self.assertRaises(ValueError):
            dv.validate_xml_draft('<title>缺ID</title><p>无视频号</p>', video_id='7712782052986326302')

    def test_validate_record_payload_accepts_valid_payload(self):
        payload = {
            'fldTitle': '酒红丝绒圣诞裙',
            'fldUrl': 'https://www.tiktok.com/@sun487582/video/7712782052986326302',
            'fldReport': '[报告](https://example.feishu.cn/docx/doc123)',
            'fldViews': 413400,
            'fldStatus': '已完成',
            'fldTags': ['脚本拆解', 'TikTok'],
        }
        res = dv.validate_record_payload(
            payload,
            SAMPLE_SCHEMA,
            video_id='7712782052986326302',
            doc_receipt=SAMPLE_DOC_RECEIPT,
        )
        self.assertTrue(res['ok'])
        self.assertEqual(res['video_id'], '7712782052986326302')

    def test_validate_record_payload_rejects_bad_selects_readonly_and_duplicates(self):
        base = {
            'fldTitle': '测试',
            'fldUrl': 'https://www.tiktok.com/@a/video/123',
            'fldReport': 'https://example.feishu.cn/docx/doc123',
            'fldStatus': '已完成',
        }
        # Single-select must not be a list
        with self.assertRaises(ValueError):
            dv.validate_record_payload({**base, 'fldStatus': ['已完成']}, SAMPLE_SCHEMA)
        # Single-select must match existing option
        with self.assertRaises(ValueError):
            dv.validate_record_payload({**base, 'fldStatus': '未定义状态'}, SAMPLE_SCHEMA)
        # Multi-select rejects unknown option unless allowed
        with self.assertRaises(ValueError):
            dv.validate_record_payload({**base, 'fldTags': ['未知标签']}, SAMPLE_SCHEMA)
        # Readonly / forbidden fields rejected by ID or name
        for bad_key in ('fldCreatedAt', '提交时间', 'fldSubmitter', '提交人', 'fldFormula'):
            with self.assertRaises(ValueError):
                dv.validate_record_payload({**base, bad_key: 'x'}, SAMPLE_SCHEMA)
        # Duplicate ID + name rejected
        with self.assertRaises(ValueError):
            dv.validate_record_payload({**base, '任务名称': '重复'}, SAMPLE_SCHEMA)
        # Video ID mismatch rejected
        with self.assertRaises(ValueError):
            dv.validate_record_payload(base, SAMPLE_SCHEMA, video_id='999')
        # Doc receipt URL mismatch rejected
        with self.assertRaises(ValueError):
            dv.validate_record_payload(
                {**base, 'fldReport': 'https://example.feishu.cn/docx/other'},
                SAMPLE_SCHEMA,
                doc_receipt=SAMPLE_DOC_RECEIPT,
            )

    def test_legacy_validate_delivery_and_existing_report(self):
        schema = [
            {'name': '产品', 'type': 'text'},
            {'name': '状态', 'type': 'select', 'options': [{'name': 'OK'}]},
            {'name': '任务名称', 'type': 'text'},
        ]
        analysis = {
            'video_id': '123',
            'quality_reviewed': True,
            'video_url': 'https://www.tiktok.com/@u/video/123',
            'fields': {'产品': '连衣裙', '状态': 'OK'},
        }
        products = [{'video_id': '123', 'video_url': 'https://www.tiktok.com/@u/video/123'}]
        plan = {
            'analyst': [{'binding': '123', 'record_id': 'rec1'}],
            'monitor': [{'binding': '123', 'record_id': 'rec2'}],
        }
        product, _, _, date = dv.validate_delivery(
            analysis, products, plan, {'observation_date': '2026-12-01'}, schema
        )
        self.assertEqual(product['video_id'], '123')
        self.assertEqual(date, '2026-12-01')
        dv.validate_existing_report('[doc](https://example.feishu.cn/docx/doc123)', SAMPLE_DOC_RECEIPT)
        with self.assertRaises(ValueError):
            dv.validate_existing_report('https://example.feishu.cn/docx/wrong', SAMPLE_DOC_RECEIPT)

    def test_cli_check_xml_and_check_record_with_utf8_bom(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            xml_path = d / 'draft.xml'
            schema_path = d / 'fields.json'
            payload_path = d / 'payload.json'
            receipt_path = d / 'receipt.json'
            xml_path.write_text('<title>CLI测试</title><p>123</p>', encoding='utf-8-sig')
            schema_path.write_text(json.dumps(SAMPLE_SCHEMA, ensure_ascii=False), encoding='utf-8-sig')
            receipt_path.write_text(json.dumps(SAMPLE_DOC_RECEIPT, ensure_ascii=False), encoding='utf-8-sig')
            payload_path.write_text(
                json.dumps(
                    {
                        'fldTitle': '测试',
                        'fldUrl': 'https://www.tiktok.com/@u/video/123',
                        'fldReport': 'https://example.feishu.cn/docx/doc123',
                        'fldStatus': '已完成',
                    },
                    ensure_ascii=False,
                ),
                encoding='utf-8-sig',
            )
            self.assertEqual(dv.main(['check-xml', '--xml', str(xml_path), '--video-id', '123']), 0)
            self.assertEqual(
                dv.main(
                    [
                        'check-record',
                        '--payload',
                        str(payload_path),
                        '--schema',
                        str(schema_path),
                        '--video-id',
                        '123',
                        '--doc-receipt',
                        str(receipt_path),
                    ]
                ),
                0,
            )
            self.assertEqual(dv.main(['check-xml', '--xml', str(xml_path), '--video-id', '999']), 1)


if __name__ == '__main__':
    unittest.main()
