from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
from pathlib import Path
from dataclasses import replace
import json
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'app'))
import filing_core as core
from filing_identity import current_application_number, application_kind
from pdf_reader import PdfPage, read_pdf_pages


class NumberRuleTests(unittest.TestCase):
    def test_three_prefixes_without_readable_title(self):
        for prefix,kind in [('1','patent'),('2','utility_solution'),('3','industrial_design')]:
            with self.subTest(prefix=prefix):
                number=current_application_number('Dấu nhận đơn\nSố đơn: '+prefix+' - 2026 - 01171')
                self.assertEqual(number,prefix+'-2026-01171')
                self.assertEqual(application_kind(number),kind)

    def test_header_number_is_not_replaced_by_old_application_references(self):
        text='ĐĂNG KÝ SÁNG CHẾ\n2-2026-01171\nNGUỒN GỐC ĐƠN\nĐơn gốc: 1-2024-00001\nGIẤY ỦY QUYỀN\nSố đơn: 3-2026-00222'
        self.assertEqual(current_application_number(text),'2-2026-01171')

    def test_references_and_ambiguous_headers_do_not_create_an_identity(self):
        for text in ['QUYỀN ƯU TIÊN\nSố đơn: 1-2026-00001',
                     'GIẤY ỦY QUYỀN\nSố đơn: 3-2026-00222',
                     'DẤU NHẬN ĐƠN\n1-2026-00001\n2-2026-01171']:
            with self.subTest(text=text):self.assertEqual(current_application_number(text),'')

    def test_design_number_routes_from_patent_parser_without_heading(self):
        pages=[PdfPage('Số đơn: 3-2026-00222',[],595,842)]
        with patch.object(core,'read_pdf_pages',return_value=(pages,[])):
            with self.assertRaises(core.DesignFilingRequired):core.parse_filing_pdf('test.pdf')

    def test_patent_number_wins_over_utility_checkbox_and_design_heading(self):
        inputs=fixture_json(FIXTURE_ROOT/'softip_filing_exe_20261023/inputs.json')
        source=Path(next(x['local'] for x in inputs if x['case']=='1-2026-03056'))
        pages,warnings=read_pdf_pages(source,'filing',include_tables=True)
        text='X Bằng độc quyền giải pháp hữu ích\n'+pages[0].text+'\nĐĂNG KÝ KIỂU DÁNG CÔNG NGHIỆP'
        changed=[replace(pages[0],text=text),*pages[1:]]
        self.assertTrue(core._checked(text,'Bằng độc quyền giải pháp hữu ích'))
        self.assertTrue(core.is_design_filing([text]))
        with patch.object(core,'read_pdf_pages',return_value=(changed,warnings)):
            data=core.parse_filing_pdf(source)
        self.assertEqual(data.application_no,'1-2026-03056')
        self.assertEqual(data.application_type,'Patent')


if __name__=='__main__':unittest.main(verbosity=2)
