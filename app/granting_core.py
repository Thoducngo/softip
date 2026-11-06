from __future__ import annotations
from output_paths import check_output_paths, new_export_folder

import html
import os
import re
import sys
import tempfile
import unicodedata
import uuid
import zipfile
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable



class GrantingError(RuntimeError):
    pass


class DesignGrantDetected(GrantingError):
    """The uploaded grant belongs to the industrial-design workspace."""
    pass

class InvitationDetected(GrantingError):
    """The document is a fee notice, not an issued patent."""
    def __init__(self, kind):
        self.kind = kind
        super().__init__('Đã nhận diện thông báo mời nộp phí cấp bằng. Anh mở Invitation để xử lý hồ sơ.')


MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


@dataclass
class GrantData:
    source_pdf: str = ""
    grant_type: str = "invention"
    patent_no: str = ""
    decision_no: str = ""
    grant_date_numeric: str = ""
    grant_date_long: str = ""
    application_no: str = ""
    filing_date_numeric: str = ""
    filing_date_long: str = ""
    divisional_application_no: str = ""
    converted_application_no: str = ""
    national_phase_date: str = ""
    pct_application_no: str = ""
    pct_filing_date: str = ""
    pct_publication_no: str = ""
    pct_publication_date: str = ""
    title_vn: str = ""
    title_en: str = ""
    owner_name: str = ""
    owner_address: str = ""
    priority_no: str = ""
    priority_date_numeric: str = ""
    priority_country: str = ""
    application_publication_date: str = ""
    gazette_a: str = ""
    patent_publication_date: str = ""
    gazette_b: str = ""
    inventors: list[str] = field(default_factory=list)
    inventor_addresses: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    review_fields: list[str] = field(default_factory=list)
    representative: str = "HAVIP CO., LTD."
    ipc_edition: str = ""
    ipc_class: str = ""
    claims_count: str = ""
    independent_claims: str = ""
    spec_pages: str = ""
    recipient_name: str = "Global IP Southeast Asia Pte Ltd."
    recipient_address_line1: str = "Suite 2B-1, Level 21, Block 2B, Plaza Sentral, Jalan"
    recipient_address_line2: str = "Stesen Sentral 5, KL Sentral, 50470 Kuala Lumpur."
    recipient_address_line3: str = ""
    recipient_telephone_label: str = "Tel"
    recipient_telephone: str = "+603-78765050"
    recipient_facsimile_label: str = "Fax"
    recipient_facsimile: str = ""
    recipient_email_label: str = "Email"
    recipient_email: str = "postoffice@gip-asean.com"
    recipient_website_label: str = "Website"
    recipient_website: str = ""
    recipient_attention: str = "Ms. Wong"
    yr_ref: str = ""
    or_ref: str = ""
    report_date: str = ""
    prepared_by: str = "Duc Ngo Tho"
    signatory_name: str = "Do Thi My Lien/Ms."
    signatory_title: str = "Director, Patent Attorney"
    ocr_text_page1: str = ""
    ocr_text_page2: str = ""
    abstract_text: str = ""
    figure_caption: str = ""
    figure_max_cm: str = "9.5"


def _resource_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _templates_dir() -> Path:
    return _resource_dir() / "templates"


def _ascii_key(value: str) -> str:
    value = unicodedata.normalize("NFD", value)
    value = "".join(ch for ch in value if unicodedata.category(ch) != "Mn")
    value = value.upper().replace("Đ", "D")
    return re.sub(r"[^A-Z0-9]+", " ", value).strip()


def _compact(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _long_date(value: str) -> str:
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value.strip())
    if not match:
        return value.strip()
    day, month, year = (int(part) for part in match.groups())
    if month < 1 or month > 12:
        return value.strip()
    return f"{day:02d} {MONTHS[month - 1]} {year}"


def _long_date_us(value: str) -> str:
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value.strip())
    if not match:
        return value.strip()
    day, month, year = (int(part) for part in match.groups())
    if month < 1 or month > 12:
        return value.strip()
    return f"{MONTHS[month - 1]} {day:02d}, {year}"


def _today_long() -> str:
    now = datetime.now()
    return f"{now.day:02d} {MONTHS[now.month - 1]} {now.year}"


def parse_grant_pdf(pdf_path: str | os.PathLike[str]) -> GrantData:
    source = Path(pdf_path).resolve()
    if not source.exists():
        raise GrantingError(f"Không tìm thấy PDF: {source}")
    try:
        from grant_ocr import read_grant_pages
        from grant_parser import parse_pages, is_design_grant
        pages, warnings = read_grant_pages(source)
        if is_design_grant(pages):
            raise DesignGrantDetected('Đã nhận diện bằng kiểu dáng công nghiệp. Anh chọn Granting → Kiểu dáng công nghiệp để đọc hồ sơ.')
        values = parse_pages(pages, str(source), warnings)
        values['grant_date_long'] = _long_date(values['grant_date_numeric'])
        values['filing_date_long'] = _long_date(values['filing_date_numeric'])
        values['report_date'] = _today_long()
        return GrantData(**values)
    except GrantingError:
        raise
    except Exception as exc:
        raise GrantingError(f"Không đọc được PDF cấp bằng: {exc}") from exc


