"""Industrial-design filing: source-led extraction and template-preserving Word output."""
from __future__ import annotations
from output_paths import check_output_paths, new_export_folder
from copy import deepcopy
from datetime import date,datetime
from pathlib import Path
import hashlib,io,json,re,sys,zipfile,uuid,shutil
from lxml import etree as E
from PIL import Image
from pdf_reader import read_pdf_pages as read_pdf,fold_text,clean_text
from filing_core import _filing_receipt_date,extract_barcode_png,_representative_english
from filing_identity import current_application_number, application_kind

RESOURCE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
TEMPLATES=RESOURCE/'templates/design_filing'
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS={'w':W};XMLSPACE='{http://www.w3.org/XML/1998/namespace}space'
APP_RE=r'3\s*-\s*\d{4}\s*-\s*\d{5,6}'
DATE_RE=r'\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{4}'

class DesignFilingError(ValueError):pass

class OtherFilingRequired(DesignFilingError):
    """A positively identified patent/utility form belongs to another Filing tab."""
    def __init__(self, kind):
        self.kind = kind
        label = 'giải pháp hữu ích' if kind == 'utility_solution' else 'sáng chế'
        super().__init__('Đã nhận diện tờ khai ' + label + '. Đang chuyển sang đúng loại hồ sơ…')

def compact(value):return re.sub(r'\s+',' ',str(value or '')).strip()
def first(pattern,text,default='',flags=re.I|re.M):
    match=re.search(pattern,fold_text(text),flags)
    return compact(text[match.start(1):match.end(1)]) if match else default
def between(text,start,end):
    folded=fold_text(text);a=re.search(start,folded,re.I|re.M)
    if not a:return ''
    b=re.search(end,folded[a.end():],re.I|re.M)
    return text[a.end():a.end()+b.start() if b else len(text)].strip()
def numeric(value):
    try:
        text=str(value or '').strip()
        parsed=date.fromisoformat(text) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',text) else datetime.strptime(re.sub(r'[.-]','/',text),'%d/%m/%Y').date()
        return parsed.strftime('%d/%m/%Y')
    except ValueError as exc:raise DesignFilingError('Ngày không hợp lệ: '+str(value)) from exc
def long_date(value,classic=False):
    d=datetime.strptime(numeric(value),'%d/%m/%Y')
    return d.strftime('%B %d, %Y').replace(' 0',' ') if classic else d.strftime('%d %B %Y').lstrip('0')
def selected(text,label):
    # A lone X may belong to the receiving officer's right-hand column.
    # Never carry it across a newline to the next applicant document label.
    return bool(re.search(r'^[ \t]*[Xx×☒][ \t]*'+label,fold_text(text),re.I|re.M))
def nationality(value):
    values={'JAPAN':'Japanese','INDONESIA':'Indonesian','MALAYSIA':'Malaysian','VIET NAM':'Vietnamese','VIETNAM':'Vietnamese','CHINA':'Chinese','KOREA':'Korean','REPUBLIC OF KOREA':'Korean','UNITED STATES':'American','TAIWAN':'Taiwanese','SINGAPORE':'Singaporean'}
    return values.get(fold_text(value).upper(),value)

TITLE_GLOSSARY={
    'DUNG CU VIET':'WRITING INSTRUMENT',
    'MU BAO HIEM':'HELMET',
    'KHOA KINH MU BAO HIEM':'HELMET VISOR LOCK ASSEMBLED',
}
FIELD_GLOSSARY={
    'LA DO DUNG VAN PHONG, DUNG DE VIET':'Stationery, used for writing',
    'DUNG DE BAO VE VUNG DAU NGUOI SU DUNG':'Used to protect the user’s head',
    'DUNG DE CO DINH KINH CHAN GIO TREN MU BAO HIEM':'Used to secure the visor of a helmet.',
}

def people(block,authors=False):
    result=[];folded=fold_text(block)
    matches=list(re.finditer(r'Ten day du\s*:',folded,re.I))
    for i,match in enumerate(matches):
        item=block[match.end():matches[i+1].start() if i+1<len(matches) else len(block)]
        name=compact(re.split(r'Quoc tich\s*:|Dia chi\s*:|\n',fold_text(item),maxsplit=1,flags=re.I)[0])
        # Keep accents/case from the corresponding source span.
        stop=re.search(r'Quoc tich\s*:|Dia chi\s*:|\n',fold_text(item),re.I)
        name=compact(item[:stop.start() if stop else len(item)])
        address=compact(between(item,r'Dia chi\s*:',r'So can cuoc|So chung minh|Dien thoai\s*:|\n\s*(?:[Xx]\s*)?Ngoai tac gia'))
        if not name:continue
        record={'name':name,'address':address}
        if authors:record['nationality']=nationality(first(r'Quoc tich\s*:\s*([^\n]+)',item))
        record['phone']=first(r'Dien thoai\s*:\s*([^\n]*?)(?=Email\s*:|$)',item)
        record['email']=first(r'Email[ \t]*:[ \t]*([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})',item)
        record['identifier']=''
        if record not in result:result.append(record)
    return result

