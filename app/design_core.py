"""Standalone industrial design granting. Original Word packages are patched in place."""
from __future__ import annotations
from output_paths import check_output_paths, new_export_folder

from copy import deepcopy
from datetime import datetime, date
from pathlib import Path
import calendar, io, json, re, sys, uuid, zipfile, subprocess
from lxml import etree as E
from PIL import Image, ImageOps
import pypdfium2 as pdfium
from grant_ocr import read_grant_pages
from pdf_reader import clean_text, fold_text, PdfReadError

RESOURCE=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
TEMPLATE_DIR=RESOURCE/'templates/design_granting'
W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
NS={'w':W,'r':R}
XMLSPACE='{http://www.w3.org/XML/1998/namespace}space'
DATE_RE=r'\d{1,2}[/.-]\d{1,2}[/.-]\d{4}'
APP_RE=r'3\s*[-–]\s*\d{4}\s*[-–]\s*\d{4,6}'

class DesignError(ValueError): pass

def parse_date(value):
    value=str(value or '').strip()
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): return date.fromisoformat(value)
        return datetime.strptime(re.sub(r'[.-]','/',value),'%d/%m/%Y').date()
    except ValueError as exc: raise DesignError('Ngày không hợp lệ: '+value) from exc

def numeric(value): return parse_date(value).strftime('%d/%m/%Y')
def long_date(value): return parse_date(value).strftime('%d %B %Y')
def shift_months(value, months):
    x=parse_date(value); m=x.year*12+x.month-1+months; y,month=divmod(m,12);month+=1
    return date(y,month,min(x.day,calendar.monthrange(y,month)[1])).strftime('%d/%m/%Y')

def dates(filing, expiry=''):
    expiry=numeric(expiry) if expiry else shift_months(filing,60)
    return {'expiry_date':expiry,'renewal_start':shift_months(expiry,-6)}

def _join(lines):
    text=' '.join(x.strip() for x in lines if x.strip())
    return re.sub(r'(?<=\w)-\s+(?=\w)','-',text).strip(' |\\©')

def _between(text,start,end):
    f=fold_text(text)
    m=re.search(start,f,re.I|re.M)
    if not m:return ''
    n=re.search(end,f[m.end():],re.I|re.M)
    return text[m.end():m.end()+n.start() if n else len(text)].strip(' :\n|')

def _authors(block):
    result=[]
    for item in re.split(r'(?m)^\s*(?=\d+[.)]\s)',block):
        lines=[x.strip() for x in item.splitlines() if x.strip()]
        if not lines or not re.match(r'\d+[.)]',lines[0]):continue
        name=re.sub(r'^\d+[.)]\s*','',lines[0]).strip()
        if re.search(r'danh sach|attached',fold_text(name),re.I):continue
        result.append({'name':name,'address':_join(lines[1:])})
    return result

