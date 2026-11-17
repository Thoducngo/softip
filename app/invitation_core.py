"""Grant-fee invitations: PDF facts and the user's retained Word templates."""
from __future__ import annotations
from copy import deepcopy
from output_paths import check_output_paths, new_export_folder
from pathlib import Path
from datetime import date,datetime
import calendar,hashlib,json,re,shutil,sys,uuid,zipfile
from lxml import etree as E
from pdf_reader import read_pdf_pages,fold_text
from design_filing_core import compact,numeric,long_date,p_text,set_text,replace_tokens,_write_docx,W,NS

RESOURCE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
TEMPLATES=RESOURCE/'templates/invitation'
class InvitationError(ValueError):pass

DESIGN_FEE_KEYS=('grant_fee','registration_fee','publication_fee','extra_images_fee','extra_embodiment_fee')
PATENT_FEE_KEYS=('grant_fee','registration_fee','publication_fee','annuity_fee','extra_independent_claim_fee','first_year_use_fee')
FEE_KEYS=DESIGN_FEE_KEYS # Compatibility for the design regression suite.
def fee_keys(data):return DESIGN_FEE_KEYS if data.get('application_kind')=='industrial_design' else PATENT_FEE_KEYS
def fee_amount(data,key):return data.get(key,'0' if key=='extra_embodiment_fee' else '')

EXTRA_EMBODIMENT_FEE_LABEL = (
    r'Le\s+phi\s+cap\s+van\s+bang\s+bao\s+ho\s+cho\s+'
    r'(?:phuong\s+an(?:\s*/\s*san\s+pham)?|san\s+pham)\s+thu\s+(?:hai|2)\s+tro\s+di'
)
TITLE_GLOSSARY={'TA LOT':'DIAPER','DE GIAY':'SHOE SOLE','KINH CHE MU BAO HIEM':'HELMET VISOR','CAN GAT CHOT HAM KINH MU BAO HIEM':'HELMET RATCHET LEVER'}
TITLE_GLOSSARY.update({
 'CONG XA KHONG KHI CUA MAY DIEU HOA KHONG KHI VA MAY DIEU HOA KHONG KHI CO CONG XA KHONG KHI NAY':'AN AIR OUTLET OF AN AIR CONDITIONER AND AN AIR CONDITIONER COMPRISING SUCH AIR OUTLET',
 'CONG XA KHI CUA MAY DIEU HOA KHONG KHI':'AN AIR DISCHARGE PORT OF AN AIR CONDITIONING UNIT',
})

def add_months(value,months):
    d=datetime.strptime(numeric(value),'%d/%m/%Y').date()
    index=d.year*12+d.month-1+int(months);year,month=divmod(index,12);month+=1
    return date(year,month,min(d.day,calendar.monthrange(year,month)[1])).strftime('%d/%m/%Y')

def span(text,pattern,default=''):
    match=re.search(pattern,fold_text(text),re.I|re.S)
    return compact(text[match.start(1):match.end(1)]) if match else default

def source_date(value):
    value=compact(value)
    if re.fullmatch(r'\d{1,2}[/.-]\d{1,2}[/.-]\d{4}',value):return numeric(value)
    months={name.lower():i for i,name in enumerate(calendar.month_name) if name}
    m=re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})',value)
    if m:return date(int(m[3]),months[m[1].lower()],int(m[2])).strftime('%d/%m/%Y')
    m=re.fullmatch(r'(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})',value)
    if m:return date(int(m[3]),months[m[2].lower()],int(m[1])).strftime('%d/%m/%Y')
    raise InvitationError('Không đọc được ngày: '+value)

def signatory(text):
    # span() compacts lines; keep source boundaries when selecting the name.
    m=re.search(r'(?:PHO CUC TRUONG|Deputy Director)\s*(.*?)(?=\n\s*\(\*|\n\s*(?:Tham dinh vien|Examiner)|$)',fold_text(text),re.I|re.S)
    if not m:return ''
    original=text[m.start(1):m.end(1)]
    candidates=[compact(line) for line in original.splitlines() if compact(line) and not re.match(r'[-(]|Nhu tren|Luu:|As above|As abve|Archives',fold_text(compact(line)),re.I)]
    return candidates[-1] if candidates else ''

