"""Label/INID-based extraction. No document-specific dates or serial numbers."""
from __future__ import annotations
import re
from datetime import datetime
from pdf_reader import PdfPage, clean_text, fold_text, IPC_PATTERN, normalize_ipc, normalize_wo, _row_text
from title_ocr import reviewed_title


LABELS = {
    'patent_no':'Số bằng', 'application_no':'Số đơn', 'title_vn':'Tên sáng chế tiếng Việt',
    'title_en':'Tên tiếng Anh', 'grant_date_numeric':'Ngày cấp', 'filing_date_numeric':'Ngày nộp đơn',
    'owner_name':'Chủ bằng', 'owner_address':'Địa chỉ chủ bằng', 'inventors':'Tác giả',
    'inventor_addresses':'Địa chỉ tác giả', 'decision_no':'Số quyết định',
    'ipc_edition':'Phiên bản IPC', 'application_publication_date':'Ngày công bố đơn',
    'patent_publication_date':'Ngày công bố bằng', 'priority_date_numeric':'Ngày ưu tiên',
}
TRANSLATIONS = {
    'QUAT TRAN':('QUẠT TRẦN','CEILING FAN'),
    'MAY CAT MONG DUNG CHO CAC TAM CO HINH DANG DAC BIET':
        ('MÁY CẮT MỘNG DÙNG CHO CÁC TẤM CÓ HÌNH DẠNG ĐẶC BIỆT',
         'TENONING MACHINE FOR SPECIAL-SHAPED PLATES'),
}
# Diacritics verified directly against the supplied INID (54) page. Match the
# complete title only; never restore accents by guessing individual words.
REVIEWED_TITLES = [
    'KẾT CẤU LẮP DÙNG ĐỂ LẮP MÔ TƠ DÙNG CHO MÁY LỌC KHÔNG KHÍ, '
    'MÁY LỌC KHÔNG KHÍ CÓ KẾT CẤU NÀY VÀ PHƯƠNG PHÁP LẮP MÔ TƠ DÙNG CHO '
    'MÁY LỌC KHÔNG KHÍ SỬ DỤNG KẾT CẤU NÀY',
]
MARKER = re.compile(r'\((11|12|19|21|22|24|28|30|43|45|51|54|62|67|71|72|73|74|85|86|87)\)')
INID_LABELS = {
    '11': r'SO BANG|PATENT NO',
    '21': r'SO DON\s*:|APPLICATION (?:NO|NUMBER)',
    '22': r'NGAY NOP DON|FILING DATE',
    '30': r'DON UU TIEN|PRIORITY',
    '43': r'NGAY CONG BO DON|APPLICATION PUBLICATION',
    '45': r'NGAY CONG BO VAN BANG|PATENT PUBLICATION',
    '62': r'SO DON GOC CUA DON TACH',
    '67': r'SO DON GOC CUA DON CHUYEN DOI',
    '71': r'CHU BANG|NGUOI NOP DON|PATENT OWNER',
    '73': r'CHU BANG|PATENT OWNER',
    '85': r'NGAY VAO GIAI DOAN QUOC GIA|NATIONAL PHASE',
    '86': r'SO DON PCT|PCT APPLICATION',
    '87': r'SO CONG BO (?:DON )?PCT|PCT PUBLICATION',
}


def compact(text):
    return re.sub(r'\s+', ' ', text).strip()


def find(pattern, text, flags=re.I):
    match = re.search(pattern, fold_text(text), flags)
    return text[match.start(1):match.end(1)].strip() if match else ''


def after_label(text):
    """Only strip the leading field label, never colons inside a title/address."""
    lines = text.strip().splitlines()
    if not lines:
        return ''
    first = lines[0]
    if ':' in first:
        lines[0] = first.split(':', 1)[1].strip()
    else:
        labels = r'^(?:Danh sach tac gia|Inventor\(s\)|Inventors?|Chu Bang doc quyen|Patent Owner|Ten sang che|Title of invention)\s*'
        m = re.match(labels, fold_text(first), re.I)
        if m:
            lines[0] = first[m.end():]
    return '\n'.join(lines).strip().lstrip('© ').strip()