TEXT_NODE_PATTERN = re.compile(r"(<w:t(?:\s[^>]*)?>)(.*?)(</w:t>)", re.DOTALL)


def _patch_text_nodes(xml_bytes: bytes, replacements: dict[int, str]) -> bytes:
    text = xml_bytes.decode("utf-8")
    index = -1

    def replace(match: re.Match[str]) -> str:
        nonlocal index
        index += 1
        if index not in replacements:
            return match.group(0)
        escaped = html.escape(str(replacements[index]), quote=False)
        escaped = escaped.replace("\n", '</w:t><w:br/><w:t xml:space="preserve">')
        opening = re.sub(r'\sxml:space="[^"]*"', '', match.group(1))
        opening = opening[:-1] + ' xml:space="preserve">'
        return f"{opening}{escaped}{match.group(3)}"

    patched = TEXT_NODE_PATTERN.sub(replace, text)
    if replacements and max(replacements) > index:
        raise GrantingError("Mẫu report không còn đúng cấu trúc dự kiến.")
    return patched.encode("utf-8")


def _patch_tokens(xml_bytes: bytes, values: dict[str, str]) -> bytes:
    text = xml_bytes.decode("utf-8")

    def replace(match: re.Match[str]) -> str:
        content = html.unescape(match.group(2))
        for key, value in values.items():
            content = content.replace("{{" + key + "}}", str(value or ""))
        escaped = html.escape(content, quote=False).replace("\n", "</w:t><w:br/><w:t>")
        return f"{match.group(1)}{escaped}{match.group(3)}"

    return TEXT_NODE_PATTERN.sub(replace, text).encode("utf-8")


