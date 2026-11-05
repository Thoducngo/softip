"""Local PDF text extraction, with page-level OCR and preserved word positions."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
from pdfminer.pdfdocument import PDFPasswordIncorrect
from PIL import Image, ImageOps
from scan_consensus import merge_scan_passes


class PdfReadError(RuntimeError):
    pass


def clean_text(value: str) -> str:
    value = unicodedata.normalize("NFC", value or "").replace("\x00", "").replace("\u00a0", " ")
    value = value.translate(str.maketrans({"–": "-", "—": "-", "−": "-", "（": "(", "）": ")"}))
    value = re.sub(r"(?<=\d)[ \t]*([/.-])[ \t]*(?=\d)", r"\1", value)
    value = re.sub(r"\([ \t]*(\d{2})[ \t]*\)", r"(\1)", value)
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in value.splitlines()).strip()


def fold_text(value: str) -> str:
    """ASCII label matching without changing offsets into NFC source text."""
    return "".join(
        "".join(c for c in unicodedata.normalize("NFD", char) if unicodedata.category(c) != "Mn")
        .replace("đ", "d").replace("Đ", "D") for char in value
    )


@dataclass
class PdfPage:
    text: str
    words: list[dict]
    width: float
    height: float
    method: str = "text"
    tables: list = field(default_factory=list)
    ocr_layout_text: str = ""
    image_backed: bool = False


IPC_PATTERN = r"\b([A-H])([0-9OIl]{2})([A-Z])\s*(\d+)\s*/\s*(\d+)\b"


def normalize_ipc(value: str) -> str:
    # OCR substitutions are confined to the two numeric IPC class positions.
    return re.sub(IPC_PATTERN, lambda m: m[1] + m[2].translate(str.maketrans({'O':'0', 'I':'1', 'l':'1'})) + m[3] + ' ' + m[4] + '/' + m[5], value)


def normalize_wo(value: str) -> str:
    return re.sub(r"\bW[O0]\s*(\d{4})\s*/\s*(\d+)\b", r"WO\1/\2", value, flags=re.I)


def _row_text(words: list[dict]) -> str:
    """OCR may return complete columns in sequence; reconstruct visual rows."""
    rows = []
    for word in sorted(words, key=lambda item: (item['top'], item['x0'])):
        if not rows or abs(rows[-1][0]['top'] - word['top']) > 3:
            rows.append([word])
        else:
            rows[-1].append(word)
    return clean_text("\n".join(" ".join(word['text'] for word in sorted(row, key=lambda item: item['x0'])) for row in rows))


def _quality(text: str, kind: str) -> float:
    plain = fold_text(text).upper()
    letters = len(re.findall(r"[A-Z0-9]", plain))
    corruption = len(re.findall(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]", text))
    anchors = len(re.findall(r"\((?:11|21|22|30|43|51|54|57|71|72|73|74|85|86|87)\)", plain))
    if kind == "filing":
        anchors += sum(label in plain for label in ("TEN SANG CHE", "NGUOI NOP DON", "TAC GIA", "TEN DAY DU", "DIA CHI", "TO KHAI", "PHI NOP DON"))
    if kind == "granting":
        anchors += sum(label in plain for label in ("TEN SANG CHE", "CHU BANG", "SO DON", "NGAY NOP DON", "QUYET DINH", "BANG DOC QUYEN"))
    if kind == "design_filing":
        anchors += sum(label in plain for label in ("DAU NHAN DON", "TEN KIEU DANG CONG NGHIEP",
                                                   "NGUOI NOP DON", "TAC GIA", "QUYEN UU TIEN"))
    if kind == "invitation":
        anchors += sum(label in plain for label in ("SO DON", "NGAY NOP DON", "NGUOI NOP DON",
                                                   "CAC KHOAN PHI", "TONG SO", "APPLICATION NO", "TOTAL FEE"))
    return min(letters, 1500) / 150 + anchors * 8 - corruption * 8


def _has_page_image(page) -> bool:
    # A scan can have an invisible, selectable OCR layer.
    return any(min(image['width'], page.width) * min(image['height'], page.height)
               >= page.width * page.height * .75 for image in page.images)


def _needs_ocr(page: PdfPage, kind: str, index: int) -> bool:
    if page.image_backed:
        return True
    text = page.text
    if len(re.sub(r"\W", "", text)) < 60:
        return True
    if re.search(r"\(cid:\d+\)|\ufffd|[\ue000-\uf8ff]", text):
        return True
    plain = fold_text(text).upper()
    if index == 0 and kind == "publication":
        return len(re.findall(r"\((?:11|21|22|43|54|71|72|73)\)", plain)) < 3
    if index == 0 and kind == "filing":
        return not ("TEN SANG CHE" in plain and re.search(r"NGUOI NOP DON|CHU DON", plain))
    if kind == "granting":
        return _quality(text, kind) < 25
    return False


def _better_ocr_text(recognized: str, native: str, kind: str) -> bool:
    def rank(text):
        return _quality(text, kind), sum(first != second for first, second in zip(text, fold_text(text)))
    return rank(recognized) > rank(native)


def _ocr_image(image_path: Path) -> dict:
    resources = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    script = resources / "pdf_ocr.ps1"
    powershell = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not script.exists() or not powershell.exists():
        raise PdfReadError("Không tìm thấy bộ OCR cục bộ đi kèm app.")
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-ImagePath", str(image_path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0, timeout=90, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PdfReadError("OCR quá thời gian cho một trang; vui lòng dùng bản scan rõ hơn.") from exc
    if result.returncode:
        raise PdfReadError("Windows OCR chưa đọc được trang này. Kiểm tra gói nhận dạng chữ trong Windows.")
    try:
        return json.loads(result.stdout.lstrip("\ufeff"))
    except (ValueError, TypeError) as exc:
        raise PdfReadError("OCR không trả về dữ liệu hợp lệ.") from exc


def _render_ocr_page(pdf, index: int, kind: str, *, dpi: int | None = None):
    """Render from the PDF itself, with a pixel cap for oversized pages."""
    with closing(pdf[index]) as page:
        width, height = page.get_size()
        dpi = dpi or (288 if kind == 'publication' else 300)
        if dpi > 396:
            pixel_limit, longest_edge = 28_000_000, 6800
        elif dpi > 300:
            pixel_limit, longest_edge = 19_000_000, 5400
        else:
            pixel_limit, longest_edge = 12_000_000, 3500 if kind == 'publication' else 4200
        scale = min(dpi / 72, longest_edge / max(width, height), math.sqrt(pixel_limit / (width * height)))
        with closing(page.render(scale=scale)) as bitmap:
            return bitmap.to_pil().convert("RGB"), width, height, max(1, round(scale * 72))


def _read_bundled_scan(pdf, index: int, folder: Path, kind: str):
    base_dpi = 288 if kind in ('publication', 'granting') else 300
    dimensions, paths = [], []
    for pass_number, dpi in enumerate((base_dpi, 396, 504)):
        try:
            image, width, height, actual_dpi = _render_ocr_page(pdf, index, kind, dpi=dpi)
            if kind != 'publication' or pass_number:
                image = ImageOps.grayscale(image)
            if kind == 'granting' and index == 0 and pass_number < 2:
                # Keep the existing treatment for the colored security background.
                image = image.point(lambda level: 0 if level < 150 else 255)
            elif pass_number == 2:
                image = ImageOps.autocontrast(image, cutoff=.3)
            path = folder / f'ocr-{index + 1}-{dpi}.png'
            metadata = {} if pass_number == 0 and kind in ('granting', 'publication') else {'dpi': (actual_dpi, actual_dpi)}
            image.save(path, **metadata)
        except (OSError, ValueError, pdfium.PdfiumError):
            continue
        paths.append(path)
        dimensions.append((width, height, image.width, image.height))
    if not paths:
        return None, None
    try:
        results = _ocr_bundled_images(paths, page_passes=True)
    finally:
        for path in paths:
            path.unlink(missing_ok=True)
    usable = [(payload, size) for payload, size in zip(results, dimensions)
              if payload and payload['text'].strip() and payload['words'] and abs(payload.get('rotation', 0)) < .01]
    if not usable:
        return None, None
    valid = [(payload, size) for payload, size in usable
             if payload.get('confidence', 0) >= 65
             and (kind != 'publication' or _quality(payload['text'], kind) >= 20)]
    if not valid:
        return None, None
    # Prefer the familiar base layout when it is strong. If it missed most
    # useful anchors, a sharper pass can provide the page's reading order.
    baseline, size = valid[0]
    top_score = max(_quality(payload['text'], kind) for payload, _ in valid)
    if baseline['confidence'] < 80 or _quality(baseline['text'], kind) < top_score * .8:
        baseline, size = max(valid, key=lambda entry: (_quality(entry[0]['text'], kind), entry[0]['confidence']))
    alternatives = [(payload, geometry[2:]) for payload, geometry in usable if payload is not baseline]
    return merge_scan_passes(baseline, size[2:], alternatives), size


def _bundled_pdf_page(payload, size, kind) -> PdfPage:
    width, height, pixel_width, pixel_height = size
    sx, sy = width / pixel_width, height / pixel_height
    words = [{**word, 'text':clean_text(word['text']), 'x0':word['x0'] * sx, 'x1':word['x1'] * sx,
              'top':word['top'] * sy, 'bottom':word['bottom'] * sy} for word in payload['words']]
    text = payload['text']
    if kind == 'publication':
        for word in words:
            # Keep footer positions available to the figure check.
            if (word['top'] > height*.94
                    and width*.25 < (word['x0']+word['x1'])/2 < width*.75
                    and re.fullmatch(r'(?=[0-9OQIl]*[0-9])[0-9OQIl]{1,6}', word['text'])):
                text = re.sub(r'(?:^|\n)\s*'+re.escape(word['text'])+r'\s*\Z', '', text)
    return PdfPage(clean_text(text), words, width, height, 'ocr-vie')


def _ocr_page(pdf, index: int, folder: Path, kind: str) -> tuple[PdfPage, str]:
    try:
        payload, size = _read_bundled_scan(pdf, index, folder, kind)
        if payload is not None:
            return _bundled_pdf_page(payload, size, kind), 'vi'
    except PdfReadError:
        pass
    # Keep the existing Windows OCR path as a fallback with its own size cap.
    original, width, height, _ = _render_ocr_page(pdf, index, kind)
    original.thumbnail((2500, 2500), Image.Resampling.LANCZOS)
    best = None
    # Only retry orientation if the first recognition does not contain useful labels.
    for angle in (0, 90, 270, 180):
        image = original if angle == 0 else original.rotate(angle, expand=True)
        image_path = folder / f"page-{index + 1}-{angle}.png"
        image.save(image_path, format="PNG")
        payload = _ocr_image(image_path)
        text = clean_text("\n".join(line.get("text", "") for line in payload.get("lines", [])))
        score = _quality(text, kind)
        if best is None or score > best[0]:
            best = (score, text, payload, angle)
        if score >= 20 or (angle == 0 and len(text) > 400 and score >= 8):
            break
    _, text, payload, angle = best
    if angle in (90, 270):
        width, height = height, width
    sx, sy = width / payload["width"], height / payload["height"]
    words = []
    for line_id, line in enumerate(payload.get("lines", [])):
        for word in line.get("words", []):
            words.append({"text": clean_text(word["text"]), "x0": word["x"] * sx,
                          "x1": (word["x"] + word["width"]) * sx, "top": word["y"] * sy,
                          "bottom": (word["y"] + word["height"]) * sy, "line_id": line_id})
    return PdfPage(_row_text(words), words, width, height, "ocr"), payload.get("language", "")


def _ocr_bundled_image(image_path: Path, *, digits_only: bool = False) -> dict:
    return _ocr_bundled_images([image_path], digits_only=digits_only)[0]


def _ocr_bundled_images(paths, *, digits_only=False, page_passes=False):
    """Reuse the offline OCR worker for the three renders of one page."""
    runtime = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'ocr_runtime'
    command = [str(runtime / 'node.exe'), str(runtime / 'recognize.cjs')]
    if digits_only:
        command.append('--digits')
    if page_passes:
        command.append('--page-passes')
    command.extend(map(str, paths))
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=150,
                                creationflags=0x08000000 if os.name == 'nt' else 0)
        if result.returncode:
            raise PdfReadError('Bộ OCR cục bộ chưa đọc được ảnh này.')
        payloads = json.loads(result.stdout)
        if not isinstance(payloads, list) or len(payloads) != len(paths):
            raise ValueError('Invalid OCR result count')
        for payload in payloads:
            if payload is None and page_passes:
                continue
            if not isinstance(payload, dict) or not isinstance(payload.get('text'), str) or not isinstance(payload.get('words'), list):
                raise ValueError('Invalid OCR result')
        return payloads
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise PdfReadError('Bộ OCR cục bộ chưa đọc được ảnh này.') from exc


def read_pdf_pages(source: Path, kind: str, *, include_tables: bool = False, max_pages: int | None = None,
                   ocr_enabled: bool = True, allow_empty: bool = False) -> tuple[list[PdfPage], list[str]]:
    pages, warnings = [], []
    try:
        with pdfplumber.open(source) as pdf:
            if not pdf.pages:
                raise PdfReadError("PDF không có trang nào.")
            for index, page in enumerate(pdf.pages[:max_pages]):
                try:
                    native = page.dedupe_chars()
                    text = clean_text(native.extract_text(x_tolerance=2, y_tolerance=3) or "")
                    words = native.extract_words(x_tolerance=2, y_tolerance=3, use_text_flow=False)
                except Exception:
                    text, words = "", []
                entry = PdfPage(text, words, float(page.width), float(page.height))
                try:
                    entry.image_backed = _has_page_image(page)
                except (KeyError, TypeError, ValueError):
                    pass
                if include_tables:
                    try:
                        entry.tables = page.extract_tables() or []
                    except Exception:
                        warnings.append(f"Trang {index + 1}: chưa đọc được bảng; cần kiểm tra số liệu phí.")
                pages.append(entry)
    except PdfReadError:
        raise
    except Exception as exc:
        if isinstance(exc, PDFPasswordIncorrect) or isinstance(exc.__context__, PDFPasswordIncorrect):
            raise PdfReadError("PDF được bảo vệ bằng mật khẩu.") from exc
        raise PdfReadError("Không mở được PDF. Kiểm tra file có bị hỏng hoặc đặt mật khẩu không.") from exc
    candidates = [i for i, page in enumerate(pages) if ocr_enabled and _needs_ocr(page, kind, i)]
    if candidates:
        pdf = pdfium.PdfDocument(str(source))
        ocr_pages, fallback_language = [], False
        try:
            with tempfile.TemporaryDirectory(prefix="softip_pdf_ocr_") as folder:
                for index in candidates:
                    try:
                        recognized, language = _ocr_page(pdf, index, Path(folder), kind)
                        if _better_ocr_text(recognized.text, pages[index].text, kind):
                            # Text-derived tables are unreliable when their text layer was rejected.
                            pages[index] = recognized
                            ocr_pages.append(str(index + 1))
                            fallback_language |= not language.lower().startswith("vi")
                    except PdfReadError as exc:
                        warnings.append(f"Trang {index + 1}: {exc}")
                    except (OSError, pdfium.PdfiumError):
                        warnings.append(f"Trang {index + 1}: chưa tạo được ảnh cho OCR.")
        finally:
            pdf.close()
        if ocr_pages:
            warnings.append("Đã đọc bằng OCR cục bộ trang " + ", ".join(ocr_pages) + "; kiểm tra tên riêng, số đơn, ngày và dấu tiếng Việt.")
        if fallback_language:
            warnings.append("Windows chưa có OCR tiếng Việt; đang dùng ngôn ngữ OCR có sẵn, dấu tiếng Việt có thể sai.")
    if not allow_empty and not any(page.text for page in pages):
        raise PdfReadError("Không nhận dạng được chữ trong PDF. " + " ".join(warnings[:2]))
    return pages, warnings
