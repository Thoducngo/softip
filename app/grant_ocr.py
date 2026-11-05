"""Vietnamese/English offline OCR of grant pages 1-2 only."""
from __future__ import annotations
import json
import os
import re
from datetime import datetime
from pathlib import Path
import subprocess
import sys
import tempfile
import pypdfium2 as pdfium
from PIL import ImageOps
from pdf_reader import PdfPage, PdfReadError, _ocr_bundled_image, _render_ocr_page, clean_text, read_pdf_pages


def _recover_title(document, result, size, runtime, folder):
    """Read only INID 54 at higher resolution with the Vietnamese model."""
    from difflib import SequenceMatcher
    from grant_parser import field_blocks, after_label, compact
    from pdf_reader import fold_text
    from title_ocr import read_zoomed_title, reviewed_title
    marker = next((w for w in result['words'] if w['text'].strip() == '(54)'), None)
    if marker is None:
        return
    stops = [w['top'] for w in result['words'] if
             re.fullmatch(r'\(\d{2}\)', w['text'].strip()) and w['top'] > marker['bottom']]
    if not stops:
        return
    width, height, pxwidth, pxheight = size
    top = max(0, marker['top'] * height/pxheight - 7)
    bottom = min(stops) * height/pxheight - 3
    if not 10 < bottom-top < height*.35:
        return
    x0 = max(0, marker['x0'] * width/pxwidth - 3)
    block = field_blocks(PdfPage(result['text'],[],width,height)).get('54','')
    if not re.search(r'Ten sang che\s*:', fold_text(block), re.I):
        return
    old = compact(after_label(block))
    if not old:
        return
    words = [{**word, 'x0':word['x0'] * width/pxwidth, 'x1':word['x1'] * width/pxwidth,
              'top':word['top'] * height/pxheight, 'bottom':word['bottom'] * height/pxheight}
             for word in result['words']]
    candidate = read_zoomed_title(document, 1, PdfPage(result['text'], words, width, height, 'ocr-vie'), old)
    if candidate:
        title, _ = reviewed_title(candidate, corroborated_ocr=True)
        result['text'] = re.sub(r'(\(54\))[\s\S]*?(?=\(\d{2}\)|$)',
                                lambda m: m[1]+' Tên sáng chế: '+title+'\n\n', result['text'], count=1)
        return
    page = document[1]
    try:
        paths = []
        for scale, threshold in ((3,None),(6,170)):
            bitmap = page.render(scale=scale)
            try:
                image = bitmap.to_pil().convert('L')
                crop = ImageOps.expand(image.crop(tuple(round(v*scale) for v in
                           (x0,top,width-8,bottom))), border=35, fill=255)
                if threshold is not None:
                    crop = crop.point(lambda value: 0 if value<threshold else 255)
                path = Path(folder)/f'title-{scale}.png';crop.save(path);paths.append(path)
            finally:
                bitmap.close()
    finally:
        page.close()
    process = subprocess.run([str(runtime/'node.exe'),str(runtime/'recognize.cjs'),'--title',*map(str,paths)],
                             capture_output=True,text=True,encoding='utf-8',errors='replace',
                             creationflags=0x08000000 if os.name=='nt' else 0,timeout=40)
    if process.returncode:
        return
    candidates=[]
    for item in json.loads(process.stdout):
        match=re.search(r'Ten sang che\s*:\s*',fold_text(item['text']),re.I)
        if not match:
            continue
        title=compact(item['text'][match.end():])
        if (float(item.get('confidence',0))>=60 and .85*len(old)<=len(title)<=1.2*len(old)
                and SequenceMatcher(None,fold_text(old).upper(),fold_text(title).upper()).ratio()>=.96):
            candidates.append((sum(ord(c)>127 for c in title),float(item['confidence']),title))
    if candidates:
        title=max(candidates)[2]
        result['text']=re.sub(r'(\(54\))[\s\S]*?(?=\(\d{2}\)|$)',lambda m:m[1]+' Tên sáng chế: '+title+'\n\n',result['text'],count=1)


def _recover_ipc_edition(document, result, size, runtime, folder):
    """Read the small superscript again; never repair digits by guessing."""
    if re.search(r'\bIPC\s*20\d{2}\.\d{2}', result['text']):
        return
    marker = next((w for w in result['words'] if w['text'].upper() == 'IPC'), None)
    if marker is None:
        return
    width, height, pxwidth, pxheight = size
    scale = 6
    page=document[1]
    bitmap=page.render(scale=scale)
    try:
        image=bitmap.to_pil().convert('L')
        x0=marker['x0']*width/pxwidth
        x1=marker['x1']*width/pxwidth
        top=marker['top']*height/pxheight
        bottom=marker['bottom']*height/pxheight
        box=tuple(round(v*scale) for v in (max(0,x0-4),max(0,top-12),min(width,x1+65),min(height,bottom+6)))
        crop=ImageOps.expand(image.crop(box),border=30,fill=255)
        paths=[]
        for threshold in (None,200):
            path=Path(folder)/f'ipc-crop-{threshold}.png'
            variant=crop if threshold is None else crop.point(lambda level: 255 if level>threshold else 0)
            variant.save(path); paths.append(path)
    finally:
        bitmap.close();page.close()
    process=subprocess.run([str(runtime/'node.exe'),str(runtime/'recognize.cjs'),*map(str,paths)],
                           capture_output=True,text=True,encoding='utf-8',errors='replace',
                           creationflags=0x08000000 if os.name=='nt' else 0,timeout=30)
    if process.returncode:
        return
    candidates=set()
    for item in json.loads(process.stdout):
        for word in item['words']:
            m=re.fullmatch(r'(20\d{2})\.(0[1-9]|1[0-2])[:;]?',word['text'])
            if m and float(word.get('confidence',0))>=65 and int(m[1])<=datetime.now().year+1:
                candidates.add(m[1]+'.'+m[2])
    if len(candidates)==1:
        edition=candidates.pop()
        result['text']=re.sub(r'\bIPC[^\n:]{0,24}:','IPC '+edition+':',result['text'],count=1)