def _compact_inventor_paragraph(xml_bytes: bytes) -> bytes:
    """Keep the template paragraph but make the inventor block compact and left-aligned."""
    text = xml_bytes.decode("utf-8")
    pattern = re.compile(
        r'(<w:p\b[^>]*w14:paraId="4666EA2C"[^>]*>.*?</w:p>)',
        flags=re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        raise GrantingError("Không tìm thấy vùng danh sách tác giả trong mẫu bằng tiếng Anh.")
    paragraph = match.group(1)
    paragraph = re.sub(
        r'<w:jc\s+w:val="[^"]+"\s*/>',
        '<w:jc w:val="left"/>',
        paragraph,
        count=1,
    )
    if "<w:spacing " not in paragraph:
        paragraph = paragraph.replace(
            "<w:pPr>",
            '<w:pPr><w:spacing w:before="0" w:after="0" w:line="276" w:lineRule="auto"/>',
            1,
        )
    paragraph = re.sub(r'<w:sz\s+w:val="\d+"\s*/>', '<w:sz w:val="24"/>', paragraph)
    paragraph = re.sub(r'<w:szCs\s+w:val="\d+"\s*/>', '<w:szCs w:val="24"/>', paragraph)

    # The supplied template contains ten visually blank paragraphs after the
    # inventor list in the same table cell.  Word lays those out as a large
    # white gap before item (74), so discard only paragraphs that are truly
    # empty while preserving any later non-empty/template content.
    cell_end = text.find("</w:tc>", match.end())
    if cell_end < 0:
        raise GrantingError("Không tìm thấy ô danh sách tác giả trong mẫu bằng tiếng Anh.")
    cell_tail = text[match.end() : cell_end]

    def remove_empty_paragraph(candidate: re.Match[str]) -> str:
        value = candidate.group(0)
        visible_text = "".join(
            html.unescape(item.group(2)) for item in TEXT_NODE_PATTERN.finditer(value)
        ).strip()
        has_nontext_content = any(
            marker in value
            for marker in ("<w:drawing", "<w:object", "<w:pict", "<w:fldChar", "<w:instrText")
        )
        return value if visible_text or has_nontext_content else ""

    cell_tail = re.sub(
        r"<w:p\b[^>]*>.*?</w:p>",
        remove_empty_paragraph,
        cell_tail,
        flags=re.DOTALL,
    )
    return (
        text[: match.start()] + paragraph + cell_tail + text[cell_end:]
    ).encode("utf-8")


def _compact_utility_inventor_block(xml_bytes: bytes, inventors: str) -> bytes:
    """Replace the sample inventor rows while retaining the supplied paragraph design."""
    text = xml_bytes.decode("utf-8")
    paragraphs = list(re.finditer(r"<w:p\b[^>]*>.*?</w:p>", text, flags=re.DOTALL))

    def visible(match: re.Match[str]) -> str:
        return _compact(
            "".join(html.unescape(item.group(2)) for item in TEXT_NODE_PATTERN.finditer(match.group(0)))
        )

    label_index = next(
        (index for index, match in enumerate(paragraphs) if "List of inventors" in visible(match)),
        -1,
    )
    representative_index = next(
        (
            index
            for index, match in enumerate(paragraphs)
            if index > label_index and visible(match).startswith("(74)")
        ),
        -1,
    )
    if label_index < 0 or representative_index <= label_index + 1:
        raise GrantingError("Không tìm thấy vùng danh sách tác giả trong mẫu giải pháp hữu ích.")

    inventor_paragraph = paragraphs[label_index + 1].group(0)
    first = True

    def replace_text(match: re.Match[str]) -> str:
        nonlocal first
        value = inventors if first else ""
        first = False
        escaped = html.escape(value, quote=False).replace("\n", "</w:t><w:br/><w:t>")
        return f"{match.group(1)}{escaped}{match.group(3)}"

    inventor_paragraph = TEXT_NODE_PATTERN.sub(replace_text, inventor_paragraph)
    if "<w:pPr>" not in inventor_paragraph:
        inventor_paragraph = inventor_paragraph.replace(
            ">", "><w:pPr></w:pPr>", 1
        )
    if re.search(r'<w:jc\s+w:val="[^"]+"\s*/>', inventor_paragraph):
        inventor_paragraph = re.sub(
            r'<w:jc\s+w:val="[^"]+"\s*/>',
            '<w:jc w:val="left"/>',
            inventor_paragraph,
        )
    else:
        inventor_paragraph = inventor_paragraph.replace(
            "<w:pPr>", '<w:pPr><w:jc w:val="left"/>', 1
        )
    if "<w:spacing " in inventor_paragraph:
        inventor_paragraph = re.sub(
            r"<w:spacing\b[^>]*/>",
            '<w:spacing w:before="0" w:after="0" w:line="276" w:lineRule="auto"/>',
            inventor_paragraph,
            count=1,
        )
    else:
        inventor_paragraph = inventor_paragraph.replace(
            "<w:pPr>",
            '<w:pPr><w:spacing w:before="0" w:after="0" w:line="276" w:lineRule="auto"/>',
            1,
        )
    inventor_paragraph = re.sub(r'<w:sz\s+w:val="\d+"\s*/>', '<w:sz w:val="24"/>', inventor_paragraph)
    inventor_paragraph = re.sub(r'<w:szCs\s+w:val="\d+"\s*/>', '<w:szCs w:val="24"/>', inventor_paragraph)

    start = paragraphs[label_index + 1].start()
    end = paragraphs[representative_index].start()
    return (text[:start] + inventor_paragraph + text[end:]).encode("utf-8")


def _copy_and_patch_docx(
    template: Path,
    output: Path,
    *,
    node_replacements: dict[str, dict[int, str]] | None = None,
    token_values: dict[str, str] | None = None,
    part_transformers: dict[str, Callable[[bytes], bytes]] | None = None,
    media_replacements: dict[str, bytes] | None = None,
) -> None:
    node_replacements = node_replacements or {}
    token_values = token_values or {}
    part_transformers = part_transformers or {}
    media_replacements = media_replacements or {}
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(uuid.uuid4().hex[:16] + ".tmp")
    try:
        with zipfile.ZipFile(template, "r") as source, zipfile.ZipFile(temp, "w") as target:
            for info in source.infolist():
                payload = source.read(info.filename)
                if info.filename in node_replacements:
                    payload = _patch_text_nodes(payload, node_replacements[info.filename])
                if token_values and info.filename.endswith(".xml"):
                    payload = _patch_tokens(payload, token_values)
                if info.filename in part_transformers:
                    payload = part_transformers[info.filename](payload)
                if info.filename in media_replacements:
                    payload = media_replacements[info.filename]
                target.writestr(info, payload)
        os.replace(temp, output)
    finally:
        if temp.exists():
            temp.unlink()


def _inventors_text(data: GrantData) -> str:
    lines = []
    for index, inventor in enumerate(data.inventors, 1):
        lines.append(f"{index}. {inventor}")
        if index <= len(data.inventor_addresses) and data.inventor_addresses[index-1]:
            lines.append(data.inventor_addresses[index-1])
    return "\n".join(lines)


def _english_values(data: GrantData) -> dict[str, str]:
    return {
        "PREPARED_BY": data.prepared_by,
        "REPORT_DATE": data.report_date,
        "PATENT_NO": data.patent_no,
        "TITLE_EN": data.title_en.upper(),
        "OWNER_NAME": data.owner_name,
        "OWNER_ADDRESS": data.owner_address,
        "APPLICATION_NO": data.application_no,
        "FILING_DATE_NUMERIC": data.filing_date_numeric,
        "CLAIMS_COUNT": data.claims_count,
        "INDEPENDENT_CLAIMS": data.independent_claims,
        "SPEC_PAGES": data.spec_pages,
        "DECISION_NO": data.decision_no,
        "GRANT_DATE_LONG": data.grant_date_long or _long_date(data.grant_date_numeric),
        "GRANT_DATE_NUMERIC": data.grant_date_numeric,
        "PRIORITY_NO": data.priority_no,
        "PRIORITY_DATE_NUMERIC": data.priority_date_numeric,
        "PRIORITY_COUNTRY": data.priority_country,
        "APPLICATION_PUBLICATION_DATE": data.application_publication_date,
        "GAZETTE_A": data.gazette_a,
        "PATENT_PUBLICATION_DATE": data.patent_publication_date,
        "GAZETTE_B": data.gazette_b,
        "INVENTORS": _inventors_text(data),
        "REPRESENTATIVE": data.representative,
        "IPC_EDITION": data.ipc_edition,
        "IPC_CLASS": data.ipc_class,
    }


def _bracketed_ipc_edition(edition: str) -> str:
    edition = edition.strip().removeprefix("[").removesuffix("]").strip()
    return f"[{edition}]" if edition else ""


def _patent_bibliography_layout(payload: bytes, data: GrantData) -> bytes:
    """Fill the original empty value cells; compact only blank header lines."""
    text = _compact_inventor_paragraph(payload).decode('utf-8')
    values = {
        'Original application of the divisional application': data.divisional_application_no,
        'Original application of the converted application': data.converted_application_no,
        'Date of national phase entry of the PCT application': data.national_phase_date,
        'PCT application No.': data.pct_application_no,
        'PCT filing date': data.pct_filing_date,
        'PCT publication No.': data.pct_publication_no,
        'PCT publication date': data.pct_publication_date,
    }
    def visible(xml):
        return _compact(''.join(html.unescape(m.group(2)) for m in TEXT_NODE_PATTERN.finditer(xml)))
    def fill_row(match):
        row = match.group(0)
        if '(19)' in visible(row):
            row = re.sub(r'<w:trHeight\b[^>]*/>', '', row, count=1)
        cells = list(re.finditer(r'<w:tc\b[^>]*>.*?</w:tc>', row, re.S))
        for i in range(len(cells)-2, -1, -1):
            value = values.get(visible(cells[i].group(0)).removesuffix(":"))
            if not value:
                continue
            target = cells[i+1]
            cell = target.group(0)
            if visible(cell):
                raise GrantingError('Ô dữ liệu PCT trong mẫu bằng không còn trống như dự kiến.')
            run = '<w:r><w:rPr><w:sz w:val="24"/></w:rPr><w:t xml:space="preserve">'+html.escape(value)+'</w:t></w:r>'
            if '</w:p>' in cell:
                cell=cell.replace('</w:p>',run+'</w:p>',1)
            else:
                cell=re.sub(r'<w:p\b([^>]*)/>',r'<w:p\1>'+run+'</w:p>',cell,count=1)
            row=row[:target.start()]+cell+row[target.end():]
        return row
    text=re.sub(r'<w:tr\b[^>]*>.*?</w:tr>',fill_row,text,flags=re.S)
    # Include the empty separator above the page-2 header, after the cover section.
    start=text.find('</w:sectPr>')
    end=text.find('Granted under Decision',start)
    if start>=0 and end>start:
        header=text[start:end]
        def compact_blank(m):
            p=m.group(0)
            if visible(p) or any(t in p for t in ('<w:drawing','<w:pict','<w:object','<w:br','<w:sectPr','<w:fldChar')):
                return p
            spacing='<w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>'
            if '<w:pPr>' in p:
                p=re.sub(r'<w:spacing\b[^>]*/>','',p)
                p=p.replace('<w:pPr>','<w:pPr>'+spacing,1)
            else:
                p=p.replace('>','><w:pPr>'+spacing+'</w:pPr>',1)
            return p
        header=re.sub(r'<w:p\b[^>]*>.*?</w:p>',compact_blank,header,flags=re.S)
        text=text[:start]+header+text[end:]
    # Newly inserted PCT values and inventor runs follow the approved page-2 size.
    # Cover typography stays as supplied in the original template.
    from lxml import etree as E
    root = E.fromstring(text.encode('utf-8'))
    ns = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
    body = root.find('w:body', ns)
    ipc_edition = _bracketed_ipc_edition(data.ipc_edition)
    edition_run = None
    in_bibliography = False
    for child in body:
        if child.find('.//w:sectPr', ns) is not None:
            if in_bibliography:
                break
            in_bibliography = True
            continue
        if not in_bibliography:
            continue
        if child.xpath('w:tr/w:tc/w:p/w:r/w:t[.="Registration No.:"]', namespaces=ns):
            # Give the short labels room for the colon without widening the table.
            width_attr, value_attr = (f'{{{ns["w"]}}}{name}' for name in ('w', 'val'))
            grid = child.findall('w:tblGrid/w:gridCol', ns)
            width_changes = [0, 0, 0, 110, 90, -200, 0, 0, 0, 0, 0]
            for column, change in zip(grid, width_changes, strict=True):
                column.set(width_attr, str(int(column.get(width_attr)) + change))
            for row in child.findall('w:tr', ns):
                start_column = 0
                for cell in row.findall('w:tc/w:tcPr', ns):
                    span = cell.find('w:gridSpan', ns)
                    end_column = start_column + (int(span.get(value_attr)) if span is not None else 1)
                    change = sum(width_changes[start_column:end_column])
                    if change:
                        width = cell.find('w:tcW', ns)
                        width.set(width_attr, str(int(width.get(width_attr)) + change))
                    start_column = end_column
        for run in child.iter('{'+ns['w']+'}r'):
            props = run.find('w:rPr', ns)
            if props is None:
                props = E.Element('{'+ns['w']+'}rPr'); run.insert(0, props)
            for superscript in list(props.findall('w:vertAlign', ns)):
                props.remove(superscript)
            for tag in ('sz', 'szCs'):
                item = props.find('w:'+tag, ns)
                if item is None: item = E.SubElement(props, '{'+ns['w']+'}'+tag)
                item.set('{'+ns['w']+'}val', '23')
            if ipc_edition and run.findtext('w:t', namespaces=ns) == ipc_edition:
                paragraph = ''.join(run.getparent().xpath('w:r/w:t/text()', namespaces=ns))
                if paragraph == 'IPC ' + ipc_edition:
                    edition_run = run
    if ipc_edition:
        if edition_run is None:
            raise GrantingError('Không tìm thấy ô phiên bản IPC trong mẫu bằng tiếng Anh.')
        props = edition_run.find('w:rPr', ns)
        colon_run = E.Element(f"{{{ns['w']}}}r")
        colon_run.append(deepcopy(props))
        E.SubElement(colon_run, f"{{{ns['w']}}}t").text = ':'
        edition_run.addnext(colon_run)
        E.SubElement(props, f"{{{ns['w']}}}vertAlign").set(f"{{{ns['w']}}}val", 'superscript')
    return E.tostring(root, xml_declaration=True, encoding='UTF-8', standalone=True)


def _generate_utility_english(data: GrantData, output: Path) -> None:
    template = _templates_dir() / "Utility_Solution_Patent_Registration_EN_Template.docx"
    if not template.exists():
        raise GrantingError("Không tìm thấy mẫu Utility Solution Patent English đi kèm app.")

    decision_en = data.decision_no.replace("QĐ", "QD").replace("QÐ", "QD")
    grant_date_us = _long_date_us(data.grant_date_numeric)
    filing_date_us = _long_date_us(data.filing_date_numeric)
    priority = "   ".join(
        item for item in (data.priority_no, data.priority_date_numeric, data.priority_country) if item
    )
    ipc_edition = _bracketed_ipc_edition(data.ipc_edition)
    nodes = {
        7: data.patent_no,
        8: "",
        10: data.title_en.upper(),
        13: data.owner_name,
        14: data.owner_address,
        16: "",
        20: data.application_no,
        21: "",
        22: "",
        23: "",
        24: "",
        25: "",
        27: filing_date_us,
        28: "",
        29: "",
        30: "",
        36: data.claims_count,
        40: data.spec_pages,
        41: "",
        45: decision_en,
        46: "",
        47: "",
        48: "",
        49: "",
        50: "",
        54: grant_date_us,
        55: "",
        61: '2-',
        62: '',
        63: data.patent_no.zfill(7),
        64: "",
        79: '2-',
        80: '',
        81: data.patent_no.zfill(7),
        82: "",
        88: decision_en,
        89: "",
        90: "",
        91: "",
        95: grant_date_us + " ",
        96: "",
        104: "Registration No.: ",
        105: data.patent_no,
        106: "",
        109: "Application No.: ",
        110: data.application_no,
        111: "",
        112: "",
        113: "",
        114: "",
        115: "",
        116: "",
        117: "",
        123: data.grant_date_numeric,
        124: "",
        125: "",
        126: "",
        127: "",
        128: "",
        129: "",
        132: data.filing_date_numeric,
        133: "",
        134: "",
        135: "",
        136: "",
        137: '(62)  Original application of the divisional application: '+data.divisional_application_no,
        138: '(67)  Original application of the converted application: '+data.converted_application_no,
        139: '',
        140: '',
        142: 'The date of national phase entry of the PCT application: '+data.national_phase_date,
        143: '',
        144: '(86)  PCT application No.: '+data.pct_application_no,
        147: 'PCT filing date: '+data.pct_filing_date,
        148: '(87) PCT publication No.: '+data.pct_publication_no,
        149: '                 PCT publication date: '+data.pct_publication_date,
        150: "(30) Priority application No.:" + (("   " + priority) if priority else ""),
        157: data.application_publication_date,
        158: "",
        159: "",
        160: "",
        161: "",
        162: "",
        167: data.gazette_a,
        170: ": " + data.patent_publication_date if data.patent_publication_date else ":",
        171: "",
        172: "",
        177: data.gazette_b,
        185: data.owner_name,
        187: data.owner_address,
        190: "",
        210: "  Representative: ",
        211: "",
        212: data.representative,
        214: data.title_en.upper(),
        215: "(51) IPC application" + (" " if ipc_edition else ""),
        216: ipc_edition,
        217: "",
        218: "",
        220: data.ipc_class,
        222: data.claims_count,
        224: (
            "Number of independent claims: "
            + data.independent_claims
            + "   Page number of the specification: "
        ),
        225: data.spec_pages,
        226: "",
    }
    inventors = _inventors_text(data)
    _copy_and_patch_docx(
        template,
        output,
        node_replacements={"word/document.xml": nodes},
        part_transformers={
            "word/document.xml": lambda payload: _compact_utility_inventor_block(payload, inventors)
        },
        media_replacements=_safe_barcode(template, data, '4933', 'word/media/image3.png'),
    )


def _safe_barcode(template: Path, data: GrantData, sample_number: str, media_name: str) -> dict[str, bytes]:
    # Copy the actual printed barcode from this dossier, including on the cover.
    if data.source_pdf and Path(data.source_pdf).is_file():
        from grant_barcode import source_barcode_png
        try:
            return {media_name: source_barcode_png(data.source_pdf)}
        except (ValueError, OSError) as exc:
            raise GrantingError(str(exc)) from exc
    if data.patent_no == sample_number:
        return {}
    raise GrantingError('Cần PDF bằng gốc để giữ đúng mã vạch trong bản Word.')


def _generate_utility_report(data: GrantData, output: Path) -> None:
    template = _templates_dir() / "Utility_Solution_Report_Grant_Template.docx"
    if not template.exists():
        raise GrantingError("Không tìm thấy mẫu Utility Solution Report on grant đi kèm app.")

    grant_date = data.grant_date_long or _long_date(data.grant_date_numeric)
    day_month = " ".join(grant_date.split()[:2]) if grant_date else ""
    address_tail = "\n".join(
        part for part in (data.recipient_address_line2, data.recipient_address_line3) if part
    )
    contacts = []
    if data.recipient_telephone:
        contacts.append(
            ": ".join(
                part for part in (data.recipient_telephone_label, data.recipient_telephone) if part
            )
        )
    if data.recipient_facsimile:
        contacts.append(
            ": ".join(
                part for part in (data.recipient_facsimile_label, data.recipient_facsimile) if part
            )
        )
    website = ((data.recipient_website_label or 'Website') + ': ' + data.recipient_website) if data.recipient_website else ''
    if data.recipient_attention:
        website = "\n".join(part for part in (website, "Attn.: " + data.recipient_attention) if part)
    nodes = {
        21: data.recipient_name,
        22: data.recipient_address_line1,
        23: address_tail,
        24: "   ".join(contacts),
        25: (data.recipient_email_label or "Email") + ":\u00a0" if data.recipient_email else '',
        26: data.recipient_email,
        27: "",
        28: "",
        30: "",
        31: website,
        33: ("Y/R: " + data.yr_ref) if data.yr_ref else "Y/R:",
        35: ("O/R: " + data.or_ref) if data.or_ref else "O/R:",
        36: "",
        37: "",
        38: "",
        39: "",
        40: data.report_date,
        41: "",
        42: "",
        43: "",
        49: data.patent_no,
        50: "",
        56: data.application_no,
        57: "",
        58: "",
        59: "",
        72: '2-',
        73: data.patent_no.zfill(7),
        81: data.decision_no,
        82: "",
        83: "",
        84: "",
        85: "",
        86: "",
        88: grant_date + ".",
        89: "",
        91: "",
        92: "",
        93: "",
        94: "",
        95: (
            "Validity: from the grant date and remaining valid for 10 years from the "
            "filing date (the patent must be paid maintenance fee before"
        ),
        97: day_month + " every year).",
        98: "",
        99: "",
        105: data.signatory_name,
        106: data.signatory_title,
        107: "",
        108: "",
        109: "",
        111: data.signatory_name,
        112: data.signatory_title,
        113: "",
        114: "",
        115: "",
        119: data.patent_no,
        129: data.patent_no,
    }
    for index in range(136, 145):
        nodes[index] = ""
    def contact_xml(payload):
        # Attention is ordinary text, never a link to the sample recipient's website.
        text=payload.decode('utf-8')
        def plain(match):
            value=match.group(1)
            value=re.sub(r'<w:rStyle\b[^>]*w:val="Hyperlink"[^>]*/>', '', value)
            value=re.sub(r'<w:color\b[^>]*/>|<w:u\b[^>]*/>', '', value)
            return value
        return re.sub(r'<w:hyperlink\b[^>]*r:id="rId12"[^>]*>(.*?)</w:hyperlink>', plain, text, flags=re.S).encode('utf-8')
    def contact_rels(payload):
        text=payload.decode('utf-8')
        from urllib.parse import quote
        email='mailto:'+quote(data.recipient_email.replace(';',','),safe='@,.')
        def update(match):
            relationship=match.group(0)
            if re.search(r'Id="rId(?:10|11)"',relationship):
                relationship=re.sub(r'Target="[^"]*"','Target="'+html.escape(email,quote=True)+'"',relationship)
            return relationship
        return re.sub(r'<Relationship\b[^>]*/>',update,text).encode('utf-8')
    _copy_and_patch_docx(
        template,
        output,
        node_replacements={"word/document.xml": nodes},
        part_transformers={'word/document.xml':contact_xml, 'word/_rels/document.xml.rels':contact_rels},
    )


def _generate_english(data: GrantData, output: Path) -> None:
    if data.grant_type == "utility_solution":
        _generate_utility_english(data, output)
        return
    template = _templates_dir() / "Patent_Registration_EN_Template.docx"
    if not template.exists():
        raise GrantingError("Không tìm thấy mẫu Patent Registration English đi kèm app.")
    inventors = _inventors_text(data)
    app_publication = " – ".join(
        part
        for part in (
            data.application_publication_date,
            f"Gazette Part A No. {data.gazette_a}" if data.gazette_a else "",
        )
        if part
    )
    patent_publication = " – ".join(
        part
        for part in (
            data.patent_publication_date,
            f"Gazette Part B No. {data.gazette_b}" if data.gazette_b else "",
        )
        if part
    )
    grant_date_long = data.grant_date_long or _long_date(data.grant_date_numeric)
    ipc_edition = _bracketed_ipc_edition(data.ipc_edition)
    nodes = {
        6: data.patent_no,
        8: data.title_en.upper(),
        11: data.owner_name,
        12: data.owner_address,
        15: data.application_no,
        17: data.filing_date_numeric,
        29: data.claims_count,
        34: data.spec_pages,
        37: data.decision_no,
        44: grant_date_long,
        55: data.patent_no.zfill(7),
        73: data.patent_no.zfill(7),
        75: data.decision_no,
        79: grant_date_long + ", with respect to the grant of a patent",
        84: "Registration No.:",
        85: data.patent_no,
        89: data.grant_date_numeric,
        94: "Application No.:",
        95: data.application_no,
        97: "Filing date:",
        98: data.filing_date_numeric,
        100: "Original application of the divisional application:",
        102: "Original application of the converted application:",
        104: "Date of national phase entry of the PCT application:",
        106: "PCT application No.:",
        107: "PCT filing date:",
        109: "PCT publication No.:",
        110: "PCT publication date:",
        112: "Priority application No.:",
        113: data.priority_no,
        115: data.priority_date_numeric,
        116: data.priority_country,
        118: "Application publication date:",
        119: app_publication,
        128: "Patent publication date:",
        129: patent_publication,
        136: "Owner:",
        137: data.owner_name,
        138: data.owner_address,
        141: "(s):",
        142: inventors,
        167: "Representative:",
        168: data.representative,
        172: " of invention:",
        173: data.title_en.upper(),
        175: "IPC" if ipc_edition else "IPC:",
        176: " " if ipc_edition else "",
        177: ipc_edition,
        178: data.ipc_class,
        185: "): " + data.claims_count,
        191: data.independent_claims,
        200: data.spec_pages,
    }
    for start, end in (
        (18, 23),
        (30, 30),
        (38, 42),
        (45, 48),
        (76, 77),
        (80, 82),
        (90, 92),
        (114, 114),
        (120, 126),
        (130, 134),
        (143, 165),
        (179, 180),
        (186, 186),
        (192, 192),
    ):
        for index in range(start, end + 1):
            nodes.setdefault(index, "")
    _copy_and_patch_docx(
        template,
        output,
        node_replacements={"word/document.xml": nodes},
        part_transformers={"word/document.xml": lambda payload: _patent_bibliography_layout(payload, data)},
        token_values={"PATENT_NO": data.patent_no},
        media_replacements=_safe_barcode(template, data, '58774', 'word/media/image2.png'),
    )


def _generate_report(data: GrantData, output: Path) -> None:
    if data.grant_type == "utility_solution":
        _generate_utility_report(data, output)
        return
    template = _templates_dir() / "Report_Grant_Template.docx"
    if not template.exists():
        raise GrantingError("Không tìm thấy mẫu Report on grant đi kèm app.")

    grant_date = data.grant_date_long or _long_date(data.grant_date_numeric)
    day_month = " ".join(grant_date.split()[:2]) if grant_date else ""
    address_tail = "\n".join(
        part for part in (data.recipient_address_line2, data.recipient_address_line3) if part
    )
    contact_1 = (
        ": ".join(
            part for part in (data.recipient_telephone_label, data.recipient_telephone) if part
        )
        if data.recipient_telephone
        else ""
    )
    contact_2 = (
        ": ".join(
            part for part in (data.recipient_facsimile_label, data.recipient_facsimile) if part
        )
        if data.recipient_facsimile
        else ""
    )
    contact_3_parts = []
    if data.recipient_email:
        contact_3_parts.append(
            ": ".join(part for part in (data.recipient_email_label, data.recipient_email) if part)
        )
    if data.recipient_attention:
        contact_3_parts.append("Attn.: " + data.recipient_attention)
    nodes = {
        21: data.recipient_name,
        22: data.recipient_address_line1,
        23: address_tail,
        24: contact_1,
        25: contact_2,
        26: "\n".join(contact_3_parts),
        27: ("Y/R: " + data.yr_ref) if data.yr_ref else "Y/R:",
        28: ("O/R: " + data.or_ref) if data.or_ref else "O/R:",
        29: data.report_date,
        30: "",
        35: data.patent_no,
        44: data.application_no,
        59: data.patent_no,
        68: data.decision_no,
        75: grant_date,
        82: day_month,
        91: data.signatory_name,
        92: data.signatory_title,
        105: data.patent_no,
    }
    for start, end in (
        (45, 45),
        (60, 60),
        (69, 73),
        (76, 79),
        (83, 84),
        (93, 101),
        (106, 106),
        (109, 124),
    ):
        for index in range(start, end + 1):
            nodes.setdefault(index, "")
    _copy_and_patch_docx(
        template,
        output,
        node_replacements={"word/document.xml": nodes},
    )


def validate_for_generation(data: GrantData) -> list[str]:
    required = {
        "Patent No.": data.patent_no,
        "Decision No.": data.decision_no,
        "Granting date": data.grant_date_numeric,
        "Application No.": data.application_no,
        "Filing date": data.filing_date_numeric,
        "English title": data.title_en,
        "Patent owner": data.owner_name,
        "Report date": data.report_date,
    }
    return [label for label, value in required.items() if not str(value).strip()]


def generate_documents(data: GrantData, output_dir: str | os.PathLike[str], attachments=None) -> tuple[Path, Path]:
    data = data_from_mapping(asdict(data))
    from grant_parser import date_value
    for field, label in (('grant_date_numeric','Ngày cấp'),('filing_date_numeric','Ngày nộp đơn'),
                         ('priority_date_numeric','Ngày ưu tiên'),('application_publication_date','Ngày công bố đơn'),
                         ('patent_publication_date','Ngày công bố bằng'),('national_phase_date','Ngày vào pha quốc gia'),
                         ('pct_filing_date','Ngày nộp PCT'),('pct_publication_date','Ngày công bố PCT')):
        value = str(getattr(data, field)).strip()
        if value and not date_value(value):
            raise GrantingError(label + ' không hợp lệ. Anh nhập ngày theo dạng ngày/tháng/năm.')
    missing = validate_for_generation(data)
    if missing:
        raise GrantingError("Còn thiếu dữ liệu bắt buộc: " + ", ".join(missing))
    target = Path(output_dir).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r'[<>:"/\\|?*]+', '_', data.patent_no or data.application_no or "Patent")
    check_output_paths(target, [f"{stem} Report on grant.docx", f"{stem} [EN] Patent Registration.docx"])
    report = target / f"{stem} Report on grant.docx"
    english = target / f"{stem} [EN] Patent Registration.docx"
    from grant_annex import append_annex
    # Publish only after the annex and both Word packages have been validated.
    with tempfile.TemporaryDirectory(prefix=".sg-", dir=target) as temp:
        stage = Path(temp)
        draft_report, draft_english = stage / "r.docx", stage / "e.docx"
        _generate_report(data, draft_report)
        _generate_english(data, draft_english)
        append_annex(draft_english, data, attachments)
        verify_docx_basic([draft_report, draft_english])
        created = []
        try:
            for draft, output in ((draft_report, report), (draft_english, english)):
                if os.name == "nt":
                    draft.rename(output)
                else:
                    os.link(draft, output)
                created.append(output)
        except OSError:
            for output in created:
                output.unlink()
            raise
    return report, english


