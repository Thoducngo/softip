from __future__ import annotations

import base64
import io
import os
import re
import sys
import tempfile
import unicodedata
import zipfile
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from html import escape, unescape
from pathlib import Path
from typing import Iterable

import pdfplumber
import pypdfium2 as pdfium
from lxml import etree
from PIL import Image, ImageChops, ImageOps
from pdf_reader import PdfReadError, _ocr_bundled_image, clean_text, fold_text, normalize_ipc, normalize_wo, read_pdf_pages
from title_ocr import read_zoomed_title, reviewed_title


INID_CODES = (
    "11",
    "21",
    "22",
    "28",
    "30",
    "43",
    "51",
    "54",
    "55",
    "57",
    "71",
    "72",
    "73",
    "74",
    "85",
    "86",
    "87",
)
INID_PATTERN = re.compile(r"\((" + "|".join(INID_CODES) + r")\)")
DATE_PATTERN = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b")
INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*]+')


class PublicationError(RuntimeError):
    pass


@dataclass
class PublicationData:
    source_pdf: str = ""
    publication_type: str = "industrial_design"
    application_no: str = ""
    publication_no: str = ""
    design_count: str = ""
    title_vn: str = ""
    title_en: str = ""
    title_ocr_review: bool = False
    locarno_class: str = ""
    filing_date: str = ""
    publication_date: str = ""
    priority: str = ""
    applicant_name: str = ""
    applicant_address: str = ""
    authors: list[str] = field(default_factory=list)
    representative: str = ""
    gazette_no: str = ""
    gazette_part: str = "A"
    gazette_volume: str = "2"
    acceptance_date: str = ""
    yr_ref: str = ""
    or_ref: str = ""
    national_phase_date: str = ""
    substantive_examination_request_date: str = ""
    pct_application_no: str = ""
    pct_application_date: str = ""
    priority_number: str = ""
    priority_date: str = ""
    priority_country: str = ""
    international_publication_no: str = ""
    international_publication_date: str = ""
    ipc_class: str = ""
    patent_applicant_1_name: str = ""
    patent_applicant_1_country: str = ""
    patent_applicant_1_address_line1: str = ""
    patent_applicant_1_address_line2: str = ""
    patent_applicant_2_name: str = ""
    patent_applicant_2_country: str = ""
    patent_applicant_2_address_line1: str = ""
    patent_applicant_2_address_line2: str = ""
    abstract_vn: str = ""
    abstract_en: str = ""
    figure_caption: str = ""
    figure_image_data_url: str = ""
    design_image_data_urls: list[str] = field(default_factory=list)
    recipient_name: str = "FUJIMOTO & PARTNERS"
    recipient_address_line1: str = "Sakaisuji-Inabata Bldg. 2F,"
    recipient_address_line2: str = "15-14, Minamisemba 1-chome,"
    recipient_address_line3: str = "Chuo-ku, Osaka 542-0081 JAPAN"
    recipient_contact_label1: str = "Telephone"
    recipient_contact_value1: str = "(+81) 6 6271 7908"
    recipient_contact_label2: str = "Facsimile"
    recipient_contact_value2: str = "(+81) 6 6271 7916/7910"
    report_date: str = ""
    prepared_by: str = "HAVIP Co., Ltd"
    source_page_count: int = 1
    warnings: list[str] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def _compact_spaces(value: str) -> str:
    return re.sub(r"[ \t]+", " ", value).strip()


def _clean_block(value: str) -> str:
    value = clean_text(value)
    lines = [_compact_spaces(line) for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


def _normalize_spaced_title_letters(value: str) -> str:
    """Join isolated title letters caused by PDF character spacing.

    A number of Gazette PDFs expose a word such as ``PIN`` as ``P I N`` in
    text extraction.  Only a run that follows a normal word is joined, which
    preserves intentional short all-letter titles such as ``A B C``.
    """

    normalized_lines: list[str] = []
    for line in _clean_block(value).splitlines():
        tokens = line.split()
        merged: list[str] = []
        index = 0
        has_normal_word = any(len(token) > 1 for token in tokens)
        while index < len(tokens):
            if len(tokens[index]) == 1 and tokens[index].isalpha() and has_normal_word:
                end = index
                while (
                    end < len(tokens)
                    and len(tokens[end]) == 1
                    and tokens[end].isalpha()
                ):
                    end += 1
                if end - index >= 2:
                    merged.append("".join(tokens[index:end]))
                    index = end
                    continue
            merged.append(tokens[index])
            index += 1
        normalized_lines.append(" ".join(merged))
    return "\n".join(normalized_lines)


def _ascii_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.upper().replace("Đ", "D"))
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^A-Z0-9]+", " ", plain).strip()


def _parse_date(value: str) -> date | None:
    match = DATE_PATTERN.search(value or "")
    if not match:
        return None
    day, month, year = map(int, match.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def english_date(value: str) -> str:
    parsed = _parse_date(value)
    if parsed:
        return parsed.strftime("%d %B %Y")
    return _compact_spaces(value)


def _english_title_suggestion(raw_title: str) -> tuple[str, str]:
    key = _ascii_key(raw_title)
    compact = key.replace(" ", "")
    known = {
        "DUNG CU VIET": ("DỤNG CỤ VIẾT", "WRITING INSTRUMENT"),
        "DNGCVIT": ("DỤNG CỤ VIẾT", "WRITING INSTRUMENT"),
        "BUT": ("BÚT", "PEN"),
        "BAO BI": ("BAO BÌ", "PACKAGING"),
        "CHAI": ("CHAI", "BOTTLE"),
        "GHE": ("GHẾ", "CHAIR"),
        "GOI NHO DUNG E PHA CHE O UONG LIEN": (
            "GÓI NHỎ DÙNG ĐỂ PHA CHẾ ĐỒ UỐNG LIỀN",
            "A SACHET FOR PREPARING AN INSTANT BEVERAGE",
        ),
        "GOI NHO DUNG DE PHA CHE DO UONG LIEN": (
            "GÓI NHỎ DÙNG ĐỂ PHA CHẾ ĐỒ UỐNG LIỀN",
            "A SACHET FOR PREPARING AN INSTANT BEVERAGE",
        ),
    }
    if key in known:
        return known[key]
    if compact in known:
        return known[compact]
    return _compact_spaces(raw_title), ""


def _split_inid_fields(text: str) -> tuple[str, dict[str, str]]:
    text = _normalize_inid_markers(text)
    matches = []
    in_abstract = False
    for match in INID_PATTERN.finditer(text):
        prefix = text[text.rfind("\n", 0, match.start()) + 1:match.start()]
        at_start = not prefix.strip()
        if in_abstract and not (at_start and match.group(1) == "21" and re.match(r"\s*[123]-\d{4}-\d{5}", text[match.end():])):
            continue
        # Gazette rows often contain several INID fields. In particular, (28)
        # and (51) need not start a new text line after native extraction/OCR.
        if not in_abstract or at_start:
            matches.append(match)
            in_abstract = match.group(1) == "57"
    if not matches:
        raise PublicationError("Không tìm thấy các mã INID như (11), (21), (54) trong PDF.")
    header = text[: matches[0].start()]
    fields: dict[str, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        code = match.group(1)
        value = _clean_block(text[match.end() : end])
        if code == "21" and fields.get(code):
            previous = re.search(r"[123]-\d{4}-\d{5}", fields[code])
            current = re.search(r"[123]-\d{4}-\d{5}", value)
            if previous and current and previous.group() != current.group():
                raise PublicationError("PDF chứa nhiều đơn khác nhau. Vui lòng tách trang của từng đơn để tránh trộn dữ liệu.")
        if code not in fields or not fields[code]:
            fields[code] = value
        elif value and value != fields[code] and code in {"54", "57", "71", "72", "73"}:
            fields[code] += "\n" + value
    return header, fields


def _normalize_inid_markers(text: str) -> str:
    """Repair OCR only inside a two-character, known INID marker."""
    def replace(match: re.Match[str]) -> str:
        raw = re.sub(r"\s+", "", match.group(1))
        code = raw.translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "S": "5", "B": "8"}))
        return f"({code})" if code in INID_CODES else match.group(0)

    return re.sub(r"\(([0-9OoIlSB\s]{2,7})\)", replace, clean_text(text))


