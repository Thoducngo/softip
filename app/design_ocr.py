"""Read small design-patent fields again without guessing from a sample."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import json,os,re,subprocess,sys,tempfile
import pypdfium2 as pdfium
from PIL import ImageChops,ImageOps
from pdf_reader import clean_text,fold_text


def _normal(value):
    return re.sub(r'\s+',' ',value.replace('\u2044','/').replace('\u2215','/')).strip()


def _person(result):
    # A printed name must be a complete, well-recognized line, not a seal/title.
    lines={}
    for word in result.get('words',[]):
        lines.setdefault(word['line_id'],[]).append(word)
    people=[]
    for words in lines.values():
        value=_normal(' '.join(w['text'] for w in words)).strip(' _-.,|')
        folded=fold_text(value)
        if not re.fullmatch(r'[A-Z][a-z]+(?: [A-Z][a-z]+){1,5}',folded):continue
        if any(w in folded.lower().split() for w in ['cuc','truong','pho','office','property','vietnam','viet','nam','tue']):continue
        confidences=[float(w.get('confidence',0)) for w in words]
        if min(confidences)<55 or sum(confidences)/len(confidences)<75:continue
        people.append(folded)
    return people[-1] if people else ''


def _consensus(values):
    values=[x for x in values if x]
    counts=Counter(values)
    return next((x for x,n in counts.items() if n>=2),'')


def refine_design_fields(source,pages,data):
    """Only replace fields supported by agreeing crop passes of this PDF."""
    runtime=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'ocr_runtime'
    if not (runtime/'node.exe').is_file():return
    jobs=[];tags=[]
    def marker(code):return next((w for w in pages[1].words if w['text']==f'({code})'),None)
    document=pdfium.PdfDocument(str(source))
    try:
        with tempfile.TemporaryDirectory(prefix='softip_design_detail_') as temp:
            images={}
            def crop(label,index,box,thresholds,psm):
                if index not in images:
                    page=document[index];bitmap=page.render(scale=6)
                    try:
                        image=bitmap.to_pil().convert('RGB');r,g,b=image.split()
                        # Red stamps and purple security backgrounds are lighter
                        # in the maximum RGB channel than the black printed name.
                        images[index]=ImageChops.lighter(r,ImageChops.lighter(g,b))
                    finally:bitmap.close();page.close()
                image=images[index]
                x0,y0,x1,y1=box
                if x1<=x0 or y1<=y0:return
                bounds=(max(0,round(x0*6)),max(0,round(y0*6)),min(image.width,round(x1*6)),min(image.height,round(y1*6)))
                detail=ImageOps.expand(image.crop(bounds),border=36,fill=255)
                for threshold in thresholds:
                    path=Path(temp)/f'{label}-{threshold}.png'
                    detail.point(lambda level:255 if level>threshold else 0).save(path)
                    jobs.append({'path':str(path),'psm':psm});tags.append(label)
            if pages[0].method.startswith('ocr') and not data.get('signatory'):
                w,h=pages[0].width,pages[0].height
                crop('signatory',0,(.50*w,.78*h,.97*w,.95*h),(140,160),3)
            if len(pages)>1 and pages[1].method.startswith('ocr') and data.get('layout')=='detail':
                a,b=marker('72'),marker('74')
                if a and b and b['top']>a['bottom']:
                    crop('authors',1,(a['x0']-3,a['top']-3,pages[1].width*.96,b['top']-3),(140,180),3)
                label=marker('51')
                if label and not data.get('locarno_edition'):
                    row=[w for w in pages[1].words if abs(w['top']-label['top'])<12 and w['x0']>label['x1']]
                    edition=next((w for w in row if re.search(r'[®©]|\(\d{1,2}\)',w['text'])),None)
                    if edition:
                        crop('edition',1,(edition['x0']-3,edition['top']-5,edition['x1']+2,edition['bottom']+2),(140,180),7)
            if not jobs:return
            manifest=Path(temp)/'jobs.json';manifest.write_text(json.dumps(jobs),'utf8')
            result=subprocess.run([str(runtime/'node.exe'),str(runtime/'recognize-detail.cjs'),str(manifest)],capture_output=True,text=True,encoding='utf8',errors='replace',timeout=45,creationflags=0x08000000 if os.name=='nt' else 0)
            if result.returncode:return
            candidates={}
            for tag,item in zip(tags,json.loads(result.stdout)):candidates.setdefault(tag,[]).append(item)
            person=_consensus([_person(x) for x in candidates.get('signatory',[])])
            if person:
                data['signatory']=person;data['evidence']['signatory']='Trang 1; OCR vùng chữ ký, hai lần đọc khớp nhau'
                data['warnings']=[x for x in data['warnings'] if not x.startswith('Chưa đọc được signatory.')]
            editions=[]
            for item in candidates.get('edition',[]):
                m=re.search(r'\((\d{1,2})\)',item.get('text',''))
                if m and float(item.get('confidence',0))>=65:editions.append(m[1])
            edition=_consensus(editions)
            if edition:
                data['locarno_edition']=edition;data['evidence']['locarno_edition']='Trang 2; OCR chữ nhỏ tại mục (51), hai lần đọc khớp nhau'
                data['warnings']=[x for x in data['warnings'] if not x.startswith('Kiểm tra số phiên bản Locarno')]
            from design_core import _authors
            author_candidates=[]
            for item in candidates.get('authors',[]):
                block=re.sub(r'^.*?\(72\)[^\n]*\n','',item.get('text',''),count=1,flags=re.S)
                authors=_authors(clean_text(block.replace('\u2044','/').replace('\u2215','/')))
                if authors and float(item.get('confidence',0))>=70:author_candidates.append(authors)
            if len(author_candidates)==2:
                signatures=[json.dumps([{k:_normal(v) for k,v in a.items()} for a in authors],sort_keys=True,ensure_ascii=False) for authors in author_candidates]
                if signatures[0]==signatures[1] and [a['name'] for a in author_candidates[0]]==[a['name'] for a in data['authors']]:
                    data['authors']=author_candidates[0];data['evidence']['authors']='Trang 2; OCR vùng mục (72), hai lần đọc khớp tên và địa chỉ'
    finally:document.close()
