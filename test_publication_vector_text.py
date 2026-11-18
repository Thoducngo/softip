from fixture_support import FIXTURES as FIXTURE_ROOT
"""Real vector-text publication regression. Set SOFTIP_PUBLICATION_PDF to the supplied PDF."""
import json,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
import publication_core as core
import pdf_reader

class VectorPublicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=Path(os.environ.get('SOFTIP_PUBLICATION_PDF',str(FIXTURE_ROOT/'publication_05840/source.pdf')))
        if not cls.source.is_file():raise unittest.SkipTest('Real publication PDF not present in this checkout')

    def test_bundled_vietnamese_ocr_reads_source_text_without_windows_ocr(self):
        with patch.object(pdf_reader,'_ocr_image',side_effect=pdf_reader.PdfReadError('Windows OCR unavailable')):
            data=core.parse_publication_pdf(self.source)
        self.assertEqual(data.application_no,'1-2026-05840')
        self.assertEqual(data.publication_no,'129471 A')
        self.assertEqual(data.pct_application_no,'PCT/JP2024/046184')
        self.assertEqual(data.title_vn,'SƠN GIÀU KẼM GỐC NƯỚC LOẠI MỘT THÀNH PHẦN')
        self.assertEqual(data.title_en,'SINGLE-COMPONENT WATER-BASED ZINC-RICH PAINT')
        self.assertIn('Sáng chế liên quan đến sơn giàu kẽm gốc nước',data.abstract_vn)
        self.assertIn('70%',data.abstract_vn)
        self.assertIn('0,02%',data.abstract_vn)
        self.assertIn('vanadi',data.abstract_vn)
        self.assertTrue(data.abstract_vn.endswith('hợp chất vanadi.'), data.abstract_vn)
        self.assertFalse(any('Windows chưa có' in w for w in data.warnings))

    def test_vector_letter_outlines_do_not_require_an_illustration(self):
        self.assertIsNone(core.extract_patent_figure(self.source))

    def test_vector_page_number_is_read_from_the_source_footer(self):
        self.assertEqual(core._source_gazette_page(str(self.source)),'97')

if __name__=='__main__':unittest.main(verbosity=2)
