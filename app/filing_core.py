from __future__ import annotations

import calendar
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import zipfile
from copy import deepcopy
from ctypes import wintypes
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Iterable

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image
from lxml import etree
from pdf_reader import PdfPage, IPC_PATTERN, clean_text, fold_text, normalize_ipc, normalize_wo, read_pdf_pages
from filing_identity import current_application_number, application_kind


APPLICATION_PATTERN = re.compile(r"\b[12]-\d{4}-\d{5}\b")
DATE_PATTERN = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
TOKEN_PATTERN = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*]+')
OLE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")


class FilingError(RuntimeError):
    pass


class DesignFilingRequired(FilingError):
    """A design declaration must not be processed by the patent templates."""


def is_design_filing(page_texts: list[str]) -> bool:
    # Inspect form headings, not filenames or incidental references to another case.
    for text in page_texts[:2]:
        folded = re.sub(r"\s+", " ", fold_text(text)).upper()
        if re.search(r"(?:DANG KY|TEN|YEU CAU CAP BANG DOC QUYEN)\s+KIEU DANG CONG NGHIEP", folded):
            return True
    return False


@dataclass
class FilingData:
    source_pdf: str = ""
    application_no: str = ""
    application_type: str = "Patent"
    hard_copy_requested: bool = False
    filing_date: str = ""
    or_ref: str = ""
    pct_application_no: str = ""
    pct_filing_date: str = ""
    pct_publication_no: str = ""
    pct_publication_date: str = ""
    is_pct_application: bool = False
    has_filing_amendments: bool = False
    is_divisional_application: bool = False
    divisional_application_no: str = ""
    divisional_filing_date: str = ""
    is_converted_application: bool = False
    converted_application_no: str = ""
    converted_filing_date: str = ""
    is_state_budget_invention: bool = False
    state_task_agency: str = ""
    state_task_name: str = ""
    state_task_code: str = ""
    title_vn: str = ""
    title_en: str = ""
    ipc: str = ""
    applicant_name: str = ""
    applicant_address: str = ""
    applicants: list[dict[str, str]] = field(default_factory=list)
    applicant_is_inventor: bool = False
    has_further_applicants: bool = False
    representative_code: str = ""
    representative_name_en: str = ""
    representative_address_en: str = ""
    representative_phone: str = ""
    representative_email: str = ""
    representative_is_legal: bool = False
    representative_is_ip_agent: bool = True
    representative_is_other: bool = False
    inventor_name: str = ""
    inventor_nationality: str = ""
    inventor_address: str = ""
    inventor_2_name: str = ""
    inventor_2_nationality: str = ""
    inventor_2_address: str = ""
    inventor_3_name: str = ""
    inventor_3_nationality: str = ""
    inventor_3_address: str = ""
    inventors: list[dict[str, str]] = field(default_factory=list)
    has_further_inventors: bool = False
    priority_basis_vietnam: bool = False
    priority_basis_paris: bool = False
    priority_basis_other: bool = False
    priority_no: str = ""
    priority_date: str = ""
    priority_country: str = ""
    priority_2_no: str = ""
    priority_2_date: str = ""
    priority_2_country: str = ""
    priority_3_no: str = ""
    priority_3_date: str = ""
    priority_3_country: str = ""
    substantive_exam_requested: bool = False
    filing_fee_selected: bool = False
    formality_fee_selected: bool = False
    extra_pages_fee_selected: bool = False
    classification_fee_selected: bool = False
    priority_fee_selected: bool = False
    amendment_fee_selected: bool = False
    search_fee_selected: bool = False
    publication_fee_selected: bool = False
    substantive_fee_selected: bool = False
    substantive_extra_fee_selected: bool = False
    filing_fee_count: str = "1"
    independent_claims: str = ""
    filing_fee: str = ""
    formality_fee: str = ""
    extra_spec_pages: str = ""
    extra_pages_fee: str = ""
    classification_subclasses: str = ""
    classification_fee: str = ""
    priority_request_count: str = ""
    priority_fee: str = ""
    amendment_request_count: str = ""
    amendment_fee: str = ""
    search_claims: str = ""
    search_fee: str = ""
    publication_count: str = "1"
    publication_fee: str = ""
    substantive_claims: str = ""
    substantive_fee: str = ""
    substantive_extra_pages: str = ""
    substantive_extra_fee: str = ""
    total_fee: str = ""
    request_form_pages: str = ""
    specification_pages: str = ""
    abstract_pages: str = ""
    vietnamese_translation_pages: str = ""
    has_request_form: bool = False
    has_specification: bool = False
    has_fee_receipt: bool = False
    has_abstract: bool = False
    has_vietnamese_translation: bool = False
    has_power_of_attorney: bool = False
    has_poa_translation: bool = False
    poa_translation_pages: str = ""
    has_poa_original: bool = False
    has_poa_copy: bool = False
    poa_original_will_follow: bool = False
    poa_original_filed_before: bool = False
    poa_original_application_no: str = ""
    has_priority_documents: bool = False
    has_first_application_copy: bool = False
    first_application_copy_count: str = ""
    has_priority_assignment: bool = False
    has_application_assignment: bool = False
    has_additional_documents: bool = False
    receiving_officer: str = ""
    additional_pages: str = "0"
    additional_page_no: str = ""
    amendment_text_en: str = ""
    other_doc_1_name: str = "English specification"
    other_doc_1_pages: str = ""
    other_doc_2_name: str = "IPRS"
    other_doc_2_pages: str = ""
    other_doc_3_name: str = "International Publication"
    other_doc_3_pages: str = ""
    other_doc_4_name: str = ""
    other_doc_4_pages: str = ""
    signer_company: str = "HAVIP INTELLECTUAL PROPERTY CO., LTD."
    signer_title: str = "DIRECTOR"
    signer_name: str = "Do Thi My Lien"
    recipient_name: str = "Global IP Southeast Asia Pte Ltd."
    recipient_address_line1: str = (
        "Suite 2B-1, Level 21, Block 2B, Plaza Sentral, Jalan Stesen Sentral 5, "
        "KL Sentral, 50470 Kuala Lumpur."
    )
    recipient_address_line2: str = ""
    recipient_address_line3: str = ""
    recipient_telephone_label: str = "Tel"
    recipient_telephone: str = "+603-78765050"
    recipient_facsimile_label: str = "Fax"
    recipient_facsimile: str = ""
    recipient_email_label: str = "Email"
    recipient_email: str = "postoffice@gip-asean.com"
    recipient_attention: str = "Ms. Wong"
    yr_ref: str = ""
    report_date: str = ""
    salutation: str = "Dear Colleagues"
    debit_note_no: str = ""
    substantive_exam_deadline: str = ""
    poa_deadline: str = ""
    priority_document_deadline: str = ""
    signer_role: str = "Patent Attorney"
    source_page_count: int = 0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _compact_spaces(value: str) -> str:
    return re.sub(r"[ \t]+", " ", value or "").strip()


def _clean_line(value: str) -> str:
    return re.sub(r"\s+", " ", clean_text(value or "")).strip()


def _ascii_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", (value or "").upper())
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    plain = plain.replace("Đ", "D")
    return re.sub(r"[^A-Z0-9]+", " ", plain).strip()


def _without_diacritics(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value or "")
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return plain.replace("Đ", "D").replace("đ", "d")


