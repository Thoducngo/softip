"""Local, ordered industrial-design publication pictures in the existing INID 55 slot."""
from copy import deepcopy
from pathlib import Path
import base64,io,re,zipfile
from lxml import etree as E
from PIL import Image,ImageOps

MAX_IMAGES=30
MAX_IMAGE_BYTES=15*1024*1024
MAX_TOTAL_BYTES=60*1024*1024
NS={
    'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
    'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
    'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'wp':'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing',
    'pic':'http://schemas.openxmlformats.org/drawingml/2006/picture',
}
REL='http://schemas.openxmlformats.org/package/2006/relationships'
W=NS['w']

def decode_design_images(values):
    if not isinstance(values,list):raise ValueError('Danh sách ảnh kiểu dáng không hợp lệ.')
    if len(values)>MAX_IMAGES:raise ValueError('Anh chọn tối đa 30 ảnh kiểu dáng mỗi lần xuất.')
    images=[];total=0
    for index,value in enumerate(values,1):
        try:
            if not isinstance(value,str) or not re.match(r'^data:image/(png|jpeg|jpg);base64,',value):
                raise ValueError('cần là ảnh PNG hoặc JPG')
            encoded=value.split(',',1)[1]
            if len(encoded)>((MAX_IMAGE_BYTES+2)//3)*4:raise ValueError('lớn hơn 15 MB')
            raw=base64.b64decode(encoded,validate=True)
            if not raw or len(raw)>MAX_IMAGE_BYTES:raise ValueError('trống hoặc lớn hơn 15 MB')
            total+=len(raw)
            if total>MAX_TOTAL_BYTES:raise ValueError('tổng dung lượng ảnh lớn hơn 60 MB')
            with Image.open(io.BytesIO(raw)) as check:
                if check.format not in ('PNG','JPEG'):raise ValueError('cần là ảnh PNG hoặc JPG')
                if check.width*check.height>50_000_000:raise ValueError('ảnh quá lớn, anh giảm kích thước xuống dưới 50 triệu điểm ảnh')
                check.verify()
            with Image.open(io.BytesIO(raw)) as source:
                picture=ImageOps.exif_transpose(source).convert('RGBA')
                picture.thumbnail((1800,1800),Image.Resampling.LANCZOS)
                canvas=Image.new('RGBA',picture.size,'white');canvas.alpha_composite(picture)
                buffer=io.BytesIO();canvas.convert('RGB').save(buffer,format='PNG',optimize=True)
                images.append(buffer.getvalue())
        except Exception as exc:
            raise ValueError(f'Ảnh kiểu dáng thứ {index} không hợp lệ: {exc}') from exc
    return images

def replace_design_images(output,images):
    """Clone the original picture row for extra images; retain all other package parts."""
    if not images:return
    output=Path(output)
    with zipfile.ZipFile(output) as package:
        infos=package.infolist();parts={n:package.read(n) for n in package.namelist()}
    document=E.fromstring(parts['word/document.xml'])
    rels=E.fromstring(parts['word/_rels/document.xml.rels'])
    slots=document.xpath('//w:drawing//a:blip[@r:embed]',namespaces=NS)
    if len(slots)!=1:raise ValueError('Mẫu Publication kiểu dáng không còn đúng vị trí hình (55).')
    blip=slots[0];row=blip.xpath('ancestor::w:tr[1]',namespaces=NS)[0]
    if not row.xpath('./w:tc[1]//w:t[text()="(55)"]',namespaces=NS):
        raise ValueError('Không xác định được dòng hình (55) trong mẫu Publication kiểu dáng.')
    prototype=deepcopy(row);parent=row.getparent();position=parent.index(row)
    extent=row.find('.//wp:extent',NS)
    max_width,max_height=int(extent.get('cx')),int(extent.get('cy'))
    source_id=blip.get('{'+NS['r']+'}embed')
    source_rel=next(r for r in rels if r.get('Id')==source_id)
    source_target=source_rel.get('Target')
    drawing_id=max(int(n.get('id','0')) for n in document.findall('.//wp:docPr',NS))
    used_ids={n.get('Id') for n in rels}
    for i,payload in enumerate(images):
        current=row if i==0 else deepcopy(prototype)
        properties=current.find('w:trPr',NS)
        if properties is None:properties=E.SubElement(current,'{'+W+'}trPr')
        if properties.find('w:cantSplit',NS) is None:E.SubElement(properties,'{'+W+'}cantSplit')
        if i:
            for height in properties.findall('w:trHeight',NS):properties.remove(height)
            for text in current.xpath('./w:tc[1]//w:t',namespaces=NS):text.text=''
            for node in current.iter():
                for key in list(node.attrib):
                    if key.startswith('{http://schemas.microsoft.com/office/word/2010/'):
                        del node.attrib[key]
            parent.insert(position+i,current)
            rid=f'rIdSoftIPDesignImage{i+1}'
            while rid in used_ids:rid+='x'
            used_ids.add(rid);target=f'media/softip_publication_design_{i+1}.png'
            E.SubElement(rels,'{'+REL+'}Relationship',Id=rid,Type=NS['r']+'/image',Target=target)
        else:rid=source_id;target=source_target
        parts['word/'+target]=payload
        with Image.open(io.BytesIO(payload)) as image:width,height=image.size
        scale=min(max_width/width,max_height/height)
        for size in current.xpath('.//wp:extent|.//pic:spPr/a:xfrm/a:ext',namespaces=NS):
            size.set('cx',str(round(width*scale)));size.set('cy',str(round(height*scale)))
        for image_ref in current.findall('.//a:blip',NS):image_ref.set('{'+NS['r']+'}embed',rid)
        for descriptor in current.xpath('.//wp:docPr|.//pic:cNvPr',namespaces=NS):
            descriptor.set('id',str(drawing_id+i+1));descriptor.set('name',f'Published design image {i+1}')
    parts['word/document.xml']=E.tostring(document,xml_declaration=True,encoding='UTF-8',standalone=True)
    parts['word/_rels/document.xml.rels']=E.tostring(rels,xml_declaration=True,encoding='UTF-8',standalone=True)
    temporary=output.with_suffix('.images.tmp')
    try:
        with zipfile.ZipFile(temporary,'w',zipfile.ZIP_DEFLATED) as package:
            for info in infos:package.writestr(info,parts.pop(info.filename))
            for name,payload in parts.items():package.writestr(name,payload)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
