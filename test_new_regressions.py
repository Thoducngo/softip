"""Regression cases verified independently against the nine source PDFs."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'app'))
import filing_core as core
from pdf_reader import PdfPage,read_pdf_pages

EXPECTED={
 '2-2026-00536':('Utility Solution','11 June 2026','CHẾ PHẨM BỔ SUNG HỖ TRỢ SỨC KHOẺ HỆ THẦN KINH','BREGO LIFE SCIENCES SDN BHD',['WONG KIM CHEW'],'UI2025003559','13 June 2025','7','1','1.083.000'),
 '2-2026-00528':('Utility Solution','10 June 2026','CHẾ PHẨM BỔ SUNG HỖ TRỢ SỨC KHOẺ KHỚP','BREGO LIFE SCIENCES SDN BHD',['WONG KIM CHEW'],'UI2025003432','10 June 2025','8','1','1.691.000'),
 '2-2026-01102':('Utility Solution','13 October 2026','GIÀY DÉP','ONE STOP SHOES & UNIFORMS (M) SDN. BHD.',['CHEE AH MEE'],'UI2025006350','13 October 2025','11','2','1.115.000'),
 '1-2026-03056':('Patent','15 April 2026','THIẾT BỊ BẢO VỆ GIÀY DÉP','One Stop Shoes & Uniforms (M) Sdn. Bhd.',['Chee Ah Mee'],'PI2025002290','15 April 2025','20','2','1.187.000'),
 '1-2026-03653':('Patent','04 May 2026','ĐẾ GIÀY HOẶC ĐẾ TRONG GIÀY CÓ KẾT CẤU MASSAGE VÀ SẢN PHẨM GIÀY DÉP ĐƯỢC GẮN ĐẾ GIÀY HOẶC ĐẾ TRONG GIÀY NÀY','ONE STOP SHOES & UNIFORMS (M) SDN. BHD.',['CHEE AH MEE'],'PI2025002817','07 May 2025','15','2','1.327.000'),
 '1-2026-03960':('Patent','14 May 2026','PHƯƠNG PHÁP ĐƯỢC CẢI TIẾN THỰC HIỆN TRÊN MÁY TÍNH DÙNG ĐỂ TRUYỀN TẢI DỮ LIỆU ĐIỆN TỬ AN TOÀN VÀ THIẾT BỊ MÁY TÍNH THỰC HIỆN PHƯƠNG PHÁP NÀY','BURBANK SOFTWARE LTD',['PIKE, Justin','WATTS, Dave'],'2316490.8','27 October 2023','45','2','1.987.000'),
 '1-2026-04911':('Patent','15 June 2026','QUY TRÌNH DỆT BẰNG CỤM ĐẦU MÁY ĐÔI CỦA MÁY DỆT GĂNG TAY','ZHEJIANG RUIFENG INTELLIGENT TECHNOLOGY CO., LTD.',['LAN, Shanbing','WU, Huasheng','LAN, Yongqiang'],'202311509296.5','14 November 2023','23','2','2.975.000'),
 '1-2026-04999':('Patent','17 June 2026','TRỤC CHÍNH CHO TUABIN GIÓ VÀ TUABIN GIÓ','DONGFANG ELECTRIC WIND POWER CO., LTD.',['XIONG, Kang','WANG, Qijun','ZENG, Zhi','ZENG, Yu','ZHEN, Hongliang','DONG, Yuanyuan','WANG, Hongxian','ZHAO, Da','JIA, Zhaodi','JIANG, Shiping'],'202411705859.2','26 November 2024','18','2','1.251.000'),
 '1-2026-05509':('Patent','30 June 2026','CỤM KẾT CẤU ĐỒ NỘI THẤT','LEYO HOLDINGS SDN BHD',['NG, Teck Lai'],'PI2023007659','15 December 2023','26','2','1.135.000'),
}

def validate_record(case,data):
    expected=EXPECTED[case]
    keys=['application_type','filing_date','title_vn','applicant_name','inventors','priority_no','priority_date','specification_pages','abstract_pages','total_fee']
    errors=[]
    for key,want in zip(keys,expected):
        got=[i['name'] for i in data['inventors']] if key=='inventors' else data[key]
        if got!=want:errors.append(f'{key}: {got!r} != {want!r}')
    if data['application_no']!=case:errors.append('application_no mismatch')
    return errors

class NewFilingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths={e['case']:Path(e['local']) for e in json.loads((Path('C:\\Users\\ADMIN\\Documents\\ChatGPT\\04 – IT & Company Systems\\work\\softip_filing_exe_20261023\\inputs.json')).read_text(encoding='utf-8'))}
        cls.data={case:core.parse_filing_pdf(path) for case,path in cls.paths.items()}

    def test_nine_real_inputs(self):
        for case,d in self.data.items():
            with self.subTest(case=case):self.assertEqual(validate_record(case,d.to_dict()),[])

    def test_native_table_title_does_not_contain_ipc_edition(self):
        d=self.data['1-2026-03960']
        self.assertNotIn('2012.01',d.title_vn)
        self.assertEqual(d.ipc,'G06Q 20/32; G06Q 20/34; G07F 7/08; G06Q 20/12; G06Q 20/40')

    def test_ocr_positions_without_tables(self):
        for case in ('1-2026-03960','1-2026-05509'):
            page=read_pdf_pages(self.paths[case],'filing',include_tables=True)[0][0]
            page.tables=[];page.method='ocr'
            title,ipc=core._title_and_ipc(page.text,page)
            self.assertEqual(title,EXPECTED[case][2])
            self.assertEqual(ipc,self.data[case].ipc)

    def test_wrapped_ipc_restores_known_title_suggestion(self):
        d=self.data['1-2026-05509']
        self.assertEqual(d.title_en,'A FURNITURE ASSEMBLY')
        self.assertEqual(d.ipc,'A47B 47/04; A47B 88/90; A47B 88/95; F16B 5/00; F16B 12/24')

    def test_inventors_continue_after_signing_footer(self):
        d=self.data['1-2026-04999']
        self.assertEqual(len(d.inventors),10)
        self.assertEqual([i['name'] for i in d.inventors[-2:]],['JIA, Zhaodi','JIANG, Shiping'])
        self.assertEqual(len({i['address'] for i in d.inventors}),1)

    def test_empty_additional_documents_stay_empty(self):
        for case in ('2-2026-00528','2-2026-00536'):
            for i in range(1,5):
                self.assertEqual(getattr(self.data[case],f'other_doc_{i}_name'),'')

    def test_figure_without_page_count_is_not_lost(self):
        d=self.data['1-2026-04999']
        self.assertEqual(d.other_doc_3_name,'Fig. 2')
        self.assertEqual(d.other_doc_3_pages,'')
        self.assertNotEqual(d.other_doc_3_name,d.other_doc_1_name)

    def test_two_priorities_and_poa_reference(self):
        d=self.data['2-2026-00528']
        self.assertEqual((d.priority_2_no,d.priority_2_date,d.priority_2_country),('UI2026003013','18 May 2026','MY'))
        d=self.data['2-2026-01102']
        self.assertTrue(d.poa_original_filed_before)
        self.assertFalse(d.poa_original_will_follow)
        self.assertEqual(d.poa_original_application_no,'1-2026-03056')

    def test_report_two_pass_template_protection(self):
        self.assertIn('foreach ($field in $protected)',core.POWERSHELL_REPORT_SCRIPT)
        self.assertIn('if ($matches -gt 1000)',core.POWERSHELL_REPORT_SCRIPT)

if __name__=='__main__':unittest.main(verbosity=2)
