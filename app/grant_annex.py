"""Local attachments for patent abstract page 3 and specification page 4 onward."""
from pathlib import Path
from copy import deepcopy
import io,json,os,subprocess,sys,tempfile,zipfile
import uuid
from lxml import etree as E
from PIL import Image,ImageOps
import pypdfium2 as pdfium
from focus_preview import _PDFIUM_LOCK

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
NS={'w':W}
ALLOWED={'abstract':{'.doc','.docx','.pdf','.png','.jpg','.jpeg'},
         'figure':{'.pdf','.png','.jpg','.jpeg'},'specification':{'.doc','.docx','.pdf'}}

def _word_job(plan,folder):
    plan['result']=str(folder/('result-'+uuid.uuid4().hex+'.json'))
    job=folder/('plan-'+uuid.uuid4().hex+'.json');job.write_text(json.dumps(plan,ensure_ascii=False),'utf-8-sig')
    script=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'grant_annex.ps1'
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),str(job)],
                          capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180,
                          creationflags=0x08000000 if os.name=='nt' else 0)
    if not Path(plan['result']).is_file():raise ValueError('Chưa ghép được tệp đính kèm. Anh kiểm tra Microsoft Word và đóng hộp thoại Word nếu có.')
    status=json.loads(Path(plan['result']).read_text('utf-8-sig'))
    if not status.get('ok'):raise ValueError(status.get('error') or 'Chưa ghép được nội dung đính kèm.')
    if result.returncode:raise ValueError('Microsoft Word chưa lưu xong bản ghép tài liệu.')
    return status