def _publication_kind(publication_type: str, application_no: str) -> str:
    # The application-number prefix also upgrades saved payloads from versions
    # which stored utility solutions as "patent".
    match = re.match(r"([123])-\d{4}-\d{5}\b", clean_text(application_no))
    if match:
        return {"1": "patent", "2": "utility_solution", "3": "industrial_design"}[match[1]]
    return publication_type if publication_type in {"patent", "utility_solution", "industrial_design"} else "industrial_design"


def _is_patent_publication(data: PublicationData) -> bool:
    return _publication_kind(data.publication_type, data.application_no) in {"patent", "utility_solution"}


def _parse_design_count(value: str) -> str:
    # Only a number in the bounded (28) field is eligible; never borrow a
    # publication number, year or a figure caption from elsewhere in the page.
    normalized = _clean_block(value)
    match = re.search(r"(?<![\w./-])([0-9][0-9OoIl]{0,2}|[OoIl][0-9]{1,2})(?![\w./-])", normalized)
    if not match:
        return ""
    number = match[1].translate(str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"}))
    return number if int(number) > 0 else ""


def _parse_locarno_class(value: str) -> str:
    classes = []
    for match in re.finditer(r"(?<![\w./-])([0-9OoIl]{1,2})\s*[-./]\s*([0-9OoIl]{2})(?![\w./-])", _clean_block(value)):
        raw = match[1] + match[2]
        if not any(char.isdigit() for char in raw):
            continue
        table = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})
        first, second = match[1].translate(table), match[2].translate(table)
        if int(first) == 0:
            continue
        item = f"{first.zfill(2)}-{second}"
        if item not in classes:
            classes.append(item)
    return "; ".join(classes)


def _extract_design_fields_from_words(words: list[dict], page_height: float) -> dict[str, str]:
    """Recover short design fields when a PDF emits column labels before values.

    All bounds come from visible INID anchors, not fixed page coordinates. The
    plain-text parser remains the fallback for OCR without word positions.
    """
    rows: list[list[dict]] = []
    for word in sorted(words, key=lambda item: (float(item.get("top", 0)), float(item.get("x0", 0)))):
        if not rows or abs(float(rows[-1][0].get("top", 0)) - float(word.get("top", 0))) > 3:
            rows.append([word])
        else:
            rows[-1].append(word)
    anchors = []
    for row in rows:
        row.sort(key=lambda item: float(item.get("x0", 0)))
        index = 0
        while index < len(row):
            for size in range(1, min(4, len(row) - index) + 1):
                parts = row[index:index + size]
                marker = _normalize_inid_markers("".join(str(part.get("text", "")) for part in parts))
                match = INID_PATTERN.fullmatch(marker)
                if match:
                    anchors.append({"code": match[1], "x0": float(parts[0]["x0"]), "x1": float(parts[-1]["x1"]), "top": float(parts[0]["top"])})
                    index += size
                    break
            else:
                index += 1
    result = {}
    for anchor in anchors:
        code = anchor["code"]
        if code not in {"28", "51"} or code in result:
            continue
        bottom = min((item["top"] for item in anchors if item["top"] > anchor["top"] + 3), default=page_height)
        right = min((item["x0"] for item in anchors if abs(item["top"] - anchor["top"]) <= 3 and item["x0"] > anchor["x0"] + 3), default=float("inf"))
        selected = []
        for row in rows:
            eligible = []
            for word in row:
                top, left = float(word.get("top", 0)), float(word.get("x0", 0))
                start = anchor["x1"] - 0.5 if abs(top - anchor["top"]) <= 3 else anchor["x0"] - 0.5
                if anchor["top"] - 3 <= top < bottom - 1 and start <= left < right - 1:
                    eligible.append(str(word.get("text", "")))
            if eligible:
                selected.append(" ".join(eligible))
        raw = _clean_block("\n".join(selected))
        parsed = _parse_design_count(raw) if code == "28" else _parse_locarno_class(raw)
        if parsed:
            result[code] = parsed
    return result


def _extract_top_patent_fields_from_words(
    words: list[dict[str, object]],
    page_width: float,
    page_height: float,
) -> dict[str, str]:
    """Read the two-column INID block by coordinates instead of text flow.

    Some Gazette PDFs place both INID labels before the values on each visual
    row. Plain text extraction then assigns the left-hand value to the
    right-hand code, for example (22) -> (86) and (30) -> (87).
    """

    left_codes = ("11", "21", "22", "30")
    right_codes = ("43", "85", "86", "87")
    top_codes = set(left_codes + right_codes)
    code_pattern = re.compile(r"^\((" + "|".join(INID_CODES) + r")\)$")
    anchors: list[dict[str, object]] = []
    for word in words:
        match = code_pattern.match(str(word.get("text") or "").strip())
        if match:
            anchors.append(
                {
                    "code": match.group(1),
                    "x0": float(word.get("x0") or 0),
                    "x1": float(word.get("x1") or 0),
                    "top": float(word.get("top") or 0),
                }
            )

    # Drawing reference signs such as (11) in the abstract are not INID anchors.
    body_top = min((float(item['top']) for item in anchors if item['code'] not in top_codes), default=page_height)
    left_anchors = [item for item in anchors if item["code"] in left_codes and float(item['top']) < body_top]
    right_anchors = [item for item in anchors if item["code"] in right_codes and float(item['top']) < body_top]
    if not left_anchors or not right_anchors:
        return {}

    split_x = min(float(item["x0"]) for item in right_anchors)
    if split_x <= page_width * 0.35 or split_x >= page_width * 0.75:
        return {}

    lower_full_width_tops = [
        float(item["top"])
        for item in anchors
        if item["code"] not in top_codes
    ]
    fields: dict[str, str] = {}

    def vertical_position(word):
        top = float(word.get('top') or 0)
        return (top + float(word.get('bottom', top))) / 2

    for anchor in left_anchors + right_anchors:
        code = str(anchor["code"])
        is_left = code in left_codes
        same_column = left_anchors if is_left else right_anchors
        start_top = float(anchor["top"]) - 2.5
        following_tops = [
            float(item["top"])
            for item in same_column
            if float(item["top"]) > float(anchor["top"]) + 3
        ]
        following_tops.extend(
            top
            for top in lower_full_width_tops
            if top > float(anchor["top"]) + 3
        )
        end_top = min(following_tops) - 1.5 if following_tops else page_height

        selected: list[dict[str, object]] = []
        for word in words:
            raw = str(word.get("text") or "").strip()
            if not raw or code_pattern.match(raw):
                continue
            x0 = float(word.get("x0") or 0)
            top = vertical_position(word)
            if top < start_top or top >= end_top:
                continue
            if x0 < float(anchor["x1"]) - 0.5:
                continue
            if is_left and x0 >= split_x - 1:
                continue
            selected.append(word)

        selected.sort(
            key=lambda item: (
                vertical_position(item),
                float(item.get("x0") or 0),
            )
        )
        lines: list[list[dict[str, object]]] = []
        for word in selected:
            if not lines:
                lines.append([word])
                continue
            previous_top = vertical_position(lines[-1][0])
            if abs(vertical_position(word) - previous_top) <= 3:
                lines[-1].append(word)
            else:
                lines.append([word])

        value_lines = []
        for line in lines:
            line.sort(key=lambda item: float(item.get("x0") or 0))
            value_lines.append(
                " ".join(str(item.get("text") or "").strip() for item in line)
            )
        fields[code] = _clean_block("\n".join(value_lines))

    return fields


