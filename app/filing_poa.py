"""Source-only POA checklist, shared by patent/utility and design filing."""
import re
from pdf_reader import fold_text


def _block(text):
    text=fold_text(text or '')
    match=re.search(r'VAN BAN UY QUYEN',text,re.I)
    if not match:return ''
    start=text.rfind('\n',0,match.start())+1
    end=re.search(r'TAI LIEU CHUNG MINH|TAI LIEU XAC NHAN|CO TAI LIEU BO TRO|CAM KET CUA',text[match.end():],re.I)
    return text[start:match.end()+end.start() if end else len(text)]


def _left_text(page):
    candidates=[]
    for table in getattr(page,'tables',[]) or []:
        for row in table or []:
            for cell in row or []:
                if isinstance(cell,str) and re.search('VAN BAN UY QUYEN',fold_text(cell),re.I) and re.search('BAN GOC',fold_text(cell),re.I):
                    candidates.append(cell)
    if candidates:
        # The applicant's table cell excludes the officer's independent Xs.
        return max(candidates,key=len)
    words=getattr(page,'words',[]) or []
    if words:
        width=getattr(page,'width',0) or max(w['x1'] for w in words)
        headings=[w for w in words if fold_text(w['text']).strip().upper()=='KIEM' and w['x0']>width*.55]
        cutoff=min(w['x0'] for w in headings)-8 if headings else width
        rows=[]
        for word in sorted((w for w in words if w['x0']<cutoff),key=lambda w:(w['top'],w['x0'])):
            if not rows or abs(rows[-1][0]['top']-word['top'])>3:rows.append([word])
            else:rows[-1].append(word)
        return '\n'.join(' '.join(w['text'] for w in sorted(row,key=lambda w:w['x0'])) for row in rows)
    return getattr(page,'text','')


def read_poa(pages):
    text=''
    for page in pages:
        text=_block(_left_text(page))
        if text:break
    text=re.sub('[☒☑✓✔■\uf0fd]',' X ',text)
    text=re.sub('[☐□\uf097]',' ',text)
    lines=[' '.join(line.upper().split()) for line in text.splitlines()]
    def checked(label,anywhere=False):
        prefix=r'(?:^|[ (])X[ \t]+' if anywhere else r'^X[ \t]+'
        return any(re.search(prefix+label,line) for line in lines)
    previous=re.search(r'BAN GOC DA NOP THEO DON SO\s*:\s*([123]\s*-\s*\d{4}\s*-\s*\d{5,6})',text,re.I)
    translation=re.search(r'BAN DICH TIENG VIET[^\n]*?\bGOM[ \t]+(\d+)[ \t]+TRANG',text,re.I)
    # These are independent source facts. Never infer a sub-option from Copy,
    # a parent checkbox, a written reference, or a tick in the officer's column.
    return {
        'has_power_of_attorney':checked(r'VAN BAN UY QUYEN\b'),
        'has_poa_translation':checked(r'BAN DICH TIENG VIET\b'),
        'has_poa_original':checked(r'BAN GOC(?:[ \t]*(?:X)?$|[ \t]+\((?:KY|KI)\b)'),
        'has_poa_copy':checked(r'BAN SAO(?:[ (]|$)'),
        'poa_original_will_follow':checked(r'BAN GOC SE NOP SAU\b',anywhere=True),
        'poa_original_filed_before':checked(r'BAN GOC DA NOP THEO DON SO\b'),
        'poa_original_application_no':re.sub(r'\s+','',previous[1]) if previous else '',
        'poa_translation_pages':translation[1] if translation else '',
    }
