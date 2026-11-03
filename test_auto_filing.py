"""Wrong Filing tab must route the PDF without accepting the wrong template."""
from pathlib import Path
from types import SimpleNamespace
import base64
import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
import design_filing_app as app
import design_filing_core as core


class AutoFilingTests(unittest.TestCase):
    def setUp(self):
        self.server = app.create_server()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/api/parse'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.server.state.cleanup()
        self.thread.join(2)

    def parse(self, text, filename='source.pdf'):
        body = {'filename': filename, 'data_url': 'data:application/pdf;base64,' +
                base64.b64encode(b'%PDF-TEST').decode()}
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(),
                                         headers={'Content-Type': 'application/json'})
        pages = [SimpleNamespace(text=text, tables=[])]
        with patch.object(core, 'read_pdf', return_value=(pages, [])):
            try:
                with urllib.request.urlopen(request) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as response:
                return response.code, json.load(response)

    def test_utility_pdf_in_design_routes_without_retaining_wrong_upload(self):
        status, result = self.parse('TỜ KHAI\nĐĂNG KÝ SÁNG CHẾ\n2-2026-01171\nTÊN SÁNG CHẾ\nHỆ THỐNG ĐIỀU HÒA KHÔNG KHÍ')
        self.assertEqual(status, 200)
        self.assertEqual(result['route_kind'], 'utility_solution')
        self.assertNotIn('data', result)
        self.assertFalse(self.server.state.uploads)
        self.assertFalse(list(self.server.state.folder.glob('*.pdf')))

    def test_patent_routes_from_content_even_when_filename_has_wrong_prefix(self):
        status, result = self.parse('TỜ KHAI\nĐĂNG KÝ SÁNG CHẾ\n1-2026-03056\nTÊN SÁNG CHẾ\nQUẠT TRẦN', '3-2026-00428.pdf')
        self.assertEqual(status, 200)
        self.assertEqual(result['route_kind'], 'patent')

    def test_unknown_pdf_is_not_routed_based_on_filename_or_incidental_number(self):
        status, result = self.parse('Thông báo khác\n2-2026-01171', '2-2026-01171.pdf')
        self.assertEqual(status, 400)
        self.assertNotIn('route_kind', result)
        self.assertFalse(self.server.state.uploads)

    def test_missing_number_does_not_guess_between_patent_and_utility(self):
        status, result = self.parse('TỜ KHAI\nĐĂNG KÝ SÁNG CHẾ\nTÊN SÁNG CHẾ\nQUẠT TRẦN')
        self.assertEqual(status, 400)
        self.assertNotIn('route_kind', result)

    def test_number_routes_even_if_form_heading_is_unreadable(self):
        for prefix, kind in [('1', 'patent'), ('2', 'utility_solution')]:
            with self.subTest(prefix=prefix):
                status, result = self.parse('DẤU NHẬN ĐƠN\nSố đơn: '+prefix+'-2026-01171')
                self.assertEqual(status, 200)
                self.assertEqual(result['route_kind'], kind)

    def test_number_overrides_wrong_design_heading(self):
        status, result = self.parse('TỜ KHAI\nĐĂNG KÝ KIỂU DÁNG CÔNG NGHIỆP\nDẤU NHẬN ĐƠN\nSố đơn: 2-2026-01171')
        self.assertEqual(status, 200)
        self.assertEqual(result['route_kind'], 'utility_solution')

    def test_poa_reference_is_not_current_application(self):
        status, result = self.parse('GIẤY ỦY QUYỀN\nBản gốc đã nộp theo\nSố đơn: 1-2026-03056')
        self.assertEqual(status, 400)
        self.assertNotIn('route_kind', result)


if __name__ == '__main__':
    unittest.main(verbosity=2)