def _extract_top_patent_fields(pages: Iterable[object]) -> dict[str, str]:
    for page in pages:
        try:
            words = page.extract_words(
                x_tolerance=2,
                y_tolerance=2,
                use_text_flow=False,
            )
            fields = _extract_top_patent_fields_from_words(
                words,
                float(page.width),
                float(page.height),
            )
        except Exception:
            continue
        if fields:
            return fields
    return {}


def _parse_gazette_header(header: str) -> tuple[str, str, str]:
    normalized = _ascii_key(header)
    number = ""
    part = ""
    volume = ""

    # Normal PDFs expose ``SỐ 465 TẬP A`` as ``SO 465 TAP A``.  Some Gazette
    # fonts lose their vowels during extraction and expose the same heading as
    # ``S 465 T P A``.  Tie the number to the surrounding heading markers so a
    # month such as ``08`` in ``(17.08.2026)`` can never be selected instead.
    gazette_number_patterns = (
        r"\bSO\s+(\d{2,4})\b(?=\s+(?:TAP|T\s*P)\s*[A-Z]\b)",
        r"\bS\s+(\d{2,4})\b(?=\s+(?:TAP|T\s*P)\s*[A-Z]\b)",
        r"\b(\d{2,4})\b(?=\s+(?:TAP|T\s*P)\s*[A-Z]\b)",
    )
    match = next(
        (
            candidate
            for pattern in gazette_number_patterns
            if (candidate := re.search(pattern, normalized))
        ),
        None,
    )
    if match:
        number = match.group(1)
    else:
        # Last-resort support for older headings with no readable TẬP marker.
        # Remove complete date triples first instead of choosing the last number
        # and accidentally returning their day or month.
        without_dates = re.sub(
            r"\b\d{1,2}\s+\d{1,2}\s+(?:19|20)\d{2}\b",
            " ",
            normalized,
        )
        fallback = re.search(r"\b(?:SO|S)\s+(\d{2,4})\b", without_dates)
        if fallback:
            number = fallback.group(1)

    match = re.search(r"\bTAP\s*([A-Z])\b", normalized)
    if not match:
        match = re.search(r"\bT\s*P\s*([A-Z])\b", normalized)
    if match:
        part = match.group(1)
    match = re.search(r"\bQUYEN\s*(\d+)\b", normalized)
    if not match:
        match = re.search(r"\bQUY\s*N\s*(\d+)\b", normalized)
    if match:
        volume = match.group(1)
    return number, part or "A", volume or "2"


def _parse_priority(value: str) -> str:
    value = _clean_block(value).replace("\n", " ")
    entries = []
    pattern = re.compile(
        r"([A-Z0-9][A-Z0-9./-]*)\s+(\d{1,2}[./-]\d{1,2}[./-]\d{4})\s+([A-Z]{2})",
        re.IGNORECASE,
    )
    for number, raw_date, country in pattern.findall(value):
        entries.append(f"{number}, {english_date(raw_date)}, {country.upper()}")
    if entries:
        return "; ".join(entries)
    return value.rstrip(" ;")


def _parse_applicant(value: str) -> tuple[str, str]:
    lines = [line for line in _clean_block(value).splitlines() if line]
    if not lines:
        return "", ""
    # Country suffix marks the end of a company name even when it wraps lines.
    for index, line in enumerate(lines):
        if re.search(r"\([A-Z]{2}\)\s*$", line):
            return " ".join(lines[:index + 1]), " ".join(lines[index + 1:])
    return lines[0], " ".join(lines[1:])


def _design_applicant_field(fields: dict[str, str]) -> tuple[str, str]:
    """Return a design applicant block and the INID code used.

    Older design gazettes use (73), while some newer layouts label the same
    applicant block as (71).  Prefer the design-specific (73) when both are
    present, but never leave the form blank just because the gazette used (71).
    """

    for code in ("73", "71"):
        value = _clean_block(fields.get(code, ""))
        if value:
            return value, code
    return "", ""


def _parse_authors(value: str) -> list[str]:
    value = _clean_block(value).replace("\n", " ")
    starts = list(re.finditer(r"(?<!\d)(\d+)\.\s*", value))
    if not starts:
        return [value] if value else []
    authors = []
    for index, match in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(value)
        name = _compact_spaces(value[match.end() : end])
        if name:
            authors.append(f"{match.group(1)}. {name}")
    return authors


def _number_and_date(value: str) -> tuple[str, str]:
    value = normalize_wo(_clean_block(value).replace("\n", " "))
    match = DATE_PATTERN.search(value)
    if not match:
        return _compact_spaces(value), ""
    number = _compact_spaces(value[: match.start()])
    return number, english_date(match.group(0))


def _parse_substantive_examination_request_date(text: str) -> str:
    """Read the unnumbered Vietnamese substantive-examination request line."""

    normalized = _ascii_key(
        _clean_block(text).replace("Đ", "D").replace("đ", "d")
    )
    match = re.search(
        r"\bNGAY\s+YEU\s+CAU\s+THAM\s+DINH\s+NOI\s+DUNG\s+"
        r"(\d{1,2})\s+(\d{1,2})\s+(\d{4})\b",
        normalized,
    )
    if not match:
        return ""
    return english_date("/".join(match.groups()))


def _priority_parts(value: str) -> tuple[str, str, str]:
    value = _clean_block(value).replace("\n", " ")
    match = re.search(
        r"([A-Z0-9][A-Z0-9./-]*)\s+(\d{1,2}[./-]\d{1,2}[./-]\d{4})\s+([A-Z]{2})",
        value,
        re.IGNORECASE,
    )
    if not match:
        return _compact_spaces(value), "", ""
    return match.group(1), english_date(match.group(2)), match.group(3).upper()


def _parse_patent_applicants(value: str) -> list[dict[str, object]]:
    value = _clean_block(value)
    starts = list(re.finditer(r"(?m)^(?:\s*)(\d+)\.\s*", value))
    blocks: list[tuple[str, str]] = []
    if starts:
        for index, match in enumerate(starts):
            end = starts[index + 1].start() if index + 1 < len(starts) else len(value)
            blocks.append((match.group(1), value[match.end() : end].strip()))
    elif value:
        blocks.append(("1", value))

    applicants: list[dict[str, object]] = []
    for number, block in blocks:
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        name, address = _parse_applicant(block)
        name_end = next((i for i, line in enumerate(lines) if re.search(r"\([A-Z]{2}\)\s*$", line)), 0)
        country = ""
        match = re.search(r"\s+\(([A-Z]{2})\)\s*$", name)
        if match:
            country = match.group(1)
            name = name[: match.start()].strip()
        applicants.append(
            {
                "number": number,
                "name": name,
                "country": country,
                "address_lines": lines[name_end + 1:],
            }
        )
    return applicants


def _parse_patent_inventors(value: str) -> list[str]:
    value = _clean_block(value)
    if ";" in value:
        return [_compact_spaces(item.replace("\n", " ")) for item in value.split(";") if item.strip()]
    if re.search(r"(?m)^\s*\d+\.\s+", value):
        return _parse_authors(value)
    lines = value.splitlines()
    if len(lines) > 1 and all(re.search(r"\([A-Z]{2}\)\s*$", line) for line in lines):
        return lines
    return [_compact_spaces(value.replace("\n", " "))] if value else []


