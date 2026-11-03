"""Insert drawing pages into the retained 45341 template's own page slot."""
from copy import deepcopy
from pathlib import Path
import io,re,uuid,zipfile
from lxml import etree as E
from PIL import Image,ImageOps
from docx import Document
from docx.shared import Inches
from design_core import W,R,NS,DesignError,_text


def insert_design_drawings(parts,data,attachments):
    doc=E.fromstring(parts['word/document.xml']);body=doc.find('w:body',NS)
    nodes=list(body)
    amend=next((i for i,n in enumerate(nodes) if _text(n).strip()=='Amendment, renewal'),None)
    if amend is None:raise DesignError('Mẫu 45341 thiếu trang Amendment, renewal.')
    headings=[i for i,n in enumerate(nodes) if re.fullmatch(r'INDUSTRIAL DESIGN PATENT NO\.\s*\d+',_text(n).strip())]
    count=next((i for i,n in enumerate(nodes) if re.match(r'^Number of photographs/drawings\s*:',_text(n).strip(),re.I)),None)
    if count is None:raise DesignError('Mẫu 45341 thiếu bìa bộ ảnh/bản vẽ.')
    final_heading=max((i for i in headings if i<amend),default=-1)
    start=next((i for i in headings if count<i<final_heading),None)
    if start is None:raise DesignError('Mẫu 45341 thiếu vị trí chèn bộ hình trước trang cuối.')
    boundary=final_heading
    if boundary and not _text(nodes[boundary-1]).strip() and nodes[boundary-1].xpath('.//w:br[@w:type="page"]',namespaces=NS):boundary-=1
    if not attachments:return parts

    d=Document();sect=body.find('w:sectPr',NS)
    size=sect.find('w:pgSz',NS);margin=sect.find('w:pgMar',NS)
    width=(int(size.get('{'+W+'}w'))-int(margin.get('{'+W+'}left'))-int(margin.get('{'+W+'}right')))/1440
    height=(int(size.get('{'+W+'}h'))-int(margin.get('{'+W+'}top'))-int(margin.get('{'+W+'}bottom')))/1440-1
    for item in attachments:
        with Image.open(item['path']) as original:image=ImageOps.exif_transpose(original).convert('RGB')
        if item.get('crop_top',0):image=image.crop((0,round(image.height*item['crop_top']/100),image.width,image.height))
        ratio=min(width/image.width,height/image.height)
        buffer=io.BytesIO();image.save(buffer,format='PNG');buffer.seek(0)
        d.add_paragraph().add_run().add_picture(buffer,width=Inches(image.width*ratio),height=Inches(image.height*ratio))
    buffer=io.BytesIO();d.save(buffer);buffer.seek(0)
    header=deepcopy(nodes[start]);blank=deepcopy(nodes[start+1])
    for child in list(blank):
        if child.tag!='{'+W+'}pPr':blank.remove(child)
    pr=blank.find('w:pPr',NS)
    if pr is None:pr=E.SubElement(blank,'{'+W+'}pPr')
    for tag in ('spacing','jc'):
        for old in pr.findall('w:'+tag,NS):pr.remove(old)
    E.SubElement(pr,'{'+W+'}spacing',{'{'+W+'}before':'0','{'+W+'}after':'0'})
    E.SubElement(pr,'{'+W+'}jc',{'{'+W+'}val':'center'})
    with zipfile.ZipFile(buffer) as source:
        extra=E.fromstring(source.read('word/document.xml'))
        rels=E.fromstring(parts['word/_rels/document.xml.rels']);mapping={}
        for rel in E.fromstring(source.read('word/_rels/document.xml.rels')):
            if not rel.get('Type','').endswith('/image'):continue
            rid='rIdSoftIP'+uuid.uuid4().hex[:12];mapping[rel.get('Id')]=rid
            target='media/design-'+uuid.uuid4().hex+'.png'
            parts['word/'+target]=source.read('word/'+rel.get('Target'));rel.set('Id',rid);rel.set('Target',target);rels.append(rel)
        page_nodes=[]
        for i,picture in enumerate(extra.xpath('/w:document/w:body/w:p[.//w:drawing]',namespaces=NS)):
            page_nodes.append(deepcopy(header));paragraph=deepcopy(blank)
            for run in picture.findall('w:r',NS):paragraph.append(deepcopy(run))
            for node in paragraph.iter():
                for attr,value in list(node.attrib.items()):
                    if attr.startswith('{'+R+'}') and value in mapping:node.set(attr,mapping[value])
                if E.QName(node).localname in ('docPr','cNvPr'):node.set('id',str(10001+i))
            page_nodes.append(paragraph)
        if len(page_nodes)!=2*len(attachments):raise DesignError('Không chèn đủ các trang hình vào bản dịch.')
        for node in nodes[start:boundary]:body.remove(node)
        for i,node in enumerate(page_nodes):body.insert(start+i,node)
        parts['word/document.xml']=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
        parts['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    return parts