def _prepared_word(source,folder):
    source=Path(source)
    if source.suffix.lower()=='.doc':
        converted=folder/('converted-'+uuid.uuid4().hex+'.docx')
        _word_job({'mode':'convert','input':str(source),'output':str(converted)},folder)
        source=converted
    prefix='SoftIP'+uuid.uuid4().hex[:10]
    with zipfile.ZipFile(source) as z:parts={n:z.read(n) for n in z.namelist()};infos=z.infolist()
    styles=E.fromstring(parts['word/styles.xml'])
    ids={s.get('{'+W+'}styleId'):prefix+s.get('{'+W+'}styleId') for s in styles.findall('w:style',NS)}
    normal=next((s for s in styles.findall('w:style',NS) if s.get('{'+W+'}styleId')=='Normal'),None)
    if normal is not None:
        for parent,defaults in [('rPr','rPrDefault/rPr'),('pPr','pPrDefault/pPr')]:
            props=normal.find('w:'+parent,NS)
            if props is None:props=E.SubElement(normal,'{'+W+'}'+parent)
            default=styles.find('w:docDefaults/'+ '/'.join('w:'+x for x in defaults.split('/')),NS)
            if default is not None:
                for item in default:
                    if props.find(item.tag) is None:props.append(deepcopy(item))
    theme={}
    if 'word/theme/theme1.xml' in parts:
        a={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
        t=E.fromstring(parts['word/theme/theme1.xml'])
        for key in ('major','minor'):
            latin=t.find('.//a:'+key+'Font/a:latin',a)
            if latin is not None:theme[key]=latin.get('typeface')
    parts['word/styles.xml']=E.tostring(styles,xml_declaration=True,encoding='UTF-8',standalone=True)
    for name,payload in list(parts.items()):
        if not name.startswith('word/') or not name.endswith('.xml'):continue
        root=E.fromstring(payload)
        for node in root.iter():
            local=E.QName(node).localname
            if node.tag=='{'+W+'}style':
                node.set('{'+W+'}styleId',ids[node.get('{'+W+'}styleId')]);node.attrib.pop('{'+W+'}default',None);node.set('{'+W+'}customStyle','1')
                label=node.find('w:name',NS)
                if label is not None:label.set('{'+W+'}val',prefix+' '+label.get('{'+W+'}val',''))
            elif local in ('pStyle','rStyle','tblStyle','basedOn','next','link','styleLink','numStyleLink'):
                value=node.get('{'+W+'}val')
                if value in ids:node.set('{'+W+'}val',ids[value])
            if node.tag=='{'+W+'}rFonts':
                for key in ('ascii','hAnsi','eastAsia','cs'):
                    attr='{'+W+'}'+key+'Theme';value=node.get(attr,'');font=theme.get('major' if value.startswith('major') else 'minor')
                    if value and font:node.set('{'+W+'}'+key,font);node.attrib.pop(attr,None)
        if name=='word/document.xml' and 'Normal' in ids:
            for paragraph in root.iter('{'+W+'}p'):
                props=paragraph.find('w:pPr',NS)
                if props is None:props=E.Element('{'+W+'}pPr');paragraph.insert(0,props)
                if props.find('w:pStyle',NS) is None:
                    style=E.Element('{'+W+'}pStyle');style.set('{'+W+'}val',ids['Normal']);props.insert(0,style)
        parts[name]=E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
    output=folder/(prefix+'.docx')
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
        for info in infos:z.writestr(info,parts[info.filename])
    return str(output)

def validate_attachment(path,role):
    path=Path(path);suffix=path.suffix.lower()
    if role not in ALLOWED or suffix not in ALLOWED[role]:
        raise ValueError('Định dạng tệp đính kèm chưa được hỗ trợ cho mục này.')
    if not 0<path.stat().st_size<=100*1024*1024:raise ValueError('Tệp đính kèm trống hoặc quá 100 MB.')
    if suffix=='.pdf':
        with _PDFIUM_LOCK,pdfium.PdfDocument(str(path)) as doc:
            pages=len(doc)
        if not pages or pages>300:raise ValueError('PDF đính kèm cần có từ 1 đến 300 trang.')
        if role!='specification' and pages!=1:raise ValueError('Tệp tóm tắt hoặc hình công bố cần là PDF một trang.')
    elif suffix=='.docx':
        with zipfile.ZipFile(path) as doc:
            if sum(x.file_size for x in doc.infolist())>200*1024*1024:raise ValueError('Tệp Word đính kèm quá lớn sau khi giải nén.')
            E.fromstring(doc.read('word/document.xml'))
    elif suffix=='.doc':
        if path.read_bytes()[:8]!=bytes.fromhex('D0CF11E0A1B11AE1'):raise ValueError('Tệp DOC đính kèm không đúng định dạng Word.')
    else:
        with Image.open(path) as image:image.verify()

def _picture_pages(path):
    path=Path(path)
    if path.suffix.lower()=='.pdf':
        with _PDFIUM_LOCK,pdfium.PdfDocument(str(path)) as doc:
            for page in doc:
                bitmap=page.render(scale=1.8)
                try:yield bitmap.to_pil().convert('RGB')
                finally:bitmap.close();page.close()
    else:
        with Image.open(path) as image:yield ImageOps.exif_transpose(image).convert('RGB')

def _snippet(path,*,text='',image=None,max_height=9.2,caption=''):
    from docx import Document
    from docx.shared import Inches,Pt
    d=Document();s=d.sections[0];s.page_width=Inches(8.27);s.page_height=Inches(11.69)
    s.left_margin=s.right_margin=Inches(.79);s.top_margin=s.bottom_margin=Inches(.79)
    style=d.styles['Normal'];style.font.name='Times New Roman';style.font.size=Pt(12)
    style.paragraph_format.space_after=Pt(6);style.paragraph_format.line_spacing=1.15
    if text:
        for line in text.strip().splitlines():d.add_paragraph(line)
    if image:
        for i,picture in enumerate(_picture_pages(image)):
            if i:d.add_page_break()
            factor=min(6.45/picture.width,max_height/picture.height)
            buffer=io.BytesIO();picture.save(buffer,format='PNG');buffer.seek(0)
            p=d.add_paragraph();p.alignment=1;p.paragraph_format.space_after=Pt(0)
            p.add_run().add_picture(buffer,width=Inches(picture.width*factor),height=Inches(picture.height*factor))
        if caption:
            p=d.add_paragraph(caption);p.alignment=1
    d.save(path)
    return str(path)

def _bookmark(name,ident,page_break=False):
    p=E.Element('{'+W+'}p');pr=E.SubElement(p,'{'+W+'}pPr')
    if page_break:E.SubElement(pr,'{'+W+'}pageBreakBefore')
    spacing=E.SubElement(pr,'{'+W+'}spacing')
    for key,value in [('before','0'),('after','0'),('line','20'),('lineRule','exact')]:spacing.set('{'+W+'}'+key,value)
    a=E.SubElement(p,'{'+W+'}bookmarkStart');a.set('{'+W+'}id',str(ident));a.set('{'+W+'}name',name)
    b=E.SubElement(p,'{'+W+'}bookmarkEnd');b.set('{'+W+'}id',str(ident))
    return p

def append_annex(output,data,attachments):
    attachments=attachments or {}
    text=str(data.abstract_text or '').strip()
    if not text and not attachments:return
    if data.grant_type!='invention':raise ValueError('Các tệp tóm tắt và bản mô tả hiện dùng cho Granting sáng chế.')
    if text and attachments.get('abstract'):raise ValueError('Anh chọn nhập tóm tắt hoặc đính kèm tệp tóm tắt, không dùng cả hai cùng lúc.')
    for role,path in attachments.items():validate_attachment(path,role)
    with tempfile.TemporaryDirectory(prefix='softip_grant_annex_') as folder:
        folder=Path(folder);operations=[]
        abstract=attachments.get('abstract');figure=attachments.get('figure');spec=attachments.get('specification')
        if abstract:
            path=str(abstract) if Path(abstract).suffix.lower() in ('.doc','.docx') else _snippet(folder/'abstract.docx',image=abstract,max_height=5.3 if figure else 9.1)
            operations.append({'bookmark':'SOFTIP_ABSTRACT','file':path})
        elif text:
            operations.append({'bookmark':'SOFTIP_ABSTRACT','file':_snippet(folder/'abstract.docx',text=text)})
        if figure:
            try:height=float(str(data.figure_max_cm or '9.5').replace(',','.'))
            except ValueError:raise ValueError('Chiều cao hình cần là số từ 1 đến 20 cm.')
            if not 1<=height<=20:raise ValueError('Chiều cao hình cần từ 1 đến 20 cm.')
            operations.append({'bookmark':'SOFTIP_FIGURE','file':_snippet(folder/'figure.docx',image=figure,max_height=height/2.54,caption=data.figure_caption)})
        if spec:
            path=str(spec) if Path(spec).suffix.lower() in ('.doc','.docx') else _snippet(folder/'specification.docx',image=spec,max_height=9.05)
            operations.append({'bookmark':'SOFTIP_SPECIFICATION','file':path})
        for operation in operations:
            operation['file']=_prepared_word(operation['file'],folder)
        with zipfile.ZipFile(output) as z:parts={n:z.read(n) for n in z.namelist()};infos=z.infolist()
        doc=E.fromstring(parts['word/document.xml']);body=doc.find('w:body',NS);final=body.find('w:sectPr',NS)
        # The last blank section is page 3, reserved for the abstract and figure.
        last=final.getprevious()
        if last is not None and last.tag=='{'+W+'}p' and not last.xpath('.//w:t|.//w:sectPr',namespaces=NS):body.remove(last)
        for name,ident in [('SOFTIP_ABSTRACT',50001),('SOFTIP_FIGURE',50002),('SOFTIP_SUMMARY_END',50003)]:
            body.insert(list(body).index(final),_bookmark(name,ident))
        if spec:
            pagebreak=E.Element('{'+W+'}p');run=E.SubElement(pagebreak,'{'+W+'}r')
            E.SubElement(run,'{'+W+'}br').set('{'+W+'}type','page')
            body.insert(list(body).index(final),pagebreak)
            body.insert(list(body).index(final),_bookmark('SOFTIP_SPECIFICATION',50004))
        parts['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
        with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as z:
            for info in infos:z.writestr(info,parts[info.filename])
        _word_job({'output':str(Path(output).resolve()),'patent_no':data.patent_no,'operations':operations,'has_specification':bool(spec)},folder)