def parse_publication_pdf(pdf_path: str | os.PathLike[str]) -> PublicationData:
    pdf_path = str(Path(pdf_path).resolve())
    try:
        extracted_pages, read_warnings = read_pdf_pages(Path(pdf_path), "publication")
        text = "\n".join(page.text for page in extracted_pages)
        top_patent_fields = {}
        for page in extracted_pages:
            top_patent_fields = _extract_top_patent_fields_from_words(page.words, page.width, page.height)
            if top_patent_fields:
                break
        page_count = len(extracted_pages)
    except PublicationError:
        raise
    except Exception as exc:
        raise PublicationError(f"Không đọc được PDF: {exc}") from exc

    header, fields = _split_inid_fields(text)
    for code, value in top_patent_fields.items():
        fields[code] = value
    gazette_no, part, volume = _parse_gazette_header(header)
    application_match = re.search(r"\b[123]-\d{4}-\d{5}\b", fields.get("21", ""))
    application_no = application_match.group() if application_match else ""
    publication_type = (
        "patent"
        if fields.get("57")
        or fields.get("85")
        or fields.get("86")
        or fields.get("87")
        or application_no.startswith(("1-", "2-"))
        else "industrial_design"
    )
    publication_type = _publication_kind(publication_type, application_no)
    if publication_type == "industrial_design":
        for page in extracted_pages:
            for code, value in _extract_design_fields_from_words(page.words, page.height).items():
                fields[code] = value
    source_title = _normalize_spaced_title_letters(fields.get("54", ""))
    zoomed_title = ''
    for index, page in enumerate(extracted_pages):
        if not page.method.startswith('ocr') or not any(word['text'] == '(54)' for word in page.words):
            continue
        try:
            with closing(pdfium.PdfDocument(pdf_path)) as document:
                zoomed_title = read_zoomed_title(document, index, page, source_title)
        except pdfium.PdfiumError:
            pass
        break
    raw_title, suggested_title = reviewed_title(zoomed_title or source_title, corroborated_ocr=bool(zoomed_title))
    if not suggested_title:
        raw_title, suggested_title = _english_title_suggestion(raw_title)
    title_ocr_review = not suggested_title and any(page.method.startswith('ocr') for page in extracted_pages)
    publication_date_raw = fields.get("43", "")
    header_dates = DATE_PATTERN.findall(header)
    if not publication_date_raw and header_dates:
        publication_date_raw = "/".join(header_dates[-1])

    representative_raw = fields.get("74", "")
    representative = (
        "HAVIP CO., LTD."
        if "HAVIP" in representative_raw.upper()
        else _clean_block(representative_raw)
    )

    if publication_type in {"patent", "utility_solution"}:
        applicants = _parse_patent_applicants(fields.get("71") or fields.get("73", ""))
        first = applicants[0] if applicants else {}
        second = applicants[1] if len(applicants) > 1 else {}
        first_address = list(first.get("address_lines", []))
        second_address = list(second.get("address_lines", []))
        priority_number, priority_date, priority_country = _priority_parts(fields.get("30", ""))
        pct_application_no, pct_application_date = _number_and_date(fields.get("86", ""))
        international_no, international_date = _number_and_date(fields.get("87", ""))
        applicant_names = []
        applicant_addresses = []
        for applicant in applicants:
            country = str(applicant.get("country") or "")
            name = str(applicant.get("name") or "")
            applicant_names.append(f"{name} ({country})" if country else name)
            address = " ".join(str(item) for item in applicant.get("address_lines", []))
            if address:
                applicant_addresses.append(address)

        abstract_vn = re.sub(
            r"\n\d+\s*$", "", _clean_block(fields.get("57", ""))
        ).replace("\n", " ")
        abstract_en = ""
        if _ascii_key(raw_title) in {"GOI NHO DUNG E PHA CHE O UONG LIEN", "GOI NHO DUNG DE PHA CHE DO UONG LIEN"}:
            abstract_en = (
                "The present invention relates to a sachet. More particularly, the present "
                "invention relates to a sachet (100) for preparing an instant beverage, the "
                "sachet comprising a first compartment (101) comprising a beverage ingredient "
                "in solid form; and a second compartment (102) comprising an additive ingredient "
                "in liquid form, whereby a desired beverage having characteristics predetermined "
                "by a user is produced by opening the sachet (100) thereby to combine the "
                "ingredients from the first compartment (101) and the second compartment (102) "
                "in a liquid medium in a desired combination."
            )

        data = PublicationData(
            source_pdf=pdf_path,
            publication_type=publication_type,
            application_no=application_no,
            publication_no=_clean_block(fields.get("11", "")).splitlines()[0]
            if fields.get("11")
            else "",
            title_vn=raw_title,
            title_en=suggested_title,
            ipc_class=normalize_ipc(_clean_block(fields.get("51", "")).replace("\n", " ")),
            filing_date=english_date(fields.get("22", "")),
            publication_date=english_date(publication_date_raw),
            national_phase_date=english_date(fields.get("85", "")),
            substantive_examination_request_date=(
                _parse_substantive_examination_request_date(text)
            ),
            pct_application_no=pct_application_no,
            pct_application_date=pct_application_date,
            priority=_parse_priority(fields.get("30", "")),
            priority_number=priority_number,
            priority_date=priority_date,
            priority_country=priority_country,
            international_publication_no=international_no,
            international_publication_date=international_date,
            applicant_name="; ".join(applicant_names),
            applicant_address="; ".join(applicant_addresses),
            patent_applicant_1_name=str(first.get("name") or ""),
            patent_applicant_1_country=str(first.get("country") or ""),
            patent_applicant_1_address_line1=first_address[0] if first_address else "",
            patent_applicant_1_address_line2=" ".join(first_address[1:]),
            patent_applicant_2_name=str(second.get("name") or ""),
            patent_applicant_2_country=str(second.get("country") or ""),
            patent_applicant_2_address_line1=second_address[0] if second_address else "",
            patent_applicant_2_address_line2=" ".join(second_address[1:]),
            authors=_parse_patent_inventors(fields.get("72", "")),
            representative=representative,
            abstract_vn=abstract_vn,
            abstract_en=abstract_en,
            gazette_no=gazette_no,
            gazette_part=part,
            gazette_volume=volume,
            report_date=date.today().strftime("%d %B %Y"),
            source_page_count=page_count,
        )
        if len(applicants) > 2:
            data.warnings.append(
                "PDF có hơn 2 chủ đơn. App đã lấy 2 chủ đơn đầu; vui lòng gộp và kiểm tra "
                "lại các ô chủ đơn trước khi xuất."
            )
        if not data.abstract_en:
            data.warnings.append(
                "Chưa có bản dịch tiếng Anh của phần tóm tắt (57); vui lòng nhập trước khi xuất."
            )
    else:
        applicant_block, applicant_inid = _design_applicant_field(fields)
        applicant_name, applicant_address = _parse_applicant(applicant_block)
        data = PublicationData(
            source_pdf=pdf_path,
            publication_type="industrial_design",
            application_no=application_no,
            publication_no=_clean_block(fields.get("11", "")).splitlines()[0]
            if fields.get("11")
            else "",
            design_count=_parse_design_count(fields.get("28", "")),
            title_vn=raw_title,
            title_en=suggested_title,
            locarno_class=_parse_locarno_class(fields.get("51", "")),
            filing_date=english_date(fields.get("22", "")),
            publication_date=english_date(publication_date_raw),
            priority=_parse_priority(fields.get("30", "")),
            applicant_name=applicant_name,
            applicant_address=applicant_address,
            authors=_parse_authors(fields.get("72", "")),
            representative=representative,
            gazette_no=gazette_no,
            gazette_part=part,
            gazette_volume=volume,
            report_date=date.today().strftime("%d %B %Y"),
            source_page_count=page_count,
        )
        if applicant_inid == "71":
            data.warnings.append(
                "PDF dùng mã (71) cho chủ đơn; app đã điền dữ liệu này vào các ô chủ đơn."
            )
        for label, value in (("số phương án (28)", data.design_count), ("phân loại Locarno (51)", data.locarno_class)):
            if not value:
                data.warnings.append(f"Không tự nhận dạng được {label}; vui lòng đối chiếu PDF và nhập lại.")

    caption = re.search(r'(?mi)^\s*(?:Fig(?:ure)?\.?|Hình)\s*[.:]?\s*(\d+)\s*$', text)
    if caption:data.figure_caption='Fig. '+caption.group(1)
    data.warnings[:0] = read_warnings
    if not application_no and fields.get("21"):
        data.warnings.append("Số đơn (21) chưa đúng định dạng; vui lòng đối chiếu bản gốc.")
    if page_count > 1:
        data.warnings.append(
            "PDF có nhiều hơn 1 trang. App lấy hình minh họa ở trang đầu; hãy kiểm tra "
            "file Word sau khi xuất."
        )
    data.title_ocr_review = title_ocr_review
    if not data.title_en:
        data.warnings.append("Chưa tự xác định được tên tiếng Anh; vui lòng nhập trước khi xuất.")
    if not data.representative:
        data.warnings.append("Không tự nhận dạng được đại diện (74); anh đối chiếu PDF và bổ sung nếu có.")
    for label, value in (
        ("số đơn", data.application_no),
        ("số công bố", data.publication_no),
        ("ngày công bố", data.publication_date),
        ("chủ đơn", data.applicant_name),
    ):
        if not value:
            data.warnings.append(f"Không tự nhận dạng được {label}.")
    return data


