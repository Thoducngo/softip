from fixture_support import FIXTURES as FIXTURE_ROOT
"""Scan regressions, including an optional local corpus kept outside Git."""
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'app'))
from design_filing_core import parse_pdf as read_design_filing
from filing_core import parse_filing_pdf
from grant_parser import parse_pages
from granting_core import parse_grant_pdf
from invitation_core import parse_pdf as read_invitation
from pdf_reader import PdfPage, _needs_ocr, _read_bundled_scan, _render_ocr_page, read_pdf_pages

from scan_consensus import merge_scan_passes


class ScanConsensusTests(unittest.TestCase):
    def reading(self, rows, scale=1, confidence=92, rotation=0):
        words = []
        for index, (y, row) in enumerate(rows):
            for x, text in row:
                words.append(dict(text=text, x0=x*scale, x1=(x+8)*scale,
                                  top=y*scale, bottom=(y+8)*scale,
                                  confidence=confidence, line_id=index))
        text = '\n'.join(' '.join(text for _, text in row) for _, row in rows)
        return dict(text=text, words=words, confidence=confidence, rotation=rotation)

    def test_matches_positions_across_scales_and_preserves_reading_order(self):
        base = self.reading([(20, [(5, '20/08/2026'), (50, 'DIA')]),
                             (40, [(5, 'MA'), (50, 'SON')])], confidence=70)
        second = self.reading([(40, [(5, 'MÃ'), (50, 'SƠN')]),
                               (20, [(5, '20/08/2026'), (50, 'ĐỊA')])], 2)
        third = self.reading([(20, [(5, '21/08/2026'), (50, 'ĐỊA')]),
                              (40, [(5, 'MÃ'), (50, 'SƠN')])], 3)
        merged = merge_scan_passes(base, (100, 100), [(second, (200, 200)), (third, (300, 300))])
        self.assertEqual(merged['text'], '20/08/2026 ĐỊA\nMÃ SƠN')
        self.assertEqual(merged['words'][-1]['x0'], 50)
        self.assertEqual(merged['words'][-1]['text'], 'SƠN')
        self.assertEqual(base['words'][-1]['text'], 'SON')

    def test_missing_words_recovered_and_uncorroborated_rotation_ignored(self):
        base = self.reading([(20, [(5, 'VĂN'), (35, 'HỘ')])], confidence=78)
        row = [(20, [(5, 'VĂN'), (18, 'BẢO'), (35, 'HỘ')])]
        second = self.reading(row, 2)
        third = self.reading(row, 3)
        merged = merge_scan_passes(base, (100, 100), [(second, (200, 200)), (third, (300, 300))])
        self.assertEqual(merged['text'], 'VĂN BẢO HỘ')
        self.assertAlmostEqual(merged['words'][1]['x0'], 18)
        rotated = dict(third, rotation=.02)
        merged = merge_scan_passes(base, (100, 100), [(second, (200, 200)), (rotated, (300, 300))])
        self.assertEqual(merged['text'], 'VĂN HỘ')

    def test_keeps_accents_and_protects_dates_even_when_high_zoom_agrees(self):
        rows = [(20, [(5, '20/08/2026'), (35, 'SƠN')])]
        base = self.reading(rows, confidence=80)
        less_clear = [(20, [(5, '21/08/2026'), (35, 'SON')])]
        second = self.reading(less_clear, 2, confidence=85)
        third = self.reading(less_clear, 3, confidence=85)
        result = merge_scan_passes(base, (100, 100), [(second, (200, 200)), (third, (300, 300))])
        self.assertEqual(result['text'], '20/08/2026 SƠN')

    def test_raster_page_with_selectable_text_still_gets_ocr(self):
        source = '(11) 129471 A\n(21) 1-2026-05840\n(54) A sufficiently long and valid title for a patent'
        native = PdfPage(source, [], 100, 100)
        self.assertFalse(_needs_ocr(native, 'publication', 0))
        native.image_backed = True
        self.assertTrue(_needs_ocr(native, 'publication', 0))

    def test_oversized_pages_keep_three_distinct_bounded_scales(self):
        page = Mock()
        page.get_size.return_value = (2400, 3400)
        for dpi in (300, 396, 504):
            _render_ocr_page([page], 0, 'filing', dpi=dpi)
        scales = [call.kwargs['scale'] for call in page.render.call_args_list]
        self.assertEqual(len(set(scales)), 3)
        self.assertEqual(scales, sorted(scales))
        self.assertLessEqual(2400 * 3400 * scales[-1] ** 2, 28_000_000)

    def test_render_calls_all_three_resolutions_even_when_first_pass_is_strong(self):
        from PIL import Image
        rows = [(20, [(5, 'VĂN'), (18, 'BẢO'), (35, 'HỘ')])]
        payload = self.reading(rows)
        with TemporaryDirectory() as temp, patch('pdf_reader._render_ocr_page') as render, \
                patch('pdf_reader._ocr_bundled_images', return_value=[payload]*3) as recognize:
            render.side_effect = [(Image.new('L', (100, 100)), 100, 100, dpi) for dpi in (300, 396, 504)]
            result, size = _read_bundled_scan(None, 0, Path(temp), 'filing')
        self.assertEqual([call.kwargs['dpi'] for call in render.call_args_list], [300, 396, 504])
        self.assertEqual(len(recognize.call_args.args[0]), 3)
        self.assertEqual(result['text'], 'VĂN BẢO HỘ')
        self.assertEqual(size, (100, 100, 100, 100))

