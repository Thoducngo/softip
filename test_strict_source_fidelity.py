"""Regressions derived from source PDFs and reported document-fidelity failures."""
import json
import io
from pathlib import Path
import sys
import tempfile
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from lxml import etree
from PIL import Image,ImageChops

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'app'))
import filing_core as core
import invitation_core as invitation
import design_filing_core as design
import design_core as design_grant
import publication_core as publication
from pdf_reader import read_pdf_pages

INPUTS = ROOT.parent / 'softip_filing_exe_20261023' / 'inputs.json'
PATHS = {item['case']: item['local'] for item in json.loads(INPUTS.read_text(encoding='utf-8'))}


class SourceFidelityTests(unittest.TestCase):
    def test_utility_abstract_placeholder_has_no_visible_box(self):
        template=ROOT/'app/templates/Utility_Solution_Patent_Registration_EN_Template.docx'
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        with ZipFile(template) as archive:
            doc=etree.fromstring(archive.read('word/document.xml'))
        table=doc.xpath('/w:document/w:body/w:tbl',namespaces=ns)[-1]
        self.assertFalse(''.join(table.xpath('.//w:t/text()',namespaces=ns)).strip())
        for edge in table.xpath('./w:tblPr/w:tblBorders/*',namespaces=ns):
            self.assertIn(edge.get('{%s}val'%ns['w']),('nil','none'))

    def test_design_grant_layout_follows_explicit_source_format(self):
        for case,expected in [('42392','classic'),('45341','detail')]:
            path=ROOT.parent/'softip_v2_0_2_design45943_20261026'/'qa'/(case+'-exe-parsed.json')
            recorded=json.loads(path.read_text(encoding='utf8'))
            pages=[SimpleNamespace(text=text,method='ocr') for text in recorded['ocr_pages']]
            with self.subTest(case=case):
                data=design_grant.parse_pages(pages,case,recorded['source_pages'])
                self.assertEqual(data['layout'],expected)

    def test_classic_design_grant_includes_amendment_after_drawings(self):
        data=json.loads((ROOT.parent/'softip_design_granting_20261024/qa/42392-reviewed.json').read_text(encoding='utf8'))
        data['layout']='classic'
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'output.docx'
            design_grant.english_document(data,output,[])
            with ZipFile(output) as archive:root=etree.fromstring(archive.read('word/document.xml'))
        text=' '.join(root.xpath('//w:t/text()',namespaces={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}))
        self.assertIn('Amendment, renewal',text)
        self.assertLess(text.index('Photos/drawings'),text.index('Amendment, renewal'))

    def test_classic_design_grant_keeps_the_source_barcode_image(self):
        from design_barcode import source_classic_barcode_png
        source=next((ROOT.parent/'softip_design_granting_20261024/source').glob('42392*.pdf'))
        original=source_classic_barcode_png(source)
        self.assertTrue(original.startswith(b'\x89PNG'))
        img=Image.open(io.BytesIO(original)).convert('RGB')
        # The original is partly covered by red ribbon, and must stay so.
        self.assertTrue(any(r>130 and r>g*1.3 and r>b*1.3 for r,g,b in img.getdata()))
        data=json.loads((ROOT.parent/'softip_design_granting_20261024/qa/42392-reviewed.json').read_text(encoding='utf8'))
        data['layout']='classic'
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/'output.docx'
            design_grant.english_document(data,output,[],source_pdf=source)
            with ZipFile(output) as archive:
                self.assertEqual(archive.read('word/media/design-original-barcode.png'),original)

    def test_source_page_positions_are_recorded(self):
        design_pdf=next((ROOT.parent/'softip_design_filing_20261024/source').glob('3-2026-00428*.pdf'))
        d=design.parse_pdf(design_pdf)
        self.assertEqual(d['source_continuation_page'],4)
        invitation_pdf=next((ROOT.parent/'softip_invitation_patent_20261025/source').glob('1-2023-09060*pdf'))
        i=invitation.parse_pdf(invitation_pdf)
        self.assertEqual(i['source_signoff_page'],2)

    def test_two_page_invitation_break_is_on_main_document_paragraph(self):
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        source=next((ROOT.parent/'softip_invitation_patent_20261025/source').glob('1-2023-09060*pdf'))
        data=invitation.parse_pdf(source)
        profiles=json.loads((invitation.TEMPLATES/'recipient_profiles.json').read_text(encoding='utf8'))
        data.update(profiles['global_ip'])
        with tempfile.TemporaryDirectory() as directory:
            english,_=invitation.generate_documents(data,source,directory)
            with ZipFile(english) as archive:doc=etree.fromstring(archive.read('word/document.xml'))
        body=doc.find('w:body',ns)
        marker=next(p for p in body.findall('w:p',ns) if 'Receipients' in ''.join(p.xpath('.//w:t/text()',namespaces=ns)))
        self.assertTrue(marker.xpath('./w:pPr/w:pageBreakBefore',namespaces=ns))

    def test_notice_keeps_the_qr_from_its_pdf(self):
        from invitation_qr import source_notice_qr_png
        source=next((ROOT.parent/'softip_invitation_patent_20261025/source').glob('1-2023-09060*pdf'))
        qr=source_notice_qr_png(source)
        self.assertTrue(qr.startswith(b'\x89PNG'))
        data=invitation.parse_pdf(source)
        profiles=json.loads((invitation.TEMPLATES/'recipient_profiles.json').read_text(encoding='utf8'))
        data.update(profiles['global_ip'])
        with tempfile.TemporaryDirectory() as directory:
            english,_=invitation.generate_documents(data,source,directory)
            with ZipFile(english) as archive:
                self.assertEqual(archive.read('word/media/softip-notice-qr.png'),qr)

    def test_design_unknown_representative_address_is_not_replaced(self):
        path=next((ROOT.parent/'softip_design_filing_20261024/source').glob('3-2026-00428*.pdf'))
        pages,warnings=read_pdf_pages(path,'design_filing',max_pages=30,include_tables=True)
        pages=deepcopy(pages)
        original='VP10-12, tầng 10 tòa nhà Gold Tower, số 275 đường Nguyễn Trãi, phường Khương Đình, thành phố Hà Nội.'
        pages[0].text=pages[0].text.replace(original,'12 Đường Mới, Hà Nội.')
        with patch.object(design,'read_pdf',return_value=(pages,warnings)):
            data=design.parse_pdf(path)
        self.assertEqual(data['representative_address_en'],'12 Đường Mới, Hà Nội.')

    def test_patent_publication_figure_always_comes_from_current_source(self):
        inputs=json.loads((ROOT.parent/'softip_publication_granting_exe_20261023/inputs.json').read_text(encoding='utf-8'))
        path=next(x['local'] for x in inputs if x['case']=='real-patent-03055')
        data=publication.parse_publication_pdf(path)
        data.figure_image_data_url=''
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(publication,'extract_patent_figure',return_value=b'current-pdf-figure') as extract, \
             patch.object(publication,'_copy_and_patch_docx'),patch.object(publication,'_align_publication_to_source'), \
             patch.object(publication,'_generate_report'):
            publication._generate_patent_documents(data,Path(directory),ROOT/'app/templates')
        extract.assert_called_once_with(data.source_pdf)

    def test_source_patent_figure_is_not_shrunken_by_large_white_margins(self):
        entries=json.loads((ROOT.parent/'softip_publication_granting_exe_20261023/inputs.json').read_text(encoding='utf-8'))
        source=next(x['local'] for x in entries if x['case']=='real-patent-03055')
        image=Image.open(io.BytesIO(publication.extract_patent_figure(source))).convert('L')
        bounds=ImageChops.invert(image).point(lambda p:255 if p>5 else 0).getbbox()
        self.assertIsNotNone(bounds)
        self.assertGreater((bounds[3]-bounds[1])/image.height,.75)

    def test_absent_publication_representative_and_caption_are_not_invented(self):
        entries=json.loads((ROOT.parent/'softip_publication_granting_exe_20261023/inputs.json').read_text(encoding='utf-8'))
        source=next(x['local'] for x in entries if x['case']=='real-patent-03055')
        original=publication._split_inid_fields
        def without_rep(text):
            header,fields=original(text);fields.pop('74',None);return header,fields
        with patch.object(publication,'_split_inid_fields',side_effect=without_rep):
            data=publication.parse_publication_pdf(source)
        self.assertEqual(data.representative,'')
        # In this source the Fig. 1 caption is already part of the image.
        self.assertEqual(data.figure_caption,'')

    def test_publication_extract_follows_source_without_blue_grid(self):
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        entries=json.loads((ROOT.parent/'softip_publication_granting_exe_20261023/inputs.json').read_text(encoding='utf-8'))
        for case,page_number in [('real-patent-03055','447'),('real-design-00428','161')]:
            with self.subTest(case=case),tempfile.TemporaryDirectory() as directory:
                data=publication.parse_publication_pdf(next(x['local'] for x in entries if x['case']==case))
                english,_=publication.generate_documents(data,directory)
                with ZipFile(english) as archive:
                    xml=etree.fromstring(archive.read('word/document.xml'))
                    footer=etree.fromstring(archive.read('word/footer1.xml'))
                table=xml.find('w:body/w:tbl',ns)
                first=''.join(table.find('w:tr',ns).xpath('.//w:t/text()',namespaces=ns))
                self.assertIn('(11)',first)
                self.assertNotIn('INID',first)
                self.assertFalse(table.xpath('.//w:shd[@w:fill="2E5FA3" or @w:fill="2F5E9E"]',namespaces=ns))
                self.assertEqual(''.join(footer.xpath('//w:t/text()',namespaces=ns)).strip(),page_number)
                section=xml.find('w:body/w:sectPr',ns)
                self.assertTrue(section.xpath('./w:titlePg',namespaces=ns))
                self.assertEqual(section.xpath('./w:footerReference/@w:type',namespaces=ns),['first'])

    def test_real_vietnamese_utility_invitation(self):
        pdf = Path(r'C:\Users\ADMIN\Desktop\template\dong phí\New folder\2-2023-00728 [VIE] Notification of paying granting fee.pdf')
        data = invitation.parse_pdf(pdf)
        expected = {'application_no':'2-2023-00728', 'application_kind':'utility_solution',
                    'notification_no':'140133/SHTT-SC.IP', 'notification_date':'22/08/2026',
                    'filing_date':'20/11/2023', 'title_vn':'MÁY PHAY HAI ĐẦU CHỐNG LỆCH',
                    'claims_count':'09', 'independent_claims':'01', 'description_pages':'21',
                    'grant_fee':'60000', 'registration_fee':'120000', 'publication_fee':'120000',
                    'annuity_fee':'50000', 'extra_independent_claim_fee':'0', 'first_year_use_fee':'300000',
                    'total_fee':'650000', 'deadline_months':'03', 'deadline_date':'22/11/2026'}
        for key, value in expected.items():
            with self.subTest(field=key):self.assertEqual(data[key],value)

    def test_utility_notice_uses_utility_solution_terminology(self):
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        with ZipFile(ROOT/'app/templates/invitation/utility_solution_notice.docx') as archive:
            root=etree.fromstring(archive.read('word/document.xml'))
        text=' '.join(''.join(p.xpath('.//w:t/text()',namespaces=ns))
                      for p in root.xpath('//w:p',namespaces=ns))
        # The approved 08586 layout uses a shared "Title:" label. The body
        # must still identify the application and subject as a utility solution.
        self.assertIn('Title:',text)
        self.assertIn('utility solution application:',text)
        self.assertIn('The applied utility solution meets',text)
        self.assertNotIn('The applied invention meets',text)

    def test_patent_cover_term_starts_on_grant_date(self):
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        with ZipFile(ROOT/'app/templates/Patent_Registration_EN_Template.docx') as archive:
            root=etree.fromstring(archive.read('word/document.xml'))
        cover=next(''.join(p.xpath('.//w:t/text()',namespaces=ns))
                   for p in root.xpath('//w:p',namespaces=ns)
                   if ''.join(p.xpath('.//w:t/text()',namespaces=ns)).startswith('Validity:'))
        self.assertIn('grant date',cover.lower())
        self.assertIn('20 years',cover.lower())
        self.assertIn('filing date',cover.lower())

    def test_contact_details_are_read_from_each_source(self):
        for case, email in (('2-2026-00536', 'account@havip.com.vn'),
                            ('1-2026-03056', 'info@havip.com.vn')):
            with self.subTest(case=case):
                data = core.parse_filing_pdf(PATHS[case])
                self.assertEqual(data.representative_phone, '84-24-5525035')
                self.assertEqual(data.representative_email, email)
                self.assertEqual(data.representative_code, '042')

    def test_other_or_missing_representative_is_not_replaced_with_havip(self):
        section = ('ĐẠI DIỆN CỦA NGƯỜI NỘP ĐƠN\n'
                   'Mã đại diện: 123\nTên đầy đủ: Công ty Ví dụ\n'
                   'Địa chỉ: 12 Đường Mới\nĐiện thoại: 12345 Email: abc@example.com\n')
        info = core._extract_representative(section)
        self.assertEqual(info['code'], '123')
        self.assertEqual(info['name'], 'Công ty Ví dụ')
        self.assertEqual(info['address'], '12 Đường Mới')
        self.assertEqual(info['phone'], '12345')
        self.assertEqual(info['email'], 'abc@example.com')
        self.assertEqual(core._extract_representative('no data')['phone'], '')

    def test_missing_contact_does_not_turn_footnotes_into_the_address(self):
        section=('ĐẠI DIỆN CỦA NGƯỜI NỘP ĐƠN\nTên đầy đủ: Công ty Ví dụ\n'
                 'Địa chỉ: 12 Đường Mới\n'
                 '1 Trong Tờ khai này, người nộp đơn đánh dấu vào ô phù hợp.\n'
                 'CHỦ ĐƠN/ĐẠI DIỆN CỦA CHỦ ĐƠN KÝ TÊN')
        info=core._extract_representative(section)
        self.assertEqual(info['address'],'12 Đường Mới')
        self.assertEqual(info['phone'],'')
        self.assertEqual(info['email'],'')

    def test_output_contains_source_contacts(self):
        data = core.parse_filing_pdf(PATHS['2-2026-00536'])
        data.title_en = 'TEST TITLE'
        with tempfile.TemporaryDirectory() as directory:
            doc = core.generate_english_application(data, directory)
            with ZipFile(doc) as archive:
                xml = archive.read('word/document.xml').decode('utf-8')
        self.assertIn('84-24-5525035', xml)
        self.assertIn('account@havip.com.vn', xml)
        self.assertNotIn('(84-24) 35525 035', xml)

    def test_title_alone_never_invents_amendment(self):
        with patch.object(core, '_title_and_ipc', return_value=('SƠN GIÀU KẼM GỐC NƯỚC LOẠI MỘT THÀNH PHẦN', '')):
            data = core.parse_filing_pdf(PATHS['2-2026-00536'])
        self.assertEqual(data.amendment_text_en, '')
        self.assertNotIn('7810482', core._token_values(data)['AMENDMENT_TEXT_EN'])

    def test_filing_template_leaves_room_for_the_source_footnote(self):
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        with ZipFile(ROOT/'app/templates/EN_Application_Filing_Template.docx') as archive:
            xml=etree.fromstring(archive.read('word/document.xml'))
        table=xml.find('w:body/w:tbl',ns)
        paras=[p for p in table.xpath('.//w:p',namespaces=ns)
               if '{{APPLICANT_ADDRESS}}' in ''.join(p.xpath('.//w:t/text()',namespaces=ns))]
        self.assertEqual(len(paras),1)
        spacing=paras[0].find('w:pPr/w:spacing',ns)
        self.assertLessEqual(int(spacing.get('{'+ns['w']+'}before','0')),60)
        self.assertLessEqual(int(spacing.get('{'+ns['w']+'}after','0')),60)

    def test_many_inventors_continuation_can_break_across_pages(self):
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        data=core.parse_filing_pdf(PATHS['1-2026-04999']);data.title_en='TEST TITLE'
        with tempfile.TemporaryDirectory() as directory:
            doc=core.generate_english_application(data,directory)
            with ZipFile(doc) as archive:xml=etree.fromstring(archive.read('word/document.xml'))
        rows=xml.xpath('//w:tr[contains(string(.), "OTHER INVENTOR(S)")]',namespaces=ns)
        self.assertEqual(len(rows),1)
        table=rows[0].getparent()
        self.assertFalse(table.xpath('.//w:pPr/w:keepNext',namespaces=ns))


if __name__ == '__main__':
    unittest.main(verbosity=2)