def _field_blocks(text):
    # Native PDF text and OCR are both line-preserving. Separating INID (24)
    # from (11) also handles two fields printed side-by-side on the same row.
    text = clean_text(text)
    markers = list(MARKER.finditer(text))
    blocks = {}
    for index, marker in enumerate(markers):
        end = markers[index+1].start() if index+1 < len(markers) else len(text)
        blocks[marker[1]] = text[marker.end():end].strip()
    return blocks


def _has_inid_label(code, value):
    return re.match(INID_LABELS[code], compact(fold_text(value)), re.I) is not None


def detached_inid_codes(text, blocks=None):
    """Detect code-only OCR lines that were separated from their printed row."""
    if blocks is None:
        blocks = _field_blocks(text)
    standalone = re.findall(r'(?m)^[ \t]*\((\d{2})\)[ \t]*$', text)
    return {code for code in standalone if code in INID_LABELS
            and not _has_inid_label(code, blocks.get(code, ''))}


def field_blocks(page):
    blocks = _field_blocks(page.text)
    if not page.method.startswith('ocr'):
        return blocks
    detached = detached_inid_codes(page.text, blocks)
    if not detached:
        return blocks
    # A second render can group the code with its label. If it does not, try
    # the original coordinates. Never replace a correctly grouped section.
    alternatives = [_field_blocks(page.ocr_layout_text)]
    if page.words:
        alternatives.append(_field_blocks(_row_text(page.words)))
    for code in detached:
        blocks[code] = next((candidate[code] for candidate in alternatives
                             if _has_inid_label(code, candidate.get(code, ''))), '')
    return blocks


def cover_block(text, start, end):
    plain = fold_text(text)
    match = re.search(start, plain, re.I)
    if not match:
        return ''
    tail = text[match.end():]
    stop = re.search(end, fold_text(tail), re.I)
    return tail[:stop.start()].strip() if stop else ''


def date_value(text):
    plain = fold_text(text)
    match = re.search(r'(?<!\d)(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{4})(?!\d)', plain)
    if not match:
        match = re.search(r'ngay\s*(\d{1,2})\s*thang\s*(\d{1,2})\s*nam\s*(\d{4})', plain, re.I)
    if not match:
        return ''
    day, month, year = map(int, match.groups())
    try:
        return datetime(year, month, day).strftime('%d/%m/%Y')
    except ValueError:
        return ''


def owner_parts(text):
    text = after_label(text)
    country = re.search(r'\([A-Z]{2}\)', text)
    if country:
        return compact(text[:country.end()]), compact(text[country.end():])
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (lines[0], compact(' '.join(lines[1:]))) if lines else ('','')


def inventor_parts(text):
    names, addresses = [], []
    for line in after_label(text).splitlines():
        line = line.strip()
        if not line:
            continue
        numbered = re.match(r'^\s*(?:\d+[.)]|\(\d+\))\s*(.+)', line)
        country = re.search(r'\([A-Z]{2}\)\s*$', line)
        if numbered or country:
            names.append(numbered[1].strip() if numbered else line)
            addresses.append('')
        elif names:
            addresses[-1] = compact(addresses[-1] + ' ' + line)
        else:
            # Unnumbered names without a country are retained, with a warning
            # from the caller: the document may not expose a clear separator.
            names.append(line)
            addresses.append('')
    return names, addresses


def is_design_grant(pages: list[PdfPage]) -> bool:
    if len(pages)<2:return False
    cover=clean_text(pages[0].text)
    blocks=field_blocks(pages[1])
    return bool(re.search(r'\b3\s*[-–]\s*\d{4}\s*[-–]\s*\d{4,6}\b',blocks.get('21','')) or re.search(r'KIEU\s+DANG\s+CONG\s+NGHIEP',fold_text(cover).upper()))


