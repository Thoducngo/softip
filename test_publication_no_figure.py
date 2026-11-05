"""A chemistry publication without a drawing must export without template artwork."""
from pathlib import Path
from zipfile import ZipFile
import base64,io,sys,tempfile,unittest
from unittest.mock import patch
from lxml import etree as E
from PIL import Image
from reportlab.pdfgen import canvas

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'app'))
import publication_core as core

NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}

class PublicationWithoutFigureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='softip-text-publication-')
        self.root=Path(self.temp.name)
        self.pdf=self.root/'source.pdf'
        pdf=canvas.Canvas(str(self.pdf),pagesize=(595,842))
        pdf.line(55,790,540,790)
        pdf.drawString(60,760,'Publication 1-2026-05840')
        pdf.drawString(60,730,'(57) A zinc-rich paint composition. No figure is published.')
        pdf.drawString(295,25,'97')
        pdf.save()
        self.data=core.PublicationData(
            publication_type='patent',application_no='1-2026-05840',
            publication_no='129471 A',publication_date='01 October 2026',
            filing_date='26 December 2024',title_en='SINGLE-COMPONENT WATER-BASED ZINC-RICH PAINT',
            patent_applicant_1_name='ROVAL CORPORATION',patent_applicant_1_country='JP',
            abstract_en='A zinc-rich paint composition.',report_date='05/11/2026',
            source_pdf=str(self.pdf))

    def tearDown(self):
        self.temp.cleanup()

    def test_text_only_patent_and_utility_export_without_template_image(self):
        for kind in ('patent','utility_solution'):
            with self.subTest(kind=kind):
                self.data.publication_type=kind
                self.data.application_no=('1' if kind=='patent' else '2')+'-2026-05840'
                files=core.generate_documents(self.data,self.root/kind)
                self.assertEqual(len(files),2)
                with ZipFile(files[0]) as package:
                    doc=E.fromstring(package.read('word/document.xml'))
                    self.assertFalse(doc.xpath('//a:blip',namespaces=NS))
                    self.assertNotIn('word/media/image1.png',package.namelist())
                    rels=E.fromstring(package.read('word/_rels/document.xml.rels'))
                    self.assertFalse([r for r in rels if r.get('Target')=='media/image1.png'])
                    text=''.join(doc.xpath('//w:t/text()',namespaces=NS))
                    self.assertIn(self.data.abstract_en,text)
                    self.assertIn(self.data.application_no,text)
                    applicant_row=doc.xpath('//w:tr[.//w:t[text()="(71)"]]',namespaces=NS)[0]
                    applicant_cell=applicant_row.findall('w:tc',NS)[-1]
                    self.assertTrue(all(''.join(p.xpath('.//w:t/text()',namespaces=NS)).strip()
                                        for p in applicant_cell.findall('w:p',NS)))
                    footer=E.fromstring(package.read('word/footer1.xml'))
                    self.assertIn('97',''.join(footer.xpath('//w:t/text()',namespaces=NS)))

    def test_explicit_attachment_still_exports_an_image_for_a_text_only_pdf(self):
        buffer=io.BytesIO()
        Image.new('RGB',(80,80),'blue').save(buffer,format='PNG')
        self.data.figure_image_data_url='data:image/png;base64,'+base64.b64encode(buffer.getvalue()).decode()
        files=core.generate_documents(self.data,self.root/'attached')
        with ZipFile(files[0]) as package:
            doc=E.fromstring(package.read('word/document.xml'))
            self.assertTrue(doc.xpath('//a:blip',namespaces=NS))
            self.assertTrue(package.read('word/media/image1.png').startswith(b'\x89PNG'))

    def test_second_applicant_content_is_preserved_when_empty_lines_are_removed(self):
        self.data.patent_applicant_2_name='SECOND APPLICANT LTD.'
        self.data.patent_applicant_2_country='JP'
        self.data.patent_applicant_2_address_line1='Second applicant address'
        files=core.generate_documents(self.data,self.root/'two-applicants')
        with ZipFile(files[0]) as package:
            doc=E.fromstring(package.read('word/document.xml'))
            row=doc.xpath('//w:tr[.//w:t[text()="(71)"]]',namespaces=NS)[0]
            text=' '.join(row.xpath('.//w:t/text()',namespaces=NS))
            for value in ('ROVAL CORPORATION','SECOND APPLICANT LTD.','Second applicant address'):
                self.assertIn(value,text)

    def test_graphics_that_cannot_be_extracted_are_not_silently_dropped(self):
        pdf=canvas.Canvas(str(self.pdf),pagesize=(595,842))
        pdf.drawString(60,760,'A publication with a vector drawing')
        pdf.rect(100,300,150,150)
        pdf.save()
        with self.assertRaises(core.PublicationError):
            core.generate_documents(self.data,self.root/'vector')

    def test_figure_read_error_is_not_treated_as_absent_figure(self):
        with patch.object(core,'extract_patent_figure',side_effect=core.PublicationError('Cannot decode drawing')):
            with self.assertRaisesRegex(core.PublicationError,'Cannot decode'):
                core.generate_documents(self.data,self.root/'failure')

    def test_drawing_on_later_page_is_not_mistaken_for_text_only_pdf(self):
        pdf=canvas.Canvas(str(self.pdf),pagesize=(595,842))
        pdf.drawString(60,760,'First page contains only abstract text')
        pdf.showPage()
        pdf.rect(100,300,150,150)
        pdf.save()
        with self.assertRaises(core.PublicationError):
            core.generate_documents(self.data,self.root/'later-figure')

if __name__=='__main__':
    unittest.main(verbosity=2)
