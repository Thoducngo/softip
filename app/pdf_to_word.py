"""Local PDF to DOCX pilot. Layout mode uses full-page images."""
import argparse
from collections import Counter
from contextlib import closing
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION_START
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.shared import Pt
import pdfplumber
import pypdfium2 as pdfium

from pdf_reader import PdfReadError, _ocr_image

MAX_FILE = 100 * 1024 * 1024
MAX_PAGES = 200


def _section(section, width, height, margin):
    section.orientation = WD_ORIENT.LANDSCAPE if width > height else WD_ORIENT.PORTRAIT
    section.page_width, section.page_height = Pt(width), Pt(height)
    section.left_margin = section.right_margin = Pt(margin)
    section.top_margin = section.bottom_margin = Pt(margin)


def _png(page, width, height, crop=None):
    scale = min(2.5, 4000 / max(width, height))
    with closing(page.render(scale=scale, crop=crop or (0, 0, 0, 0))) as bitmap:
        with bitmap.to_pil().convert("RGB") as image:
            output = BytesIO()
            image.save(output, format="PNG")
    output.seek(0)
    return output


def _layout_page(document, picture, width, height):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.line_spacing = Pt(1)
    paragraph.paragraph_format.space_after = Pt(0)
    inline = paragraph.add_run().add_picture(picture, width=Pt(width), height=Pt(height))._inline
    anchor = OxmlElement("wp:anchor")
    for key, value in {"distT":"0", "distB":"0", "distL":"0", "distR":"0",
                       "simplePos":"0", "relativeHeight":"0", "behindDoc":"0",
                       "locked":"0", "layoutInCell":"1", "allowOverlap":"1"}.items():
        anchor.set(key, value)
    position = OxmlElement("wp:simplePos")
    position.set("x", "0")
    position.set("y", "0")
    anchor.append(position)
    for direction in ("H", "V"):
        position = OxmlElement("wp:position" + direction)
        position.set("relativeFrom", "page")
        offset = OxmlElement("wp:posOffset")
        offset.text = "0"
        position.append(offset)
        anchor.append(position)
    anchor.append(inline[0])
    anchor.append(OxmlElement("wp:wrapNone"))
    for child in list(inline):
        anchor.append(child)
    inline.getparent().replace(inline, anchor)


def _ocr_lines(image, folder):
    path = folder / "ocr.png"
    path.write_bytes(image.getbuffer())
    payload = _ocr_image(path)
    lines = [line["text"].strip() for line in payload.get("lines", []) if line.get("text", "").strip()]
    return lines, payload.get("language", "")


def _in_box(word, box):
    x = (word["x0"] + word["x1"]) / 2
    y = (word["top"] + word["bottom"]) / 2
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _lines(words):
    rows = []
    for word in sorted(words, key=lambda item: (item["top"], item["x0"])):
        if not rows or abs(rows[-1][0]["top"] - word["top"]) > 3:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row, key=lambda item: item["x0"]) for row in rows]


def _edges(values):
    edges = []
    for value in sorted(values):
        if not edges or value - edges[-1] > 1:
            edges.append(value)
    return edges


def _write_table(document, cells, available_width):
    x_edges = _edges(box[k] for box, _ in cells for k in (0, 2))
    y_edges = _edges(box[k] for box, _ in cells for k in (1, 3))
    positions, occupied = [], set()
    for box, text in cells:
        x0, x1 = (min(range(len(x_edges)), key=lambda i: abs(x_edges[i]-box[k])) for k in (0, 2))
        y0, y1 = (min(range(len(y_edges)), key=lambda i: abs(y_edges[i]-box[k])) for k in (1, 3))
        region = {(y, x) for y in range(y0, y1) for x in range(x0, x1)}
        if not region or occupied.intersection(region):
            for _, value in sorted(cells, key=lambda item: (item[0][1], item[0][0])):
                if value:
                    document.add_paragraph(value)
            return False
        occupied.update(region)
        positions.append((x0, x1, y0, y1, text))
    table = document.add_table(rows=len(y_edges)-1, cols=len(x_edges)-1)
    table.style = "Table Grid"
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    scale = min(1, available_width / (x_edges[-1] - x_edges[0]))
    widths = [Pt((right-left)*scale) for left, right in zip(x_edges, x_edges[1:])]
    for column, width in zip(table.columns, widths):
        column.width = width
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = width
    for x0, x1, y0, y1, text in positions:
        cell = table.cell(y0, x0)
        cell.text = text
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(9)
    # Build spans directly from the validated rectangular grid. Sequential merges
    # can invalidate python-docx cell offsets while other cells are still pending.
    xml_cells = [list(row.tc_lst) for row in table._tbl.tr_lst]
    for x0, x1, y0, y1, _ in positions:
        for y in range(y0, y1):
            left = xml_cells[y][x0]
            properties = left.get_or_add_tcPr()
            properties.get_or_add_tcW().width = Pt(sum(w.pt for w in widths[x0:x1]))
            if x1-x0 > 1:
                properties.get_or_add_gridSpan().val = x1-x0
            if y1-y0 > 1:
                properties.get_or_add_vMerge().val = "restart" if y == y0 else "continue"
            for extra in xml_cells[y][x0+1:x1]:
                extra.getparent().remove(extra)
    return True