def parse_pages(pages: list[PdfPage], source_pdf='', reader_warnings=()) -> dict:
    if len(pages) < 2:
        raise ValueError('PDF cấp bằng cần có đủ trang 1 và trang 2.')
    page1, page2 = pages[:2]
    cover = clean_text(page1.text)
    blocks = field_blocks(page2)
    if is_design_grant(pages):
        raise ValueError('Anh chọn Granting → Kiểu dáng công nghiệp để đọc bằng kiểu dáng này.')
    data = {'source_pdf':str(source_pdf), 'ocr_text_page1':cover, 'ocr_text_page2':page2.text,
            'warnings':list(reader_warnings), 'review_fields':[]}

    def warn(field, message):
        data['warnings'].append(message)
        if field not in data['review_fields']:
            data['review_fields'].append(field)

    def choose(field, value, fallback=''):
        data[field] = value or fallback
        if value and fallback and compact(fold_text(value)).upper() != compact(fold_text(fallback)).upper():
            warn(field, f'{LABELS.get(field,field)} khác nhau giữa trang 2 ({value}) và trang 1 ({fallback}); đang dùng trang 2, anh kiểm tra lại.')
        return data[field]

    def date_field(field, code, fallback=''):
        raw = blocks.get(code, '')
        result = date_value(raw)
        if re.search(r'\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{4}', raw) and not result:
            warn(field, f'{LABELS.get(field,field)} không hợp lệ trong bản nhận dạng; cần nhập lại từ PDF.')
        return choose(field, result, fallback)

    app_cover = find(r'So don\s*:\s*([12]\s*-\s*\d{4}\s*-\s*\d{5})', cover)
    app = choose('application_no', find(r'\b([12]-\d{4}-\d{5})\b', blocks.get('21','')), app_cover)
    data['grant_type'] = 'utility_solution' if app.startswith('2-') or re.search(r'GIAI PHAP HUU', fold_text(cover).upper()) else 'invention'
    choose('patent_no', find(r'\b(\d{3,8})\b', after_label(blocks.get('11',''))), find(r'(?m)^So\s*:\s*(\d{3,8})\b', cover))
    date_field('grant_date_numeric','24', date_value(cover_block(cover,r'Quyet dinh',r'cua Cuc|Co hieu luc')))
    filing_cover = find(r'Ngay nop don\s*:\s*([^\n]+)',cover)
    date_field('filing_date_numeric','22',date_value(filing_cover))
    date_field('application_publication_date','43')
    date_field('patent_publication_date','45')
    date_field('priority_date_numeric','30')

    title = compact(after_label(blocks.get('54','')))
    title_cover = compact(cover_block(cover,r'Ten sang che\s*:',r'Chu Bang|Patent Owner'))
    title = choose('title_vn',title,title_cover)
    prior_reviewed = next((t for t in REVIEWED_TITLES if compact(fold_text(t)).upper()==compact(fold_text(title)).upper()),None)
    if prior_reviewed:
        title = data['title_vn'] = prior_reviewed
    approved = TRANSLATIONS.get(compact(fold_text(title)).upper())
    if not approved:
        canonical, english = reviewed_title(title)
        if english:
            approved = canonical, english
    data['title_en'] = approved[1] if approved else ''
    if approved:
        data['title_vn'] = approved[0]
    elif title:
        warn('title_en','Tên tiếng Anh chưa có bản dịch đã xác nhận; anh nhập bản dịch trước khi xuất Word.')

    owner, address = owner_parts(blocks.get('73',blocks.get('71','')))
    cover_owner, cover_address = owner_parts(cover_block(cover,r'Chu Bang doc quyen\s*:',r'So don\s*:'))
    if owner.count('(') != owner.count(')') and cover_owner and cover_owner.count('(') == cover_owner.count(')'):
        warn('owner_name', f'Tên chủ bằng ở trang 2 bị lỗi dấu ngoặc ({owner}); đang dùng trang 1, anh kiểm tra lại.')
        owner, address = cover_owner, cover_address
    choose('owner_name',owner,cover_owner)
    choose('owner_address',address,cover_address)
    data['inventors'], data['inventor_addresses'] = inventor_parts(blocks.get('72',''))
    if any(not address for address in data['inventor_addresses']):
        warn('inventor_addresses','Có tác giả chưa đọc được địa chỉ; app không tự lấy địa chỉ chủ bằng để điền thay.')

    decisions = []
    for text in (page2.text,cover):
        m = re.search(r'\b(\d{3,8})\s*/\s' + r'*Q[DĐ]\s*-\s*SHTT\s*[.]?\s*([I¡iJlL]?[Pp])?\b',text,re.I)
        if m:
            suffix = m[2] or ''
            decisions.append(m[1]+'/QĐ-SHTT'+('.IP' if len(suffix)==2 else ('.'+suffix.upper() if suffix else '')))
    data['decision_no'] = next((x for x in decisions if x.endswith('.IP')), decisions[0] if decisions else '')
    if data['decision_no'] and not data['decision_no'].endswith('.IP'):
        warn('decision_no','Phần đuôi số quyết định chưa rõ; anh kiểm tra ký hiệu trên PDF gốc.')
    priority = after_label(blocks.get('30',''))
    priority_match = re.search(r'([A-Z0-9][A-Z0-9./-]*)\s+\d{1,2}[/.-]\d{1,2}[/.-]\d{4}\s+[A-Z]{2}\b', priority, re.I)
    data['priority_no'] = priority_match[1] if priority_match else ''
    if priority and not data['priority_no']:
        warn('priority_no', 'Chưa đọc rõ số đơn ưu tiên; anh kiểm tra mục (30) trên PDF.')
    data['priority_country'] = find(r'\d{4}\s+([A-Z]{2})\b',priority)
    data['gazette_a'] = find(r'(?:tap|Part)\s*A\s*:\s*(\d+)',blocks.get('43',''))
    data['gazette_b'] = find(r'(?:tap|Part)\s*B\s*:\s*(\d+)',blocks.get('45',''))
    ipc = blocks.get('51','')
    data['ipc_class'] = '; '.join(dict.fromkeys(normalize_ipc(match[0]) for match in re.finditer(IPC_PATTERN, ipc)))
    data['ipc_edition'] = find(r'IPC\s*(20\d{2}[.]\d{2})\b',ipc)
    if not data['ipc_edition']:
        warn('ipc_edition','Chưa đọc rõ phiên bản IPC in nhỏ; để trống, không tự gán năm.')
    counts = blocks.get('28','')
    for field, pattern in [('claims_count',r'(?:So diem yeu cau bao ho|Number of claims?)\s*[:(s) ]*\s*(\d+)'),
                           ('independent_claims',r'(?:So diem doc lap|Independent claims?)\s*[: ]*\s*(\d+)'),
                           ('spec_pages',r'(?:So trang mo ta|Number of pages?)\s*[: ]*\s*(\d+)')]:
        data[field] = find(pattern,counts)
    data['representative'] = compact(after_label(blocks.get('74','')))
    for field, code in (('divisional_application_no','62'), ('converted_application_no','67')):
        data[field] = find(r'\b([12]-\d{4}-\d{5})\b', blocks.get(code,''))
    data['national_phase_date'] = date_value(blocks.get('85',''))
    data['pct_application_no'] = find(r'\b(PCT\s*/\s*[A-Z]{2}\s*\d{4}\s*/\s*\d{4,8})\b', blocks.get('86',''))
    data['pct_application_no'] = re.sub(r'\s+', '', data['pct_application_no'])
    data['pct_filing_date'] = date_value(blocks.get('86',''))
    wo = find(r'\b(WO\s*/?\s*\d{4}\s*/\s*\d{4,8})\b', blocks.get('87',''))
    data['pct_publication_no'] = normalize_wo(wo) if wo else ''
    data['pct_publication_date'] = date_value(blocks.get('87',''))
    for field in ('patent_no','application_no','grant_date_numeric','filing_date_numeric','title_vn','owner_name','inventors'):
        if not data.get(field):
            warn(field,f'Chưa đọc được {LABELS[field].lower()}; anh bổ sung theo PDF gốc.')
    if any(page.method.startswith('ocr') for page in pages):
        for field in ('patent_no','application_no','grant_date_numeric','filing_date_numeric',
                      'title_vn','owner_name','owner_address','inventors','inventor_addresses','ipc_edition'):
            if field not in data['review_fields']:
                data['review_fields'].append(field)
    return data