def invitation_application(text):
    """Identify a fee invitation from its body, without trusting the filename."""
    folded=fold_text(text)
    if not re.search(r'dap ung cac (?:dieu kien|tieu chuan) bao ho|meets? the requirements? of protection',folded,re.I):return ''
    if not re.search(r'nguoi nop don can nop|cac khoan phi|following official fees',folded,re.I):return ''
    return span(text,r'(?:So don|Filing number|Application No\.?)\s*:\s*([123]\s*-\s*\d{4}\s*-\s*\d{5,6})').replace(' ','')

def parse_pdf(path):
    path=Path(path).resolve();pages,warnings=read_pdf_pages(path,'invitation',max_pages=30,include_tables=True)
    text='\n'.join(p.text for p in pages);folded=fold_text(text)
    english=bool(re.search(r'meets? the requirements? of protection',folded,re.I)) and not re.search(r'Nguoi nop don',folded,re.I)
    if not re.search(r'dap ung cac (?:dieu kien|tieu chuan) bao ho|meets? the requirements? of protection',folded,re.I) or not re.search(r'nguoi nop don can nop|cac khoan phi|following official fees',folded,re.I):
        raise InvitationError('PDF chưa được nhận dạng là thông báo chấp nhận bảo hộ và mời nộp phí cấp bằng.')
    application=invitation_application(text)
    kind={'1':'patent','2':'utility_solution','3':'industrial_design'}.get(application[:1])
    if not kind:raise InvitationError('Chưa đọc được loại đơn và số đơn từ PDF.')
    notice=span(text,r'(?:So|No\.?)\s*:\s*(\d+\s*/\s*SHTT\s*-\s*(?:KDCN|SC))').replace(' ','')
    if notice and (re.search(r'(?:KDCN|SC)\s*\.\s*IP\b',folded[:600],re.I) or re.search(r'^[ \t]*IP[ \t]*$',folded[:600],re.M)):notice+='.IP'
    if notice and not notice.endswith('.IP') and pages[0].method.startswith('ocr'):
        warnings.append('Anh kiểm tra ký hiệu cuối số thông báo trên PDF gốc. OCR có thể chưa đọc được phần chữ in nhỏ.')
    stamp=re.search(r'ngay\s+(\d{1,2})\s+thang\s+(\d{1,2})\s+nam\s+(\d{4})',folded,re.I)
    notification_date=numeric('/'.join(stamp.groups())) if stamp else ''
    if english:notification_date=source_date(span(text,r'Hanoi,\s*([^\n]+)'))
    title=span(text,r'(?:Ten kieu dang cong nghiep|Ten sang che|Ten giai phap huu ich|Invention title|Design title)\s*:\s*(.*?)(?=\n\s*Ngay uu tien|\n\s*Cuc So huu tri tue|\n\s*The Intellectual Property)')
    signoff_page=next((i+1 for i,p in enumerate(pages) if re.search(r'(?m)^\s*(?:Noi nhan|Recipients?)\s*:',fold_text(p.text),re.I)),0)
    data={'application_no':application,'application_kind':kind,'notification_no':notice,'notification_date':notification_date,
      'filing_date':span(text,r'Ngay nop don\s*:\s*(\d{1,2}/\d{1,2}/\d{4})'),
      'applicant_name':span(text,r'(?:Nguoi nop don|Applicant)\s*(?:\([^)]*\))?\s*:\s*(.*?)(?=\n\s*(?:Dia chi|Address)\s*:)'),
      'applicant_address':span(text,r'\n(?:Dia chi|Address)\s*:\s*(.*?)(?=\n(?:Dai dien cua nguoi nop don|Invention title|Design title))'),
      'representative_en':span(text,r'(?:Dai dien cua nguoi nop don|Representative)\s*:\s*(.*?)(?=\n\s*(?:Ten sang che|Ten giai phap huu ich|Invention title|Title|Ten kieu dang cong nghiep|Design title)\s*:)'),
      'title_vn':title if not english else '', 'title_en':title if english else TITLE_GLOSSARY.get(fold_text(title).upper(),''),
      'priority_date':span(text,r'Ngay uu tien\s*(?:\([^)]*\))?\s*:\s*(\d{1,2}/\d{1,2}/\d{4})'),
      'priority_no':span(text,r'So don uu tien\s*:\s*(\S+)'), 'priority_country':span(text,r'Nuoc uu tien\s*:\s*(\S+)'),
      'embodiments':span(text,r'So phuong an/san pham\s*:\s*(\d+)'),'photos_count':span(text,r'So anh chup,\s*ban ve\s*:\s*(\d+)'),
      'deadline_months':span(text,r'(?:Trong thoi han|within)\s*(\d+)\s*(?:thang|months)'),'deadline_date':'',
      'total_fee':span(text,r'(?:Tong so|Total fee)\s*:\s*([\d. ,]+)\s*(?:dong|VND)').replace('.','').replace(',','').replace(' ',''),
      'signatory_vn':signatory(text) if not english else '', 'signatory_en':fold_text(signatory(text)), 'warnings':warnings,
      'source_language':'en' if english else 'vi','source_signoff_page':signoff_page,
      'report_date':date.today().strftime('%d/%m/%Y'),'yr_ref':'','or_ref':'','debit_note_no':'','recipient_profile':'custom',
      'recipient_name':'','salutation':'Dear Colleagues','source_name':path.name,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
      'evidence':{'pages':[{'number':i+1,'text':p.text} for i,p in enumerate(pages)]}}
    labels=[r'Le phi cap van bang bao ho',r'Phi dang ba',r'Phi cong bo(?! anh)',r'Phi cong bo anh chup/hinh ve thu hai tro di',EXTRA_EMBODIMENT_FEE_LABEL]
    if kind!='industrial_design':
        labels=[r'(?:Le phi cap van bang bao ho|Granting a patent)',r'(?:Phi dang ba|Registration of the granted patent)',r'(?:Phi cong bo|Publication of granted patent)',r'(?:Le phi duy tri hieu luc|Annuity payment)',r'(?:Le phi cap van bang bao ho cho diem doc lap thu hai tro di|Granting fee for the second and subsequent independent claims)',r'(?:Phi su dung van bang bao ho cho nam thu nhat|Using of granted patent for the 1st year)']
        data['claims_count']=span(text,r'(?:So diem yeu cau bao ho|Number of claim\(s\))\s*:\s*(\d+)')
        data['independent_claims']=span(text,r'(?:So diem doc lap|Number of independent claim\s*\(s\))\s*:\s*(\d+)')
        data['description_pages']=span(text,r'(?:So trang mo ta|Number of description page)\s*:\s*(\d+)')
        examiner=span(text,r'(?:Tham dinh vien thu ly|Examiner)\s*:\s*([^\n]+)')
        data['examiner_name_en']=fold_text(compact(examiner.split('(')[0]))
        division=span(examiner,r'\((?:Phong\s*:\s*)?([^)]*)\)')
        data['examiner_division_en']=division if english else {'PHONG XAY DUNG - GIAO THONG':'Division of Construction and Transport'}.get(fold_text(division).upper(),'')
        if not data['examiner_division_en'] and division:warnings.append('Cần nhập tên phòng của thẩm định viên bằng tiếng Anh.')
    for key,label in zip(fee_keys(data),labels):data[key]=span(text,label+r'\s*:\s*([\d. ,]+)\s*(?:dong|VND)').replace('.','').replace(',','').replace(' ','')
    if kind=='industrial_design' and not data['extra_embodiment_fee']:
        if re.search(EXTRA_EMBODIMENT_FEE_LABEL,folded,re.I):
            warnings.append('Chưa đọc được lệ phí cấp văn bằng cho phương án/sản phẩm thứ hai trở đi.')
        else:
            data['extra_embodiment_fee']='0'
    if kind!='industrial_design' and not data['extra_independent_claim_fee'] and not re.search(labels[4],folded,re.I):data['extra_independent_claim_fee']='0'
    address=span(text,r'Kinh gui\s*:\s*Cong ty[^\n]+\n(.*?)(?=Can cu ket qua)')
    data['agent_address_en']='Unit 10-12, Floor 10, Gold Tower, 275 Nguyen Trai, '+('Thanh Xuan Trung Ward, Thanh Xuan district, Hanoi' if 'Thanh Xuan Trung' in fold_text(address) else 'Khuong Dinh Ward, Hanoi' if 'Khuong Dinh' in fold_text(address) else '')
    if not english and not ('Thanh Xuan Trung' in fold_text(address) or 'Khuong Dinh' in fold_text(address)):
        data['agent_address_en']='';warnings.append('Cần nhập địa chỉ người nhận thông báo bằng tiếng Anh theo PDF.')
    if english:
        data['filing_date']=source_date(span(text,r'Official Filing Date\s*:\s*([^\n]+)'))
        data['agent_address_en']=span(text,r'\n(Unit 10-12,.*?)(?=\nBased on substantive)')
    if notification_date and data['deadline_months']:data['deadline_date']=add_months(notification_date,data['deadline_months'])
    for key,label in [('application_no','số đơn'),('notification_no','số thông báo'),('notification_date','ngày thông báo'),('filing_date','ngày nộp đơn'),('title_vn','tên kiểu dáng'),('deadline_date','hạn đóng phí')]:
        if not data[key] and not (english and key=='title_vn'):warnings.append('Chưa đọc được '+label+'.')
    if all(data[k].isdigit() for k in (*fee_keys(data),'total_fee')) and sum(int(data[k]) for k in fee_keys(data))!=int(data['total_fee']):warnings.append('Tổng phí không khớp các dòng phí trong PDF.')
    if not data['title_en']:warnings.append('Cần bổ sung tên tiếng Anh.')
    if english:warnings.append('PDF đầu vào bằng tiếng Anh; dữ liệu được lấy từ bản này.')
    return data