def parse_pages(pages,source_name='',page_count=0):
    p1=clean_text(pages[0].text);p2=clean_text(pages[1].text) if len(pages)>1 else ''
    f1=fold_text(p1);f2=fold_text(p2)
    if not re.search(r'KIEU\s+DANG\s+CONG\s+NGHIEP',f1,re.I):
        raise DesignError('PDF này chưa nhận dạng được là bằng kiểu dáng công nghiệp. Chọn đúng PDF bằng gốc.')
    detail=bool(re.search(r'\(21\).*|\(73\)',f2))
    evidence={};warnings=[];conflicts=[]
    def get(pattern,text=p1,flags=re.I|re.M):
        match=re.search(pattern,fold_text(text),flags)
        return text[match.start(1):match.end(1)].strip(' |') if match else ''
    # Use the classic layout only with affirmative evidence on page 2; when OCR
    # is ambiguous, retain the user's 45341 default instead of guessing.
    classic_confirmed=not detail and bool(re.search(r'TAC\s+GIA\s+KHAC',f2,re.I))
    data={'source_name':source_name,'source_pages':page_count,'source_layout':'detail' if detail else 'classic','layout':'classic' if classic_confirmed else 'detail',
          'report_date':date.today().strftime('%d/%m/%Y'),'yr_ref':'','or_ref':'',
          'signatory':'Nguyen Hoang Giang' if re.search(r'Nguyen\s+Hoang\s+Giang',f1,re.I) else '', 'representative':'HAVIP CO., LTD.',
          'locarno':'','locarno_edition':'','priority':[], 'divisional_no':'',
          'publication_date':'','gazette_a':'','patent_publication_date':'','gazette_b':''}
    data['patent_no']=get(r'\bSo\s*:\s*(\d{3,7})\b')
    data['application_no']=re.sub(r'\s+','',get(r'So\s+don\s*:\s*('+APP_RE+r')'))
    data['filing_date']=get(r'Ngay\s+nop\s+don\s*:\s*('+DATE_RE+r')')
    data['grant_date']=get(r'\bngay\s*:\s*('+DATE_RE+r')')
    decision=get(r'Quyet\s+din\w*\s+so\s*:\s*(\d+)\s*/\s*Q[DĐ]')
    # The official prefix is translated consistently; the identifier is never taken from a template.
    data['decision_no']=decision+'/QD-SHTT.IP' if decision else ''
    title=get(r'Ten\s+kieu\s+da\w*\s+cong\s+nghiep\s*:\s*([^\n]+)')
    data['title_vn']=re.sub(r'\s+[lI|]$','',title).strip()
    owner=_between(p1,r'Chu\s+Ban[gă]?\s+doc\s+quyen\s*:',r'^\s*(?:Tac\s+gia\s*:|[|I\s]*So\s+don\s*:)')
    lines=owner.splitlines()
    data['owner_name']=lines[0].strip() if lines else ''
    data['owner_address']=_join(lines[1:])
    first=_between(p1,r'Tac\s+gia\s*:',r'^\s*So\s+don\s*:')
    authors=_authors(first)
    if detail:
        def inid(code,next_code):return _between(p2,r'\('+code+r'\)[^\n:]*:',r'\('+next_code+r'\)')
        source_app=get(r'\(21\)\s*So\s+don\s*:\s*('+APP_RE+r')',p2)
        source_filing=get(r'\(22\)[^\n:]*:\s*('+DATE_RE+r')',p2)
        source_patent=get(r'\(11\)[^\n:]*:\s*(\d+)',p2)
        source_grant=get(r'\(15\)[^\n:]*:\s*('+DATE_RE+r')',p2)
        source_decision=get(r'Quyet\s+dinh\s+so\s+(\d+)\s*/',p2)
        for key,value in [('application_no',source_app),('filing_date',source_filing),('patent_no',source_patent),('grant_date',source_grant),('decision_no',source_decision+'/QD-SHTT.IP' if source_decision else '')]:
            if value:
                value=re.sub(r'\s+','',value)
                if data.get(key) and data[key]!=value: conflicts.append({'field':key,'page1':data[key],'page2':value})
                data[key]=value;evidence[key]='Trang 2; đối chiếu trang 1'
        block=inid('73','72');block=re.sub(r'^[\s©]+','',block)
        ownerlines=[x for x in block.splitlines() if x.strip()]
        if ownerlines:
            data['owner_name']=ownerlines[0].strip();data['owner_address']=_join(ownerlines[1:])
        authors=_authors(inid('72','74'))
        data['title_vn']=inid('54','51')
        data['representative']=inid('74','54')
        loc=get(r'\(51\)[^\n]*?[:®]\s*(\d{2}-\d{2}(?:\s*[,;]\s*\d{2}-\d{2})*)',p2)
        data['locarno']=loc
        # Superscripts are often absent from OCR: do not silently reuse edition 8 from the sample.
        data['locarno_edition']=get(r'\(51\)[^\n]*?\((\d{1,2})\)\s*:',p2)
        data['divisional_no']=get(r'\(62\)[^\n:]*:\s*('+APP_RE+r')',p2)
        priority=inid('30','43')
        for m in re.finditer(r'(\S+)\s+('+DATE_RE+r')\s+([A-Z]{2})\b',priority):
            data['priority'].append({'number':m[1],'date':m[2],'country':m[3]})
        for code,key,gaz,part in [('43','publication_date','gazette_a','A'),('45','patent_publication_date','gazette_b','B')]:
            data[key]=get(r'\('+code+r'\)[^\n:]*:\s*('+DATE_RE+r')',p2)
            data[gaz]=get(r'\('+code+r'\)[^\n]*?tap\s*'+part+r'\s*:\s*(\d+)',p2)
        expiry=get(r'\(18\)[^\n:]*:\s*('+DATE_RE+r')',p2)
    else:
        authors+=_authors(_between(p2,r'Tac\s+gia\s+khac\s*:',r'\Z'))
        expiry=''
    data['authors']=authors
    body=p2 if detail else p1
    data['embodiments']=get(r'S[oe]\s+phuong\s+an\s*/\s*bo\s+san\s+pham\s*:\s*(\d+)',body)
    data['photos_count']=get(r'So\s+anh\s+chup\s*[,/]\s*ban\s+ve\s*:\s*(\d+)',body)
    # The two translations supplied by the user are the glossary authority.
    glossary={'TUI':'BAG','TA LOT':'DIAPER',
              'BO KHOA CAI CHO MU BAO HIEM':'BUCKLE FOR HELMET'}
    title_key=fold_text(data['title_vn']).upper()
    data['title_en']=glossary.get(title_key,'')
    # Restore accents only for this complete technical phrase verified on the
    # source. This never substitutes a case number, party name or address.
    if title_key=='BO KHOA CAI CHO MU BAO HIEM':
        data['title_vn']='BỘ KHÓA CÀI CHO MŨ BẢO HIỂM'
    if data['filing_date']:
        data.update(dates(data['filing_date'],expiry))
        evidence['expiry_date']='Trang 2' if expiry else 'Tính 5 năm từ ngày nộp đơn; cần đối chiếu'
        if expiry and numeric(expiry)!=shift_months(data['filing_date'],60):
            warnings.append('Ngày hết hạn trên bằng khác mốc 5 năm từ ngày nộp đơn; cần kiểm tra.')
    else:data.update(expiry_date='',renewal_start='')
    for key in ('patent_no','decision_no','application_no','filing_date','grant_date','title_vn','owner_name','owner_address','authors','embodiments','photos_count','signatory'):
        evidence.setdefault(key,'Trang 1–2, OCR' if pages[0].method.startswith('ocr') else 'Trang 1–2, chữ gốc')
        if not data.get(key):warnings.append('Chưa đọc được '+key+'. Anh nhập và đối chiếu bằng gốc.')
    if detail and not data['locarno_edition']:warnings.append('Kiểm tra số phiên bản Locarno (chữ nhỏ trên trang 2); app không tự đoán.')
    if conflicts:warnings.append('Có dữ liệu khác nhau giữa trang 1 và trang 2. Bắt buộc đối chiếu trước khi xuất.')
    if not data['title_en']:warnings.append('Nhập tên tiếng Anh đã được duyệt.')
    data.update(warnings=warnings,conflicts=conflicts,evidence=evidence,ocr_pages=[p1,p2])
    return data