def verify_docx_basic(paths: Iterable[str | os.PathLike[str]]) -> list[str]:
    summaries = []
    for raw in paths:
        path = Path(raw)
        if not path.exists() or path.stat().st_size < 5_000:
            raise GrantingError(f"File Word đầu ra không hợp lệ: {path}")
        with zipfile.ZipFile(path, "r") as package:
            bad = package.testzip()
            if bad:
                raise GrantingError(f"Gói Word bị lỗi tại {bad}: {path.name}")
            document = package.read("word/document.xml").decode("utf-8")
            if "{{" in document or "}}" in document:
                raise GrantingError(f"File Word còn sót trường mẫu: {path.name}")
            summaries.append(f"{path.name}: {path.stat().st_size:,} bytes")
    return summaries


def data_from_mapping(mapping: dict) -> GrantData:
    clean = dict(mapping)
    application_no = str(clean.get('application_no') or '').strip()
    if application_no.startswith('3-') or clean.get('grant_type') == 'industrial_design':
        raise GrantingError('Anh chọn Granting → Kiểu dáng công nghiệp để xuất bằng kiểu dáng này.')
    if application_no.startswith(('1-', '2-')):
        clean['grant_type'] = 'utility_solution' if application_no.startswith('2-') else 'invention'
    elif clean.get('grant_type', 'invention') not in {'invention','utility_solution'}:
        raise GrantingError('Loại văn bằng không hợp lệ.')
    # Numeric fields are the source of truth after an edit in the form.
    for field in ('grant_date', 'filing_date'):
        numeric = str(clean.get(field+'_numeric') or '').strip()
        clean[field+'_long'] = _long_date(numeric)
    if "recipient_telephone" not in clean and clean.get("recipient_phone"):
        clean["recipient_telephone"] = re.sub(
            r"^(?:Telephone|Tel)\s*:\s*", "", str(clean["recipient_phone"]), flags=re.IGNORECASE
        )
    if "recipient_facsimile" not in clean and clean.get("recipient_fax"):
        clean["recipient_facsimile"] = re.sub(
            r"^(?:Facsimile|Fax)\s*:\s*", "", str(clean["recipient_fax"]), flags=re.IGNORECASE
        )
    if clean.get("recipient_email"):
        clean["recipient_email"] = re.sub(
            r"^Email\s*:\s*", "", str(clean["recipient_email"]), flags=re.IGNORECASE
        )
    if isinstance(clean.get("inventors"), str):
        clean["inventors"] = [line.strip() for line in clean["inventors"].splitlines() if line.strip()]
    if isinstance(clean.get("inventor_addresses"), str):
        clean["inventor_addresses"] = [line.strip() for line in clean["inventor_addresses"].splitlines()]
    known = set(GrantData.__dataclass_fields__)
    return GrantData(**{key: value for key, value in clean.items() if key in known})


def data_as_dict(data: GrantData) -> dict:
    return asdict(data)