def validate(data):
    if not isinstance(data,dict):return ['Dữ liệu hồ sơ không hợp lệ.']
    errors=[]
    kind=data.get('application_kind');prefix={'patent':'1','utility_solution':'2','industrial_design':'3'}.get(kind)
    if not prefix:errors.append('Loại hồ sơ không hợp lệ.')
    required=[('embodiments','Số phương án'),('photos_count','Số ảnh')] if kind=='industrial_design' else [('claims_count','Số điểm yêu cầu bảo hộ'),('independent_claims','Số điểm độc lập'),('description_pages','Số trang mô tả')]
    for key,label in [('application_no','Số đơn'),('notification_no','Số thông báo'),('notification_date','Ngày thông báo'),('filing_date','Ngày nộp đơn'),('title_en','Tên tiếng Anh'),('applicant_name','Chủ đơn'),('applicant_address','Địa chỉ chủ đơn'),('deadline_months','Thời hạn nộp phí'),('deadline_date','Hạn đóng phí'),('agent_address_en','Địa chỉ nhận thông báo tiếng Anh'),('signatory_en','Người ký thông báo'),('recipient_name','Người nhận report'),('report_date','Ngày report')]+required:
        if not compact(data.get(key)):errors.append('Cần bổ sung '+label+'.')
    if data.get('application_no') and (not re.fullmatch(r'[123]-\d{4}-\d{5,6}',str(data['application_no'])) or not str(data['application_no']).startswith(str(prefix)+'-')):errors.append('Số đơn chưa khớp loại hồ sơ đã chọn.')
    for key in ('notification_date','filing_date','priority_date','deadline_date','report_date'):
        if data.get(key):
            try:numeric(data[key])
            except ValueError:errors.append('Ngày không hợp lệ tại '+key+'.')
    priority=[bool(data.get(k)) for k in ('priority_date','priority_no','priority_country')]
    if any(priority) and not all(priority):errors.append('Cần đủ số đơn, ngày và nước ưu tiên hoặc để trống cả ba.')
    for key in (*fee_keys(data),'total_fee'):
        amount=str(fee_amount(data,key))
        if not amount.isdigit() or len(amount)>14:errors.append('Số tiền không hợp lệ tại '+key+'.')
    if not any('Số tiền' in e for e in errors) and sum(int(fee_amount(data,k)) for k in fee_keys(data))!=int(data['total_fee']):errors.append('Tổng phí chưa khớp các dòng phí.')
    for key in tuple(k for k,_ in required)+('deadline_months',):
        if data.get(key) and (not str(data[key]).isdigit() or not 0<int(data[key])<=10000):errors.append('Số liệu không hợp lệ tại '+key+'.')
    if kind!='industrial_design':
        if str(data.get('claims_count','')).isdigit() and str(data.get('independent_claims','')).isdigit() and int(data['independent_claims'])>int(data['claims_count']):errors.append('Số điểm độc lập vượt quá tổng số điểm yêu cầu bảo hộ.')
        if data.get('examiner_name_en') and not data.get('examiner_division_en'):errors.append('Cần bổ sung tên phòng của thẩm định viên bằng tiếng Anh.')
    return errors

