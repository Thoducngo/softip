"""Extract the printed, possibly obscured barcode from a classic design grant."""
from collections import defaultdict
from io import BytesIO
from pathlib import Path
import pypdfium2 as pdfium
from PIL import ImageOps


def source_classic_barcode_png(source):
    """Return a faithful colour crop, or empty bytes if no bars are detected."""
    scale=3
    document=pdfium.PdfDocument(str(Path(source)))
    try:
        page=document[0]
        try:
            bitmap=page.render(scale=scale)
            try:image=bitmap.to_pil().convert('RGB')
            finally:bitmap.close()
        finally:page.close()
    finally:document.close()
    left=int(image.width*.05);top=int(image.height*.72)
    gray=ImageOps.grayscale(image).crop((left,top,int(image.width*.50),int(image.height*.95)))
    pixels=gray.load();groups=defaultdict(list)
    for x in range(gray.width):
        start=None
        for y in range(gray.height+1):
            dark=y<gray.height and pixels[x,y]<135
            if dark and start is None:start=y
            elif not dark and start is not None:
                if 5*scale<=y-start<=45*scale:
                    groups[(round(start/(3*scale)),round(y/(3*scale)))].append((x,start,y))
                start=None
    candidates=[]
    for bars in groups.values():
        xs=sorted(set(item[0] for item in bars))
        runs=1+sum(b-a>1 for a,b in zip(xs,xs[1:]))
        mean_height=sum(b-a for _,a,b in bars)/len(bars)
        if runs>=14 and xs[-1]-xs[0]>30*scale and mean_height>=12*scale:
            candidates.append((runs,len(xs),bars))
    if not candidates:return b''
    bars=max(candidates,key=lambda item:(item[0],item[1]))[2]
    # Include both ribbon-covered ends, but never alter the source pixels.
    box=(max(0,left+min(x for x,_,_ in bars)-25*scale),
         max(0,top+min(a for _,a,_ in bars)-4*scale),
         min(image.width,left+max(x for x,_,_ in bars)+25*scale),
         min(image.height,top+max(b for _,_,b in bars)+4*scale))
    out=BytesIO();image.crop(box).save(out,format='PNG');return out.getvalue()