def read_grant_pages(source: Path) -> tuple[list[PdfPage], list[str]]:
    # Reuse the native text reader without performing Windows OCR first.
    import pdf_reader
    pages, warnings = read_pdf_pages(source, 'granting', max_pages=2, ocr_enabled=False, allow_empty=True)
    from invitation_core import invitation_application
    from granting_core import InvitationDetected
    from filing_identity import application_kind
    application = invitation_application('\n'.join(page.text for page in pages))
    if application:
        raise InvitationDetected(application_kind(application))
    if len(pages) < 2:
        if not any(page.text.strip() for page in pages):
            notice_pages, _ = read_pdf_pages(source, 'invitation', max_pages=1)
            application = invitation_application('\n'.join(page.text for page in notice_pages))
            if application:
                raise InvitationDetected(application_kind(application))
        raise PdfReadError('PDF cấp bằng cần có đủ trang 1 và trang 2. Nếu đây là thông báo nộp phí, anh mở Invitation.')
    if len(pages) == 2 and all(pdf_reader._quality(page.text, 'granting') >= 25 for page in pages):
        return pages, warnings
    runtime = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'ocr_runtime'
    node = runtime / 'node.exe'
    if not node.exists():
        raise PdfReadError('Không tìm thấy bộ OCR tiếng Việt đi kèm SoftIP.')
    document = pdfium.PdfDocument(str(source))
    layout_text = ''
    try:
        if len(document) < 2:
            raise PdfReadError('PDF cấp bằng cần có đủ trang 1 và trang 2.')
        dimensions = []
        with tempfile.TemporaryDirectory(prefix='softip_grant_vi_') as folder:
            paths = []
            for index in (0, 1):
                page = document[index]
                width, height = page.get_size()
                bitmap = page.render(scale=4.0)
                image = bitmap.to_pil().convert('RGB')
                bitmap.close()
                page.close()
                # Remove light security backgrounds while retaining dark printed text.
                image = ImageOps.grayscale(image)
                if index == 0:
                    image = image.point(lambda level: 0 if level < 150 else 255)
                path = Path(folder) / f'grant-page-{index+1}.png'
                image.save(path)
                paths.append(path)
                dimensions.append((width, height, image.width, image.height))
            result = subprocess.run([str(node), str(runtime / 'recognize.cjs'), *map(str, paths)],
                                    capture_output=True, text=True, encoding='utf-8', errors='replace',
                                    creationflags=0x08000000 if os.name == 'nt' else 0, timeout=150)
            if result.returncode:
                raise PdfReadError('Bộ OCR tiếng Việt chưa đọc được PDF này; vui lòng dùng bản scan rõ hơn.')
            recognized = json.loads(result.stdout)
            from grant_parser import detached_inid_codes
            if detached_inid_codes(clean_text(recognized[1]['text'])):
                try:
                    image, _, _, dpi = _render_ocr_page(document, 1, 'granting')
                    alternate = Path(folder) / 'grant-layout-300.png'
                    ImageOps.grayscale(image).save(alternate, dpi=(dpi, dpi))
                    retry = _ocr_bundled_image(alternate)
                    if retry.get('confidence', 0) >= 65:
                        layout_text = clean_text(retry['text'])
                except (OSError, ValueError, PdfReadError, pdfium.PdfiumError):
                    # The original OCR and its coordinates remain usable.
                    pass
            try:
                _recover_title(document, recognized[1], dimensions[1], runtime, folder)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
            try:
                _recover_ipc_edition(document, recognized[1], dimensions[1], runtime, folder)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                # A failed detail pass must not discard successfully read pages.
                pass
    finally:
        document.close()
    output = []
    for index, (result, size) in enumerate(zip(recognized, dimensions)):
        width, height, pxwidth, pxheight = size
        words = [{**word, 'x0':word['x0'] * width/pxwidth, 'x1':word['x1'] * width/pxwidth,
                  'top':word['top'] * height/pxheight, 'bottom':word['bottom'] * height/pxheight} for word in result['words']]
        page = PdfPage(clean_text(result['text']), words, width, height, 'ocr-vie')
        if index == 1:
            page.ocr_layout_text = layout_text
        if len(pages) > index and pdf_reader._quality(pages[index].text, 'granting') >= 25:
            page = pages[index]
        output.append(page)
    warnings.append('Đã nhận dạng trang 1–2 bằng OCR tiếng Việt/Anh trên máy. Vui lòng đối chiếu các trường được đánh dấu trước khi xuất.')
    return output, warnings
