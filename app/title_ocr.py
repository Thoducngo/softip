"""Second-pass OCR for INID (54) with the bundled Vietnamese detail model."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile

import pypdfium2 as pdfium
from PIL import ImageFilter, ImageOps

from pdf_reader import clean_text, fold_text


# Complete phrases checked against their printed source. The folded spelling
# is used only for agreeing OCR passes, never to rewrite native PDF text.
REVIEWED_TITLES = (
    ('SƠN GIÀU KẼM GỐC NƯỚC LOẠI MỘT THÀNH PHẦN',
     'SINGLE-COMPONENT WATER-BASED ZINC-RICH PAINT'),
    ('CỔNG XẢ KHÔNG KHÍ CỦA MÁY ĐIỀU HÒA KHÔNG KHÍ VÀ '
     'MÁY ĐIỀU HÒA KHÔNG KHÍ CÓ CỔNG XẢ KHÔNG KHÍ NÀY',
     'AN AIR OUTLET OF AN AIR CONDITIONER AND AN AIR CONDITIONER COMPRISING SUCH AIR OUTLET'),
)
TITLE_LABEL = re.compile(r'^TEN (?:SANG CHE|GIAI PHAP HUU ICH|KIEU DANG CONG NGHIEP)\s*:\s*', re.I)


def _title_text(value):
    value = ' '.join(clean_text(value).split())
    label = TITLE_LABEL.match(fold_text(value))
    return value[label.end():] if label else value


def _bounds(page):
    if not page.method.startswith('ocr'):
        return None
    marker = next((word for word in page.words if word['text'] == '(54)'), None)
    if marker is None:
        return None
    following = [word['top'] for word in page.words
                 if re.fullmatch(r'\(\d{2}\)', word['text'])
                 and abs(word['x0'] - marker['x0']) < 18
                 and word['top'] >= marker['bottom']]
    limit = min(following, default=page.height)
    left = max(0, marker['x1'] + 1)
    letters = [word for word in page.words if word['x0'] >= left
               and marker['top'] - 1 <= (word['top'] + word['bottom']) / 2 < limit]
    if not letters:
        return None
    first_top = min(word['top'] for word in letters)
    previous = max((word['bottom'] for word in page.words
                    if word['x0'] >= left and word['bottom'] < first_top), default=0)
    top = max(0, first_top - 2, (previous + first_top) / 2)
    bottom = min(limit - 1, max(word['bottom'] for word in letters) + 2)
    right = min(page.width - 1, max(word['x1'] for word in letters) + 10)
    if not 8 <= bottom - top <= 110 or not 22 <= right - left <= 700:
        return None
    return left, top, right, bottom


def _agreed_title(results, original):
    base = fold_text(_title_text(original)).casefold()
    votes = Counter()
    for result in results:
        if result['confidence'] < 75:
            continue
        candidate = _title_text(result['text'])
        if candidate and (not base or fold_text(candidate).casefold() == base):
            votes[candidate] += 1
    ranked = votes.most_common(2)
    if ranked and ranked[0][1] >= 2 and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]):
        return ranked[0][0]
    return ''


def read_zoomed_title(document, index, page, original):
    """Render the title region directly at 360–576 DPI, then compare passes."""
    bounds = _bounds(page)
    if bounds is None:
        return ''
    runtime = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'ocr_runtime'
    left, top, right, bottom = bounds
    try:
        with tempfile.TemporaryDirectory(prefix='softip_title_ocr_') as folder, closing(document[index]) as source:
            width, height = source.get_size()
            paths = []
            for scale, sharpen in ((5, False), (6.5, True), (8, False)):
                scale = min(scale, 4600 / (right - left))
                crop = (left, max(0, height - bottom), max(0, width - right), top)
                with closing(source.render(scale=scale, crop=crop, grayscale=True)) as bitmap:
                    image = bitmap.to_pil().copy()
                if sharpen:
                    image = ImageOps.autocontrast(image, cutoff=.3).filter(
                        ImageFilter.UnsharpMask(radius=1.4, percent=135, threshold=2))
                path = Path(folder) / f'title-{len(paths)}.png'
                ImageOps.expand(image, border=30, fill=255).save(path, dpi=(round(scale * 72),) * 2)
                paths.append(str(path))
            process = subprocess.run([str(runtime/'node.exe'), str(runtime/'recognize.cjs'), '--detail-title', *paths],
                                     capture_output=True, text=True, encoding='utf8', errors='replace',
                                     timeout=22, creationflags=0x08000000 if sys.platform == 'win32' else 0)
            if process.returncode == 0:
                return _agreed_title(json.loads(process.stdout), original)
    except (OSError, ValueError, pdfium.PdfiumError, subprocess.TimeoutExpired):
        pass
    return ''


def reviewed_title(value, *, corroborated_ocr=False):
    key = _title_text(value).casefold()
    for vietnamese, english in REVIEWED_TITLES:
        if key == vietnamese.casefold() or (
                corroborated_ocr and fold_text(key) == fold_text(vietnamese.casefold())):
            return vietnamese, english
    return value, ''