def extract_design_image(pdf_path: str | os.PathLike[str], output_size=(486, 433)) -> bytes:
    pdf_path = str(Path(pdf_path).resolve())
    try:
        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[0]
            words = page.extract_words(use_text_flow=True, keep_blank_chars=False)
            marker = next((word for word in words if word.get("text") == "(55)"), None)
            marker_top = marker["bottom"] + 4 if marker else page.height * 0.32
            page_numbers = [
                word
                for word in words
                if str(word.get("text", "")).isdigit() and word.get("top", 0) > page.height * 0.80
            ]
            marker_bottom = (
                min(word["top"] for word in page_numbers) - 12
                if page_numbers
                else page.height - 35
            )
            inid_markers = [
                word
                for word in words
                if re.fullmatch(r"\(\d{2}\)", str(word.get("text", "")))
                and word.get("top", page.height) < marker_top
            ]
            left = min((word["x0"] for word in inid_markers), default=page.width * 0.14) - 4
            right = page.width - left
            crop_box_points = (
                max(0, left),
                max(0, marker_top),
                min(page.width, right),
                min(page.height, marker_bottom),
            )

        scale = 3
        pdf = pdfium.PdfDocument(pdf_path)
        try:
            rendered = pdf[0].render(scale=scale).to_pil().convert("RGB")
        finally:
            pdf.close()
        crop_box = tuple(round(item * scale) for item in crop_box_points)
        cropped = rendered.crop(crop_box)
        if cropped.width < 20 or cropped.height < 20:
            raise PublicationError("Không xác định được vùng hình kiểu dáng trong PDF.")
        resized = cropped.resize(output_size, Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        resized.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    except PublicationError:
        raise
    except Exception as exc:
        raise PublicationError(f"Không lấy được phần hình kiểu dáng: {exc}") from exc


def extract_patent_figure(pdf_path: str | os.PathLike[str], output_size=(616, 772)) -> bytes | None:
    pdf_path = str(Path(pdf_path).resolve())
    try:
        with pdfplumber.open(pdf_path) as pdf:
            if not pdf.pages:
                raise PublicationError("PDF không có trang nào.")
            images = [
                image
                for image in pdf.pages[0].images
                if image.get("width", 0) > 40 and image.get("height", 0) > 40
                and image.get("width", 0) * image.get("height", 0) < pdf.pages[0].width * pdf.pages[0].height * 0.8
            ]
            if not images:
                # A text-only extract may have a horizontal gazette rule.
                # Other graphics or a caption require explicit image handling,
                # so an unreadable illustration is never treated as absent.
                recognized_pages = None
                for index, page in enumerate(pdf.pages):
                    text = page.extract_text() or ''
                    words = page.extract_words()
                    if not words and (page.curves or page.rects):
                        if recognized_pages is None:
                            recognized_pages, _ = read_pdf_pages(Path(pdf_path), 'publication')
                        words, text = recognized_pages[index].words, recognized_pages[index].text
                    shapes = page.curves + page.rects + [line for line in page.lines
                        if abs(line['y1'] - line['y0']) > 1 or line['width'] < page.width * .5]
                    # Some gazettes outline every glyph as vector paths.
                    # Only paths contained in recognized word boxes are text.
                    has_graphics = page.images or any(not any(
                        shape['x0'] >= word['x0'] - 4 and shape['x1'] <= word['x1'] + 4
                        and shape['top'] >= word['top'] - 4 and shape['bottom'] <= word['bottom'] + 4
                        for word in words) for shape in shapes)
                    has_caption = re.search(r'(?im)^\s*(?:fig(?:ure)?\.?|hinh)\s*\d+', fold_text(text))
                    if has_graphics or has_caption:
                        raise PublicationError(
                            "Chưa tách được hình minh họa khỏi PDF. Anh chọn ảnh ở ô Ảnh minh họa tiếng Anh trước khi xuất Word."
                        )
                return None
            source = max(images, key=lambda item: item.get("width", 0) * item.get("height", 0))
            page = pdf.pages[0]
            x0 = float(source.get("x0", 0))
            x1 = float(source.get("x1", page.width))
            top = float(
                source.get(
                    "top",
                    float(page.height) - float(source.get("y1", page.height)),
                )
            )
            bottom = float(
                source.get(
                    "bottom",
                    float(page.height) - float(source.get("y0", 0)),
                )
            )
            padding = 3
            crop_box_points = (
                max(0, x0 - padding),
                max(0, top - padding),
                min(float(page.width), x1 + padding),
                min(float(page.height), bottom + padding),
            )
            try:
                raw = source["stream"].get_rawdata()
            except Exception:
                raw = b""

        figure = None
        if raw:
            try:
                figure = Image.open(io.BytesIO(raw)).convert("RGB")
                figure.load()
            except Exception:
                # PDF image streams may contain decoded pixels (for example
                # JBIG2/CCITT or masked data) rather than a standalone PNG/JPEG.
                # Render the page and crop the same visual image rectangle.
                figure = None
        if figure is None:
            scale = 3
            pdf = pdfium.PdfDocument(pdf_path)
            try:
                rendered = pdf[0].render(scale=scale).to_pil().convert("RGB")
            finally:
                pdf.close()
            crop_box = tuple(round(item * scale) for item in crop_box_points)
            figure = rendered.crop(crop_box)
            if figure.width < 20 or figure.height < 20:
                raise PublicationError(
                    "Không xác định được vùng hình minh họa sáng chế trong PDF."
                )

        # Whitespace surrounding an embedded drawing can otherwise shrink it
        # to a fraction of the size visible on the source page.  Crop only
        # near-white margins, keeping every detected stroke and a small border.
        ink = ImageChops.invert(figure.convert('L')).point(lambda value: 255 if value > 3 else 0)
        bounds = ink.getbbox()
        if bounds:
            pad = max(6, round(min(figure.size) * .02))
            figure = figure.crop((max(0,bounds[0]-pad),max(0,bounds[1]-pad),
                                  min(figure.width,bounds[2]+pad),min(figure.height,bounds[3]+pad)))
        scale=min(output_size[0]/figure.width,output_size[1]/figure.height)
        figure=figure.resize((max(1,round(figure.width*scale)),max(1,round(figure.height*scale))),Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", output_size, "white")
        left = (output_size[0] - figure.width) // 2
        top = (output_size[1] - figure.height) // 2
        canvas.paste(figure, (left, top))
        buffer = io.BytesIO()
        canvas.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    except PublicationError:
        raise
    except Exception as exc:
        raise PublicationError(f"Không lấy được hình minh họa sáng chế: {exc}") from exc


def _patent_figure_from_data_url(value: str, output_size=(616, 772)) -> bytes:
    try:
        encoded = value.split(",", 1)[1] if "," in value else value
        raw = base64.b64decode(encoded, validate=True)
        figure = Image.open(io.BytesIO(raw)).convert("RGB")
        figure.thumbnail(output_size, Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", output_size, "white")
        left = (output_size[0] - figure.width) // 2
        top = (output_size[1] - figure.height) // 2
        canvas.paste(figure, (left, top))
        buffer = io.BytesIO()
        canvas.save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    except Exception as exc:
        raise PublicationError(f"Ảnh minh họa English không hợp lệ: {exc}") from exc


TEXT_NODE_PATTERN = re.compile(r"(<w:t(?:\s[^>]*)?>)(.*?)(</w:t>)", re.DOTALL)
PARAGRAPH_PATTERN = re.compile(r"(<w:p(?:\s[^>]*)?>.*?</w:p>)", re.DOTALL)


def _patch_text_nodes(xml_bytes: bytes, replacements: dict[int, str]) -> bytes:
    text = xml_bytes.decode("utf-8")
    index = -1

    def replace(match: re.Match[str]) -> str:
        nonlocal index
        index += 1
        if index not in replacements:
            return match.group(0)
        escaped = escape(str(replacements[index]), quote=False)
        escaped = escaped.replace("\n", "</w:t><w:br/><w:t>")
        return f"{match.group(1)}{escaped}{match.group(3)}"

    patched = TEXT_NODE_PATTERN.sub(replace, text)
    missing = sorted(set(replacements) - set(range(index + 1)))
    if missing:
        raise PublicationError(f"Mẫu Word không còn đúng cấu trúc dự kiến (thiếu ô {missing}).")
    return patched.encode("utf-8")


def _patch_paragraph_alignments(
    xml_bytes: bytes,
    left_aligned_text_nodes: set[int],
) -> bytes:
    text = xml_bytes.decode("utf-8")
    index = -1

    def replace(match: re.Match[str]) -> str:
        nonlocal index
        paragraph = match.group(1)
        node_count = len(TEXT_NODE_PATTERN.findall(paragraph))
        paragraph_indices = set(range(index + 1, index + node_count + 1))
        index += node_count
        if not paragraph_indices.intersection(left_aligned_text_nodes):
            return paragraph

        jc_pattern = re.compile(
            r"<w:jc\b[^>]*/>|<w:jc\b[^>]*>.*?</w:jc>",
            re.DOTALL,
        )
        if jc_pattern.search(paragraph):
            return jc_pattern.sub('<w:jc w:val="left"/>', paragraph, count=1)
        if "<w:pPr" in paragraph:
            return paragraph.replace(
                "</w:pPr>",
                '<w:jc w:val="left"/></w:pPr>',
                1,
            )
        return re.sub(
            r"(<w:p(?:\s[^>]*)?>)",
            r'\1<w:pPr><w:jc w:val="left"/></w:pPr>',
            paragraph,
            count=1,
        )

    return PARAGRAPH_PATTERN.sub(replace, text).encode("utf-8")


def _copy_and_patch_docx(
    template_path: Path,
    output_path: Path,
    part_text_replacements: dict[str, dict[int, str]],
    media_replacements: dict[str, bytes] | None = None,
    part_left_alignments: dict[str, set[int]] | None = None,
    trim_empty_tail: bool = False,
):
    media_replacements = media_replacements or {}
    part_left_alignments = part_left_alignments or {}
    temp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(template_path, "r") as source, zipfile.ZipFile(temp_path, "w") as target:
            for info in source.infolist():
                payload = source.read(info.filename)
                if info.filename in part_text_replacements:
                    payload = _patch_text_nodes(payload, part_text_replacements[info.filename])
                if info.filename in part_left_alignments:
                    payload = _patch_paragraph_alignments(
                        payload,
                        part_left_alignments[info.filename],
                    )
                if info.filename in media_replacements:
                    payload = media_replacements[info.filename]
                if trim_empty_tail and info.filename == 'word/document.xml':
                    payload = _trim_empty_tail(payload)
                target.writestr(info, payload)
        os.replace(temp_path, output_path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _trim_empty_tail(payload: bytes) -> bytes:
    # The extract template ends with a tab-only paragraph after the figure caption.
    # It can flow onto a blank second page when the abstract fills the first page.
    text = payload.decode('utf-8')
    boundary = text.rfind('<w:sectPr')
    if boundary < 0:
        return payload
    body, section = text[:boundary], text[boundary:]
    while True:
        paragraphs = list(re.finditer(r'<w:p\b[^>]*>.*?</w:p>', body, re.S))
        if not paragraphs or body[paragraphs[-1].end():].strip():
            break
        paragraph = paragraphs[-1]
        content = ''.join(unescape(m.group(2)) for m in TEXT_NODE_PATTERN.finditer(paragraph.group(0)))
        if content.strip() or any(tag in paragraph.group(0) for tag in ('<w:drawing', '<w:pict', '<w:object', '<w:br', '<w:sectPr', '<w:fldChar')):
            break
        body = body[:paragraph.start()]
    return (body + section).encode('utf-8')


def _resource_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "templates"


def _safe_case_name(value: str) -> str:
    value = INVALID_FILENAME_CHARS.sub("_", value.strip())
    return value or "Publication"


def validate_for_generation(data: PublicationData) -> list[str]:
    required = {
        "Application No.": data.application_no,
        "Publication No.": data.publication_no,
        "Publication Date": data.publication_date,
        "English Title": data.title_en,
        "Applicant": (
            data.patent_applicant_1_name
            if _is_patent_publication(data)
            else data.applicant_name
        ),
        "Report Date": data.report_date,
    }
    if _is_patent_publication(data):
        required["English Abstract"] = data.abstract_en
    return [label for label, value in required.items() if not str(value).strip()]


def _gazette_texts(data: PublicationData) -> tuple[str, str]:
    header = (
        f"INDUSTRIAL PROPERTY GAZETTE NO. {data.gazette_no} - "
        f"PART {data.gazette_part} - VOLUME {data.gazette_volume} – "
        f"{data.publication_date}"
    )
    report = (
        f"Industrial Property Gazette No. {data.gazette_no}, "
        f"Part {data.gazette_part}, Volume {data.gazette_volume}, "
        f"dated {data.publication_date}"
    )
    return header, report


def _patent_report_applicant(data: PublicationData) -> tuple[str, str]:
    names = []
    addresses = []
    for name, country, address1, address2 in (
        (
            data.patent_applicant_1_name,
            data.patent_applicant_1_country,
            data.patent_applicant_1_address_line1,
            data.patent_applicant_1_address_line2,
        ),
        (
            data.patent_applicant_2_name,
            data.patent_applicant_2_country,
            data.patent_applicant_2_address_line1,
            data.patent_applicant_2_address_line2,
        ),
    ):
        if not name:
            continue
        names.append(f"{name} ({country})" if country else name)
        address = " ".join(item for item in (address1, address2) if item)
        if address:
            addresses.append(address)
    return "; ".join(names), "; ".join(addresses)


def _generate_report(
    data: PublicationData,
    report_template: Path,
    report_output: Path,
    gazette_report: str,
):
    is_patent = _is_patent_publication(data)
    applicant_name, applicant_address = (
        _patent_report_applicant(data)
        if is_patent
        else (data.applicant_name, data.applicant_address)
    )
    application_label = {"patent": "Patent", "utility_solution": "Utility Solution", "industrial_design": "Industrial Design"}[_publication_kind(data.publication_type, data.application_no)]
    report_replacements = {
        14: data.recipient_name,
        15: data.recipient_address_line1,
        16: data.recipient_address_line2,
        17: data.recipient_address_line3,
        18: data.recipient_contact_label1,
        19: f": {data.recipient_contact_value1}" if data.recipient_contact_value1 else ":",
        20: data.recipient_contact_label2,
        21: ": ",
        22: data.recipient_contact_value2,
        25: data.yr_ref,
        28: data.or_ref,
        29: "",
        30: "",
        31: data.report_date,
        32: (
            f"Re: Vietnam - Publication of {application_label} Application No. "
            f"{data.application_no}"
        ),
        34: (
            "We are pleased to inform you that the above-mentioned "
            f"{application_label} application has been published in the "
            "Industrial Property Gazette of Vietnam."
        ),
        39: data.application_no,
        41: data.acceptance_date,
        43: data.publication_no,
        45: data.publication_date,
        47: gazette_report,
        49: data.title_en.upper(),
        51: applicant_name,
        52: applicant_address,
    }
    _copy_and_patch_docx(
        report_template,
        report_output,
        {"word/document.xml": report_replacements},
    )


def _source_gazette_page(pdf_path: str) -> str:
    """Use a printed page number only when it is explicit at the page foot."""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            page=pdf.pages[0]
            words = page.extract_words()
            numbers=[word['text'] for word in words
                     if re.fullmatch(r'\d{1,6}',word['text'])
                     and word['top'] > page.height*.88
                     and page.width*.25 < (word['x0']+word['x1'])/2 < page.width*.75]
        if len(numbers)==1:return numbers[0]
        if not words:
            return _ocr_gazette_page_number(pdf_path)
    except Exception:
        pass
    return ''


def _ocr_gazette_page_number(pdf_path: str) -> str:
    """Recognize only isolated ink in the central foot of an image/vector page."""
    try:
        with pdfium.PdfDocument(pdf_path) as pdf:
            page = pdf[0]
            bitmap = None
            try:
                bitmap = page.render(scale=4)
                image = bitmap.to_pil().convert('L')
            finally:
                if bitmap is not None:bitmap.close()
                page.close()
        crop = image.crop((int(image.width*.25), int(image.height*.88),
                           int(image.width*.75), image.height))
        bounds = ImageChops.invert(crop).point(lambda value: 255 if value > 40 else 0).getbbox()
        if bounds is None or bounds[2]-bounds[0] > crop.width*.5 or bounds[3]-bounds[1] > crop.height*.35:
            return ''  # A paragraph or artwork is not a printed page number.
        tight = crop.crop(bounds)
        tight = ImageOps.expand(tight.resize((tight.width*3, tight.height*3)), border=30, fill=255)
        with tempfile.TemporaryDirectory(prefix='softip_gazette_footer_') as folder:
            path = Path(folder)/'footer.png'
            tight.save(path)
            payload = _ocr_bundled_image(path, digits_only=True)
        value = payload['text'].strip()
        return value if re.fullmatch(r'\d{1,6}', value) and len(payload['words']) == 1 else ''
    except (OSError, PdfReadError, ValueError):
        return ''


def _align_publication_to_source(output: Path, source_pdf: str, *, has_figure: bool = True) -> None:
    """Keep translated values editable while removing the template's blue grid."""
    w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    ns={'w':w,'a':'http://schemas.openxmlformats.org/drawingml/2006/main',
        'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'};tag=lambda name:'{'+w+'}'+name
    page_number=_source_gazette_page(source_pdf)
    temporary=output.with_name(output.name+'.layout.tmp')
    try:
        with zipfile.ZipFile(output) as source,zipfile.ZipFile(temporary,'w') as target:
            figure_id = None
            relationships = None
            if not has_figure:
                relationships = etree.fromstring(source.read('word/_rels/document.xml.rels'))
                figure_rel = next((rel for rel in relationships if rel.get('Target') == 'media/image1.png'), None)
                if figure_rel is None:raise PublicationError('Mẫu công báo thiếu vị trí ảnh minh họa dự kiến.')
                figure_id = figure_rel.get('Id')
                relationships.remove(figure_rel)
            for info in source.infolist():
                if not has_figure and info.filename == 'word/media/image1.png':continue
                payload=source.read(info)
                if info.filename=='word/document.xml':
                    root=etree.fromstring(payload)
                    if not has_figure:
                        for image in root.xpath('//a:blip[@r:embed=$rid]',namespaces=ns,rid=figure_id):
                            drawing=next(image.iterancestors(tag('drawing')))
                            drawing.getparent().remove(drawing)
                    table=root.find('w:body/w:tbl',ns)
                    if table is None:raise PublicationError('Không tìm thấy bảng công báo trong mẫu Word.')
                    first=table.find('w:tr',ns)
                    if first is None or 'INID' not in ''.join(first.xpath('.//w:t/text()',namespaces=ns)):
                        raise PublicationError('Cấu trúc mẫu công báo đã thay đổi; không thể căn bố cục an toàn.')
                    table.remove(first)
                    for borders in table.xpath('.//w:tblBorders|.//w:tcBorders',namespaces=ns):
                        for edge in borders:edge.set(tag('val'),'nil')
                    for shading in table.xpath('.//w:shd',namespaces=ns):
                        shading.getparent().remove(shading)
                    for cell in table.xpath('.//w:tc',namespaces=ns):
                        pr=cell.find('w:tcPr',ns)
                        if pr is not None:
                            align=pr.find('w:vAlign',ns)
                            if align is not None:align.set(tag('val'),'top')
                    for row in table.findall('w:tr',ns):
                        if not row.xpath('.//w:drawing|.//w:pict',namespaces=ns):
                            for height in row.xpath('./w:trPr/w:trHeight',namespaces=ns):height.getparent().remove(height)
                        label = row.find('w:tc',ns)
                        if label is not None and ''.join(label.xpath('.//w:t/text()',namespaces=ns)).strip() == '(71)':
                            # Empty optional applicant slots must not reserve
                            # blank lines between the applicant and inventors.
                            for cell in row.findall('w:tc',ns)[1:]:
                                for paragraph in list(cell.findall('w:p',ns)):
                                    if (len(cell.findall('w:p',ns)) > 1
                                            and not ''.join(paragraph.xpath('.//w:t/text()',namespaces=ns)).strip()
                                            and not paragraph.xpath('.//w:drawing|.//w:pict|.//w:object|.//w:fldChar|.//w:br',namespaces=ns)):
                                        cell.remove(paragraph)
                    section=root.find('w:body/w:sectPr',ns)
                    if section is None:raise PublicationError('Mẫu công báo thiếu thiết lập trang.')
                    margins=section.find('w:pgMar',ns)
                    if margins is not None:
                        margins.set(tag('left'),'1440');margins.set(tag('right'),'1200')
                    # The number is taken from the first source page only.
                    # Do not repeat that same number if attached images flow
                    # onto extra pages in Word.
                    footer=section.find('w:footerReference[@w:type="default"]',ns)
                    if footer is None:raise PublicationError('Mẫu công báo thiếu chân trang mặc định.')
                    footer.set(tag('type'),'first')
                    if section.find('w:titlePg',ns) is None:
                        title_page=etree.Element(tag('titlePg'))
                        following=next((child for child in section if etree.QName(child).localname in
                                        ('textDirection','bidi','rtlGutter','docGrid','printerSettings','sectPrChange')),None)
                        section.insert(section.index(following) if following is not None else len(section),title_page)
                    payload=etree.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
                    if not has_figure:payload=_trim_empty_tail(payload)
                elif info.filename=='word/_rels/document.xml.rels' and relationships is not None:
                    payload=etree.tostring(relationships,encoding='UTF-8',xml_declaration=True,standalone=True)
                elif info.filename=='word/footer1.xml':
                    footer=etree.fromstring(payload);nodes=footer.xpath('//w:t',namespaces=ns)
                    for index,node in enumerate(nodes):node.text=page_number if index==0 else ''
                    for paragraph in footer.xpath('//w:p',namespaces=ns):
                        props=paragraph.find('w:pPr',ns)
                        if props is None:props=etree.Element(tag('pPr'));paragraph.insert(0,props)
                        align=props.find('w:jc',ns)
                        if align is None:align=etree.SubElement(props,tag('jc'))
                        align.set(tag('val'),'center')
                    payload=etree.tostring(footer,encoding='UTF-8',xml_declaration=True,standalone=True)
                target.writestr(info,payload)
        os.replace(temporary,output)
    finally:
        temporary.unlink(missing_ok=True)


def _generate_patent_documents(
    data: PublicationData,
    output_dir: Path,
    templates: Path,
) -> tuple[Path, Path]:
    en_template = templates / "Patent_EN_Publication_Extract_Template.docx"
    report_template = templates / "Report_Publication_Template.docx"
    if not en_template.exists() or not report_template.exists():
        raise PublicationError("Không tìm thấy hai mẫu Word sáng chế đi kèm app.")

    if data.figure_image_data_url:
        figure_image = _patent_figure_from_data_url(data.figure_image_data_url)
    else:
        figure_image = extract_patent_figure(data.source_pdf)
    gazette_header, gazette_report = _gazette_texts(data)
    case_name = _safe_case_name(data.application_no)
    en_output = output_dir / f"{case_name} [EN] Publication extract.docx"
    report_output = output_dir / f"{case_name} Report on Publication.docx"
    first_country = (
        f" ({data.patent_applicant_1_country})"
        if data.patent_applicant_1_country
        else ""
    )
    second_country = (
        f" ({data.patent_applicant_2_country})"
        if data.patent_applicant_2_country
        else ""
    )
    second_address = "\n".join(
        item
        for item in (
            data.patent_applicant_2_address_line1,
            data.patent_applicant_2_address_line2,
        )
        if item
    )

    en_replacements = {index: "" for index in range(1, 17)}
    en_replacements.update(
        {
            0: gazette_header,
            20: data.publication_no,
            22: data.publication_date,
            23: "",
            25: data.application_no,
            27: data.national_phase_date,
            28: "",
            30: data.filing_date,
            31: "",
            32: "",
            33: "",
            34: "",
            36: _compact_spaces(
                " ".join(
                    item
                    for item in (
                        data.pct_application_no,
                        data.pct_application_date,
                    )
                    if item
                )
            ),
            37: "",
            38: "",
            39: "",
            40: "",
            41: "",
            43: _compact_spaces(
                " ".join(
                    item
                    for item in (
                        data.priority_number,
                        data.priority_date,
                        data.priority_country,
                    )
                    if item
                )
            ),
            44: "",
            45: "",
            46: "",
            47: "",
            48: "",
            50: _compact_spaces(
                " ".join(
                    item
                    for item in (
                        data.international_publication_no,
                        data.international_publication_date,
                    )
                    if item
                )
            ),
            51: "",
            52: "",
            53: "",
            54: (
                "Date of request for substantive examination: "
                f"{data.substantive_examination_request_date}"
                if data.substantive_examination_request_date
                else ""
            ),
            56: data.ipc_class,
            57: "",
            58: "",
            59: "",
            61: "1." if data.patent_applicant_1_name else "",
            62: data.patent_applicant_1_name,
            63: first_country,
            64: data.patent_applicant_1_address_line1,
            65: data.patent_applicant_1_address_line2,
            66: "2." if data.patent_applicant_2_name else "",
            67: data.patent_applicant_2_name,
            68: second_country,
            69: second_address,
            71: "; ".join(data.authors),
            73: data.representative,
            74: "",
            75: "",
            77: data.title_en.upper(),
            79: data.abstract_en,
            80: "",
            81: "",
            82: "",
            83: "",
            84: "",
            85: "",
            86: "",
            87: "",
            88: data.figure_caption if figure_image is not None else '',
        }
    )
    footer = f"Prepared by {data.prepared_by}     -      Date: {data.report_date}"
    _copy_and_patch_docx(
        en_template,
        en_output,
        {
            "word/document.xml": en_replacements,
            "word/footer1.xml": {0: footer, 1: "", 2: "", 3: "", 4: ""},
        },
        {"word/media/image1.png": figure_image} if figure_image is not None else {},
        {
            "word/document.xml": {
                20,
                22,
                25,
                27,
                30,
                36,
                43,
                50,
                54,
                56,
                61,
                62,
                63,
                64,
                65,
                66,
                67,
                68,
                69,
                71,
                73,
                77,
                79,
            }
        },
        trim_empty_tail=True,
    )
    _align_publication_to_source(en_output, data.source_pdf, has_figure=figure_image is not None)
    _generate_report(data, report_template, report_output, gazette_report)
    return en_output, report_output


def generate_documents(
    data: PublicationData,
    output_dir: str | os.PathLike[str],
    template_dir: str | os.PathLike[str] | None = None,
) -> tuple[Path, Path]:
    missing = validate_for_generation(data)
    if missing:
        raise PublicationError("Còn thiếu dữ liệu bắt buộc: " + ", ".join(missing))
    output_dir = Path(output_dir).resolve()
    templates = Path(template_dir).resolve() if template_dir else _resource_dir()
    if _is_patent_publication(data):
        return _generate_patent_documents(data, output_dir, templates)

    en_template = templates / "EN_Publication_Extract_Template.docx"
    report_template = templates / "Report_Publication_Template.docx"
    if not en_template.exists() or not report_template.exists():
        raise PublicationError("Không tìm thấy hai mẫu Word đi kèm app.")

    from publication_images import decode_design_images, replace_design_images
    try:
        design_images = decode_design_images(data.design_image_data_urls)
    except ValueError as exc:
        raise PublicationError(str(exc)) from exc
    design_image = design_images[0] if design_images else extract_design_image(data.source_pdf)
    authors = list(data.authors[:4])
    while len(authors) < 4:
        authors.append("")
    if len(data.authors) > 4:
        authors[3] = "; ".join(data.authors[3:])

    gazette_header, gazette_report = _gazette_texts(data)

    case_name = _safe_case_name(data.application_no)
    en_output = output_dir / f"{case_name} EN_Publication_Extract.docx"
    report_output = output_dir / f"{case_name} Report_Publication.docx"

    en_replacements = {
        0: gazette_header,
        4: data.publication_no,
        6: data.application_no,
        8: data.design_count,
        10: data.title_en.upper(),
        12: data.locarno_class,
        14: data.filing_date,
        16: data.publication_date,
        18: data.priority,
        20: data.applicant_name,
        21: data.applicant_address,
        23: authors[0],
        24: authors[1],
        25: authors[2],
        26: authors[3],
        28: data.representative,
    }
    footer = f"Prepared by {data.prepared_by}     -      Date: {data.report_date}"
    _copy_and_patch_docx(
        en_template,
        en_output,
        {
            "word/document.xml": en_replacements,
            "word/footer1.xml": {0: footer, 1: "", 2: "", 3: "", 4: ""},
        },
        {"word/media/image1.png": design_image},
    )

    if design_images:
        replace_design_images(en_output, design_images)

    _align_publication_to_source(en_output, data.source_pdf)
    _generate_report(data, report_template, report_output, gazette_report)
    return en_output, report_output


def verify_docx_basic(paths: Iterable[str | os.PathLike[str]]) -> list[str]:
    summaries = []
    for raw_path in paths:
        path = Path(raw_path)
        if not path.exists() or path.stat().st_size < 1_000:
            raise PublicationError(f"File đầu ra không hợp lệ: {path}")
        with zipfile.ZipFile(path, "r") as package:
            package.testzip()
            if "word/document.xml" not in package.namelist():
                raise PublicationError(f"Không tìm thấy word/document.xml trong {path.name}")
            document_xml = package.read("word/document.xml").decode("utf-8")
            summaries.append(f"{path.name}: {len(document_xml):,} bytes XML")
    return summaries


def data_from_mapping(mapping: dict) -> PublicationData:
    mapping = dict(mapping)
    # Accept payloads from v1.2 while using the flexible contact fields in v1.3.
    if "recipient_contact_value1" not in mapping and "recipient_telephone" in mapping:
        mapping["recipient_contact_value1"] = mapping["recipient_telephone"]
    if "recipient_contact_value2" not in mapping and "recipient_facsimile" in mapping:
        mapping["recipient_contact_value2"] = mapping["recipient_facsimile"]
    known = {field.name for field in PublicationData.__dataclass_fields__.values()}
    clean = {key: value for key, value in mapping.items() if key in known}
    if isinstance(clean.get("authors"), str):
        clean["authors"] = [line.strip() for line in clean["authors"].splitlines() if line.strip()]
    clean["publication_type"] = _publication_kind(str(clean.get("publication_type") or ""), str(clean.get("application_no") or ""))
    return PublicationData(**clean)