def _parse_date(value: str) -> date | None:
    match = DATE_PATTERN.search(value or "")
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            return None
    normalized = _ascii_key(value)
    match = re.search(r"\bNGAY\s+(\d{1,2})\s+THANG\s+(\d{1,2})\s+NAM\s+(\d{4})\b", normalized)
    if match:
        day, month, year = map(int, match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            return None
    for pattern in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime((value or "").strip(), pattern).date()
        except ValueError:
            pass
    return None


def english_date(value: str) -> str:
    parsed = _parse_date(value)
    return parsed.strftime("%d %B %Y") if parsed else _clean_line(value)


def dmy_date(value: str) -> str:
    parsed = _parse_date(value)
    return parsed.strftime("%d/%m/%Y") if parsed else _clean_line(value)


def month_day_year(value: str) -> str:
    parsed = _parse_date(value)
    return parsed.strftime("%B %d, %Y").replace(" 0", " ") if parsed else _clean_line(value)


def _add_months(value: str, months: int) -> str:
    parsed = _parse_date(value)
    if not parsed:
        return ""
    month_index = parsed.month - 1 + months
    year = parsed.year + month_index // 12
    month = month_index % 12 + 1
    day = min(parsed.day, calendar.monthrange(year, month)[1])
    return date(year, month, day).strftime("%d %B %Y")


def _earliest_date_value(values: Iterable[str]) -> str:
    dated_values = [
        (parsed, value)
        for value in values
        if (parsed := _parse_date(value))
    ]
    if not dated_values:
        return ""
    return min(dated_values, key=lambda item: item[0])[1]


def _report_english_date(value: str) -> str:
    formatted = english_date(value)
    return formatted[1:] if formatted.startswith("0") else formatted


def _first(pattern: str | re.Pattern[str], text: str, flags: int = 0, group: int = 1) -> str:
    match = re.search(pattern, text or "", flags) if isinstance(pattern, str) else pattern.search(text or "")
    if not match and isinstance(pattern, str):
        match = re.search(fold_text(pattern), fold_text(text or ""), flags)
    return _clean_line((text or "")[match.start(group):match.end(group)]) if match else ""


def _english_nationality(value: str) -> str:
    translations = {
        "JAPAN": "Japanese",
        "JAPANESE": "Japanese",
        "VIET NAM": "Vietnamese",
        "VIETNAM": "Vietnamese",
        "UNITED STATES": "American",
        "USA": "American",
        "KOREA": "Korean",
        "REPUBLIC OF KOREA": "Korean",
        "CHINA": "Chinese",
        "MALAYSIA": "Malaysian",
        "MALAYSIAN": "Malaysian",
    }
    return translations.get(_ascii_key(value), _clean_line(value))


def _english_title_suggestion(title_vn: str) -> str:
    translations = {
        "CUM KET CAU DO NOI THAT": "A FURNITURE ASSEMBLY",
        "SON GIAU KEM GOC NUOC LOAI MOT THANH PHAN": (
            "ONE-COMPONENT WATER-BASED ZINC-RICH PAINT"
        ),
        "CHE PHAM BO SUNG HO TRO SUC KHOE KHOP": (
            "A JOINT HEALTH SUPPLEMENT COMPOSITION"
        ),
    }
    return translations.get(_ascii_key(title_vn), "")


def _title_and_ipc(page_text: str, page: PdfPage | None = None) -> tuple[str, str]:
    # Native forms put these fields in adjacent table cells. Reading the whole
    # visual row interleaves the title with IPC edition dates and wrapped codes.
    if page is not None:
        for table in page.tables or []:
            for row in table or []:
                cells = [cell for cell in row or [] if isinstance(cell, str)]
                title_cell = next((cell for cell in cells
                                   if re.search(r"TEN\s+(?:SANG CHE|GIAI PHAP HUU ICH)", fold_text(cell), re.I)
                                   and not re.search(r"NGUOI NOP DON|CHU DON|PHAN LOAI", fold_text(cell), re.I)), None)
                ipc_cell = next((cell for cell in cells
                                 if re.search(r"PHAN LOAI.*IPC", fold_text(cell), re.I | re.S)), None)
                if title_cell and ipc_cell and title_cell != ipc_cell:
                    title, _ = _title_and_ipc(title_cell)
                    codes = [normalize_ipc(match.group()) for match in re.finditer(IPC_PATTERN, ipc_cell, re.I)]
                    if title:
                        return title, "; ".join(dict.fromkeys(codes))
        # Scans have no native tables, but OCR retains word positions. Identify
        # the title/IPC band from labels and separate its two columns before
        # joining lines, so a wrapped IPC group stays in the IPC field.
        rows = []
        for word in sorted(page.words or [], key=lambda w: (w['top'], w['x0'])):
            # Footnote superscripts sit slightly above the same heading row.
            if not rows or abs(rows[-1][0]['top'] - word['top']) > 4:
                rows.append([word])
            else:
                rows[-1].append(word)
        rows = [sorted(row, key=lambda w: w['x0']) for row in rows]
        title_index = next((i for i, row in enumerate(rows) if re.search(
            r"TEN\s+(?:SANG CHE|GIAI PHAP HUU ICH)", fold_text(' '.join(w['text'] for w in row)), re.I)), None)
        if title_index is not None:
            end_index = next((i for i in range(title_index + 1, len(rows)) if re.search(
                r"(?:NGUOI NOP DON|CHU DON|DAI DIEN CUA)", fold_text(' '.join(w['text'] for w in rows[i])), re.I)), len(rows))
            band = rows[title_index:end_index]
            header = rows[title_index]
            ipc_anchor = next((w for w in header if fold_text(w['text']).upper() == 'PHAN'), None)
            code_words = [w for row in band for w in row if w['x0'] > page.width * .45
                          and re.match(r'^[A-H][0-9OIl]{2}[A-Z](?:\b|\d)', w['text'], re.I)]
            if ipc_anchor and code_words:
                boundary = min(w['x0'] for w in code_words) - 1
                left = '\n'.join(' '.join(w['text'] for w in row if (w['x0'] + w['x1']) / 2 < boundary) for row in band)
                right = '\n'.join(' '.join(w['text'] for w in row if (w['x0'] + w['x1']) / 2 >= boundary) for row in band)
                title, _ = _title_and_ipc(left)
                codes = [normalize_ipc(match.group()) for match in re.finditer(IPC_PATTERN, right, re.I)]
                if title and codes:
                    return title, "; ".join(dict.fromkeys(codes))
    block = _source_section(page_text, r"TEN\s+(?:SANG CHE|GIAI PHAP HUU ICH)",
                            r"(?:NGUOI NOP DON|CHU DON|DAI DIEN CUA)")
    title_lines = []
    ipc_pattern = IPC_PATTERN
    for line in block.splitlines():
        folded = fold_text(line)
        # The title and IPC heading can share one row in the source form.
        stop = re.search(r"PHAN LOAI|\(?Chi tiet den|\(?Theo bang phan loai", folded, re.I)
        if stop:
            line = line[:stop.start()]
        line = re.sub(ipc_pattern, "", line, flags=re.I).strip(" :;,.()")
        # A circled form section number may appear as a lone @ in OCR.
        if line and not re.fullmatch(r"[\d\s.()@]+|IPC", line, re.I):
            title_lines.append(line)
    ipc_codes = [normalize_ipc(match.group()) for match in re.finditer(ipc_pattern, page_text)]
    return _clean_line(" ".join(title_lines)), "; ".join(dict.fromkeys(ipc_codes))


def _source_section(text: str, start: str, end: str) -> str:
    folded = fold_text(text)
    match = re.search(start, folded, re.I)
    if not match:
        return ""
    finish = re.search(end, folded[match.end():], re.I)
    return text[match.end():match.end() + finish.start() if finish else len(text)]


def _party_from_section(page_text: str, start: str, end: str) -> tuple[str, str]:
    section = _source_section(page_text, fold_text(start), fold_text(end))
    name = _first(r"(?:Tên đầy đủ|Họ và tên)\s*:\s*(.*?)\s*Địa chỉ\s*:", section, re.DOTALL | re.IGNORECASE)
    address = _first(
        r"Địa chỉ\s*:\s*(.*?)(?=Số căn cước|Điện thoại\s*:|Mã số thuế|Email\s*:|$)",
        section,
        re.DOTALL | re.IGNORECASE,
    )
    return name, address


def _extract_representative(page_text: str) -> dict[str, str]:
    """Read representative details only from the applicant-representative block."""
    section = _source_section(
        page_text, r"DAI DIEN CUA NGUOI NOP DON",
        r"(?m)^[ \t]*(?:[\d①-⑩.()]+[ \t]*)?TAC GIA(?:[ \t]|$)",
    )
    footer = re.search(r'(?m)^[ \t]*(?:\d+[ \t]+Trong To khai|CHU DON[ \t]*/[ \t]*DAI DIEN CUA CHU DON)',
                       fold_text(section), re.I)
    if footer:section=section[:footer.start()]
    return {
        "code": _first(r"Mã đại diện[ \t]*:[ \t]*([A-Za-z0-9-]+)", section, re.I),
        "name": _first(r"(?:Tên đầy đủ|Họ và tên)[ \t]*:[ \t]*(.*?)(?=\s*Địa chỉ[ \t]*:|[\r\n]|$)", section, re.I),
        "address": _first(r"Địa chỉ[ \t]*:[ \t]*(.*?)(?=\s*Điện thoại[ \t]*:|\s*Email[ \t]*:|$)", section, re.I | re.S),
        "phone": _first(r"Điện thoại[ \t]*:[ \t]*([^\r\n]*?)(?=[ \t]*Email[ \t]*:|[\r\n]|$)", section, re.I),
        "email": _first(r"Email[ \t]*:[ \t]*([^\s,;<>@]+@[^\s,;<>@]+)", section, re.I),
    }


def _representative_english(info: dict[str, str]) -> tuple[str, str]:
    """Use the known translation only for the exact representative and address."""
    name, address = info['name'], info['address']
    name_key, address_key = _ascii_key(name), _ascii_key(address)
    if name_key == 'CONG TY TNHH SO HUU TRI TUE HAVIP':
        name = 'HAVIP Intellectual Property Co., Ltd'
        if address_key == ('VP10 12 TANG 10 TOA NHA GOLD TOWER SO 275 DUONG '
                           'NGUYEN TRAI PHUONG KHUONG DINH THANH PHO HA NOI'):
            address = ('Unit 10-12, 10th Fl., Gold Tower building, 275 Nguyen Trai st., '
                       'Khuong Dinh Ward, Hanoi, Vietnam')
    return name, address


def _extract_inventors(page2: str, page4: str) -> list[tuple[str, str, str]]:
    inventors: list[tuple[str, str, str]] = []
    text = page2 + "\n" + page4
    folded = fold_text(text)
    headings = list(re.finditer(r"(?m)^\s*(?:[\d①-⑩.()]+\s*)?TAC GIA(?:\s+KHAC)?\s*:?\s*$", folded, re.I))
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        section = text[heading.end():end]
        # A repeated signing footer is not the end of the inventor list: the
        # next page may continue directly with 'Tên đầy đủ', without a heading.
        boundary = re.search(r"CHI DAN VE DON|YEU CAU HUONG|CAC TAI LIEU KHAC", fold_text(section), re.I)
        if boundary:
            section = section[:boundary.start()]
        pattern = (r"(?:Ten day du|Ho va ten)\s*:\s*(.*?)\s*Quoc tich\s*:\s*(.*?)\s*"
                   r"Dia chi\s*:\s*(.*?)(?=So can cuoc|Dien thoai\s*:|Email\s*:|"
                   r"(?:Ten day du|Ho va ten)\s*:|Ngoai tac gia|$)")
        for match in re.finditer(pattern, fold_text(section), re.I | re.S):
            record = tuple(_clean_line(section[match.start(i):match.end(i)]) for i in (1, 2, 3))
            if record[0] and record not in inventors:
                inventors.append(record)
    return inventors


def _extract_applicants(text: str) -> list[dict[str, str]]:
    """Read each applicant section, including continuation-page applicants."""
    folded = fold_text(text)
    headings = list(re.finditer(
        r"(?m)^[ \t]*(?:[\d①-⑩.()]+[ \t]*)?(?:NGUOI NOP DON|CHU DON)"
        r"(?:[ \t]+KHAC)?\b(?![ \t]*/)", folded, re.I,
    ))
    records = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        section = text[heading.end():end]
        boundary = re.search(
            r"DAI DIEN CUA|(?m:^[ \t]*(?:[\d①-⑩.()]+[ \t]*)?TAC GIA\b)|"
            r"CHI DAN VE DON|YEU CAU HUONG|CAC TAI LIEU KHAC|CHU DON/DAI DIEN",
            fold_text(section), re.I,
        )
        if boundary:
            section = section[:boundary.start()]
        pattern = (
            r"(?:Ten day du|Ho va ten)\s*:\s*(.*?)\s*Dia chi\s*:\s*"
            r"(.*?)(?=So can cuoc|Dien thoai\s*:|Ma so thue|Email\s*:|Fax\s*:|"
            r"(?:Ten day du|Ho va ten)\s*:|Ngoai (?:nguoi nop don|chu don)|"
            r"(?:Nguoi nop don|Chu don) nay|\bYeu cau cap|$)"
        )
        for match in re.finditer(pattern, fold_text(section), re.I | re.S):
            name = _clean_line(section[match.start(1):match.end(1)])
            address = _clean_line(section[match.start(2):match.end(2)])
            record = {"name": name, "address": address}
            if name and record not in records:
                records.append(record)
    return records


def _money(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return ""
    return f"{int(digits):,}".replace(",", ".")


def _fee_rows(tables: list[list[list[str | None]]]) -> dict[str, tuple[str, str]]:
    result: dict[str, tuple[str, str]] = {}
    for table in tables or []:
        for row in table or []:
            cells = [_clean_line(cell or "") for cell in row or []]
            if not cells:
                continue
            label = _ascii_key(cells[0])
            if not label:
                continue
            subjects = next((cell for cell in cells[1:-1] if cell), "")
            amount = _money(cells[-1])
            result[label] = (subjects, amount)
    return result


def _find_fee(
    rows: dict[str, tuple[str, str]],
    include: str,
    exclude: str = "",
) -> tuple[str, str]:
    include_key = _ascii_key(include)
    exclude_key = _ascii_key(exclude)
    for label, value in rows.items():
        if include_key in label and (not exclude_key or exclude_key not in label):
            return value
    return "", ""


def _text_fee_rows(text: str) -> dict[str, tuple[str, str]]:
    """Recover explicitly printed row totals when a scan has no PDF table lines."""
    rows = {}
    for line in text.splitlines():
        match = re.match(r"^(?:X\s+)?((?:Le phi|Phi|Tong so phi).+?)\s+(\d{1,3}(?:[.,]\d{3})+|\d{4,})(?:\s*(?:d|VND))?$", fold_text(line), re.I)
        if not match:
            continue
        label = match[1]
        subject = re.search(r"\s+(\d+)\s*$", label)
        rows[_ascii_key(label)] = (subject[1] if subject else "", _money(match[2]))
    return rows


def _count(value: str, default: str = "") -> str:
    match = re.search(r"\d+", value or "")
    return str(int(match.group())) if match else default


def _checked(text: str, label: str, *, exact: bool = False) -> bool:
    """Return True only when a source line explicitly starts with X + label."""
    expected = _ascii_key(label)
    for raw_line in (text or "").splitlines():
        line = _ascii_key(re.sub(r"[☑✓✔■]", " X ", raw_line))
        if exact:
            if line in (f"X {expected}", f"X {expected} X"):
                return True
            continue
        if line == f"X {expected}" or line.startswith(f"X {expected} "):
            return True
    return False


def _checked_anywhere(text: str, label: str) -> bool:
    expected = f"X {_ascii_key(label)}"
    return any(expected in _ascii_key(raw_line) for raw_line in (text or "").splitlines())


def _document_page_count(text: str, label: str) -> str:
    """Read one checklist item, without crossing into another document's count."""
    folded = fold_text(text)
    heading = re.search(r"(?im)^[ \t]*(?:[X☑✓✔■][ \t]*)?" + re.escape(fold_text(label)) + r"\b", folded)
    if not heading:
        return ""
    tail = folded[heading.end():]
    boundary = re.search(
        r"(?im)^[ \t]*(?:[X☑✓✔■][ \t]*)?(?:TO KHAI|BAN MO TA|BAN TOM TAT|"
        r"BAN DICH|BAN SAO|VAN BAN|TAI LIEU|CAC TAI LIEU|CAM KET)\b", tail,
    )
    if boundary:
        tail = tail[:boundary.start()]
    return _first(r"\bgom\s*(\d+)\s*trang\b", tail, re.I)


def _priority_records(page_text: str) -> list[tuple[str, str, str]]:
    records: list[tuple[str, str, str]] = []
    for match in re.finditer(
        r"\b([A-Z0-9][A-Z0-9./-]{4,})\s+"
        r"(\d{1,2}/\d{1,2}/\d{4})\s+([A-Z]{2})\b",
        page_text or "",
    ):
        number, filing_date, country = (
            _clean_line(value) for value in match.groups()
        )
        if APPLICATION_PATTERN.fullmatch(number):
            continue
        record = (number, filing_date, country.upper())
        if record not in records:
            records.append(record)
    while len(records) < 3:
        records.append(("", "", ""))
    return records[:3]


def _parse_other_documents(page_text: str) -> list[tuple[str, str]]:
    documents: list[tuple[str, str]] = []
    for match in re.finditer(
        r"Tên tài liệu:[ \t]*([^\r\n;]+)[ \t]*;[ \t]*(?:Số trang:[ \t]*(\d+))?",
        page_text,
        re.IGNORECASE,
    ):
        documents.append((_clean_line(match.group(1)), _clean_line(match.group(2) or "")))
    translations = {
        "BAN MO TA SANG CHE TIENG ANH": "English specification",
        "BAN MO TA TIENG ANH": "English specification",
        "IPRS": "IPRS",
        "CONG BO DON QUOC TE": "International Publication",
        "YEU CAU BAO HO SUA DOI THEO PATENT JP SO 7810482": (
            "Amended claims in accordance with Japanese Patent No. 7810482"
        ),
    }
    translated = [
        (translations.get(_ascii_key(name), name), pages) for name, pages in documents
    ]
    while len(translated) < 4:
        translated.append(("", ""))
    return translated[:4]


def _receiving_officer(page3: str, tables: list[list[list[str | None]]]) -> str:
    candidates: list[str] = []
    for table in tables or []:
        for row in table or []:
            for cell in row or []:
                if not cell or "Cán bộ nhận đơn" not in cell:
                    continue
                match = re.search(
                    r"Cán bộ nhận đơn\s*\n\(ký và ghi rõ họ tên\)\s*\n([^\n]+)",
                    cell,
                    re.IGNORECASE,
                )
                if match:
                    candidates.append(_clean_line(match.group(1)))
    if candidates:
        return candidates[-1]
    lines = [_clean_line(line) for line in page3.splitlines()]
    for index, line in enumerate(lines):
        if line.lower() == "(ký và ghi rõ họ tên)":
            for candidate in lines[index + 1 : index + 5]:
                if candidate and candidate.upper() != "X":
                    return candidate
    return ""


def _filing_receipt_date(page: PdfPage, application_no: str) -> str:
    """Read a labelled date, or the date above the case number in a receipt stamp.

    PDF text order can interleave the two tiny lines 'Ngày /' and 'DATE'.
    Word positions retain the field's location even when that label is garbled.
    Never fall back to the first date anywhere on the page: it may be a PCT,
    priority, divisional or signature date.
    """
    def valid_dates(text: str) -> set[str]:
        values = set()
        for match in DATE_PATTERN.finditer(clean_text(text)):
            parsed = _parse_date(match.group(0))
            if parsed:
                values.add(parsed.strftime("%d/%m/%Y"))
        return values

    folded = fold_text(page.text).upper()
    if application_no and re.search(r"\bDAU NHAN DON\b", folded):
        anchors = [word for word in page.words
                   if clean_text(str(word.get("text", ""))) == application_no
                   and float(word["x0"]) >= page.width * .45
                   and float(word["top"]) < page.height * .35]
        stamp_dates = set()
        for anchor in anchors:
            # Limit the search to the date-value column above this stamp's
            # application number, not the lower form sections or left column.
            words = [word for word in page.words
                     if float(word["x0"]) >= max(page.width * .45, float(anchor["x0"]) - 70)
                     and float(word["x1"]) <= min(page.width, float(anchor["x1"]) + 80)
                     and max(0, float(anchor["top"]) - 120) <= float(word["top"]) < float(anchor["top"])]
            rows: list[list[dict]] = []
            for word in sorted(words, key=lambda item: (float(item["top"]), float(item["x0"]))):
                stamp_dates.update(valid_dates(str(word["text"])))
                if not rows or abs(float(rows[-1][0]["top"]) - float(word["top"])) > 2:
                    rows.append([word])
                else:
                    rows[-1].append(word)
            for row in rows:
                stamp_dates.update(valid_dates(" ".join(str(word["text"]) for word in sorted(row, key=lambda item: float(item["x0"])))))
        if stamp_dates:
            return next(iter(stamp_dates)) if len(stamp_dates) == 1 else ""

    # Preserve text-only forms; accept accentless and bilingual date labels.
    numeric_date = r"\d{1,2}\s*[./-]\s*\d{1,2}\s*[./-]\s*\d{4}"
    labelled = re.finditer(
        r"(?:\bNGAY\s*/\s*(?:DATE\s*[:/]?\s*)?|"
        r"^(?:NGAY NHAN DON|NGAY NOP DON)\s*[:/]?\s*)"
        r"(" + numeric_date + r")\b", folded, re.MULTILINE,
    )
    dates = set()
    for match in labelled:
        dates.update(valid_dates(match.group(1)))
    return next(iter(dates)) if len(dates) == 1 else ""


def parse_filing_pdf(pdf_path: str | os.PathLike[str]) -> FilingData:
    source = Path(pdf_path).resolve()
    try:
        extracted_pages, read_warnings = read_pdf_pages(source, "filing", include_tables=True)
        page_texts = [normalize_wo(page.text) for page in extracted_pages]
        page_tables = [page.tables for page in extracted_pages]
    except FilingError:
        raise
    except Exception as exc:
        raise FilingError(f"Không đọc được PDF: {exc}") from exc

    full_text = "\n".join(page_texts)
    current_number = current_application_number(page_texts[0])
    kind = application_kind(current_number)
    if kind == 'industrial_design' or (not kind and is_design_filing(page_texts)):
        raise DesignFilingRequired("Đây là tờ khai kiểu dáng công nghiệp. Anh mở Filing · Kiểu dáng công nghiệp để đọc và xuất report.")
    # Section labels, rather than fixed page numbers, identify the form fields.
    first_form_index = next((index for index, text in enumerate(page_texts)
                             if re.search(r"TEN SANG CHE", fold_text(text), re.I)), 0)
    page1 = page_texts[first_form_index]
    page2 = page3 = full_text
    page4 = full_text

    application_no = current_number or current_application_number(page1) or _first(APPLICATION_PATTERN, page1, group=0)
    filing_date_raw = _filing_receipt_date(extracted_pages[first_form_index], application_no)
    or_ref = _first(r"\b\d{3,5}/[A-Z0-9]+(?:/[A-Z0-9]+)+\b", page1, group=0)
    pct_application_no = re.sub(r"\s+", "", _first(r"\bPCT\s*/\s*[A-Z]{2}\s*\d{4}\s*/\s*\d+\b", page1, re.I, group=0)).upper()
    pct_filing_date = _first(
        r"Ngày nộp đơn quốc tế:\s*(\d{1,2}/\d{1,2}/\d{4})",
        page1,
        re.IGNORECASE,
    )
    pct_publication_no = re.sub(r"\s+", "", _first(r"\bWO\s*\d{4}\s*/\s*\d+\b", page1, re.I, group=0)).upper()
    pct_publication_date = _first(
        r"Công bố quốc tế số:.*?Ngày:\s*(\d{1,2}/\d{1,2}/\d{4})",
        page1,
        re.IGNORECASE | re.DOTALL,
    )
    title_vn, ipc = _title_and_ipc(page1, extracted_pages[first_form_index])
    applicants = _extract_applicants(full_text)
    if not applicants:
        name, address = _party_from_section(
            full_text, r"(?:NGƯỜI NỘP ĐƠN|CHỦ ĐƠN)", r"(?:ĐẠI DIỆN CỦA|TÁC GIẢ)"
        )
        applicants = [{"name": name, "address": address}] if name or address else []
    applicant_name = applicants[0]["name"] if applicants else ""
    applicant_address = applicants[0]["address"] if applicants else ""
    inventors = _extract_inventors(full_text, "")
    representative = _extract_representative(page1)
    representative_name_en, representative_address_en = _representative_english(representative)

    utility_selected = _checked(page1, "Bằng độc quyền giải pháp hữu ích")
    patent_selected = _checked(page1, "Bằng độc quyền sáng chế")
    application_type = (
        "Utility Solution"
        if application_no.startswith("2-") or (not application_no.startswith("1-") and utility_selected)
        else "Patent"
    )
    hard_copy_requested = bool(
        re.search(
            r"X\s+Bằng độc quyền (?:sáng chế|giải pháp hữu ích)\s*\(\s*X\s+Bản giấy",
            page1,
            re.IGNORECASE,
        )
    )
    is_pct_application = bool(pct_application_no) or _checked(
        page1, "Đơn này nộp trên cơ sở PCT số"
    )
    has_filing_amendments = _checked(
        page1, "Có sửa đổi, bổ sung tại thời điểm vào giai đoạn quốc gia"
    )
    is_divisional_application = _checked(page1, "Đơn tách")
    is_converted_application = _checked(page1, "Đơn chuyển đổi")
    is_state_budget_invention = _checked(
        page1,
        "Sáng chế là kết quả của nhiệm vụ khoa học và công nghệ sử dụng ngân sách nhà nước",
    )
    divisional_application_no = _first(
        r"Đơn tách:.*?từ đơn số:\s*([0-9-]+)", page1, re.IGNORECASE
    )
    divisional_filing_date = _first(
        r"Đơn tách:.*?Ngày nộp đơn:\s*(\d{1,2}/\d{1,2}/\d{4})",
        page1,
        re.IGNORECASE,
    )
    converted_application_no = _first(
        r"Đơn chuyển đổi:.*?từ đơn số:\s*([0-9-]+)", page1, re.IGNORECASE
    )
    converted_filing_date = _first(
        r"Đơn chuyển đổi:.*?Ngày nộp đơn:\s*(\d{1,2}/\d{1,2}/\d{4})",
        page1,
        re.IGNORECASE,
    )
    state_task_agency = _first(
        r"Tên cơ quan quản lý nhiệm vụ khoa học và công nghệ:[ \t]*([^\r\n]*)",
        page1,
        re.IGNORECASE,
    )
    state_task_name = _first(
        r"Tên nhiệm vụ khoa học và công nghệ:[ \t]*([^\r\n]*)",
        page1,
        re.IGNORECASE,
    )
    state_task_code = _first(
        r"Mã số nhiệm vụ khoa học và công nghệ:[ \t]*([^\r\n]*)",
        page1,
        re.IGNORECASE,
    )

    priorities = _priority_records(page2)
    priority_no, priority_date, priority_country = priorities[0]
    priority_2_no, priority_2_date, priority_2_country = priorities[1]
    priority_3_no, priority_3_date, priority_3_country = priorities[2]

    rows = _fee_rows([table for tables in page_tables for table in tables])
    for label, values in _text_fee_rows(full_text).items():
        if label not in rows:
            rows[label] = values
    filing_subject, filing_fee = _find_fee(rows, "Lệ phí nộp đơn")
    formality_subject, formality_fee = _find_fee(
        rows, "Phí thẩm định hình thức", "từ trang"
    )
    extra_subject, extra_pages_fee = _find_fee(
        rows, "Phí thẩm định hình thức từ trang"
    )
    classification_subject, classification_fee = _find_fee(
        rows, "Phí phân loại quốc tế về sáng chế"
    )
    priority_subject, priority_fee = _find_fee(
        rows, "Phí thẩm định yêu cầu hưởng quyền ưu tiên"
    )
    amendment_subject, amendment_fee = _find_fee(
        rows, "Phí thẩm định yêu cầu sửa đổi"
    )
    search_subject, search_fee = _find_fee(
        rows, "Phí tra cứu thông tin nhằm phục vụ việc thẩm định"
    )
    publication_subject, publication_fee = _find_fee(rows, "Phí công bố đơn")
    substantive_subject, substantive_fee = _find_fee(
        rows, "Phí thẩm định nội dung", "từ trang"
    )
    substantive_extra_subject, substantive_extra_fee = _find_fee(
        rows, "Phí thẩm định nội dung từ trang"
    )
    _, total_fee = _find_fee(rows, "Tổng số phí lệ phí nộp theo đơn là")

    documents_text = _source_section(
        full_text, r"CAC TAI LIEU CO TRONG DON", r"CAM KET CUA (?:NGUOI NOP DON|CHU DON)",
    ) or full_text
    request_form_pages = _document_page_count(documents_text, "Tờ khai")
    specification_pages = _document_page_count(documents_text, "Bản mô tả")
    abstract_pages = _document_page_count(documents_text, "Bản tóm tắt")
    vietnamese_translation_pages = _document_page_count(documents_text, "Bản dịch tiếng Việt")
    from filing_poa import read_poa
    poa=read_poa(extracted_pages)
    first_application_copy_count = _first(
        r"Bản sao đơn đầu tiên,\s*gồm\s*(\d+)\s*bản", page3, re.IGNORECASE
    )
    other_documents = _parse_other_documents(page4)
    additional_pages = _first(
        r"Còn\s*(\d+)\s*trang bổ sung", page3, re.IGNORECASE
    ) or "0"
    has_additional_page_content = bool(
        has_filing_amendments
        or any(record[0] for record in inventors[1:])
        or any(name for name, _ in other_documents)
    )

    # A title is not evidence of an amendment or of another patent number.
    amendment_text = ""

    filing_date_en = english_date(filing_date_raw)
    deadline_basis = (
        _earliest_date_value(
            (priority_date, priority_2_date, priority_3_date)
        )
        or filing_date_raw
    )
    padded_inventors = (inventors + [("", "", "")] * 3)[:3]
    inventor_records = [
        {
            "name": name,
            "nationality": _english_nationality(nationality),
            "address": address,
        }
        for name, nationality, address in inventors
        if any(_clean_line(value) for value in (name, nationality, address))
    ]
    data = FilingData(
        source_pdf=str(source),
        application_no=application_no,
        application_type=application_type,
        hard_copy_requested=hard_copy_requested,
        filing_date=filing_date_en,
        or_ref=or_ref,
        pct_application_no=pct_application_no,
        pct_filing_date=english_date(pct_filing_date),
        pct_publication_no=pct_publication_no,
        pct_publication_date=english_date(pct_publication_date),
        is_pct_application=is_pct_application,
        has_filing_amendments=has_filing_amendments,
        is_divisional_application=is_divisional_application,
        divisional_application_no=divisional_application_no,
        divisional_filing_date=english_date(divisional_filing_date),
        is_converted_application=is_converted_application,
        converted_application_no=converted_application_no,
        converted_filing_date=english_date(converted_filing_date),
        is_state_budget_invention=is_state_budget_invention,
        state_task_agency=state_task_agency,
        state_task_name=state_task_name,
        state_task_code=state_task_code,
        title_vn=title_vn,
        title_en=_english_title_suggestion(title_vn),
        ipc=ipc,
        applicant_name=applicant_name,
        applicant_address=applicant_address,
        applicants=applicants,
        applicant_is_inventor=_checked(
            page1, "Người nộp đơn đồng thời là tác giả sáng chế"
        ),
        has_further_applicants=len(applicants) > 1 or _checked(
            page1,
            "Ngoài người nộp đơn khai tại mục này còn có những người nộp đơn khác",
        ),
        representative_code=representative['code'],
        representative_name_en=representative_name_en,
        representative_address_en=representative_address_en,
        representative_phone=representative['phone'],
        representative_email=representative['email'],
        representative_is_legal=_checked(
            page1, "là người đại diện theo pháp luật của người nộp đơn"
        ),
        representative_is_ip_agent=_checked(
            page1,
            "là tổ chức dịch vụ đại diện sở hữu công nghiệp được uỷ quyền của người nộp đơn",
        ),
        representative_is_other=_checked(
            page1, "là người khác được uỷ quyền của người nộp đơn"
        ),
        inventor_name=padded_inventors[0][0],
        inventor_nationality=_english_nationality(padded_inventors[0][1]),
        inventor_address=padded_inventors[0][2],
        inventor_2_name=padded_inventors[1][0],
        inventor_2_nationality=_english_nationality(padded_inventors[1][1]),
        inventor_2_address=padded_inventors[1][2],
        inventor_3_name=padded_inventors[2][0],
        inventor_3_nationality=_english_nationality(padded_inventors[2][1]),
        inventor_3_address=padded_inventors[2][2],
        inventors=inventor_records,
        has_further_inventors=(
            len(inventor_records) > 1
            or _checked(
                page2, "Ngoài tác giả khai tại mục này còn có những tác giả khác"
            )
        ),
        priority_basis_vietnam=_checked(
            page2, "Theo đơn (các đơn) đầu tiên nộp tại Việt Nam"
        ),
        priority_basis_paris=_checked(
            page2, "Theo đơn (các đơn) nộp theo Công ước Paris"
        ),
        priority_basis_other=_checked(page2, "Theo thỏa thuận khác"),
        priority_no=priority_no,
        priority_date=english_date(priority_date),
        priority_country=priority_country.upper(),
        priority_2_no=priority_2_no,
        priority_2_date=english_date(priority_2_date),
        priority_2_country=priority_2_country,
        priority_3_no=priority_3_no,
        priority_3_date=english_date(priority_3_date),
        priority_3_country=priority_3_country,
        substantive_exam_requested=_checked(page2, "Yêu cầu thẩm định nội dung"),
        filing_fee_selected=_checked(page2, "Lệ phí nộp đơn"),
        formality_fee_selected=_checked(page2, "Phí thẩm định hình thức"),
        extra_pages_fee_selected=_checked(
            page2, "Phí thẩm định hình thức từ trang"
        ),
        classification_fee_selected=_checked(
            page2, "Phí phân loại quốc tế về sáng chế"
        ),
        priority_fee_selected=_checked(
            page2, "Phí thẩm định yêu cầu hưởng quyền ưu tiên"
        ),
        amendment_fee_selected=_checked(
            page2, "Phí thẩm định yêu cầu sửa đổi"
        ),
        search_fee_selected=_checked(
            page2, "Phí tra cứu thông tin nhằm phục vụ việc thẩm định"
        ),
        publication_fee_selected=_checked(page2, "Phí công bố đơn"),
        substantive_fee_selected=_checked(page2, "Phí thẩm định nội dung"),
        substantive_extra_fee_selected=_checked(
            page2, "Phí thẩm định nội dung từ trang"
        ),
        filing_fee_count=_count(filing_subject, "1"),
        independent_claims=_count(formality_subject),
        filing_fee=filing_fee,
        formality_fee=formality_fee,
        extra_spec_pages=_count(extra_subject),
        extra_pages_fee=extra_pages_fee,
        classification_subclasses=_count(classification_subject),
        classification_fee=classification_fee,
        priority_request_count=_count(priority_subject),
        priority_fee=priority_fee,
        amendment_request_count=_count(amendment_subject),
        amendment_fee=amendment_fee,
        search_claims=_count(search_subject),
        search_fee=search_fee,
        publication_count=_count(publication_subject, "1"),
        publication_fee=publication_fee,
        substantive_claims=_count(substantive_subject),
        substantive_fee=substantive_fee,
        substantive_extra_pages=_count(substantive_extra_subject),
        substantive_extra_fee=substantive_extra_fee,
        total_fee=total_fee,
        request_form_pages=request_form_pages,
        specification_pages=specification_pages,
        abstract_pages=abstract_pages,
        vietnamese_translation_pages=vietnamese_translation_pages,
        has_request_form=_checked(page3, "Tờ khai"),
        has_specification=_checked(page3, "Bản mô tả"),
        has_fee_receipt=_checked(page3, "Bản sao chứng từ nộp phí, lệ phí"),
        has_abstract=_checked(page3, "Bản tóm tắt"),
        has_vietnamese_translation=_checked(page3, "Bản dịch tiếng Việt"),
        has_power_of_attorney=poa['has_power_of_attorney'],
        has_poa_translation=poa['has_poa_translation'],
        poa_translation_pages=poa['poa_translation_pages'],
        has_poa_original=poa['has_poa_original'],
        has_poa_copy=poa['has_poa_copy'],
        poa_original_will_follow=poa['poa_original_will_follow'],
        poa_original_filed_before=poa['poa_original_filed_before'],
        poa_original_application_no=poa['poa_original_application_no'],
        has_priority_documents=_checked(
            page3, "Tài liệu chứng minh quyền ưu tiên"
        ),
        has_first_application_copy=_checked(page3, "Bản sao đơn đầu tiên"),
        first_application_copy_count=first_application_copy_count,
        has_priority_assignment=_checked(
            page3, "Giấy chuyển nhượng quyền ưu tiên"
        ),
        has_application_assignment=_checked(
            page3, "Tài liệu xác nhận quyền đăng ký"
        ),
        has_additional_documents=_checked(
            page3, "Có tài liệu bổ trợ khai tại trang bổ sung"
        ),
        receiving_officer=_receiving_officer(
            page3, page_tables[2] if len(page_tables) > 2 else []
        ),
        additional_pages=additional_pages,
        additional_page_no="1" if has_additional_page_content else "",
        amendment_text_en=amendment_text,
        other_doc_1_name=other_documents[0][0],
        other_doc_1_pages=other_documents[0][1],
        other_doc_2_name=other_documents[1][0],
        other_doc_2_pages=other_documents[1][1],
        other_doc_3_name=other_documents[2][0],
        other_doc_3_pages=other_documents[2][1],
        other_doc_4_name=other_documents[3][0],
        other_doc_4_pages=other_documents[3][1],
        report_date=date.today().strftime("%d %B %Y"),
        substantive_exam_deadline=_add_months(deadline_basis, 36),
        poa_deadline=_add_months(filing_date_raw, 1),
        priority_document_deadline=(
            _add_months(filing_date_raw, 3) if priority_no else ""
        ),
        source_page_count=len(page_texts),
        warnings=read_warnings,
    )

    if data.application_type == "Utility Solution":
        data.recipient_name = "PINTAS CONSULTING GROUP SDN. BHD."
        data.recipient_address_line1 = "No.19, Jalan SS 1/36, 47300 Petaling Jaya,"
        data.recipient_address_line2 = "Selangor, Malaysia."
        data.recipient_address_line3 = ""
        data.recipient_telephone = "+603- 7876 5050"
        data.recipient_facsimile = "+603- 7876 2678"
        data.recipient_email = "patent23@pintas-ip.com"
        data.recipient_attention = ""
        data.signer_title = "Director"

    required_checks = (
        ("số đơn", data.application_no),
        ("ngày nộp đơn", data.filing_date),
        ("tên sáng chế", data.title_vn),
        ("chủ đơn", data.applicant_name),
        ("tác giả", data.inventor_name),
    )
    if any(page.method == 'ocr' for page in extracted_pages):
        data.warnings.append("PDF dùng OCR: đối chiếu các ô đánh dấu và bảng phí với bản gốc; ô trống chưa được nhận dạng không có nghĩa là 0.")
    for label, value in required_checks:
        if not value:
            data.warnings.append(f"Không tự nhận dạng được {label}.")
    if not data.title_en:
        data.warnings.append("Vui lòng nhập tên sáng chế bằng tiếng Anh.")
    if data.has_further_applicants and len(applicants) < 2:
        data.warnings.append("Tờ khai có đánh dấu chủ đơn khác nhưng chưa đọc được danh sách; anh bổ sung tên và địa chỉ từng chủ đơn.")
    if representative['name'] and representative_name_en == representative['name']:
        data.warnings.append("Tên đại diện giữ nguyên từ PDF; anh kiểm tra bản tiếng Anh trước khi xuất.")
    if representative['address'] and representative_address_en == representative['address']:
        data.warnings.append("Địa chỉ đại diện giữ nguyên từ PDF; anh kiểm tra bản tiếng Anh trước khi xuất.")
    if data.has_filing_amendments and not data.amendment_text_en:
        data.warnings.append("Vui lòng nhập phần thuyết minh sửa đổi bằng tiếng Anh.")
    if len(page_texts) < 3:
        data.warnings.append("PDF có ít hơn 3 trang; cần kiểm tra lại tờ khai nguồn.")
    return data


def _resource_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "templates"


def _safe_case_name(value: str) -> str:
    return INVALID_FILENAME_CHARS.sub("_", _clean_line(value)) or "Patent_Filing"


def _fee_amount(value: str) -> str:
    formatted = _money(value)
    return f"{formatted} đ" if formatted else ""


def _fee_amount_comma(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    return f"{int(digits):,} đ" if digits else ""


def _subject(count: str, singular: str, plural: str | None = None, pad: bool = True) -> str:
    clean = _count(count)
    if not clean:
        return ""
    noun = singular if clean == "1" or not plural else plural
    number = clean.zfill(2) if pad else clean
    return f"{number} {noun}"


def _other_document(name: str, pages: str, index: int) -> str:
    name = _clean_line(name)
    pages = _clean_line(pages)
    if not name:
        return ""
    page_label = "page(s)" if index < 3 else "Page(s)"
    ending = "." if index == 4 else ""
    return f"- Document: {name}; {page_label}: {pages}{ending}"


def _checkbox_tokens(name: str, checked: bool) -> dict[str, str]:
    return {
        f"{name}_FONT": "Wingdings" if checked else "Symbol",
        f"{name}_CHAR": "F0FD" if checked else "F097",
    }


def _normalized_inventor_records(values: object) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    if not isinstance(values, list):
        return records
    for value in values:
        if isinstance(value, dict):
            record = {
                "name": _clean_line(str(value.get("name") or "")),
                "nationality": _clean_line(str(value.get("nationality") or "")),
                "address": _clean_line(str(value.get("address") or "")),
            }
        elif isinstance(value, (list, tuple)) and len(value) >= 3:
            record = {
                "name": _clean_line(str(value[0] or "")),
                "nationality": _clean_line(str(value[1] or "")),
                "address": _clean_line(str(value[2] or "")),
            }
        else:
            continue
        if any(record.values()):
            records.append(record)
    return records


def _normalized_applicant_records(values: object) -> list[dict[str, str]]:
    if not isinstance(values, list):
        return []
    records = []
    for value in values:
        if isinstance(value, dict):
            record = {key: _clean_line(str(value.get(key) or "")) for key in ("name", "address")}
        elif isinstance(value, (tuple, list)) and len(value) >= 2:
            record = {"name": _clean_line(str(value[0] or "")), "address": _clean_line(str(value[1] or ""))}
        else:
            continue
        if any(record.values()):
            records.append(record)
    return records


def _all_applicants(data: FilingData) -> list[dict[str, str]]:
    records = _normalized_applicant_records(data.applicants)
    first = {"name": _clean_line(data.applicant_name), "address": _clean_line(data.applicant_address)}
    if any(first.values()):
        if records:
            records[0] = first
        else:
            records = [first]
    return records


def _all_priorities(data: FilingData) -> list[tuple[str, str, str]]:
    records = [
        (data.priority_no, data.priority_date, data.priority_country),
        (data.priority_2_no, data.priority_2_date, data.priority_2_country),
        (data.priority_3_no, data.priority_3_date, data.priority_3_country),
    ]
    return [tuple(_clean_line(value) for value in record) for record in records if any(record)]


def _all_inventors(data: FilingData) -> list[dict[str, str]]:
    records = _normalized_inventor_records(data.inventors)
    fixed = [
        {
            "name": _clean_line(data.inventor_name),
            "nationality": _clean_line(data.inventor_nationality),
            "address": _clean_line(data.inventor_address),
        },
        {
            "name": _clean_line(data.inventor_2_name),
            "nationality": _clean_line(data.inventor_2_nationality),
            "address": _clean_line(data.inventor_2_address),
        },
        {
            "name": _clean_line(data.inventor_3_name),
            "nationality": _clean_line(data.inventor_3_nationality),
            "address": _clean_line(data.inventor_3_address),
        },
    ]
    if records:
        for index, record in enumerate(fixed):
            if index < len(records) and any(record.values()):
                records[index] = record
            elif any(record.values()):
                records.append(record)
    else:
        records = fixed
    return [record for record in records if any(record.values())]


def _token_values(data: FilingData) -> dict[str, str]:
    inventors = _all_inventors(data)

    def inventor(index: int, field_name: str) -> str:
        return inventors[index].get(field_name, "") if index < len(inventors) else ""

    priorities = [
        (data.priority_no, data.priority_date, data.priority_country),
        (data.priority_2_no, data.priority_2_date, data.priority_2_country),
        (data.priority_3_no, data.priority_3_date, data.priority_3_country),
    ]
    priorities = [item for item in priorities if any(_clean_line(v) for v in item)]
    values = {
        "OR_REF": data.or_ref,
        "FILING_DATE_DMY": dmy_date(data.filing_date),
        "APPLICATION_NO": data.application_no,
        "PCT_APPLICATION_NO": data.pct_application_no or "                  ",
        "PCT_FILING_DATE_DMY": dmy_date(data.pct_filing_date) or " ",
        "PCT_PUBLICATION_NO": data.pct_publication_no or "                          ",
        "PCT_PUBLICATION_DATE_DMY": dmy_date(data.pct_publication_date) or " ",
        "DIVISIONAL_APPLICATION_NO": data.divisional_application_no or "    ",
        "DIVISIONAL_FILING_DATE_DMY": dmy_date(data.divisional_filing_date) or " ",
        "CONVERTED_APPLICATION_NO": data.converted_application_no or "    ",
        "CONVERTED_FILING_DATE_DMY": dmy_date(data.converted_filing_date) or " ",
        "STATE_TASK_AGENCY": data.state_task_agency,
        "STATE_TASK_NAME": data.state_task_name,
        "STATE_TASK_CODE": data.state_task_code,
        "TITLE_EN": data.title_en,
        "IPC": data.ipc,
        "APPLICANT_NAME": data.applicant_name,
        "APPLICANT_ADDRESS": data.applicant_address,
        "REPRESENTATIVE_CODE": data.representative_code,
        "REPRESENTATIVE_NAME": data.representative_name_en,
        "REPRESENTATIVE_ADDRESS": data.representative_address_en,
        "REPRESENTATIVE_PHONE": data.representative_phone,
        "REPRESENTATIVE_EMAIL": data.representative_email,
        "INVENTOR_NAME": inventor(0, "name"),
        "INVENTOR_NATIONALITY": inventor(0, "nationality"),
        "INVENTOR_ADDRESS": inventor(0, "address"),
        "PRIORITY_NO": data.priority_no,
        "PRIORITY_DATE_DMY": dmy_date(data.priority_date),
        "PRIORITY_COUNTRY": data.priority_country,
        "PRIORITY_NUMBERS": " ".join(item[0] for item in priorities),
        "PRIORITY_DATES_DMY": "     ".join(
            dmy_date(item[1]) for item in priorities
        ),
        "PRIORITY_COUNTRY_1": (
            priorities[0][2] if len(priorities) > 0 else ""
        ),
        "PRIORITY_COUNTRY_2": (
            priorities[1][2] if len(priorities) > 1 else ""
        ),
        "PRIORITY_COUNTRY_3": (
            priorities[2][2] if len(priorities) > 2 else ""
        ),
        "FILING_FEE_SUBJECTS": (
            _subject(data.filing_fee_count, "application")
            if data.filing_fee_selected else ""
        ),
        "FILING_FEE": (
            _fee_amount_comma(data.filing_fee) if data.filing_fee_selected else ""
        ),
        "FORMALITY_SUBJECTS": _subject(
            data.independent_claims, "independent claim", "independent claim(s)"
        ) if data.formality_fee_selected else "",
        "FORMALITY_FEE": (
            _fee_amount_comma(data.formality_fee)
            if data.formality_fee_selected else ""
        ),
        "EXTRA_PAGE_SUBJECTS": _subject(
            data.extra_spec_pages, "page", "page(s)", pad=False
        ) if data.extra_pages_fee_selected else "",
        "EXTRA_PAGES_FEE": (
            _fee_amount_comma(data.extra_pages_fee)
            if data.extra_pages_fee_selected else ""
        ),
        "CLASSIFICATION_SUBJECTS": (
            _subject(data.classification_subclasses, "subclass")
            if data.classification_fee_selected else ""
        ),
        "CLASSIFICATION_FEE": (
            _fee_amount_comma(data.classification_fee)
            if data.classification_fee_selected else ""
        ),
        "PRIORITY_SUBJECTS": (
            f"{_count(data.priority_request_count).zfill(2)} request/priority(s)"
            if data.priority_fee_selected and _count(data.priority_request_count)
            else ""
        ),
        "PRIORITY_FEE": (
            _fee_amount_comma(data.priority_fee)
            if data.priority_fee_selected else ""
        ),
        "AMENDMENT_SUBJECTS": _subject(
            data.amendment_request_count, "amended content", "amended contents"
        ) if data.amendment_fee_selected else "",
        "AMENDMENT_FEE": (
            _fee_amount_comma(data.amendment_fee)
            if data.amendment_fee_selected else ""
        ),
        "SEARCH_SUBJECTS": _subject(
            data.search_claims, "independent claim", "independent claim(s)"
        ) if data.search_fee_selected else "",
        "SEARCH_FEE": (
            _fee_amount_comma(data.search_fee) if data.search_fee_selected else ""
        ),
        "PUBLICATION_SUBJECTS": (
            _subject(data.publication_count, "application")
            if data.publication_fee_selected else ""
        ),
        "PUBLICATION_FEE": (
            _fee_amount_comma(data.publication_fee)
            if data.publication_fee_selected else ""
        ),
        "SUBSTANTIVE_SUBJECTS": _subject(
            data.substantive_claims, "independent claim", "independent claim(s)"
        ) if data.substantive_fee_selected else "",
        "SUBSTANTIVE_FEE": (
            _fee_amount_comma(data.substantive_fee)
            if data.substantive_fee_selected else ""
        ),
        "SUBSTANTIVE_EXTRA_PAGE_SUBJECTS": _subject(
            data.substantive_extra_pages, "page", "page(s)", pad=False
        ) if data.substantive_extra_fee_selected else "",
        "SUBSTANTIVE_EXTRA_FEE": (
            _fee_amount_comma(data.substantive_extra_fee)
            if data.substantive_extra_fee_selected else ""
        ),
        "TOTAL_FEE": _fee_amount_comma(data.total_fee),
        "REQUEST_FORM_PAGES": data.request_form_pages,
        "SPECIFICATION_PAGES": data.specification_pages,
        "ABSTRACT_PAGES": data.abstract_pages,
        "ABSTRACT_PAGE_LABEL": (
            "page" if _count(data.abstract_pages) == "1" else "pages"
        ),
        "VIETNAMESE_TRANSLATION_PAGES": data.vietnamese_translation_pages,
        "POA_TRANSLATION_PAGES": data.poa_translation_pages,
        "POA_ORIGINAL_APPLICATION_NO": data.poa_original_application_no,
        "FIRST_APPLICATION_COPY_COUNT": data.first_application_copy_count,
        "RECEIVING_OFFICER": _without_diacritics(data.receiving_officer),
        "FILING_DATE_EN": english_date(data.filing_date),
        "SIGNER_COMPANY": data.signer_company,
        "SIGNER_TITLE": data.signer_title,
        "SIGNER_NAME": data.signer_name,
        "ADDITIONAL_PAGES": data.additional_pages,
        "ADDITIONAL_PAGE_NO": (
            f" {data.additional_page_no}" if _clean_line(data.additional_page_no) else ""
        ),
        "AMENDMENT_TEXT_EN": data.amendment_text_en,
        "INVENTOR_2_NAME": inventor(1, "name"),
        "INVENTOR_2_NATIONALITY": inventor(1, "nationality"),
        "INVENTOR_2_ADDRESS": inventor(1, "address"),
        "INVENTOR_3_NAME": inventor(2, "name"),
        "INVENTOR_3_NATIONALITY": inventor(2, "nationality"),
        "INVENTOR_3_ADDRESS": inventor(2, "address"),
        "OTHER_DOCUMENT_1": _other_document(
            data.other_doc_1_name, data.other_doc_1_pages, 1
        ),
        "OTHER_DOCUMENT_2": _other_document(
            data.other_doc_2_name, data.other_doc_2_pages, 2
        ),
        "OTHER_DOCUMENT_3": _other_document(
            data.other_doc_3_name, data.other_doc_3_pages, 3
        ),
        "OTHER_DOCUMENT_4": _other_document(
            data.other_doc_4_name, data.other_doc_4_pages, 4
        ),
    }
    checkbox_states = {
        "CHECK_PATENT": data.application_type == "Patent",
        "CHECK_PATENT_HARD_COPY": (
            data.application_type == "Patent" and data.hard_copy_requested
        ),
        "CHECK_UTILITY": data.application_type == "Utility Solution",
        "CHECK_UTILITY_HARD_COPY": (
            data.application_type == "Utility Solution" and data.hard_copy_requested
        ),
        "CHECK_PCT": data.is_pct_application or bool(_clean_line(data.pct_application_no)),
        "CHECK_AMENDMENTS": data.has_filing_amendments,
        "CHECK_DIVISIONAL": data.is_divisional_application,
        "CHECK_CONVERTED": data.is_converted_application,
        "CHECK_STATE_BUDGET": data.is_state_budget_invention,
        "CHECK_APPLICANT_INVENTOR": data.applicant_is_inventor,
        "CHECK_FURTHER_APPLICANTS": data.has_further_applicants or len(_all_applicants(data)) > 1,
        "CHECK_REP_LEGAL": data.representative_is_legal,
        "CHECK_REP_IP_AGENT": data.representative_is_ip_agent,
        "CHECK_REP_OTHER": data.representative_is_other,
        "CHECK_FURTHER_INVENTORS": data.has_further_inventors or len(inventors) > 1,
        "CHECK_PRIORITY_VN": data.priority_basis_vietnam,
        "CHECK_PRIORITY_PARIS": data.priority_basis_paris,
        "CHECK_PRIORITY_OTHER": data.priority_basis_other,
        "CHECK_SUBSTANTIVE_REQUEST": data.substantive_exam_requested,
        "CHECK_FEE_FILING": data.filing_fee_selected,
        "CHECK_FEE_FORMALITY": data.formality_fee_selected,
        "CHECK_FEE_EXTRA_PAGES": data.extra_pages_fee_selected,
        "CHECK_FEE_CLASSIFICATION": data.classification_fee_selected,
        "CHECK_FEE_PRIORITY": data.priority_fee_selected,
        "CHECK_FEE_AMENDMENT": data.amendment_fee_selected,
        "CHECK_FEE_SEARCH": data.search_fee_selected,
        "CHECK_FEE_PUBLICATION": data.publication_fee_selected,
        "CHECK_FEE_SUBSTANTIVE": data.substantive_fee_selected,
        "CHECK_FEE_SUBSTANTIVE_EXTRA": data.substantive_extra_fee_selected,
        "CHECK_DOC_REQUEST_FORM": data.has_request_form,
        "CHECK_DOC_SPECIFICATION": data.has_specification,
        "CHECK_DOC_FEE_RECEIPT": data.has_fee_receipt,
        "CHECK_DOC_ABSTRACT": data.has_abstract,
        "CHECK_DOC_VI_TRANSLATION": data.has_vietnamese_translation,
        "CHECK_DOC_POA": data.has_power_of_attorney,
        "CHECK_DOC_POA_TRANSLATION": data.has_poa_translation,
        "CHECK_DOC_POA_ORIGINAL": data.has_poa_original,
        "CHECK_DOC_POA_COPY": data.has_poa_copy,
        "CHECK_DOC_POA_FOLLOW": data.poa_original_will_follow,
        "CHECK_DOC_POA_FILED": data.poa_original_filed_before,
        "CHECK_DOC_PRIORITY": data.has_priority_documents,
        "CHECK_DOC_FIRST_APPLICATION": data.has_first_application_copy,
        "CHECK_DOC_PRIORITY_ASSIGNMENT": data.has_priority_assignment,
        "CHECK_DOC_APPLICATION_ASSIGNMENT": data.has_application_assignment,
        "CHECK_DOC_ADDITIONAL": data.has_additional_documents,
        "CHECK_AMENDMENT_APPLICANT_NAME": False,
        "CHECK_AMENDMENT_APPLICANT_ADDRESS": False,
        "CHECK_AMENDMENT_OTHER": data.has_filing_amendments,
        "CHECK_OTHER_APPLICANT_INVENTOR": False,
        "CHECK_DUPLICATE_PATENT_CERTIFICATE": False,
    }
    for checkbox_name, checked in checkbox_states.items():
        values.update(_checkbox_tokens(checkbox_name, checked))
    return values


def _replace_tokens(payload: bytes, values: dict[str, str]) -> bytes:
    text = payload.decode("utf-8")
    for token, value in values.items():
        text = text.replace("{{" + token + "}}", escape(str(value or ""), quote=False))
    return text.encode("utf-8")


def _replace_barcode_suffix(payload: bytes, suffix: str) -> bytes:
    normalized = _clean_line(suffix).upper()
    if normalized == "SC":
        return payload
    if normalized != "HI":
        raise FilingError(f"Mã loại đơn cạnh barcode không hợp lệ: {suffix}")
    pattern = re.compile(rb"(<w:t(?: [^>]*)?>)SC(</w:t>)")
    matches = pattern.findall(payload)
    if len(matches) != 1:
        raise FilingError(
            "Mẫu Application phải có đúng một nhãn SC cạnh barcode."
        )
    return pattern.sub(rb"\1HI\2", payload, count=1)


def _insert_additional_inventor_rows(
    payload: bytes,
    inventors: list[dict[str, str]],
) -> bytes:
    additional = inventors[3:]
    if not additional:
        return payload

    locator = b"{{INVENTOR_3_NAME}}"
    token_position = payload.find(locator)
    if token_position < 0:
        raise FilingError(
            "Mẫu Application không có dòng OTHER INVENTOR(S) để chèn thêm tác giả."
        )
    row_start = payload.rfind(b"<w:tr", 0, token_position)
    row_end_marker = payload.find(b"</w:tr>", token_position)
    if row_start < 0 or row_end_marker < 0:
        raise FilingError("Không xác định được dòng mẫu OTHER INVENTOR(S).")
    row_end = row_end_marker + len(b"</w:tr>")
    template_row = payload[row_start:row_end]
    required_tokens = (
        b"{{INVENTOR_3_NAME}}",
        b"{{INVENTOR_3_NATIONALITY}}",
        b"{{INVENTOR_3_ADDRESS}}",
    )
    if not all(token in template_row for token in required_tokens):
        raise FilingError("Dòng mẫu OTHER INVENTOR(S) không đầy đủ trường dữ liệu.")

    inserted_rows = []
    for record in additional:
        inserted_rows.append(
            _replace_tokens(
                template_row,
                {
                    "INVENTOR_3_NAME": record.get("name", ""),
                    "INVENTOR_3_NATIONALITY": record.get("nationality", ""),
                    "INVENTOR_3_ADDRESS": record.get("address", ""),
                },
            )
        )
    payload = payload[:row_end] + b"".join(inserted_rows) + payload[row_end:]
    # The template joins every continuation paragraph to the next one.  With
    # many inventors Word then pushes the whole chain to another page, leaving
    # a nearly empty sheet.  Allow Word to break this continuation table only;
    # keep the content, font, table structure and the other pages unchanged.
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    root = etree.fromstring(payload)
    target = root.xpath('//w:tr[.//w:t[contains(., "{{INVENTOR_3_NAME}}")]]', namespaces=ns)
    if len(target) != 1:
        raise FilingError("Không xác định được bảng tác giả bổ sung trong mẫu Word.")
    for keep in target[0].getparent().xpath('.//w:pPr/w:keepNext', namespaces=ns):
        keep.getparent().remove(keep)
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


def _expand_applicants_and_priorities(
    payload: bytes,
    applicants: list[dict[str, str]],
    priorities: list[tuple[str, str, str]],
) -> bytes:
    """Repeat the user's own continuation blocks and priority table cells."""
    if len(applicants) < 2 and len(priorities) < 2:
        return payload
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    w = "{" + ns["w"] + "}"
    root = etree.fromstring(payload)

    def text(element):
        return "".join(element.itertext())

    def expandable(row):
        for height in row.findall("./w:trPr/w:trHeight", ns):
            height.set(w + "hRule", "atLeast")
        # Cloned paragraphs must not reuse Word's paragraph identifiers.
        for element in row.iter():
            for key in list(element.attrib):
                if key.endswith("}paraId") or key.endswith("}textId"):
                    del element.attrib[key]

    if len(applicants) > 1:
        row = next((item for item in root.findall(".//w:tr", ns)
                    if "OTHER APPLICANT(S)" in text(item)), None)
        if row is None:
            raise FilingError("Mẫu Application thiếu mục OTHER APPLICANT(S).")
        parent = row.getparent()
        position = parent.index(row)
        for index, applicant in enumerate(applicants[1:]):
            new_row = deepcopy(row)
            expandable(new_row)
            for paragraph in list(new_row.findall(".//w:p", ns)):
                label = _clean_line(text(paragraph))
                if index and "OTHER APPLICANT(S)" in label:
                    paragraph.getparent().remove(paragraph)
                    continue
                key = "name" if label.startswith("Full name") else "address" if label.startswith("Address") else ""
                if key:
                    runs = paragraph.findall("w:r", ns)
                    run = etree.SubElement(paragraph, w + "r")
                    if runs and runs[-1].find("w:rPr", ns) is not None:
                        run.append(deepcopy(runs[-1].find("w:rPr", ns)))
                    value = etree.SubElement(run, w + "t")
                    value.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                    value.text = " " + applicant[key]
            parent.insert(position + index, new_row)
        parent.remove(row)

    if len(priorities) > 1:
        row = next((item for item in root.findall(".//w:tr", ns)
                    if "{{PRIORITY_NO}}" in text(item)), None)
        if row is None:
            raise FilingError("Mẫu Application thiếu bảng dữ liệu ưu tiên.")
        cells = row.findall("w:tc", ns)
        tokens = ("PRIORITY_NO", "PRIORITY_DATE_DMY", "PRIORITY_COUNTRY")
        if len(cells) != 4 or any("{{" + token + "}}" not in text(cell)
                                  for cell, token in zip(cells[1:], tokens)):
            raise FilingError("Cấu trúc bảng ưu tiên của mẫu Application không hợp lệ.")
        template_row = deepcopy(row)
        parent = row.getparent()
        position = parent.index(row)
        # The existing explanatory cell spans the headings and all records.
        height = row.find("./w:trPr/w:trHeight", ns)
        if height is not None:
            height.getparent().remove(height)
        merge = etree.SubElement(cells[0].find("w:tcPr", ns), w + "vMerge")
        merge.set(w + "val", "restart")
        for cell, token in zip(cells[1:], tokens):
            for paragraph in list(cell.findall("w:p", ns)):
                if "{{" + token + "}}" in text(paragraph):
                    cell.remove(paragraph)
        for index, (number, filing_date, country) in enumerate(priorities):
            new_row = deepcopy(template_row)
            expandable(new_row)
            for height in new_row.findall("./w:trPr/w:trHeight", ns):
                height.getparent().remove(height)
            new_cells = new_row.findall("w:tc", ns)
            for paragraph in list(new_cells[0].findall("w:p", ns)):
                new_cells[0].remove(paragraph)
            etree.SubElement(new_cells[0], w + "p")
            etree.SubElement(new_cells[0].find("w:tcPr", ns), w + "vMerge")
            for cell, token, value in zip(new_cells[1:], tokens, (number, dmy_date(filing_date), country)):
                for paragraph in list(cell.findall("w:p", ns)):
                    if "{{" + token + "}}" not in text(paragraph):
                        cell.remove(paragraph)
                for node in cell.findall(".//w:t", ns):
                    if node.text:
                        node.text = node.text.replace("{{" + token + "}}", value)
            parent.insert(position + index + 1, new_row)
    return etree.tostring(root, encoding="UTF-8", xml_declaration=True, standalone=True)


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", wintypes.DWORD * 3),
    ]


def _image_to_emf(image: Image.Image, size: tuple[int, int] = (167, 99)) -> bytes:
    if os.name != "nt":
        raise FilingError("Chức năng tạo mã vạch EMF yêu cầu Windows.")
    image = image.convert("L").resize(size, Image.Resampling.LANCZOS)
    image = image.point(lambda value: 0 if value < 190 else 255).convert("RGB")
    width, height = image.size
    row_stride = ((width * 3 + 3) // 4) * 4
    pixels = image.load()
    rows: list[bytes] = []
    for y in range(height - 1, -1, -1):
        row = bytearray()
        for x in range(width):
            red, green, blue = pixels[x, y]
            row.extend((blue, green, red))
        row.extend(b"\0" * (row_stride - width * 3))
        rows.append(bytes(row))
    bits = b"".join(rows)

    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi.CreateEnhMetaFileW.argtypes = [
        wintypes.HDC,
        wintypes.LPCWSTR,
        ctypes.POINTER(_RECT),
        wintypes.LPCWSTR,
    ]
    gdi.CreateEnhMetaFileW.restype = wintypes.HDC
    gdi.StretchDIBits.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(_BITMAPINFO),
        wintypes.UINT,
        wintypes.DWORD,
    ]
    gdi.StretchDIBits.restype = ctypes.c_int
    gdi.CloseEnhMetaFile.argtypes = [wintypes.HDC]
    gdi.CloseEnhMetaFile.restype = wintypes.HANDLE
    gdi.DeleteEnhMetaFile.argtypes = [wintypes.HANDLE]
    gdi.DeleteEnhMetaFile.restype = wintypes.BOOL

    descriptor, temporary_name = tempfile.mkstemp(suffix=".emf")
    os.close(descriptor)
    temporary = Path(temporary_name)
    temporary.unlink(missing_ok=True)
    try:
        frame = _RECT(
            0,
            0,
            round(width / 96 * 2.54 * 100),
            round(height / 96 * 2.54 * 100),
        )
        hdc = gdi.CreateEnhMetaFileW(
            None, str(temporary), ctypes.byref(frame), "HAVIP\0Barcode\0\0"
        )
        if not hdc:
            raise ctypes.WinError(ctypes.get_last_error())
        header = _BITMAPINFOHEADER(
            ctypes.sizeof(_BITMAPINFOHEADER),
            width,
            height,
            1,
            24,
            0,
            len(bits),
            0,
            0,
            0,
            0,
        )
        bitmap = _BITMAPINFO(header, (0, 0, 0))
        buffer = ctypes.create_string_buffer(bits)
        copied = gdi.StretchDIBits(
            hdc,
            0,
            0,
            width,
            height,
            0,
            0,
            width,
            height,
            buffer,
            ctypes.byref(bitmap),
            0,
            0x00CC0020,
        )
        handle = gdi.CloseEnhMetaFile(hdc)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        gdi.DeleteEnhMetaFile(handle)
        if copied <= 0 or not temporary.exists():
            raise FilingError("Không tạo được mã vạch EMF.")
        return temporary.read_bytes()
    except FilingError:
        raise
    except Exception as exc:
        raise FilingError(f"Không tạo được mã vạch EMF: {exc}") from exc
    finally:
        temporary.unlink(missing_ok=True)


def extract_barcode_png(pdf_path: str | os.PathLike[str]) -> bytes:
    source = Path(pdf_path).resolve()
    try:
        with pdfplumber.open(source) as pdf:
            page = pdf.pages[0]
            images = page.images
            if not images:
                raise FilingError("Không tìm thấy mã vạch trên trang đầu của PDF.")
            likely_barcodes = [
                item
                for item in images
                if float(item.get("x0", 0)) > float(page.width) * 0.4
                and float(item.get("top", page.height)) < float(page.height) * 0.3
                and float(item.get("width", 0)) > float(item.get("height", 1)) * 2
            ]
            if not likely_barcodes:
                raise FilingError("Chưa tách được mã vạch trên trang đầu. Vui lòng dùng PDF gốc có mã vạch rõ; app không lấy cả ảnh trang làm mã vạch.")
            candidate = max(
                likely_barcodes,
                key=lambda item: float(item.get("width", 0))
                * float(item.get("height", 0)),
            )
            bbox = (
                float(candidate["x0"]),
                float(candidate["top"]),
                float(candidate["x1"]),
                float(candidate["bottom"]),
            )
            page_width = float(page.width)
            page_height = float(page.height)

        document = pdfium.PdfDocument(str(source))
        try:
            rendered = document[0].render(scale=4).to_pil().convert("RGB")
        finally:
            document.close()
        scale_x = rendered.width / page_width
        scale_y = rendered.height / page_height
        left = max(0, round(bbox[0] * scale_x))
        top = max(0, round(bbox[1] * scale_y))
        right = min(rendered.width, round(bbox[2] * scale_x))
        bottom = min(rendered.height, round(bbox[3] * scale_y))
        if right - left < 20 or bottom - top < 10:
            raise FilingError("Vùng mã vạch nhận dạng được trong PDF quá nhỏ.")
        barcode = rendered.crop((left, top, right, bottom)).convert("L")
        barcode = barcode.point(lambda value: 0 if value < 190 else 255).convert("RGB")
        output = io.BytesIO()
        barcode.save(output, format="PNG", optimize=True)
        return output.getvalue()
    except FilingError:
        raise
    except Exception as exc:
        raise FilingError(f"Không lấy được mã vạch từ PDF: {exc}") from exc


def _copy_and_fill_docx(
    template: Path,
    output: Path,
    values: dict[str, str],
    barcode_png: bytes,
    inventors: list[dict[str, str]],
    barcode_suffix: str,
    applicants: list[dict[str, str]] | None = None,
    priorities: list[tuple[str, str, str]] | None = None,
) -> None:
    try:
        with zipfile.ZipFile(template) as source_zip:
            media_name = (
                "word/media/image1.emf"
                if "word/media/image1.emf" in source_zip.namelist()
                else "word/media/image1.png"
            )
            with zipfile.ZipFile(output, "w") as output_zip:
                for info in source_zip.infolist():
                    payload = source_zip.read(info)
                    if (
                        media_name.endswith(".emf")
                        and info.filename == "[Content_Types].xml"
                    ):
                        payload = payload.replace(
                            b'<Default Extension="emf" ContentType="image/x-emf"/>',
                            b'<Default Extension="png" ContentType="image/png"/>',
                        )
                    elif (
                        media_name.endswith(".emf")
                        and info.filename == "word/_rels/document.xml.rels"
                    ):
                        payload = payload.replace(
                            b"media/image1.emf",
                            b"media/image1.png",
                        )
                    elif info.filename.endswith(".xml"):
                        if info.filename == "word/document.xml":
                            payload = _insert_additional_inventor_rows(
                                payload,
                                inventors,
                            )
                            payload = _expand_applicants_and_priorities(
                                payload, applicants or [], priorities or [],
                            )
                            payload = _replace_barcode_suffix(
                                payload,
                                barcode_suffix,
                            )
                        payload = _replace_tokens(payload, values)
                    elif info.filename == media_name:
                        output_zip.writestr(
                            "word/media/image1.png",
                            barcode_png,
                            compress_type=zipfile.ZIP_DEFLATED,
                        )
                        continue
                    output_zip.writestr(info, payload)
    except Exception as exc:
        output.unlink(missing_ok=True)
        raise FilingError(f"Không tạo được file Application Word: {exc}") from exc

    with zipfile.ZipFile(output) as generated:
        remaining = []
        for name in generated.namelist():
            if name.endswith(".xml"):
                remaining.extend(
                    TOKEN_PATTERN.findall(generated.read(name).decode("utf-8"))
                )
        if remaining:
            output.unlink(missing_ok=True)
            raise FilingError(
                "Mẫu Application còn trường chưa được thay: "
                + ", ".join(sorted(set(remaining)))
            )


def validate_for_generation(data: FilingData) -> list[str]:
    missing = []
    required = (
        ("số đơn", data.application_no),
        ("ngày nộp đơn", data.filing_date),
        ("tên sáng chế tiếng Anh", data.title_en),
        ("chủ đơn", data.applicant_name),
        ("tác giả", data.inventor_name),
    )
    for label, value in required:
        if not _clean_line(value):
            missing.append(label)
    if not Path(data.source_pdf).exists():
        missing.append("file PDF nguồn")
    return missing


def _is_utility_solution(data: FilingData) -> bool:
    return (
        _clean_line(data.application_type).lower() == "utility solution"
        or data.application_no.startswith("2-")
    )


def _report_subject_text(
    data: FilingData,
    earliest_priority_no: str = "",
) -> str:
    """Build the exact text placed after ``Re.:`` in the full Report template."""
    application_type = "Utility Solution" if _is_utility_solution(data) else "Patent"
    application_no = _clean_line(data.application_no)
    pct_application_no = _clean_line(data.pct_application_no)
    if pct_application_no:
        return (
            "Vietnam – Entry into the national phase of the PCT application No. "
            f"{pct_application_no} under {application_type} Application No. "
            f"{application_no}"
        )

    subject = (
        f"Vietnam –New {application_type} Application No. {application_no}"
    )
    priority_no = _clean_line(earliest_priority_no)
    if priority_no:
        subject += f" claiming priority from {priority_no}"
    return subject


def generate_english_application(
    data: FilingData,
    output_dir: str | os.PathLike[str],
    template_dir: str | os.PathLike[str] | None = None,
) -> Path:
    missing = validate_for_generation(data)
    if missing:
        raise FilingError("Thiếu thông tin bắt buộc: " + ", ".join(missing) + ".")
    destination = Path(output_dir).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    templates = Path(template_dir).resolve() if template_dir else _resource_dir()
    # The Patent Application form already contains both Patent and Utility
    # Solution checkboxes. Use it as the single layout authority for both types.
    template = templates / "EN_Application_Filing_Template.docx"
    if not template.exists():
        raise FilingError(f"Không tìm thấy mẫu Application: {template}")
    output = destination / (
        f"{_safe_case_name(data.application_no)} [EN] Application as filed.docx"
    )
    _copy_and_fill_docx(
        template,
        output,
        _token_values(data),
        extract_barcode_png(data.source_pdf),
        _all_inventors(data),
        "HI" if _is_utility_solution(data) else "SC",
        _all_applicants(data),
        _all_priorities(data),
    )
    return output


def _report_replacements(data: FilingData) -> list[dict[str, str]]:
    second_address_line = "^p".join(
        part
        for part in (
            _clean_line(data.recipient_address_line2),
            _clean_line(data.recipient_address_line3),
        )
        if part
    )
    recipient_email_and_attention = (
        f"{_clean_line(data.recipient_email_label) or 'Email'}: "
        + _clean_line(data.recipient_email)
        if _clean_line(data.recipient_email)
        else ""
    )
    if _clean_line(data.recipient_attention):
        recipient_email_and_attention += (
            ("^p" if recipient_email_and_attention else "")
            + "Attn.: "
            + _clean_line(data.recipient_attention)
        )
    priority_records = [
        (data.priority_no, data.priority_date),
        (data.priority_2_no, data.priority_2_date),
        (data.priority_3_no, data.priority_3_date),
    ]
    dated_priorities = [
        (parsed, _clean_line(number), _clean_line(priority_date))
        for number, priority_date in priority_records
        if (parsed := _parse_date(priority_date))
    ]
    if dated_priorities:
        _, earliest_priority_no, earliest_priority_date = min(
            dated_priorities, key=lambda item: item[0]
        )
    else:
        earliest_priority_no, earliest_priority_date = next(
            (
                (_clean_line(number), _clean_line(priority_date))
                for number, priority_date in priority_records
                if _clean_line(number) or _clean_line(priority_date)
            ),
            ("", ""),
        )

    priority_numbers = "; ".join(number for number, _, _ in _all_priorities(data) if number)
    subject_new = _report_subject_text(data, priority_numbers or earliest_priority_no)
    applicants = _all_applicants(data)
    applicant_report = (
        "^p".join(record["name"] + ("^l" + record["address"] if record["address"] else "")
                   for record in applicants)
        if len(applicants) > 1 else data.applicant_name
    )

    deadline_basis = earliest_priority_date or data.filing_date
    substantive_deadline = _add_months(deadline_basis, 36)
    if not substantive_deadline:
        substantive_deadline = data.substantive_exam_deadline
    if data.substantive_fee_selected:
        substantive_request_new = ""
    elif earliest_priority_date:
        substantive_request_new = (
            "The deadline for submitting a request for substantive examination is "
            f"{_report_english_date(substantive_deadline)} "
            "(36 months from the priority date of "
            f"{_report_english_date(earliest_priority_date)}). "
            "Please kindly let us know when your client wishes to submit the said request."
        )
    else:
        substantive_request_new = (
            "The deadline for submitting a request for substantive examination is "
            f"{_report_english_date(substantive_deadline)} "
            "(36 months from the filing date of "
            f"{_report_english_date(data.filing_date)}). "
            "Please kindly let us know when your client wishes to submit the said request."
        )

    poa_required = (
        not data.has_power_of_attorney
        or data.poa_original_will_follow
    )
    poa_deadline = _add_months(data.filing_date, 1) or data.poa_deadline
    requested_documents = (
        "Power of Attorney and Priority document"
        if earliest_priority_no
        else "Power of Attorney"
    )
    poa_request_new = (
        "To complete the filing procedure, please send us an originally signed "
        f"{requested_documents}, preferably by {_report_english_date(poa_deadline)} "
        "(preferably 01 month from the filing date)."
        if poa_required
        else ""
    )

    subject_old = (
        "Vietnam –New Patent Application No. 1-2026-03056 claiming priority from…"
    )
    subject_old_ascii_dash = (
        "Vietnam -New Patent Application No. 1-2026-03056 claiming priority from…"
    )
    substantive_request_old = (
        "The deadline for submitting a request for substantive examination is "
        "15 April 2028 (36 months from the priority date of 15 April 2025). "
        "Please kindly let us know when your client wishes to submit the said request."
    )
    poa_request_old = (
        "To complete the filing procedure, please send us an originally signed "
        "Power of Attorney, preferably by 15 May 2026 "
        "(preferably 01 month from the filing date)"
    )
    old_priority_document_clause = (
        " and as well as the original priority document, which must be submitted "
        "no later than 15 July 2026 (3 months from the filing date)."
    )
    recipient_telephone_line = (
        f"{_clean_line(data.recipient_telephone_label) or 'Tel'}: "
        f"{_clean_line(data.recipient_telephone)}"
        if _clean_line(data.recipient_telephone)
        else ""
    )
    recipient_facsimile_line = (
        f"{_clean_line(data.recipient_facsimile_label) or 'Fax'}: "
        f"{_clean_line(data.recipient_facsimile)}"
        if _clean_line(data.recipient_facsimile)
        else ""
    )
    pairs = [
        (subject_old, subject_new),
        (subject_old_ascii_dash, subject_new),
        (substantive_request_old, substantive_request_new),
        (poa_request_old, poa_request_new),
        (old_priority_document_clause, ""),
        ("PT/9137/Onestop/24/VN", data.yr_ref),
        ("PINTAS CONSULTING GROUP SDN. BHD.", data.recipient_name),
        ("No.19, Jalan SS 1/36, 47300 Petaling Jaya,", data.recipient_address_line1),
        ("Selangor, Malaysia.", second_address_line),
        ("Tel: +603- 7876 5050", recipient_telephone_line),
        ("Fax: +603- 7876 2678", recipient_facsimile_line),
        ("+603- 7876 5050", data.recipient_telephone),
        ("+603- 7876 2678", data.recipient_facsimile),
        ("Email: patent23@pintas-ip.com", recipient_email_and_attention),
        ("1727/MA001/VN", data.or_ref),
        ("16 April 2026", _report_english_date(data.report_date)),
        ("Dear Colleagues,", data.salutation),
        ("A FOOTWEAR PROTECTION DEVICE", data.title_en),
        ("15 April 2026", _report_english_date(data.filing_date)),
        ("1-2026-03056", data.application_no),
        ("One Stop Shoes & Uniforms (M) Sdn. Bhd.", applicant_report),
        ("1380/IN/26", data.debit_note_no),
        ("Do Thi My Lien", data.signer_name),
        ("Patent Attorney", data.signer_role),
    ]
    return [
        {"old": old, "new": _clean_line(str(new or ""))}
        for old, new in sorted(pairs, key=lambda item: len(item[0]), reverse=True)
        if old
    ]


POWERSHELL_REPORT_SCRIPT = r"""
param(
    [Parameter(Mandatory=$true)][string]$DocumentPath,
    [Parameter(Mandatory=$true)][string]$MapPath
)
$ErrorActionPreference = "Stop"
$word = $null
$document = $null
function Replace-StoryText($Document, [string]$Old, [string]$New) {
    for ($storyType = 1; $storyType -le 17; $storyType++) {
        $range = $null
        try { $range = $Document.StoryRanges.Item($storyType) } catch { $range = $null }
        while ($null -ne $range) {
            $matches = 0
            while (([string]$range.Text).IndexOf($Old, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                $matches++
                if ($matches -gt 1000) { throw "Too many replacements in one report field." }
                $search = $range.Duplicate
                $find = $search.Find
                $find.ClearFormatting()
                $find.Replacement.ClearFormatting()
                $found = $find.Execute($Old, $false, $false, $false, $false, $false, $true, 0, $false)
                if (-not $found) { throw "Word could not locate a report field." }
                # Each pass removes its search token entirely. This avoids
                # Word Find repeating the previous hit after case-only edits.
                $search.Text = $New
            }
            $range = $range.NextStoryRange
        }
    }
}
try {
    $pairs = Get-Content -LiteralPath $MapPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $document = $word.Documents.Open($DocumentPath, $false, $false)
    $protected = New-Object System.Collections.ArrayList
    $prefix = "SOFTIP" + [Guid]::NewGuid().ToString("N")
    $fieldIndex = 0
    foreach ($pair in $pairs) {
        $fieldIndex++
        $marker = $prefix + "FIELD" + $fieldIndex + "END"
        $replacement = ([string]$pair.new).Replace('^p', "`r").Replace('^l', [string][char]11)
        Replace-StoryText $document ([string]$pair.old) $marker
        [void]$protected.Add([pscustomobject]@{marker=$marker; replacement=$replacement})
    }
    # Fill only after every original field has been protected: user-entered
    # references/dates/names must not be altered by a subsequent template match.
    foreach ($field in $protected) {
        Replace-StoryText $document ([string]$field.marker) ([string]$field.replacement)
    }
    $document.Save()
}
finally {
    if ($null -ne $document) {
        try { $document.Close($false) } catch {}
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($document)
    }
    if ($null -ne $word) {
        try { $word.Quit() } catch {}
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($word)
    }
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
}
"""


def generate_report_doc(
    data: FilingData,
    output_dir: str | os.PathLike[str],
    template_dir: str | os.PathLike[str] | None = None,
) -> Path:
    destination = Path(output_dir).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    templates = Path(template_dir).resolve() if template_dir else _resource_dir()
    template = templates / "Report_Filing_Template.doc"
    if not template.exists():
        raise FilingError(f"Không tìm thấy mẫu Report: {template}")
    output = destination / f"{_safe_case_name(data.application_no)} Report on filing.doc"
    shutil.copy2(template, output)

    temporary_dir = Path(tempfile.mkdtemp(prefix="havip_report_"))
    map_path = temporary_dir / "replacements.json"
    script_path = temporary_dir / "replace_report.ps1"
    try:
        map_path.write_text(
            json.dumps(_report_replacements(data), ensure_ascii=False, indent=2),
            encoding="utf-8-sig",
        )
        script_path.write_text(POWERSHELL_REPORT_SCRIPT, encoding="ascii")
        startupinfo = None
        creationflags = 0
        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = 0
            creationflags = subprocess.CREATE_NO_WINDOW
        process = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-DocumentPath",
                str(output),
                "-MapPath",
                str(map_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            startupinfo=startupinfo,
            creationflags=creationflags,
        )
        if process.returncode != 0:
            detail = _clean_line(process.stderr or process.stdout)
            raise FilingError(
                "Không thể cập nhật file Report bằng Microsoft Word. "
                "Anh kiểm tra máy đã cài Word và đóng file mẫu nếu đang mở."
                + (f" Chi tiết: {detail}" if detail else "")
            )
        if not output.exists() or output.read_bytes()[:8] != OLE_SIGNATURE:
            raise FilingError("Microsoft Word không lưu được file Report .doc hợp lệ.")
        return output
    except FilingError:
        try:
            output.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    except Exception as exc:
        try:
            output.unlink(missing_ok=True)
        except OSError:
            pass
        raise FilingError(
            "Không thể tạo Report .doc. Chức năng này cần Microsoft Word được cài đặt "
            f"trên máy. Chi tiết: {exc}"
        ) from exc
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def generate_documents(
    data: FilingData,
    output_dir: str | os.PathLike[str],
    template_dir: str | os.PathLike[str] | None = None,
) -> list[Path]:
    destination = Path(output_dir).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".havip_staging_", dir=destination))
    try:
        staged_application = generate_english_application(data, staging, template_dir)
        staged_report = generate_report_doc(data, staging, template_dir)
        outputs = [
            destination / staged_application.name,
            destination / staged_report.name,
        ]
        os.replace(staged_application, outputs[0])
        os.replace(staged_report, outputs[1])
        return outputs
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def verify_docx_basic(paths: Iterable[str | os.PathLike[str]]) -> list[str]:
    checks: list[str] = []
    for item in paths:
        path = Path(item)
        if not path.exists() or path.stat().st_size < 1000:
            raise FilingError(f"File kết quả không hợp lệ: {path}")
        if path.suffix.lower() == ".docx":
            try:
                with zipfile.ZipFile(path) as archive:
                    if "word/document.xml" not in archive.namelist():
                        raise FilingError(f"File DOCX thiếu document.xml: {path.name}")
                    if TOKEN_PATTERN.search(
                        archive.read("word/document.xml").decode("utf-8")
                    ):
                        raise FilingError(f"File DOCX còn trường mẫu: {path.name}")
            except zipfile.BadZipFile as exc:
                raise FilingError(f"File DOCX bị lỗi: {path.name}") from exc
        elif path.suffix.lower() == ".doc":
            if path.read_bytes()[:8] != OLE_SIGNATURE:
                raise FilingError(f"File DOC không đúng định dạng Word: {path.name}")
        checks.append(f"{path.name}: OK ({path.stat().st_size:,} bytes)")
    return checks


def data_from_mapping(mapping: dict) -> FilingData:
    allowed = {item.name for item in fields(FilingData)}
    clean = {key: value for key, value in mapping.items() if key in allowed}
    if not isinstance(clean.get("warnings", []), list):
        clean["warnings"] = []
    clean["inventors"] = _normalized_inventor_records(clean.get("inventors", []))
    clean["applicants"] = _normalized_applicant_records(clean.get("applicants", []))
    data = FilingData(**clean)
    data.applicants = _all_applicants(data)
    if data.applicants:
        data.applicant_name = data.applicants[0]["name"]
        data.applicant_address = data.applicants[0]["address"]
    if len(data.applicants) > 1:
        data.has_further_applicants = True
    if _clean_line(data.pct_application_no):
        data.is_pct_application = True
    if len(_all_inventors(data)) > 1:
        data.has_further_inventors = True
    return data
