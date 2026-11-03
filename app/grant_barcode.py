"""Extract the printed barcode from the original grant; no sample barcode reuse."""
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import pypdfium2 as pdfium
from PIL import ImageOps


def source_barcode_png(source):
    with pdfium.PdfDocument(str(Path(source))) as document:
        page=document[1]
        bitmap=page.render(scale=4)
        try:
            image=bitmap.to_pil().convert('RGB')
        finally:
            bitmap.close();page.close()
    scale=4
    # The clear INID page repeats the certificate barcode at the upper right.
    left=int(image.width*.48);top=int(image.height*.025)
    gray=ImageOps.grayscale(image).crop((left,top,int(image.width*.985),int(image.height*.25)))
    pixels=gray.load();groups=defaultdict(list)
    for x in range(gray.width):
        start=None
        for y in range(gray.height+1):
            dark=y<gray.height and pixels[x,y]<160
            if dark and start is None:start=y
            elif not dark and start is not None:
                if 12*scale<=y-start<=50*scale:
                    groups[(round(start/(2*scale)),round(y/(2*scale)))].append((x,start,y))
                start=None
    candidates=[]
    for bars in groups.values():
        xs=sorted(set(b[0] for b in bars))
        runs=1+sum(b-a>1 for a,b in zip(xs,xs[1:]))
        if runs<10 or xs[-1]-xs[0]<45*scale:continue
        candidates.append((runs,len(xs),bars))
    if not candidates:
        raise ValueError('Chưa tách được mã vạch từ PDF bằng gốc. Anh kiểm tra bản scan mã vạch.')
    bars=max(candidates,key=lambda c:(c[0],c[1]))[2]
    box=(left+min(x for x,a,b in bars)-3*scale,top+min(a for x,a,b in bars)-2*scale,
         left+max(x for x,a,b in bars)+3*scale,top+max(b for x,a,b in bars)+2*scale)
    crop=image.crop(box)
    result=BytesIO();crop.save(result,format='PNG')
    return result.getvalue()