def _native_blocks(document, native, page, words, width, height):
    # Use the rendered image for bounded image objects, and true cells for ruled tables.
    blocks, consumed = [], set()
    for table in native.find_tables():
        cells = []
        assigned = set()
        usable = [box for box in table.cells if box[2]-box[0] > 2 and box[3]-box[1] > 2]
        columns = _edges(box[k] for box in usable for k in (0, 2))
        rows = _edges(box[k] for box in usable for k in (1, 3))
        if not (3 <= len(columns) <= 36 and 3 <= len(rows) <= 90):
            continue
        for box in usable:
            indices = [i for i, word in enumerate(words)
                       if i not in consumed and i not in assigned and _in_box(word, box)]
            assigned.update(indices)
            text = "\n".join(" ".join(w["text"] for w in line)
                             for line in _lines(words[i] for i in indices))
            cells.append((box, text))
        if assigned:
            consumed.update(assigned)
            blocks.append((table.bbox[1], table.bbox[0], "table", cells))
    for image in native.images:
        box = (max(0, image["x0"]), max(0, image["top"]),
               min(width, image["x1"]), min(height, image["bottom"]))
        if box[2] - box[0] >= 10 and box[3] - box[1] >= 10:
            blocks.append((box[1], box[0], "image", box))
    for row in _lines(word for i, word in enumerate(words) if i not in consumed):
        blocks.append((row[0]["top"], row[0]["x0"], "text", row))
    counts = Counter()
    for _, _, kind, content in sorted(blocks, key=lambda block: block[:2]):
        counts[kind] += 1
        if kind == "table":
            if not _write_table(document, content, width-48):
                counts["table"] -= 1
                counts["table_as_text"] += 1
        elif kind == "image":
            x0, y0, x1, y1 = content
            with _png(page, width, height, (x0, height-y1, width-x1, y0)) as cropped:
                document.add_picture(cropped, width=Pt(min(x1-x0, width-48)))
        else:
            paragraph = document.add_paragraph()
            for index, word in enumerate(content):
                run = paragraph.add_run((" " if index else "") + word["text"])
                if 5 <= (word.get("size") or 0) <= 72:
                    run.font.size = Pt(word["size"])
                font = re.sub(r"^[A-Z]{6}\+", "", word.get("fontname") or "")
                if font:
                    run.bold = "bold" in font.lower()
                    run.italic = bool(re.search("italic|oblique", font, re.I))
    return dict(counts)


def _save_new(document, destination):
    # Save a full package before exposing the final name. Windows rename refuses overwrite.
    with tempfile.TemporaryDirectory(prefix=".softip-word-", dir=destination.parent) as temp:
        staged = Path(temp) / "word.docx"
        document.save(staged)
        if os.name == "nt":
            staged.rename(destination)
        else:
            os.link(staged, destination)


def convert_pdf(source, destination, mode):
    source, destination = Path(source), Path(destination)
    if mode not in {"editable", "layout"} or destination.suffix.lower() != ".docx":
        raise ValueError("Chọn chế độ editable hoặc layout và đường dẫn đầu ra .docx.")
    if destination.exists():
        raise FileExistsError(destination)
    if source.stat().st_size > MAX_FILE:
        raise ValueError("PDF vượt quá 100 MB.")
    document = Document()
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.paragraph_format.space_after = Pt(0)
    pages = []
    with (tempfile.TemporaryDirectory(prefix="softip-conversion-") as temp,
          pdfium.PdfDocument(str(source)) as pdf, pdfplumber.open(source) as native_pdf):
        if not 0 < len(pdf) <= MAX_PAGES:
            raise ValueError("Bản thử hỗ trợ PDF có từ 1 đến 200 trang.")
        for index in range(len(pdf)):
            with closing(pdf[index]) as page:
                width, height = page.get_size()
                if not 72 <= min(width, height) <= max(width, height) <= 1584:
                    raise ValueError(f"Trang {index + 1} có kích thước ngoài phạm vi bản thử.")
                section = document.sections[0] if not index else document.add_section(WD_SECTION_START.NEW_PAGE)
                _section(section, width, height, 0 if mode == "layout" else 24)
                record = {"page": index + 1, "width_pt": width, "height_pt": height}
                if mode == "layout":
                    with _png(page, width, height) as picture:
                        _layout_page(document, picture, width, height)
                    record.update(method="page-image", editable=False)
                else:
                    native = native_pdf.pages[index]
                    words = native.dedupe_chars().extract_words(extra_attrs=["fontname", "size"])
                    full_scan = len(words) < 25 and any(
                        abs(img["width"] * img["height"]) >= width * height * .65 for img in native.images)
                    if words and not full_scan:
                        blocks = _native_blocks(document, native, page, words, width, height)
                        record.update(method="native", editable=True, blocks=blocks)
                        if blocks.get("table_as_text"):
                            record["warning"] = "Có vùng bảng được chuyển thành chữ vì lưới ô không nhất quán."
                    else:
                        with _png(page, width, height) as picture:
                            try:
                                lines, language = _ocr_lines(picture, Path(temp))
                            except PdfReadError as exc:
                                lines, language = [], ""
                                record["warning"] = str(exc)
                            if lines:
                                for line in lines:
                                    document.add_paragraph(line)
                                picture.seek(0)
                                document.add_picture(picture, width=Pt(min(width-48, 240)))
                                record.update(method="ocr", editable=True, language=language,
                                              source_image_retained=True,
                                              warning="Có ảnh nguồn để đối chiếu OCR. Bảng scan chưa được dựng thành ô Word.")
                            else:
                                picture.seek(0)
                                document.add_picture(picture, width=Pt(min(width-48, (height-53)*width/height)))
                                record.update(method="page-image", editable=False,
                                              warning=record.get("warning", "OCR không tìm thấy chữ. Trang được giữ dưới dạng ảnh."))
                pages.append(record)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _save_new(document, destination)
    return {"mode": mode, "source_pages": len(pages), "pages": pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--mode", required=True, choices=("editable", "layout"))
    args = parser.parse_args()
    print(json.dumps(convert_pdf(args.source, args.destination, args.mode), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
