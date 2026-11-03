"""Local QA for Word packages and PDF renders. Visual scores are diagnostic."""
import argparse
import json
from pathlib import Path
from contextlib import closing
import re
import unicodedata
from zipfile import ZipFile

from lxml import etree
from PIL import ImageChops, ImageStat
import pypdfium2 as pdfium

W = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def _normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def compare_word(path, *, required=()):
    """Check explicit expected values. For a translation use approved target values."""
    with ZipFile(path) as archive:
        corrupt = archive.testzip()
        if corrupt:
            raise ValueError(f"Thành phần Word lỗi: {corrupt}")
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        roots = {
            name: etree.fromstring(archive.read(name), parser)
            for name in archive.namelist()
            if re.fullmatch(r"word/(?:document|header\d+|footer\d+)\.xml", name)
        }
        document = roots["word/document.xml"]
    paragraphs = []
    for root in roots.values():
        for paragraph in root.xpath("//w:p", namespaces=W):
            nodes = paragraph.xpath(".//w:t|.//w:br|.//w:tab|.//w:cr", namespaces=W)
            paragraphs.append(_normalized("".join(
                node.text or "" if etree.QName(node).localname == "t" else " " for node in nodes
            )))
    text = "\n".join(paragraphs)
    missing = [
        probe for probe in required
        if not re.search(r"(?<![\w-])" + re.escape(_normalized(probe)) + r"(?![\w-])", text)
    ]
    return {
        "passed": not missing,
        "required_count": len(required),
        "missing": missing,
        "editable_characters": sum(map(len, paragraphs)),
        "tables": len(document.xpath("//w:tbl", namespaces=W)),
        "sections": len(document.xpath("//w:sectPr", namespaces=W)),
        "drawings": len(document.xpath("//w:drawing|//w:pict", namespaces=W)),
    }


def _page_image(document, index, scale):
    with closing(document[index]) as page:
        size = list(page.get_size())
        with closing(page.render(scale=scale)) as bitmap:
            return size, bitmap.to_pil().convert("RGB")


def compare_pdf_render(source, rendered, *, page_limit=200, overlays=None):
    """Compare source to Word's PDF render at 72 dpi, without rescaling page geometry."""
    if overlays:
        overlays = Path(overlays)
        overlays.mkdir(parents=True, exist_ok=True)
    pages = []
    with pdfium.PdfDocument(str(source)) as left, pdfium.PdfDocument(str(rendered)) as right:
        counts = [len(left), len(right)]
        if max(counts) > page_limit:
            raise ValueError("Vượt giới hạn trang của công cụ đối chiếu.")
        for i in range(min(counts)):
            source_size, a = _page_image(left, i, 1)
            target_size, b = _page_image(right, i, 1)
            same_geometry = all(abs(x - y) <= 1 for x, y in zip(source_size, target_size))
            record = {"page": i + 1, "source_pt": source_size,
                      "rendered_pt": target_size, "same_geometry": same_geometry}
            with a, b:
                if a.size == b.size:
                    with ImageChops.difference(a, b) as diff:
                        record["pixel_mean_absolute_difference"] = round(sum(ImageStat.Stat(diff).mean) / (3 * 255), 5)
                        if overlays and diff.getbbox():
                            diff.save(overlays / f"page-{i + 1:03d}-diff.png")
            pages.append(record)
    return {"source_pages": counts[0], "rendered_pages": counts[1],
            "page_count_matches": counts[0] == counts[1], "pages": pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("word", type=Path)
    parser.add_argument("--required", action="append", default=[])
    parser.add_argument("--source-pdf", type=Path)
    parser.add_argument("--rendered-pdf", type=Path)
    parser.add_argument("--overlays", type=Path)
    args = parser.parse_args()
    if bool(args.source_pdf) != bool(args.rendered_pdf):
        parser.error("--source-pdf và --rendered-pdf phải được truyền cùng nhau.")
    result = {"word": compare_word(args.word, required=args.required)}
    if args.source_pdf:
        result["visual"] = compare_pdf_render(args.source_pdf, args.rendered_pdf,
                                              overlays=args.overlays)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["word"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