def parse_pdf(path):
    try:pdf=pdfium.PdfDocument(str(path))
    except (pdfium.PdfiumError,OSError) as exc:
        raise DesignError('Không mở được PDF bằng kiểu dáng. Anh kiểm tra tệp có bị hỏng hoặc đặt mật khẩu không.') from exc
    try:count=len(pdf)
    finally:pdf.close()
    if count<2:raise DesignError('Cần PDF bằng gốc có ít nhất 2 trang.')
    try:pages,warnings=read_grant_pages(Path(path))
    except PdfReadError as exc:raise DesignError(str(exc)) from exc
    result=parse_pages(pages,Path(path).name,count)
    result['warnings']=warnings+result['warnings']
    from design_ocr import refine_design_fields
    try:
        refine_design_fields(path,pages,result)
    except (OSError,ValueError,subprocess.TimeoutExpired):
        result['warnings'].append('Chưa đọc lại được vùng chữ nhỏ; anh đối chiếu các trường với PDF gốc.')
    if result['layout']=='classic':
        from design_barcode import source_classic_barcode_png
        try:barcode=source_classic_barcode_png(path)
        except (OSError,ValueError,pdfium.PdfiumError):barcode=b''
        if not barcode:result['warnings'].append('Chưa nhận dạng được mã vạch trên bìa; anh kiểm tra lại bằng gốc.')
    if count<=3 and int(result.get('photos_count') or '0')>0:
        result['warnings'].append('PDF bằng chỉ có '+str(count)+' trang. Anh kiểm tra và đính kèm riêng bộ ảnh/bản vẽ đầy đủ trước khi gửi khách.')
    return result

def validate(data):
    required={'patent_no':'Số bằng','application_no':'Số đơn','decision_no':'Số quyết định','filing_date':'Ngày nộp đơn',
              'grant_date':'Ngày cấp','title_en':'Tên tiếng Anh','owner_name':'Chủ bằng','owner_address':'Địa chỉ chủ bằng',
              'photos_count':'Số hình','embodiments':'Số phương án','recipient_name':'Người nhận','report_date':'Ngày report',
              'yr_ref':'Y/R','or_ref':'O/R','signatory':'Người ký bằng'}
    missing=[label for key,label in required.items() if not str(data.get(key,'')).strip()]
    if missing:raise DesignError('Cần điền: '+', '.join(missing)+'.')
    if data.get('layout') not in ('classic','detail'):raise DesignError('Chọn đúng mẫu bằng.')
    if not re.fullmatch(r'3-\d{4}-\d{4,6}',data['application_no']):raise DesignError('Số đơn kiểu dáng phải có dạng 3-YYYY-NNNNN.')
    if not re.fullmatch(r'\d{3,7}',data['patent_no']):raise DesignError('Số bằng không hợp lệ.')
    if not re.fullmatch(r'\d+/QD-SHTT(?:\.IP)?',data['decision_no'],re.I):raise DesignError('Kiểm tra số quyết định, ví dụ 111146/QD-SHTT.IP.')
    for key in ('embodiments','photos_count'):
        if not re.fullmatch(r'\d{1,4}',str(data[key])) or int(data[key])<1:raise DesignError('Số phương án và số hình phải lớn hơn 0.')
    if not data.get('authors') or any(not a.get('name','').strip() or not a.get('address','').strip() for a in data['authors']):
        raise DesignError('Cần đủ tên và địa chỉ của từng tác giả.')
    for key in ('filing_date','grant_date','report_date','expiry_date','renewal_start'):
        data[key]=numeric(data.get(key,''))
    if parse_date(data['filing_date'])>parse_date(data['grant_date']):raise DesignError('Ngày nộp đơn phải trước ngày cấp.')
    if parse_date(data['expiry_date'])<=parse_date(data['grant_date']):raise DesignError('Ngày hết hạn phải sau ngày cấp.')
    if parse_date(data['renewal_start'])>=parse_date(data['expiry_date']):raise DesignError('Ngày bắt đầu gia hạn phải trước ngày hết hạn.')
    for p in data.get('priority',[]):
        p['date']=numeric(p.get('date',''))
        if not p.get('number') or not re.fullmatch('[A-Z]{2}',p.get('country','')):raise DesignError('Kiểm tra số đơn và nước ưu tiên.')
    return data