def parse_pdf(path):
    path=Path(path).resolve()
    pages,warnings=read_pdf(path,kind='design_filing',max_pages=30,include_tables=True)
    p1=pages[0].text;all_text='\n\n'.join(p.text for p in pages)
    number=current_application_number(p1);kind=application_kind(number)
    if kind in ('patent','utility_solution'):
        raise OtherFilingRequired(kind)
    if not kind and not re.search(r'DANG KY KIEU DANG CONG NGHIEP|TEN KIEU DANG CONG NGHIEP',fold_text(p1),re.I):
        raise DesignFilingError('PDF chưa được nhận dạng là tờ khai đăng ký kiểu dáng công nghiệp.')
    applications=re.findall(APP_RE,p1)
    app=number or (compact(applications[0]).replace(' ','') if applications else '')
    if not app:
        candidate=re.search(APP_RE,path.name)
        if candidate:app=candidate.group().replace(' ','');warnings.append('Số đơn lấy từ tên tệp; anh đối chiếu dấu nhận đơn.')
    filing_date=_filing_receipt_date(pages[0],app)
    if filing_date:
        # Existing filing helper returns a date string; normalize to editable D/M/Y.
        try:filing_date=numeric(filing_date)
        except DesignFilingError:
            try:filing_date=datetime.strptime(filing_date,'%d %B %Y').strftime('%d/%m/%Y')
            except ValueError:filing_date=''
    if not filing_date:
        stamp=between(p1,r'DAU NHAN DON',r'TEN KIEU DANG CONG NGHIEP')
        raw=first('('+DATE_RE+')',stamp)
        if raw:
            try:filing_date=numeric(raw.replace(' ',''))
            except DesignFilingError:pass
    continuation_page=next((i+1 for i,p in enumerate(pages) if re.search(r'(?m)^\s*(?:\d+\s*)?(?:NGUOI NOP DON KHAC|TAC GIA KHAC)\b',fold_text(p.text))),0)
    data={'application_no':app,'filing_date':filing_date,'or_ref':first(r'(\d{2,6}\s*/\s*[A-Z]{1,5}\d{2,5}\s*/\s*VN)',p1).replace(' ',''),'title_vn':'','title_en':'','field_vn':'','field_en':'','locarno':'','applicants':[],'authors':[],'priorities':[],'fees':{},'warnings':warnings,'form_pages':str(len(pages)),'description_pages':'','photos_count':'','sets_count':'','report_date':date.today().strftime('%d/%m/%Y'),'yr_ref':'','debit_note_no':'','salutation':'Dear Colleagues','source_pages':len(pages),'source_continuation_page':continuation_page,'source_name':path.name,'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'source_pdf':str(path)}
    # Titles and Locarno are adjacent cells; extract independently to avoid interleaving.
    for table in pages[0].tables:
        for row in table:
            cells=[x for x in row if isinstance(x,str)]
            for cell in cells:
                folded=fold_text(cell)
                if re.search(r'TEN KIEU DANG CONG NGHIEP',folded,re.I) and not re.search(r'PHAN LOAI|NGUOI NOP DON',folded,re.I):
                    data['title_vn']=compact(re.sub(r'^.*?TEN KIEU DANG CONG NGHIEP\s*\d*','',folded,flags=re.I|re.S))
                    label=re.search(r'TEN KIEU DANG CONG NGHIEP\s*\d*',folded,re.I)
                    if label:data['title_vn']=compact(cell[label.end():])
                if 'PHAN LOAI QUOC TE' in folded.upper():
                    codes=re.findall(r'\b\d{2}\s*-\s*\d{2}\b',cell)
                    if codes:data['locarno']='; '.join(x.replace(' ','') for x in dict.fromkeys(codes))
                if folded.upper().startswith('LINH VUC SU DUNG KIEU DANG CONG NGHIEP'):
                    data['field_vn']=compact(cell[len('LINH VUC SU DUNG KIEU DANG CONG NGHIEP'):])
    if not data['title_vn']:
        titleblock=between(p1,r'TEN KIEU DANG CONG NGHIEP[^\n]*\n',r'LINH VUC SU DUNG')
        data['locarno']='; '.join(re.findall(r'\b\d{2}-\d{2}\b',titleblock))
        data['title_vn']=compact(re.sub(r'\b\d{2}-\d{2}\b','',titleblock))
    # OCR commonly reads a circled section number as punctuation. The exact
    # heading still provides a boundary, without matching mentions in prose.
    def heading(number, label):
        if not pages[0].method.startswith('ocr'):
            return rf'\n\s*{number}\s+{label}'
        return rf'\n[ \t]*(?:[^\w\n]*[{number}G]?[^\w\n]*){label}\b'

    applicant_heading = heading(2, 'NGUOI NOP DON')
    agent_heading = heading(3, 'DAI DIEN')
    author_heading = heading(4, 'TAC GIA')
    priority_heading = heading(5, 'YEU CAU')
    if pages[0].method.startswith('ocr'):
        applicant_heading += r'[ \t]*(?=\n|$)'
        author_heading += r'[ \t]*(?=\n|$)'
    if not data['field_vn']:data['field_vn']=compact(between(p1,r'LINH VUC SU DUNG KIEU DANG CONG NGHIEP',applicant_heading))
    data['title_en']=TITLE_GLOSSARY.get(fold_text(data['title_vn']).upper(),'')
    data['field_en']=FIELD_GLOSSARY.get(fold_text(data['field_vn']).upper(),'')
    applicantblock=between(p1,applicant_heading,agent_heading)
    authorblock=between(p1,author_heading,priority_heading)
    representative=between(p1,agent_heading+r'[^\n]*',author_heading)
    data['applicants']=people(applicantblock)
    data['authors']=people(authorblock,True)
    for page in pages[1:]:
        more_app=between(page.text,r'NGUOI NOP DON KHAC[^\n]*',r'TAC GIA KHAC')
        more_author=between(page.text,r'TAC GIA KHAC[^\n]*',r'CAC TAI LIEU KHAC|CHU DON/DAI DIEN')
        for record in people(more_app):
            if record not in data['applicants']:data['applicants'].append(record)
        for record in people(more_author,True):
            if record not in data['authors']:data['authors'].append(record)
    data['applicant_is_author']=selected(applicantblock,r'Nguoi nop don dong thoi la tac gia')
    data['hard_copy_requested']=bool(re.search(r'[Xx×☒]\s*Ban giay',fold_text(p1)))
    data['template_family']='current'
    data['is_divisional']=selected(p1,r'Don tach')
    data['divisional_no']=first(r'Don tach\s*:\s*('+APP_RE+')',p1).replace(' ','')
    data['divisional_date']=first(r'Don tach[^\n]*Ngay nop don\s*:\s*('+DATE_RE+')',p1)
    data['state_budget']=selected(p1,r'Kieu dang cong nghiep la ket qua')
    data['state_authority']=first(r'Ten co quan quan ly[^:\n]*:[ \t]*([^\n]*)',p1) if data['state_budget'] else ''
    data['state_project']=first(r'Ten nhiem vu khoa hoc va cong nghe[ \t]*:[ \t]*([^\n]*)',p1) if data['state_budget'] else ''
    data['state_project_code']=first(r'Ma so nhiem vu[^:\n]*:[ \t]*([^\n]*)',p1) if data['state_budget'] else ''
    data['representative_name']=first(r'Ten day du\s*:\s*([^\n]+)',representative)
    data['representative_address_vn']=compact(between(representative,r'Dia chi\s*:',r'Dien thoai\s*:'))
    rep_name,rep_address=_representative_english({'name':data['representative_name'],'address':data['representative_address_vn']})
    data['representative_name_en']='HAVIP Intellectual Property Company Limited' if rep_name=='HAVIP Intellectual Property Co., Ltd' else rep_name
    data['representative_address_en']=('Unit 10-12, 10th Floor, Gold Tower, 275 Nguyen Trai Street, Khuong Dinh Ward, Hanoi, Vietnam'
                                       if rep_address!=data['representative_address_vn'] else rep_address)
    if data['representative_address_vn'] and rep_address==data['representative_address_vn']:
        warnings.append('Địa chỉ đại diện giữ nguyên từ PDF; anh kiểm tra bản tiếng Anh trước khi xuất.')
    data['representative_phone']=first(r'Dien thoai\s*:\s*([^\n]*?)(?=Email\s*:|$)',representative)
    data['representative_email']=first(r'Email[ \t]*:[ \t]*([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})',representative)
    data['representative_code']=first(r'Ma dai dien\s*:\s*(\d+)',representative)
    data['representative_agent']=selected(representative,r'la to chuc dich vu')
    data['representative_legal']=selected(representative,r'la nguoi dai dien theo phap luat')
    data['representative_other']=selected(representative,r'la nguoi khac')
    priority=between(p1,r'5\s+YEU CAU HUONG QUYEN UU TIEN',r'\n\s*1Trong|\n\s*CHU DON/')
    for line in priority.splitlines():
        match=re.search(r'([A-Z0-9][A-Z0-9 /.-]*?)\s+('+DATE_RE+r')\s+([A-Za-z][A-Za-z ]*)$',line)
        if match:
            number=re.search(r'[A-Z]*\d[\d\s/-]*$',match[1].strip())
            if number:data['priorities'].append({'number':number.group().replace(' ',''),'date':numeric(match[2].replace(' ','')),'country':compact(match[3])})
    data['priority_paris']=selected(priority,r'Theo don.*Cong uoc Paris')
    data['priority_vietnam']=selected(priority,r'Theo don.*dau tien nop tai Viet Nam')
    data['priority_other']=selected(priority,r'Theo thoa thuan khac')
    page2='\n'.join(p.text for p in pages[1:])
    fee_specs={'filing':r'Le phi nop don','examination':r'Phi tham dinh don','priority':r'Phi tham dinh yeu cau huong quyen uu tien','search':r'Phi tra cuu thong tin','publication':r'Phi cong bo don(?:\s+Don)?\s+','extra_images':r'Phi cong bo don tu hinh thu hai tro di'}
    for key,label in fee_specs.items():
        for line in page2.splitlines():
            if re.search(r'^\s*[Xx×☒]?\s*'+label,fold_text(line),re.I):
                amount=re.search(r'(\d{1,3}(?:[.,]\d{3})+)\s*[dđ]?\s*$',line)
                if amount:
                    prefix=line[:amount.start()]
                    count=re.search(r'\b(\d+)\s+(?:Phuong an|Anh)\b',fold_text(prefix),re.I) or re.search(r'\b(\d+)\s*$',prefix)
                    data['fees'][key]={'amount':amount[1].replace('.','').replace(',',''),'count':count[1] if count else '', 'selected':bool(re.match(r'^\s*[Xx×☒]',line))}
                    break
    data['total_fee']=first(r'Tong so phi, le phi nop theo don la\s*:\s*([\d.,]+)',page2).replace('.','').replace(',','')
    data['embodiments']=data['fees'].get('examination',{}).get('count','') or data['fees'].get('search',{}).get('count','')
    data['form_pages']=first(r'To khai,\s*gom\s*(\d+)\s*trang',page2,str(len(pages)))
    data['description_pages']=first(r'Ban mo ta bang Tieng Viet,\s*gom\s*(\d+)\s*trang',page2)
    pictures=re.search(r'Bo anh chup/ban ve,\s*gom\s*(\d+)\s*anh\s*[xX×]\s*(\d+)\s*bo',fold_text(page2),re.I)
    if pictures:data['photos_count'],data['sets_count']=pictures[1],pictures[2]
    data['receiving_officer']=first(r'(Nguyen\s+Thi\s+Phuong)',page2)
    from design_filing_receiving import extract_receiving_checks
    data['receiving_checks']=extract_receiving_checks(path)
    if data['receiving_checks'] is None:
        warnings.append('Chưa đọc chắc chắn được các ô kiểm tra của cán bộ nhận đơn; cột này sẽ để trống.')
    data['late_publication']=selected(page2,r'YEU CAU CONG BO MUON')
    data['late_publication_months']=first(r'Thoi diem cong bo muon\s*:\s*thang thu\s*(\d+)',page2)
    docs=between(page2,r'CAC TAI LIEU CO TRONG DON',r'CAM KET CUA NGUOI NOP DON')
    flags={'has_form':r'To khai,','has_description':r'Ban mo ta bang Tieng Viet','has_drawings':r'Bo anh chup/ban ve','has_receipt':r'Ban sao chung tu nop phi','has_poa':r'Van ban uy quyen','poa_original':r'ban goc\s*$','poa_copy':r'ban sao\s*\(','poa_follows':r'ban goc se nop sau','poa_previous':r'ban goc da nop theo don so','has_priority_docs':r'Tai lieu chung minh quyen uu tien','has_priority_copy':r'Ban sao don dau tien','has_priority_assignment':r'Giay chuyen nhuong quyen uu tien','has_assignment':r'Tai lieu xac nhan quyen dang ky','has_extra_documents':r'Co tai lieu bo tro'}
    for key,label in flags.items():data[key]=selected(docs,label)
    data['poa_previous_application']=first(r'ban goc da nop theo don so\s*:\s*('+APP_RE+')',docs).replace(' ','')
    data['priority_copies']=first(r'Ban sao don dau tien,\s*gom\s*(\d+)\s*ban',docs)
    data['poa_language']='Vietnamese' if 'BANG TIENG VIET' in fold_text(docs).upper() else ''
    from filing_poa import read_poa
    poa=read_poa(pages)
    for target,key in [('has_poa','has_power_of_attorney'),('poa_translation','has_poa_translation'),('poa_original','has_poa_original'),('poa_copy','has_poa_copy'),('poa_follows','poa_original_will_follow'),('poa_previous','poa_original_filed_before'),('poa_previous_application','poa_original_application_no'),('poa_translation_pages','poa_translation_pages')]:
        data[target]=poa[key]
    data['recipient_profile']='fujimoto' if '/JP008/' in data['or_ref'] else 'pintas' if '/MA001/' in data['or_ref'] else 'custom'
    for field,label in [('application_no','số đơn'),('filing_date','ngày nộp đơn'),('title_vn','tên kiểu dáng'),('locarno','phân loại Locarno'),('photos_count','số ảnh/bản vẽ')]:
        if not data[field]:warnings.append('Chưa nhận dạng được '+label+'.')
    if not data['applicants']:warnings.append('Chưa nhận dạng được người nộp đơn.')
    if not data['authors']:warnings.append('Chưa nhận dạng được tác giả.')
    if selected(authorblock,r'Ngoai tac gia') and len(data['authors'])<2:warnings.append('PDF có đánh dấu tác giả bổ sung nhưng chưa đọc được danh sách; anh kiểm tra các trang sau.')
    if data['form_pages']!=str(len(pages)):warnings.append('Số trang tờ khai trong danh mục khác số trang PDF; anh đối chiếu.')
    if data['total_fee'] and data['fees'] and sum(int(f['amount']) for f in data['fees'].values() if f['selected'])!=int(data['total_fee']):warnings.append('Tổng phí không khớp các dòng phí nhận dạng; anh đối chiếu PDF.')
    data['evidence']={'pages':[{'number':i+1,'method':p.method,'text':p.text} for i,p in enumerate(pages)]}
    return data

def p_nodes(p):return [n for n in p.iter('{'+W+'}t') if next(n.iterancestors('{'+W+'}p'),None) is p]
def p_text(p):return ''.join(n.text or '' for n in p_nodes(p))
def replace_text(p,old,new):
    nodes=p_nodes(p);text=''.join(n.text or '' for n in nodes);start=text.find(old)
    if start<0:return False
    end=start+len(old);offset=0;inserted=False
    for n in nodes:
        value=n.text or '';a,b=offset,offset+len(value);offset=b
        if b<=start or a>=end:continue
        left=value[:max(0,start-a)];right=value[max(0,end-a):] if b>end else ''
        n.text=left+(new if not inserted else '')+right;n.set(XMLSPACE,'preserve');inserted=True
    return True
def set_text(p,value):
    nodes=p_nodes(p)
    if not nodes:
        run=E.SubElement(p,'{'+W+'}r');nodes=[E.SubElement(run,'{'+W+'}t')]
    # Many legacy DOC runs begin with a large bold whitespace-only run.
    # Keep the typography of the actual text, not that decorative spacer.
    anchor=max(nodes,key=lambda n:len((n.text or '').strip()))
    for n in nodes:n.text=''
    anchor.text=value;anchor.set(XMLSPACE,'preserve')
def replace_tokens(root,values):
    for p in root.iter('{'+W+'}p'):
        for token in set(re.findall(r'\{\{([a-zA-Z0-9_]+)\}\}',p_text(p))):
            replace_text(p,'{{'+token+'}}',str(values.get(token,'')))

def validate(data):
    if not isinstance(data,dict):return ['Dữ liệu hồ sơ phải là một đối tượng.']
    errors=[]
    for key,label in [('application_no','Số đơn'),('filing_date','Ngày nộp đơn'),('title_en','Tên tiếng Anh'),('field_en','Lĩnh vực sử dụng tiếng Anh'),('locarno','Locarno'),('photos_count','Số ảnh/bản vẽ'),('form_pages','Số trang tờ khai'),('description_pages','Số trang mô tả'),('recipient_name','Người nhận report'),('report_date','Ngày report')]:
        if not str(data.get(key,'')).strip():errors.append('Cần bổ sung '+label+'.')
    if data.get('application_no') and not re.fullmatch(r'3-\d{4}-\d{5,6}',str(data['application_no'])):errors.append('Số đơn kiểu dáng phải có dạng 3-YYYY-NNNNN.')
    for key in ['filing_date','report_date']:
        if data.get(key):
            try:numeric(data[key])
            except DesignFilingError as exc:errors.append(str(exc))
    for key,label in [('applicants','người nộp đơn'),('authors','tác giả')]:
        records=data.get(key)
        if not isinstance(records,list) or not records:errors.append('Cần có ít nhất một '+label+'.');continue
        if len(records)>80:errors.append('Tối đa 80 '+label+' trong một hồ sơ.')
        for i,item in enumerate(records):
            if not isinstance(item,dict) or not compact(item.get('name')) or not compact(item.get('address')):errors.append(f'Cần đủ tên và địa chỉ {label} thứ {i+1}.')
    for key in ['photos_count','sets_count','form_pages','description_pages','embodiments']:
        if data.get(key) and (not str(data[key]).isdigit() or not 0<int(data[key])<=10000):errors.append('Số liệu không hợp lệ tại '+key+'.')
    priorities=data.get('priorities',[])
    if not isinstance(priorities,list) or len(priorities)>80:errors.append('Danh sách quyền ưu tiên không hợp lệ.')
    else:
        for i,item in enumerate(priorities):
            if not isinstance(item,dict) or any(not compact(item.get(k)) for k in ['number','date','country']):
                errors.append(f'Cần đủ số đơn, ngày và nước ưu tiên thứ {i+1}.');continue
            try:
                priority_date=datetime.strptime(numeric(item['date']),'%d/%m/%Y').date()
                if data.get('filing_date') and priority_date>datetime.strptime(numeric(data['filing_date']),'%d/%m/%Y').date():errors.append('Ngày ưu tiên không được sau ngày nộp đơn.')
            except DesignFilingError as exc:errors.append(str(exc))
    fees=data.get('fees',{})
    if not isinstance(fees,dict):errors.append('Dữ liệu phí không hợp lệ.')
    else:
        total=0
        for key,item in fees.items():
            if not isinstance(item,dict):errors.append('Dòng phí không hợp lệ: '+str(key));continue
            amount=str(item.get('amount',''))
            if amount and (not amount.isdigit() or len(amount)>12):errors.append('Số tiền phí không hợp lệ: '+str(key))
            elif amount and item.get('selected'):total+=int(amount)
            count=str(item.get('count',''))
            if count and (not count.isdigit() or not 0<int(count)<=10000):errors.append('Số đối tượng tính phí không hợp lệ: '+str(key))
        declared=str(data.get('total_fee',''))
        if declared and (not declared.isdigit() or len(declared)>12):errors.append('Tổng phí không hợp lệ.')
        elif declared and int(declared)!=total:errors.append('Tổng phí chưa khớp các dòng phí; anh đối chiếu trước khi xuất.')
    if data.get('divisional_date'):
        try:numeric(data['divisional_date'])
        except DesignFilingError as exc:errors.append(str(exc))
    if data.get('late_publication') and (not str(data.get('late_publication_months','')).isdigit() or not 1<=int(data['late_publication_months'])<=7):errors.append('Cần nhập tháng công bố muộn từ 1 đến 7 theo tờ khai nguồn.')
    return errors

def _checkbox(p,index,checked):
    symbols=[s for s in p.iter('{'+W+'}sym') if s.get('{'+W+'}char') in ['F097','F0FD','F0A3','F0FE']]
    if index<len(symbols):
        symbols[index].set('{'+W+'}char','F0FD' if checked else 'F097')
        symbols[index].set('{'+W+'}font','Wingdings' if checked else 'Symbol')
        return
    # A legacy checkbox in the source is a literal Wingdings glyph, not w:sym.
    seen=0
    for node in p_nodes(p):
        value=node.text or ''
        for i,char in enumerate(value):
            if char not in ['\uf097','\uf0fd']:continue
            if seen==index:
                node.text=value[:i]
                symbol=E.Element('{'+W+'}sym');symbol.set('{'+W+'}font','Wingdings' if checked else 'Symbol');symbol.set('{'+W+'}char','F0FD' if checked else 'F097');node.addnext(symbol)
                tail=E.Element('{'+W+'}t');tail.text=value[i+1:];tail.set(XMLSPACE,'preserve');symbol.addnext(tail)
                return
            seen+=1
    raise DesignFilingError('Không tìm thấy ô tích trong mẫu Word; dừng xuất để tránh sai mẫu.')

def _values(data,family):
    values={key:compact(value) for key,value in data.items() if isinstance(value,(str,int,float)) and not isinstance(value,bool)}
    classic=family=='classic'
    values.update({'filing_date_stamp':long_date(data['filing_date'],True) if classic else numeric(data['filing_date']),'filing_date_long':long_date(data['filing_date'],classic),'report_date_long':long_date(data['report_date'],classic),'more_authors':len(data['authors'])>1,'more_applicants':len(data['applicants'])>1})
    for key,value in data.items():
        if isinstance(value,bool):values[key]=value
    # POA choices and the prior application reference are preserved from source.
    for group,prefix in [('applicants','applicant'),('authors','author')]:
        for i,record in enumerate(data[group]):
            for key in ['name','address','nationality','identifier','phone','email']:values[f'{prefix}{i}_{key}']=compact(record.get(key,''))
    for key in ['form_pages','description_pages','sets_count','priority_copies']:values[key+'_padded']=str(data.get(key,'')).zfill(2) if data.get(key) else ''
    for key in ['filing','examination','priority','search','publication','extra_images']:
        fee=data.get('fees',{}).get(key,{})
        amount=str(fee.get('amount',''))
        values['fee_'+key]=f'{int(amount):,}' if amount.isdigit() else ''
        count=str(fee.get('count',''))
        values['fee_count_'+key]=count.zfill(2) if count and (family!='classic' or key!='extra_images') else count
        values['fee_selected_'+key]=bool(fee.get('selected'))
    total=str(data.get('total_fee',''));values['total_fee_formatted']=f'{int(total):,}' if total.isdigit() else ''
    priorities=data.get('priorities',[])
    values['priority_numbers']='; '.join(compact(x.get('number')) for x in priorities)
    values['priority_dates']='; '.join(numeric(x['date']) for x in priorities if x.get('date'))
    values['priority_countries']='; '.join(compact(x.get('country')) for x in priorities)
    values['report_applicants']='; '.join(compact(x['name']) for x in data['applicants'])
    for key,default in [('telephone','Tel'),('facsimile','Fax'),('email','Email')]:
        content=compact(data.get('recipient_'+key,''));label=compact(data.get('recipient_'+key+'_label',default)) or default
        values['recipient_'+key+'_line']=label+': '+content if content else ''
    values['recipient_attention_line']='Attention: '+compact(data.get('recipient_attention')) if compact(data.get('recipient_attention')) else ''
    debit=compact(data.get('debit_note_no'))
    values['debit_enclosure']='Debit note No. '+debit+'.' if debit else ''
    if classic:
        values['enclosures_paragraph']='We enclose herewith the industrial design application as filed and its English version for your information.'+(' Debit Note No. '+debit+' for the services that have been rendered in this case for your consideration and settlement.' if debit else '')
    else:
        values['enclosures_paragraph']='We enclose herewith the original design application as filed and its English version for your information'+(' as well as our Debit Note No. '+debit+' for the services that have been rendered in this case for your consideration and settlement.' if debit else '.')
    return values

def _appendix(doc,data,family):
    body=doc.find('w:body',NS)
    tables=body.findall('w:tbl',NS)
    appendix=next((table for table in tables if any('OTHER AUTHOR' in p_text(p) for p in table.iter('{'+W+'}p'))),None)
    needed=len(data['authors'])>1 or len(data['applicants'])>1
    if not needed:
        if appendix is not None:
            previous=appendix.getprevious();body.remove(appendix)
            if previous is not None and previous.tag=='{'+W+'}p' and previous.xpath('.//w:br[@w:type="page"]',namespaces=NS):body.remove(previous)
        return
    if appendix is None:
        with zipfile.ZipFile(TEMPLATES/'classic_application.docx') as archive:classic=E.fromstring(archive.read('word/document.xml'))
        appendix=deepcopy(next(table for table in classic.find('w:body',NS).findall('w:tbl',NS) if any('OTHER AUTHOR' in p_text(p) for p in table.iter('{'+W+'}p'))))
        page=E.Element('{'+W+'}p');run=E.SubElement(page,'{'+W+'}r');E.SubElement(run,'{'+W+'}br').set('{'+W+'}type','page')
        section=body.find('w:sectPr',NS);at=body.index(section) if section is not None else len(body)
        body.insert(at,page);body.insert(at+1,appendix)
    rows=appendix.findall('./w:tr',NS)
    # Clone the source's last author row for extra authors; keep its paragraph/cell styles.
    last=next(row for row in rows if '{{author3_name}}' in ''.join(p_text(p) for p in row.iter('{'+W+'}p')))
    previous=last
    for index in range(4,len(data['authors'])):
        added=deepcopy(last)
        for node in added.iter('{'+W+'}t'):
            if node.text:node.text=node.text.replace('{{author3_','{{author'+str(index)+'_')
        previous.addnext(added);previous=added
    for index in range(max(2,len(data['authors'])),4):
        row=next((r for r in appendix.findall('./w:tr',NS) if '{{author'+str(index)+'_name}}' in ''.join(p_text(p) for p in r.iter('{'+W+'}p'))),None)
        if row is not None:appendix.remove(row)
    app_row=next(row for row in appendix.findall('./w:tr',NS) if '{{applicant1_name}}' in ''.join(p_text(p) for p in row.iter('{'+W+'}p')))
    previous=app_row
    for index in range(2,len(data['applicants'])):
        added=deepcopy(app_row)
        for node in added.iter('{'+W+'}t'):
            if node.text:node.text=node.text.replace('{{applicant1_','{{applicant'+str(index)+'_')
        previous.addnext(added);previous=added

def _priority_fee_row(doc,data,family):
    def find_row(root,prefix):
        return next((row for row in root.iter('{'+W+'}tr') if any(p_text(p).strip().startswith(prefix) for p in row.findall('./w:tc/w:p',NS))),None)
    row=find_row(doc,'Fee for priority claim examination')
    fee=data.get('fees',{}).get('priority',{})
    if not fee.get('amount'):
        if row is not None:row.getparent().remove(row)
        return
    if row is None:
        # Reuse this form's column grid; a row from the retired form has
        # different widths and can squeeze the whole table onto extra pages.
        row=deepcopy(find_row(doc,'Search fee for examination'))
        cells=row.findall('./w:tc',NS)
        for cell,text in zip(cells,[' Fee for priority claim examination','{{fee_count_priority}} priority claim','{{fee_priority}}']):
            paragraphs=cell.findall('./w:p',NS)
            set_text(paragraphs[0],text)
            for extra in paragraphs[1:]:set_text(extra,'')
        label=cells[0].find('./w:p',NS);_checkbox(label,0,bool(fee.get('selected')))
        for height in row.findall('./w:trPr/w:trHeight',NS):height.getparent().remove(height)
        find_row(doc,'Search fee for examination').addprevious(row)
        # The optional fee needs one line; reclaim the two trailing blank
        # paragraphs in the signature cell so its complete block stays on page 2.
        commitment=find_row(doc,'APPLICANT’S COMMITMENT')
        if commitment is not None:
            cell=commitment.find('./w:tc',NS)
            for p in list(cell.findall('./w:p',NS))[-2:]:
                if not p_text(p).strip() and not p.xpath('.//w:drawing|.//w:object|.//w:pict|.//w:sym',namespaces=NS):cell.remove(p)

def _write_docx(template,destination,doc,replacements=None):
    replacements=replacements or {}
    with zipfile.ZipFile(template) as original,zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as result:
        for info in original.infolist():
            if info.filename in replacements and replacements[info.filename] is None:continue
            payload=original.read(info.filename)
            if info.filename=='word/document.xml':payload=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
            if info.filename in replacements:payload=replacements[info.filename]
            result.writestr(info,payload)
        for name,payload in replacements.items():
            if name not in original.namelist() and payload is not None:result.writestr(name,payload)
    with zipfile.ZipFile(destination) as result:
        if result.testzip() is not None:raise DesignFilingError('File Word xuất chưa toàn vẹn.')
        xml=result.read('word/document.xml')
        if b'{{' in xml or b'}}' in xml:raise DesignFilingError('File Word còn trường chưa điền; dừng xuất.')

def _application_layout(doc,data):
    for p in doc.iter('{'+W+'}p'):
        text=p_text(p)
        if any('{{'+key+'}}' in text for key in
               ('priority_numbers','priority_dates','priority_countries')):
            # Paragraph-mark rPr does not format a text run. These placeholder
            # runs otherwise inherit Word's larger default font and split IDs.
            for run in p.findall('w:r',NS):
                props=run.find('w:rPr',NS)
                if props is None:props=E.Element('{'+W+'}rPr');run.insert(0,props)
                fonts=props.find('w:rFonts',NS)
                if fonts is None:fonts=E.SubElement(props,'{'+W+'}rFonts')
                fonts.attrib.clear()
                for key in ('ascii','hAnsi','eastAsia','cs'):
                    fonts.set('{'+W+'}'+key,'Times New Roman')
                for key in ('sz','szCs'):
                    size=props.find('w:'+key,NS)
                    if size is None:size=E.SubElement(props,'{'+W+'}'+key)
                    size.set('{'+W+'}val','22')
        if '{{representative_phone}}' in text or '{{representative_email}}' in text:
            props=p.find('w:pPr',NS)
            if props is None:props=E.Element('{'+W+'}pPr');p.insert(0,props)
            alignment=props.find('w:jc',NS)
            if alignment is None:alignment=E.SubElement(props,'{'+W+'}jc')
            alignment.set('{'+W+'}val','left')
            indent=props.find('w:ind',NS)
            if indent is None:indent=E.SubElement(props,'{'+W+'}ind')
            indent.attrib.clear()
            for key in ('left','right','firstLine'):indent.set('{'+W+'}'+key,'0')
            for tab in p.findall('.//w:tab',NS):tab.getparent().remove(tab)
            set_text(p,text.lstrip())
        if data.get('hard_copy_requested') and text.startswith('The applicant below requests'):
            # Paper delivery is a source fact, not a template choice.
            run=E.SubElement(p,'{'+W+'}r')
            props=E.SubElement(run,'{'+W+'}rPr')
            fonts=E.SubElement(props,'{'+W+'}rFonts');fonts.set('{'+W+'}ascii','Times New Roman');fonts.set('{'+W+'}hAnsi','Times New Roman')
            for key in ('sz','szCs'):E.SubElement(props,'{'+W+'}'+key).set('{'+W+'}val','22')
            E.SubElement(run,'{'+W+'}t').text=' ('
            symbol=E.SubElement(run,'{'+W+'}sym');symbol.set('{'+W+'}font','Wingdings');symbol.set('{'+W+'}char','F0FD')
            E.SubElement(run,'{'+W+'}t').text=' Hard copy)'


def generate_documents(data,source_pdf,output_dir):
    errors=validate(data)
    if errors:raise DesignFilingError('\n'.join(errors))
    source=Path(source_pdf).resolve()
    if not source.is_file():raise DesignFilingError('PDF nguồn của phiên này không còn. Anh chọn lại PDF.')
    if data.get('source_sha256')!=hashlib.sha256(source.read_bytes()).hexdigest():raise DesignFilingError('PDF nguồn đã thay đổi sau khi đọc; anh chọn lại để đối chiếu.')
    from design_filing_receiving import extract_receiving_checks
    data=dict(data,receiving_checks=extract_receiving_checks(source))
    # Always use the approved 02879/02882 main form, including older payloads.
    family='current'
    values=_values(data,family)
    destination=Path(output_dir).expanduser().resolve()
    job=new_export_folder(destination,data['application_no']+'_'+datetime.now().strftime('%Y%m%d_%H%M%S'),[data['application_no']+' [EN] Application as filed.docx',data['application_no']+' Report on filing.docx'])
    try:
        app_template=TEMPLATES/'d03_application.docx';report_template=TEMPLATES/(family+'_report.docx')
        with zipfile.ZipFile(app_template) as archive:doc=E.fromstring(archive.read('word/document.xml'))
        from design_filing_d03 import fill as fill_d03
        fill_d03(doc,data,dict(values),TEMPLATES,sys.modules[__name__])
        if data.get('source_continuation_page') == 4:
            # Some original forms place the supplementary-page count and note
            # on page 3, with the continuation table starting on page 4.
            marker=next((p for p in doc.iter('{'+W+'}p') if 'supplementary page(s)' in p_text(p)),None)
            if marker is None:raise DesignFilingError('Không tìm thấy vị trí ngắt trang bổ sung trong mẫu.')
            props=marker.find('{'+W+'}pPr')
            if props is None:props=E.Element('{'+W+'}pPr');marker.insert(0,props)
            if props.find('{'+W+'}pageBreakBefore') is None:E.SubElement(props,'{'+W+'}pageBreakBefore')
        replacements={}
        if family=='current':
            # Always replace the sample barcode, never copy its dossier number forward.
            png=extract_barcode_png(source)
            with zipfile.ZipFile(app_template) as archive:
                rels=E.fromstring(archive.read('word/_rels/document.xml.rels'))
                for rel in rels:
                    if rel.get('Target') in ('media/image1.emf','media/d03-barcode.png'):rel.set('Target','media/design-filing-barcode.png')
                types=E.fromstring(archive.read('[Content_Types].xml'))
                if not any(el.get('Extension')=='png' for el in types):
                    entry=E.SubElement(types,'{http://schemas.openxmlformats.org/package/2006/content-types}Default');entry.set('Extension','png');entry.set('ContentType','image/png')
            replacements={'word/media/image1.emf':None,'word/media/d03-barcode.png':None,'word/media/design-filing-barcode.png':png,
                'word/_rels/document.xml.rels':E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True),
                '[Content_Types].xml':E.tostring(types,xml_declaration=True,encoding='UTF-8',standalone=True)}
        english=job/(data['application_no']+' [EN] Application as filed.docx')
        _write_docx(app_template,english,doc,replacements)
        with zipfile.ZipFile(report_template) as archive:doc=E.fromstring(archive.read('word/document.xml'))
        optional=['recipient_address_line1','recipient_address_line2','recipient_address_line3','recipient_telephone_line','recipient_facsimile_line','recipient_email_line','recipient_attention_line','debit_enclosure']
        for p in list(doc.iter('{'+W+'}p')):
            if any(p_text(p).strip()=='{{'+key+'}}' and not values.get(key) for key in optional):p.getparent().remove(p)
        replace_tokens(doc,values)
        report=job/(data['application_no']+' Report on filing.docx')
        _write_docx(report_template,report,doc)
        return [english,report]
    except Exception:
        # Only the new job directory owned by this invocation may be removed.
        if job.parent==destination and job.is_dir():shutil.rmtree(job)
        raise
