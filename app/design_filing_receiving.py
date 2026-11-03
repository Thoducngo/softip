"""Read the receiving officer's independent checklist from vector PDF boxes."""
from collections import defaultdict
import pdfplumber
from pdf_reader import fold_text


def extract_receiving_checks(path):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:6]:
            text = fold_text(page.extract_text() or '').upper()
            if 'KIEM TRA DANH MUC' not in text:
                continue
            groups = defaultdict(list)
            for box in page.rects:
                width, height = box['width'], box['height']
                if (3 <= width <= 13 and 3 <= height <= 13
                        and abs(width-height) < 1.5 and box['x0'] > page.width * .6):
                    groups[round(box['x0'], 1)].append(box)
            candidates = [sorted(boxes, key=lambda box: box['top'])
                          for boxes in groups.values() if len(boxes) == 15]
            # D03 has exactly fifteen receiving checks. Do not transfer an
            # uncertain or different-layout sequence to unrelated slots.
            if len(candidates) != 1:
                return None
            result = []
            for box in candidates[0]:
                result.append(any(
                    char['text'].strip() in ('X','x','×','☒','✓','✔')
                    and box['x0'] < (char['x0']+char['x1'])/2 < box['x1']
                    and box['top'] < (char['top']+char['bottom'])/2 < box['bottom']
                    for char in page.chars))
            return result
    return None
