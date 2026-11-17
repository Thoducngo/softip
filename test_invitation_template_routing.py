"""Invitation template and wrong-Granting-tab regressions."""
from pathlib import Path
from http.server import ThreadingHTTPServer
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch
from zipfile import ZipFile
from lxml import etree as E

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'app'))
import granting_app
import grant_ocr
from pdf_reader import PdfPage
from invitation_core import TEMPLATES, generate_documents, parse_pdf, validate

NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}

class InvitationTemplateTests(unittest.TestCase):
    def test_both_notice_templates_use_08586_layout_and_dynamic_representative(self):
        for kind in ('patent','utility_solution'):
            with self.subTest(kind=kind):
                with ZipFile(TEMPLATES / (kind + '_notice.docx')) as package:
                    root = E.fromstring(package.read('word/document.xml'))
                    text = ' '.join(''.join(p.xpath('.//w:t/text()', namespaces=NS)) for p in root.xpath('//w:p',namespaces=NS))
                    self.assertIn('Re: Notification of substantive', text)
                    self.assertIn('Application No.:', text)
                    self.assertIn('Representative:', text)
                    self.assertIn('{{representative_en}}', text)
                    self.assertIn('P.P THE DIRECTOR', text)
                    self.assertIn('{{extra_independent_claim_fee_formatted}}', text)
                    self.assertNotIn('CEILING FAN', text)
                    self.assertNotIn('1-2022-08586', text)
                    self.assertNotIn('650,000 VND', text)
                    representative_row=next(row for row in root.xpath('//w:tr',namespaces=NS) if '{{representative_en}}' in ''.join(row.xpath('.//w:t/text()',namespaces=NS)))
                    self.assertNotIn('Address:', ''.join(representative_row.xpath('.//w:t/text()',namespaces=NS)))
                    total_row=next(row for row in root.xpath('//w:tr',namespaces=NS) if '{{total_fee_formatted}}' in ''.join(row.xpath('.//w:t/text()',namespaces=NS)))
                    total_cells=total_row.xpath('./w:tc',namespaces=NS)
                    self.assertEqual(''.join(total_cells[0].xpath('.//w:t/text()',namespaces=NS)).strip(),'Total fee:')
                    self.assertEqual(''.join(total_cells[1].xpath('.//w:t/text()',namespaces=NS)).strip(),'{{total_fee_formatted}}')
                    footer = E.fromstring(package.read('word/footer1.xml'))
                    footer_text = ' '.join(footer.xpath('//w:t/text()', namespaces=NS))
                    self.assertIn('{{examiner_name_en}}', footer_text)
                    self.assertNotIn('Pham Cong Vinh', footer_text)

    def test_design_embodiment_fee_is_read_validated_and_exported(self):
        notice = """Số: 191717/SHTT-KDCN.IP
Hà Nội, ngày 13 tháng 11 năm 2026
Kính gửi: Công ty TNHH Sở hữu trí tuệ Havip
Gold Tower, phường Khương Đình, thành phố Hà Nội.
Căn cứ kết quả thẩm định nội dung đơn đăng ký kiểu dáng công nghiệp:
Số đơn: 3-2026-00222    Ngày nộp đơn: 26/01/2026
Người nộp đơn(*): KOKUYO CO., LTD. (JP)
Địa chỉ: Osaka, Japan
Đại diện của người nộp đơn: Công ty TNHH Sở hữu trí tuệ Havip
Tên kiểu dáng công nghiệp: Dụng cụ viết
{priority}Cục Sở hữu trí tuệ có ý kiến như sau:
Đối tượng nêu trong đơn đáp ứng các điều kiện bảo hộ.
Số phương án/sản phẩm: 02    Số ảnh chụp, bản vẽ: 13
Người nộp đơn cần nộp các khoản phí/lệ phí sau:
- Lệ phí cấp văn bằng bảo hộ: 60.000 đồng
- Phí đăng bạ: 120.000 đồng
- Phí công bố: 120.000 đồng
- Phí công bố ảnh chụp/hình vẽ thứ hai trở đi: 720.000 đồng
{fee_line}Tổng số: {total} đồng
Trong thời hạn 03 tháng kể từ ngày ký công văn này
PHÓ CỤC TRƯỞNG
Nguyễn Hoàng Giang
(*) Chú thích."""
        label = 'Grant fee for the second and subsequent embodiments/products'
        with tempfile.TemporaryDirectory(prefix='softip-design-fee-') as temp:
            source = Path(temp) / 'notice.pdf'
            source.write_bytes(b'%PDF-test')
            for priority, fee_line, amount, total in (
                ('Ngày ưu tiên: 31/07/2025 Số đơn ưu tiên: 2025-015298 Nước ưu tiên: JP\n',
                 '- Lệ phí cấp Văn bằng bảo hộ cho phương án/sản phẩm\nthứ hai trở đi: 50.000 đồng\n',
                 '50000', '1.070.000'),
                ('', '- Lệ phí cấp Văn bằng bảo hộ cho phương án / sản phẩm thứ 2 trở đi: 75.000 đồng\n',
                 '75000', '1.095.000'),
                ('', '', '0', '1.020.000'),
            ):
                with self.subTest(priority=bool(priority), amount=amount):
                    text = notice.format(priority=priority, fee_line=fee_line, total=total)
                    with patch('invitation_core.read_pdf_pages', return_value=([PdfPage(text, [], 595, 842)], [])):
                        data = parse_pdf(source)
                    self.assertEqual(data.get('extra_embodiment_fee'), amount)
                    self.assertEqual(data['grant_fee'], '60000')
                    self.assertNotIn('Tổng phí không khớp các dòng phí trong PDF.', data['warnings'])
                    data.update(title_en='WRITING TOOL', recipient_name='QA')
                    self.assertEqual(validate(data), [])
                    if amount == '0':
                        data.pop('extra_embodiment_fee')  # An older client can omit this field.
                        self.assertEqual(validate(data), [])
                    else:
                        self.assertIn('Tổng phí chưa khớp các dòng phí.', validate(dict(data, extra_embodiment_fee='0')))
                    with patch('invitation_qr.source_notice_qr_png', return_value=None):
                        output = generate_documents(data, source, temp)[0]
                    with ZipFile(output) as package:
                        root = E.fromstring(package.read('word/document.xml'))
                        rows = [''.join(row.xpath('.//w:t/text()', namespaces=NS)) for row in root.xpath('//w:tr', namespaces=NS)]
                    labels = [row for row in rows if label in row]
                    if amount != '0':
                        self.assertEqual(len(labels), 1)
                        self.assertIn(f'{int(amount):,} VND', labels[0])
                        self.assertIn('Total fee:', rows[rows.index(labels[0]) + 1])
                    else:
                        self.assertEqual(labels, [])

class GrantingInvitationRoutingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='softip-routing-test-')
        self.patch = patch.object(granting_app, 'RUNTIME_TEMP', Path(self.temp.name))
        self.patch.start()
        self.before = dict(granting_app.UPLOADS)
        self.server = ThreadingHTTPServer(('127.0.0.1',0),granting_app.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
        self.patch.stop()
        granting_app.UPLOADS.clear()
        granting_app.UPLOADS.update(self.before)
        self.temp.cleanup()

    def request(self, pages, filename='source.pdf'):
        raw = (b'--regression\r\nContent-Disposition: form-data; name="pdf"; filename="' +
               filename.encode() + b'"\r\nContent-Type: application/pdf\r\n\r\n%PDF-TEST\r\n--regression--\r\n')
        request = urllib.request.Request(
            f'http://127.0.0.1:{self.server.server_port}/api/parse', raw,
            {'Content-Type':'multipart/form-data; boundary=regression'})
        with patch.object(grant_ocr,'read_pdf_pages',return_value=(pages,[])):
            try:
                with urllib.request.urlopen(request) as response:
                    return response.status,json.load(response)
            except urllib.error.HTTPError as response:
                return response.code,json.load(response)

    def test_notice_routes_by_content_for_all_three_prefixes(self):
        for prefix, kind in [('1','patent'),('2','utility_solution'),('3','industrial_design')]:
            with self.subTest(kind=kind):
                text = ('Số đơn: '+prefix+'-2024-08961\nĐối tượng nêu trong đơn đáp ứng các điều kiện bảo hộ.\n'
                        'Người nộp đơn cần nộp các khoản phí và lệ phí.')
                status, payload = self.request([PdfPage(text,[],595,842)],'3-2000-00001.pdf')
                self.assertEqual(status,200,payload)
                self.assertEqual(payload.get('route_stage'),'invitation')
                self.assertEqual(payload.get('route_kind'),kind)
                self.assertNotIn('upload_id',payload)
                self.assertEqual(granting_app.UPLOADS,self.before)
                self.assertFalse(list(Path(self.temp.name).rglob('*.pdf')))

    def test_two_page_english_notice_routes_before_grant_fields_are_parsed(self):
        text = ('Application No.: 2-2025-00578\nThe invention meets the requirements of protection.\n'
                'The applicant must pay the following official fees.')
        status,payload=self.request([PdfPage(text,[],595,842)]*2)
        self.assertEqual(status,200,payload)
        self.assertEqual(payload.get('route_stage'),'invitation')
        self.assertEqual(payload.get('route_kind'),'utility_solution')

    def test_single_page_certificate_or_incidental_number_does_not_route(self):
        for text in ('BẰNG ĐỘC QUYỀN SÁNG CHẾ\nSố đơn: 1-2024-08961',
                     'Số đơn: 1-2024-08961\nCác khoản phí tham khảo',
                     'Đáp ứng các điều kiện bảo hộ. Người nộp đơn cần nộp phí.'):
            with self.subTest(text=text):
                status,payload=self.request([PdfPage(text,[],595,842)],'Notification of paying granting fee.pdf')
                self.assertEqual(status,400,payload)
                self.assertNotIn('route_stage',payload)
                self.assertEqual(granting_app.UPLOADS,self.before)
                self.assertFalse(list(Path(self.temp.name).rglob('*.pdf')))

if __name__=='__main__':
    unittest.main(verbosity=2)