def _text(p):return ''.join(p.xpath('.//w:t/text()',namespaces=NS))
def _replace(p,value):
    nodes=p.xpath('.//w:t',namespaces=NS)
    if not nodes:
        run=E.SubElement(p,'{'+W+'}r');nodes=[E.SubElement(run,'{'+W+'}t')]
    lines=str(value).split('\n')
    nodes[0].text=lines[0];nodes[0].set(XMLSPACE,'preserve')
    for t in nodes[1:]:t.text=''
    run=nodes[0].getparent()
    for line in lines[1:]:
        E.SubElement(run,'{'+W+'}br');t=E.SubElement(run,'{'+W+'}t');t.text=line;t.set(XMLSPACE,'preserve')

def _patch_substring(p,old,new):
    """Replace across runs, retaining formatting of the first changed character."""
    nodes=p.xpath('.//w:t',namespaces=NS);text=''.join(n.text or '' for n in nodes)
    while old in text:
        start=text.index(old);end=start+len(old);pos=0;inserted=False
        for n in nodes:
            s=n.text or '';a=pos;b=pos+len(s);pos=b
            if b<=start or a>=end:continue
            lo=max(0,start-a);hi=min(len(s),end-a)
            n.text=s[:lo]+(str(new) if not inserted else '')+s[hi:];n.set(XMLSPACE,'preserve');inserted=True
        text=''.join(n.text or '' for n in nodes)
        if old==new:break

def _package(template):
    with zipfile.ZipFile(template) as z:return {i.filename:z.read(i.filename) for i in z.infolist()}

def _write_package(parts,target):
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for key,value in parts.items():z.writestr(key,value)

def _fill_slots(doc,slots):
    for path,value in slots.items():
        found=doc.xpath(path,namespaces=NS)
        if len(found)!=1:raise DesignError('Mẫu Word không khớp vị trí dữ liệu: '+path)
        _replace(found[0],value)

def _table_path(n,row,cell,p=1):return f'/w:document/w:body/w:tbl[{n}]/w:tr[{row}]/w:tc[{cell}]/w:p[{p}]'