class ScanOcrTests(unittest.TestCase):
    def source(self, name):
        path = FIXTURE_ROOT / 'scan_ocr' / 'input' / (name + '.pdf')
        if not path.is_file():
            self.fail('Required in-repository raster fixture is missing')
        return path

    def test_patent_filing_title_and_applicant_come_from_the_scan(self):
        data = parse_filing_pdf(self.source('filing'))
        self.assertEqual(data.application_no, '1-2026-03056')
        self.assertEqual(data.filing_date, '15 April 2026')
        self.assertEqual(data.title_vn, 'THIẾT BỊ BẢO VỆ GIÀY DÉP')
        self.assertEqual(data.applicant_name, 'One Stop Shoes & Uniforms (M) Sdn. Bhd.')

    def test_design_filing_ocr_does_not_depend_on_reading_the_circled_numbers(self):
        data = read_design_filing(self.source('design-filing'))
        self.assertEqual(data['application_no'], '3-2026-00428')
        self.assertEqual(data['filing_date'], '24/02/2026')
        self.assertEqual(data['title_vn'], 'DỤNG CỤ VIẾT')
        self.assertEqual(data['locarno'], '19-06')
        self.assertEqual(data['applicants'][0]['name'], 'KOKUYO CO., LTD.')
        self.assertEqual(data['authors'][0]['name'], 'Tomohiro KAWASAKI')

    def test_scan_invitation_is_classified_and_fees_are_extracted(self):
        data = read_invitation(self.source('invitation'))
        self.assertEqual(data['application_no'], '1-2024-00221')
        self.assertEqual(data['filing_date'], '20/06/2022')
        self.assertEqual(data['notification_date'], '22/08/2026')
        self.assertEqual(data['total_fee'], '650000')
        self.assertEqual(data['grant_fee'], '60000')

    def test_scan_uses_bundled_vietnamese_and_keeps_page_coordinates(self):
        pages, warnings = read_pdf_pages(self.source('utility'), 'filing')
        page = pages[0]
        self.assertEqual(page.method, 'ocr-vie')
        self.assertFalse(any('Windows chưa có' in warning for warning in warnings))
        number = next(word for word in page.words if word['text'] == '2-2026-00528')
        self.assertGreater(number['x0'], page.width * .5)
        self.assertLess(number['bottom'], page.height * .25)

    def test_real_grant_recovers_address_and_fields_after_detached_inid_codes(self):
        path = FIXTURE_ROOT / 'scan_ocr/61864-source.pdf'
        if not path.is_file():
            self.fail('Required in-repository grant fixture is missing')
        data = parse_grant_pdf(path)
        self.assertEqual(data.patent_no, '61864')
        self.assertEqual(data.owner_name, 'DAIKIN RESEARCH & DEVELOPMENT MALAYSIA SDN. BHD. (MY)')
        self.assertEqual(data.owner_address,
                         'Jalan BRP 8/2, Persiaran Bukit Rahman Putra 3, PO BOX 79 Sungai Buloh Selangor, 47000 Malaysia')
        self.assertEqual(data.inventors, ['TAN, Kok Yeong (MY)', 'TENG, Her Mei (MY)'])
        self.assertTrue(all(address.startswith('c/o Daikin Research') and address.endswith('47000 Malaysia')
                            for address in data.inventor_addresses))
        self.assertEqual(data.national_phase_date, '19/12/2023')
        self.assertEqual(data.pct_application_no, 'PCT/MY2022/050051')
        self.assertEqual(data.pct_publication_no, 'WO/2022/271006')
        self.assertEqual(data.pct_publication_date, '29/12/2022')
        self.assertEqual(data.priority_no, 'PI2021003519')
        self.assertEqual(data.application_publication_date, '03/02/2025')
        self.assertEqual(data.patent_publication_date, '15/10/2026')
        self.assertEqual(data.ipc_edition, '2023.01')
        self.assertEqual(data.title_vn,
                         'CỔNG XẢ KHÔNG KHÍ CỦA MÁY ĐIỀU HÒA KHÔNG KHÍ VÀ '
                         'MÁY ĐIỀU HÒA KHÔNG KHÍ CÓ CỔNG XẢ KHÔNG KHÍ NÀY')

    def test_invalid_owner_block_cannot_supply_an_address_for_the_cover_owner(self):
        cover = PdfPage('Chủ Bằng độc quyền: EXAMPLE CORP. (JP)\n1 Example Road\nSố đơn: 1-2026-12345',
                        [], 600, 840, 'ocr-vie')
        details = PdfPage('(73)\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM (VN\n'
                          'CỤC SỞ HỮU TRÍ TUỆ\n(72) Danh sách tác giả: 1. TEST NAME (JP)',
                          [], 600, 840, 'ocr-vie')
        self.assertEqual(parse_pages([cover, details])['owner_address'], '1 Example Road')
