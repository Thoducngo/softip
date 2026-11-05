"""Preserve a source notice's small upper-left image in its Word translation."""
from copy import deepcopy
from io import BytesIO
import uuid,zipfile
import pdfplumber
import pypdfium2 as pdfium
from lxml import etree as E

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
WP='http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'
NS={'w':W,'r':R,'wp':WP}


def source_notice_qr_png(source):
    """Copy the unique small square image in the source notice header."""
    with pdfplumber.open(source) as pdf:
        page=pdf.pages[0];width,height=float(page.width),float(page.height)
        images=[item for item in page.images
                if 20<=float(item.get('width',0))<=70 and 20<=float(item.get('height',0))<=70
                and .8<=float(item['width'])/float(item['height'])<=1.2
                and float(item['x0'])<width*.35 and float(item['top'])<height*.35]
        if len(images)!=1:return b''
        item=images[0];box=(float(item['x0']),float(item['top']),float(item['x1']),float(item['bottom']))
    scale=3;document=pdfium.PdfDocument(str(source))
    try:
        page=document[0]
        try:
            bitmap=page.render(scale=scale)
            try:image=bitmap.to_pil().convert('RGB')
            finally:bitmap.close()
        finally:page.close()
    finally:document.close()
    crop=image.crop((max(0,round((box[0]-2)*scale)),max(0,round((box[1]-2)*scale)),
                     min(image.width,round((box[2]+2)*scale)),min(image.height,round((box[3]+2)*scale))))
    out=BytesIO();crop.save(out,format='PNG');return out.getvalue()


def insert_notice_qr(doc,template,qr,is_design):
    """Add the source image on page 1, in whitespace beside the recipient."""
    if not qr:return {}
    from docx import Document
    from docx.shared import Pt
    helper=Document();helper.add_paragraph().add_run().add_picture(BytesIO(qr),width=Pt(36),height=Pt(36))
    buf=BytesIO();helper.save(buf);buf.seek(0)
    with zipfile.ZipFile(buf) as z:helper_doc=E.fromstring(z.read('word/document.xml'))
    run=deepcopy(helper_doc.xpath('//w:r[w:drawing]',namespaces=NS)[0])
    inline=run.find('.//wp:inline',NS)
    anchor=E.Element('{'+WP+'}anchor',distT='0',distB='0',distL='0',distR='0',simplePos='0',
                     relativeHeight='251658240',behindDoc='0',locked='0',layoutInCell='1',allowOverlap='1')
    E.SubElement(anchor,'{'+WP+'}simplePos',x='0',y='0')
    for axis,points in [('H',75 if is_design else 40),('V',135 if is_design else 130)]:
        pos=E.SubElement(anchor,'{'+WP+'}position'+axis,relativeFrom='page')
        E.SubElement(pos,'{'+WP+'}posOffset').text=str(points*12700)
    extent=inline.find('wp:extent',NS);anchor.append(deepcopy(extent))
    E.SubElement(anchor,'{'+WP+'}effectExtent',l='0',t='0',r='0',b='0')
    E.SubElement(anchor,'{'+WP+'}wrapNone')
    for child in inline:
        if E.QName(child).localname!='extent':anchor.append(deepcopy(child))
    inline.getparent().replace(inline,anchor)
    rid='rIdSoftIPNoticeQR'+uuid.uuid4().hex[:10]
    for node in run.iter():
        for attr in list(node.attrib):
            if attr=='{'+R+'}embed':node.set(attr,rid)
        if E.QName(node).localname in ('docPr','cNvPr'):node.set('id','920002')
    first=doc.xpath('/w:document/w:body/w:p[1]',namespaces=NS)
    if len(first)!=1:raise ValueError('Mẫu thông báo thiếu vị trí đặt mã nguồn.')
    first[0].append(run)
    with zipfile.ZipFile(template) as archive:
        rels=E.fromstring(archive.read('word/_rels/document.xml.rels'))
        content=E.fromstring(archive.read('[Content_Types].xml'))
    relns='http://schemas.openxmlformats.org/package/2006/relationships'
    E.SubElement(rels,'{'+relns+'}Relationship',Id=rid,Type=R+'/image',Target='media/softip-notice-qr.png')
    ctns=E.QName(content).namespace
    if not any(x.get('Extension')=='png' for x in content):
        E.SubElement(content,'{'+ctns+'}Default',Extension='png',ContentType='image/png')
    return {'word/media/softip-notice-qr.png':qr,
            'word/_rels/document.xml.rels':E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True),
            '[Content_Types].xml':E.tostring(content,xml_declaration=True,encoding='UTF-8',standalone=True)}