def generate_documents(data,source_pdf,output_dir):
    errors=validate(data)
    if errors:raise InvitationError('\n'.join(errors))
    source=Path(source_pdf).resolve()
    if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest()!=data.get('source_sha256'):raise InvitationError('PDF nguồn đã thay đổi. Anh chọn lại PDF.')
    values={k:compact(v) for k,v in data.items() if isinstance(v,(str,int,float))}
    values['report_applicant_name']=re.sub(r'\s*\([A-Z]{2}\)\s*$','',compact(data['applicant_name']))
    is_design=data['application_kind']=='industrial_design'
    for key in ('notification_date','filing_date','deadline_date','report_date'):values[key+'_long']=long_date(data[key],not is_design)
    for key in ('notification_date','filing_date'):values[key+'_notice']=long_date(data[key])
    for key in (*fee_keys(data),'total_fee'):values[key+'_formatted']=f"{int(fee_amount(data,key)):,} VND"
    for key in ('deadline_months','embodiments'):values[key+'_padded']=str(data[key]).zfill(2)
    for key,label in [('telephone','Tel'),('facsimile','Fax'),('email','Email')]:
        content=compact(data.get('recipient_'+key));caption=compact(data.get('recipient_'+key+'_label')) or label
        values['recipient_'+key+'_line']=caption+': '+content if content else ''
    values['recipient_attention_line']='Attention: '+compact(data.get('recipient_attention')) if data.get('recipient_attention') else ''
    values['debit_paragraph']='Our Debit Note No. '+compact(data['debit_note_no'])+', which enumerates both the official fees and our service charge for obtaining the Patent, is attached as well.' if data.get('debit_note_no') else ''
    values['debit_enclosure']='- Debit Note No. '+compact(data['debit_note_no'])+'.' if data.get('debit_note_no') else ''
    if not is_design:
        values['debit_paragraph']='We also attached herewith our Debit Note No. '+compact(data['debit_note_no'])+' for the service that has been rendered to you.' if data.get('debit_note_no') else ''
        values['debit_enclosure']='Debit Note No. '+compact(data['debit_note_no'])+'.' if data.get('debit_note_no') else ''
    destination=Path(output_dir).expanduser().resolve()
    job=new_export_folder(destination,data['application_no']+'_'+datetime.now().strftime('%Y%m%d_%H%M%S'),[data['application_no']+' [EN] Notification of paying granting fee.docx',data['application_no']+' Report on paying fee.docx'])
    try:
        outputs=[]
        notice_template=('design_notice_priority.docx' if data.get('priority_date') else 'design_notice.docx') if is_design else data['application_kind']+'_notice.docx'
        report_template='design_report.docx' if is_design else data['application_kind']+'_report.docx'
        for template,name in [(notice_template,' [EN] Notification of paying granting fee.docx'),(report_template,' Report on paying fee.docx')]:
            with zipfile.ZipFile(TEMPLATES/template) as z:doc=E.fromstring(z.read('word/document.xml'))
            if template==notice_template and data.get('source_signoff_page')==2:
                marker=next((p for p in doc.iter('{'+W+'}p') if re.match(r'\s*(?:Receipients?|Recipients?)\s*:',p_text(p),re.I)),None)
                if marker is None:raise InvitationError('Không tìm thấy vị trí phần ký trong mẫu thông báo.')
                # A recipient label can live in a floating text box; the page
                # break must be on its anchoring paragraph in the main body.
                anchor=next((p for p in marker.iterancestors('{'+W+'}p')
                             if p.getparent() is not None and p.getparent().tag=='{'+W+'}body'),None)
                if anchor is not None:marker=anchor
                props=marker.find('{'+W+'}pPr')
                if props is None:props=E.Element('{'+W+'}pPr');marker.insert(0,props)
                if props.find('{'+W+'}pageBreakBefore') is None:E.SubElement(props,'{'+W+'}pageBreakBefore')
            if is_design and template==notice_template and int(fee_amount(data,'extra_embodiment_fee')):
                row=next(r for r in doc.iter('{'+W+'}tr') if '{{extra_images_fee_formatted}}' in ''.join(p_text(p) for p in r.iter('{'+W+'}p')))
                extra_row=deepcopy(row)
                paragraphs=extra_row.xpath('./w:tc/w:p',namespaces=NS)
                for paragraph in paragraphs:
                    for attribute in tuple(paragraph.attrib):
                        if E.QName(attribute).localname in ('paraId','textId'):
                            del paragraph.attrib[attribute]
                set_text(paragraphs[0],'- Grant fee for the second and subsequent embodiments/products')
                replace_tokens(extra_row,{'extra_images_fee_formatted':values['extra_embodiment_fee_formatted']})
                row.addnext(extra_row)
            if not is_design and template==notice_template and not int(data['extra_independent_claim_fee']):
                row=next((r for r in doc.iter('{'+W+'}tr') if '{{extra_independent_claim_fee_formatted}}' in ''.join(p_text(p) for p in r.iter('{'+W+'}p'))),None)
                if row is not None:row.getparent().remove(row)
            if not is_design and template==notice_template and data.get('source_signoff_page')!=2:
                body=doc.find('{'+W+'}body')
                fee_table=next(table for table in body.iter('{'+W+'}tbl') if '{{total_fee_formatted}}' in ''.join(p_text(p) for p in table.iter('{'+W+'}p')))
                for spacing in fee_table.xpath('.//w:pPr/w:spacing',namespaces=NS):
                    spacing.set('{'+W+'}before','60')
                signature=False
                for paragraph in list(body):
                    if paragraph.tag!='{'+W+'}p':continue
                    if paragraph.xpath('.//w:txbxContent',namespaces=NS) or 'P.P THE DIRECTOR' in p_text(paragraph):signature=True
                    if not signature:continue
                    if not p_text(paragraph).strip() and not paragraph.xpath('.//w:pict|.//w:drawing',namespaces=NS):
                        body.remove(paragraph)
                        continue
                    # Keep the remaining sign-off together after removing
                    # the blank paragraphs from the legacy DOC template.
                    if '{{signatory_en}}' not in p_text(paragraph):
                        props=paragraph.find('{'+W+'}pPr')
                        if props is None:props=E.Element('{'+W+'}pPr');paragraph.insert(0,props)
                        if props.find('{'+W+'}keepNext') is None:E.SubElement(props,'{'+W+'}keepNext')
            optional=['recipient_address_line1','recipient_address_line2','recipient_address_line3','recipient_telephone_line','recipient_facsimile_line','recipient_email_line','recipient_attention_line','debit_paragraph','debit_enclosure']
            for p in list(doc.iter('{'+W+'}p')):
                if any(p_text(p).strip()=='{{'+k+'}}' and not values.get(k) for k in optional):p.getparent().remove(p)
            replace_tokens(doc,values)
            replacements={}
            with zipfile.ZipFile(TEMPLATES/template) as archive:
                for part in archive.namelist():
                    if part!='word/document.xml' and part.startswith('word/') and part.endswith('.xml') and b'{{' in archive.read(part):
                        element=E.fromstring(archive.read(part))
                        replace_tokens(element,values)
                        replacements[part]=E.tostring(element,xml_declaration=True,encoding='UTF-8',standalone=True)
            if template==notice_template:
                from invitation_qr import source_notice_qr_png,insert_notice_qr
                qr=source_notice_qr_png(source)
                replacements.update(insert_notice_qr(doc,TEMPLATES/template,qr,is_design))
            file=job/(data['application_no']+name);_write_docx(TEMPLATES/template,file,doc,replacements);outputs.append(file)
        return outputs
    except Exception:
        if job.parent==destination:shutil.rmtree(job)
        raise