def report_document(data,out,attachments=None):
    classic=data.get('source_layout',data['layout'])=='classic';case='42392' if classic else '45341'
    parts=_package(TEMPLATE_DIR/f'{case} Report on granting Patent.docx')
    doc=E.fromstring(parts['word/document.xml'])
    p=lambda n:f'/w:document/w:body/w:p[{n}]'
    owner=re.sub(r'\s*\([A-Z]{2}\)\s*$','',data['owner_name'])
    address='\n'.join(str(data.get('recipient_address_line'+str(i),'')) for i in (1,2,3)).strip()
    slots={p(13):data['recipient_name'],p(14):address,
           p(15):((data.get('recipient_telephone_label') or 'Tel')+': '+data.get('recipient_telephone','')).rstrip(': '),
           p(16):((data.get('recipient_facsimile_label') or 'Fax')+': '+data.get('recipient_facsimile','')).rstrip(': '),
           p(17):'Attn: '+data.get('recipient_attention',''),p(18):'Email: '+data.get('recipient_email',''),
           _table_path(1,1,1):'Y/R: '+data['yr_ref'],_table_path(1,1,2):'O/R: '+data['or_ref'],
           _table_path(1,1,3):long_date(data['report_date']),
           p(21):f'Re: Vietnam – Granting Patent No. {data["patent_no"]} for Industrial design “{data["title_en"]}” in the name of {owner}',
           _table_path(2,2,1):data['title_en'],_table_path(2,2,2):data['application_no'],
           _table_path(2,2,3):long_date(data['filing_date']),_table_path(2,2,4):data['patent_no'],
           _table_path(2,2,5):long_date(data['grant_date']),_table_path(2,2,6,2):data['decision_no']}
    _fill_slots(doc,slots)
    for paragraph in doc.xpath('//w:p[not(.//w:p)]',namespaces=NS):
        text=_text(paragraph)
        if 'Please file' in text and 'renewal request' in text:
            for old,new in ([('12 December 2028',long_date(data['renewal_start'])),('12 June 2029',long_date(data['expiry_date']))] if classic else [('02 November 2029',long_date(data['renewal_start'])),('02 April 2030',long_date(data['expiry_date']))]):_patch_substring(paragraph,old,new)
        elif 'Original Design Patent No.' in text or '- Patent No.' in text:
            _patch_substring(paragraph,case,data['patent_no']);_patch_substring(paragraph,'43292',data['patent_no'])
    # Empty optional contact lines must not display dangling labels.
    for n,key in [(15,'recipient_telephone'),(16,'recipient_facsimile'),(17,'recipient_attention'),(18,'recipient_email')]:
        if not data.get(key):_replace(doc.xpath(p(n),namespaces=NS)[0],'')
    parts['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
    if attachments:parts=_append_drawings(parts,data,attachments,report=True)
    _write_package(parts,out)

def _insert_classic_barcode(parts,doc,barcode):
    """Place the unmodified source crop above the certificate number."""
    if not barcode:return
    from docx import Document
    from docx.shared import Inches
    helper=Document();run=helper.add_paragraph().add_run()
    run.add_picture(io.BytesIO(barcode),width=Inches(1.3));run.add_break()
    buffer=io.BytesIO();helper.save(buffer);buffer.seek(0)
    with zipfile.ZipFile(buffer) as z:
        helper_doc=E.fromstring(z.read('word/document.xml'))
        drawing_run=deepcopy(helper_doc.xpath('//w:r[w:drawing]',namespaces=NS)[0])
    paragraph=next((p for p in doc.xpath('//w:p',namespaces=NS)
                    if re.match(r'^VN\s*3-\d{7}$',_text(p).strip(),re.I)),None)
    if paragraph is None:raise DesignError('Không tìm thấy vị trí mã vạch trong mẫu bằng kiểu dáng.')
    rels=E.fromstring(parts['word/_rels/document.xml.rels'])
    rid='rIdSoftIPClassicBarcode'+uuid.uuid4().hex[:10]
    relns='http://schemas.openxmlformats.org/package/2006/relationships'
    E.SubElement(rels,'{'+relns+'}Relationship',Id=rid,Type=R+'/image',Target='media/design-original-barcode.png')
    for node in drawing_run.iter():
        for attr in list(node.attrib):
            if attr=='{'+R+'}embed':node.set(attr,rid)
        if E.QName(node).localname in ('docPr','cNvPr'):node.set('id','920001')
    props=paragraph.find('w:pPr',NS)
    paragraph.insert(1 if props is not None else 0,drawing_run)
    parts['word/media/design-original-barcode.png']=barcode
    parts['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    content=E.fromstring(parts['[Content_Types].xml']);ctns=E.QName(content).namespace
    if not any(x.get('Extension')=='png' for x in content):
        E.SubElement(content,'{'+ctns+'}Default',Extension='png',ContentType='image/png')
    parts['[Content_Types].xml']=E.tostring(content,xml_declaration=True,encoding='UTF-8',standalone=True)


def english_document(data,out,attachments,source_pdf=None):
    classic=data['layout']=='classic';case='42392' if classic else '45341'
    filename=f'{case} '+('[ENG]' if classic else '[EN]')+' Design Patent.docx'
    parts=_package(TEMPLATE_DIR/filename);doc=E.fromstring(parts['word/document.xml']);body=doc.find('w:body',NS)
    if classic:
        # The optional legacy layout retains its original short certificate.
        slots=json.loads((TEMPLATE_DIR/f'{case}-slots.json').read_text('utf8'))
        cut=doc.xpath(slots[75]['path'],namespaces=NS)[0]
        idx=list(body).index(cut)
        for child in list(body)[idx:]:
            if child.tag!='{'+W+'}sectPr':body.remove(child)
        while len(body)>1 and body[-2].tag=='{'+W+'}p' and not _text(body[-2]):
            p=body[-2]
            if p.find('w:pPr/w:sectPr',NS) is not None:break
            body.remove(p)
    data_row=4 if classic else 3;date_row=data_row+1;count_row=data_row+2
    mapping={_table_path(2,1,2):data['title_en'],_table_path(2,2,2):data['owner_name'],
             _table_path(2,2,2,2):data['owner_address'],
             _table_path(2,data_row,2,1 if classic else 2):data['application_no'],
             _table_path(2,date_row,2):long_date(data['filing_date']),
             _table_path(2,count_row,2):data['embodiments'],_table_path(2,count_row,4):data['photos_count']}
    _fill_slots(doc,mapping)
    for p in doc.xpath('//w:p[not(.//w:p)]',namespaces=NS):
        text=_text(p)
        if 'Granted under Decision' in text:
            m=re.search(r'\d+/QD-SHTT(?:\.IP|\.ip)?',text)
            if m:_patch_substring(p,m[0],data['decision_no'])
            _patch_substring(p,'20 October 2025' if classic else '30 July 2026',long_date(data['grant_date']))
        elif text.strip()=='Nguyen Hoang Giang':_replace(p,data['signatory'])
        if not classic and re.match(r'^Number of photographs/drawings\s*:',_text(p).strip(),re.I):
            count=re.search(r'(\d+)\s*$',_text(p))
            if count and count[1]!=data['photos_count']:
                _patch_substring(p,count[1],data['photos_count'])
        if data['patent_no']!=case:
            _patch_substring(p,'3-'+case.zfill(7),'3-'+data['patent_no'].zfill(7))
            _patch_substring(p,case,data['patent_no'])
    # Replace only the barcode image from the sample, preserve other national emblems/assets.
    if not classic and data['patent_no']!=case:
        for drawing in doc.xpath('/w:document/w:body/w:tbl[4]//*[local-name()="imagedata"]',namespaces=NS):
            # The user sample uses a picture barcode. Generate a new valid Code128 for this patent.
            rid=drawing.get('{'+R+'}id')
            rel=E.fromstring(parts['word/_rels/document.xml.rels'])
            item=next((x for x in rel if x.get('Id')==rid),None)
            if item is not None:
                target=item.get('Target');image_path='word/'+target
                from reportlab.graphics.barcode import createBarcodeDrawing
                from reportlab.graphics import renderPM
                drawing128=createBarcodeDrawing('Code128',value='3-'+data['patent_no'].zfill(7),barHeight=30,humanReadable=False)
                # Windows uses reportlab's bundled renderer where available; a vector WMF sample cannot be reused.
                try:png=renderPM.drawToString(drawing128,fmt='PNG')
                except Exception:
                    from reportlab.pdfgen import canvas
                    buf=io.BytesIO();c=canvas.Canvas(buf,pagesize=(drawing128.width,drawing128.height));drawing128.drawOn(c,0,0);c.save()
                    pdf=pdfium.PdfDocument(buf.getvalue());page=pdf[0];bm=page.render(scale=3);b=io.BytesIO();bm.to_pil().save(b,format='PNG');png=b.getvalue();bm.close();page.close();pdf.close()
                target='media/design-barcode.png';parts['word/'+target]=png;item.set('Target',target)
                drawing.attrib.pop('{'+R+'}href',None)
                parts['word/_rels/document.xml.rels']=E.tostring(rel,xml_declaration=True,encoding='UTF-8',standalone=True)
    if classic:
        authors=data['authors'];cell=doc.xpath('/w:document/w:body/w:tbl[2]/w:tr[3]/w:tc[2]',namespaces=NS)[0]
        ps=cell.findall('w:p',NS);_replace(ps[0],'1. '+authors[0]['name']);_replace(ps[1],authors[0]['address']);_replace(ps[2],'2. (Attached list)' if len(authors)>1 else '')
        title_p=doc.xpath('/w:document/w:body/w:p[19]',namespaces=NS)[0]
        start=list(body).index(title_p)
        if len(authors)>1:
            name_sample=deepcopy(doc.xpath('/w:document/w:body/w:p[23]',namespaces=NS)[0]);addr_sample=deepcopy(doc.xpath('/w:document/w:body/w:p[24]',namespaces=NS)[0])
            tail=[]
            for i,a in enumerate(authors[1:],2):
                p=deepcopy(name_sample);_replace(p,f'{i}. '+a['name']);tail.append(p)
                p=deepcopy(addr_sample);_replace(p,a['address']);tail.append(p)
            namep=doc.xpath('/w:document/w:body/w:p[23]',namespaces=NS)[0];begin=list(body).index(namep)
            for child in list(body)[begin:]:
                if child.tag!='{'+W+'}sectPr':body.remove(child)
            for child in tail:body.insert(len(body)-1,child)
        else:
            for child in list(body)[start:]:
                if child.tag!='{'+W+'}sectPr':body.remove(child)
    else:
        m={_table_path(5,2,3):data['patent_no'],_table_path(5,2,5):'Granting date: '+data['grant_date'],
           _table_path(5,3,3):data['application_no'],_table_path(5,4,3):data['filing_date'],
           _table_path(5,4,5):'Expiration Date: '+data['expiry_date'],_table_path(5,5,3):data.get('divisional_no',''),
           _table_path(5,7,3):_gazette_line(data.get('publication_date',''),data.get('gazette_a',''),'A'),
           _table_path(5,8,3):_gazette_line(data.get('patent_publication_date',''),data.get('gazette_b',''),'B'),
           _table_path(5,9,3):data['owner_name'],_table_path(5,10,2):data['owner_address'],
           _table_path(5,13,3):data.get('representative',''),_table_path(5,14,3):data['title_en'],
           _table_path(5,15,3):data.get('locarno',''),_table_path(5,16,2):'Number of embodiments/products in the set: '+data['embodiments'],
           _table_path(5,16,3):'Number of photographs/drawings: '+data['photos_count']}
        _fill_slots(doc,m)
        # Preserve the sample's superscript run so this label stays on one line.
        label=doc.xpath(_table_path(5,15,2),namespaces=NS)[0]
        _patch_substring(label,'(8)','('+data['locarno_edition']+')' if data.get('locarno_edition') else '')
        prirow=doc.xpath('/w:document/w:body/w:tbl[5]/w:tr[6]',namespaces=NS)[0];parent=prirow.getparent();idx=list(parent).index(prirow)
        for j,priority in enumerate(data.get('priority') or [{'number':'','date':'','country':''}]):
            row=prirow if j==0 else deepcopy(prirow)
            for n,key in [(3,'number'),(4,'date'),(5,'country')]:_replace(row.findall('w:tc',NS)[n-1].find('w:p',NS),priority[key])
            if j:parent.insert(idx+j,row)
        cell=doc.xpath('/w:document/w:body/w:tbl[5]/w:tr',namespaces=NS)[11+max(0,len(data.get('priority',[]))-1)].findall('w:tc',NS)[1]
        ps=cell.findall('w:p',NS);name_sample=deepcopy(ps[0]);addr_sample=deepcopy(ps[1])
        for p in ps:cell.remove(p)
        for i,a in enumerate(data['authors'],1):
            for sample,value in [(name_sample,f'{i}. '+a['name']),(addr_sample,a['address'])]:
                p=deepcopy(sample);_replace(p,value);cell.append(p)
    if classic and source_pdf:
        from design_barcode import source_classic_barcode_png
        _insert_classic_barcode(parts,doc,source_classic_barcode_png(source_pdf))
    parts['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
    parts=_prune_unused_images(parts)
    if not classic:
        from design_drawings import insert_design_drawings
        parts=insert_design_drawings(parts,data,attachments)
    else:parts=_append_drawings(parts,data,attachments,report=False)
    _write_package(parts,out)

def _gazette_line(value,number,part):
    return ' – '.join(x for x in (value,('Gazette Part '+part+' No. '+number) if number else '') if x)

def _prune_unused_images(parts):
    doc=E.fromstring(parts['word/document.xml']);rels=E.fromstring(parts['word/_rels/document.xml.rels'])
    # Keep the embedded national emblem; remove only the obsolete external image source link.
    external={r.get('Id') for r in rels if r.get('Type','').endswith('/image') and r.get('TargetMode')=='External'}
    for node in doc.iter():
        for attr,value in list(node.attrib.items()):
            if attr.startswith('{'+R+'}') and value in external:node.attrib.pop(attr)
    parts['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
    ids={value for node in doc.iter() for attr,value in node.attrib.items() if attr.startswith('{'+R+'}')}
    for rel in list(rels):
        if rel.get('Type','').endswith('/image') and rel.get('Id') not in ids:
            target='word/'+rel.get('Target','');parts.pop(target,None);rels.remove(rel)
    parts['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    return parts

def _append_drawings(parts,data,attachments,report=False):
    # Build only the new appendix in python-docx, then graft its nodes/assets. Original parts remain intact.
    from docx import Document
    from docx.shared import Inches, Pt
    d=Document();sec=d.sections[0];sec.page_width=Inches(8.27);sec.page_height=Inches(11.69)
    sec.left_margin=sec.right_margin=Inches(.7);sec.top_margin=sec.bottom_margin=Inches(.55)
    style=d.styles['Normal'];style.font.name='Times New Roman';style.font.size=Pt(12)
    for i,item in enumerate(attachments or [None]):
        if i:d.add_page_break()
        p=d.add_paragraph();p.alignment=1;p.paragraph_format.space_after=Pt(5)
        p.add_run('INDUSTRIAL DESIGN PATENT NO. '+data['patent_no']).bold=True
        p=d.add_paragraph('Photos/drawings of the Industrial Design');p.alignment=1;p.paragraph_format.space_after=Pt(8)
        if item:
            image=Image.open(item['path']);image=ImageOps.exif_transpose(image).convert('RGB')
            if item.get('crop_top',0):image=image.crop((0,round(image.height*item['crop_top']/100),image.width,image.height))
            # Preserve aspect ratio, fit one selected source page to one attachment page.
            scale=min(6.8/image.width,9.3/image.height);buf=io.BytesIO();image.save(buf,format='PNG');buf.seek(0)
            p=d.add_paragraph();p.alignment=1;p.add_run().add_picture(buf,width=Inches(image.width*scale),height=Inches(image.height*scale))
    if not report:
        # The original classic certificate ends with the amendment/renewal
        # page after the pictures; it is not a report attachment.
        d.add_page_break()
        p=d.add_paragraph();p.alignment=1;p.paragraph_format.space_after=Pt(0)
        p.add_run('INDUSTRIAL DESIGN PATENT NO. '+data['patent_no']).bold=True
        p=d.add_paragraph('Amendment, renewal');p.alignment=1
    out=io.BytesIO();d.save(out);out.seek(0)
    with zipfile.ZipFile(out) as z:
        extra=E.fromstring(z.read('word/document.xml'));er=E.fromstring(z.read('word/_rels/document.xml.rels'))
        doc=E.fromstring(parts['word/document.xml']);body=doc.find('w:body',NS);rels=E.fromstring(parts['word/_rels/document.xml.rels'])
        # Final section becomes an appendix. Clone page geometry without the certificate border.
        sect=body.find('w:sectPr',NS)
        if sect is None:raise DesignError('Mẫu Word không có thông tin trang.')
        breakp=E.Element('{'+W+'}p');pr=E.SubElement(breakp,'{'+W+'}pPr');old=deepcopy(sect);pr.append(old)
        typ=old.find('w:type',NS)
        if typ is None:typ=E.Element('{'+W+'}type');old.insert(0,typ)
        typ.set('{'+W+'}val','nextPage');body.insert(len(body)-1,breakp)
        mapping={}
        for rel in er:
            if not rel.get('Type','').endswith('/image'):continue
            rid='rIdSoftIP'+uuid.uuid4().hex[:12];mapping[rel.get('Id')]=rid;target='media/design-'+uuid.uuid4().hex+'.png'
            parts['word/'+target]=z.read('word/'+rel.get('Target'));rel.set('Id',rid);rel.set('Target',target);rels.append(rel)
        for child in extra.find('w:body',NS):
            if child.tag=='{'+W+'}sectPr':continue
            for n in child.iter():
                for attr,value in list(n.attrib.items()):
                    if attr.startswith('{'+R+'}') and value in mapping:n.set(attr,mapping[value])
                # IDs in drawing properties must be unique across the combined document.
                if E.QName(n).localname in ('docPr','cNvPr'):n.set('id',str(10000+len(list(body))+len(mapping)))
            body.insert(len(body)-1,child)
        newsect=extra.find('w:body/w:sectPr',NS);body.replace(sect,deepcopy(newsect))
        # Avoid inheriting the report letterhead/footer in drawing attachments.
        content=E.fromstring(parts['[Content_Types].xml']);ctns=E.QName(content).namespace
        if not any(x.get('Extension')=='png' for x in content):E.SubElement(content,'{'+ctns+'}Default',Extension='png',ContentType='image/png')
        parts['[Content_Types].xml']=E.tostring(content,xml_declaration=True,encoding='UTF-8',standalone=True)
        parts['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
        parts['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    return parts

def generate(data,out_dir,attachments,source_pdf=None):
    data=validate(dict(data))
    out_dir=Path(out_dir).expanduser().resolve()
    # Separate run folder protects prior exports and isolates different dossiers.
    folder=new_export_folder(out_dir,data['patent_no']+'_'+datetime.now().strftime('%Y%m%d_%H%M%S'),[data['patent_no']+' Report on granting Patent.docx',data['patent_no']+' [EN] Design Patent.docx','du-lieu-doi-chieu.json'])
    report=folder/(data['patent_no']+' Report on granting Patent.docx')
    english=folder/(data['patent_no']+' [EN] Design Patent.docx')
    try:
        report_document(data,report,attachments if data.get('attach_to_report') else None)
        english_document(data,english,attachments,source_pdf=source_pdf)
        for path in (report,english):
            with zipfile.ZipFile(path) as z:
                if z.testzip():raise DesignError('File Word không toàn vẹn.')
                for name in z.namelist():
                    if name.endswith('.xml') or name.endswith('.rels'):E.fromstring(z.read(name))
        (folder/'du-lieu-doi-chieu.json').write_text(json.dumps({**data,'attachments':[{k:v for k,v in a.items() if k!='path'} for a in attachments]},ensure_ascii=False,indent=2),encoding='utf8')
        return report,english
    except Exception:
        for path in (report,english):path.unlink(missing_ok=True)
        raise
