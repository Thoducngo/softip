import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from docx import Document
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
from document_compare import compare_word
from pdf_to_word import convert_pdf
import granting_core


class PhaseOneDocuments(unittest.TestCase):
    def test_annex_failure_leaves_no_export_and_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            existing = root / "77777 Report on grant.docx"
            existing.write_bytes(b"user-edited")
            data = granting_core.GrantData(patent_no="77777")
            with (patch.object(granting_core, "validate_for_generation", return_value=[]),
                  patch.object(granting_core, "_generate_report", side_effect=lambda _, p: p.write_bytes(b"draft")),
                  patch.object(granting_core, "_generate_english", side_effect=lambda _, p: p.write_bytes(b"draft")),
                  patch("grant_annex.append_annex", side_effect=RuntimeError("Word failed"))):
                with self.assertRaisesRegex(RuntimeError, "Word failed"):
                    granting_core.generate_documents(data, root)
            self.assertEqual(list(root.iterdir()), [existing])
            self.assertEqual(existing.read_bytes(), b"user-edited")

    def test_editable_table_and_layout_have_separate_acceptance(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "document.pdf"
            pdf = canvas.Canvas(str(source), pagesize=(420, 600))
            pdf.drawString(35, 555, "Application 1-2026-00001")
            pdf.grid([35, 150, 240], [420, 450, 480])
            for y, left, right in [(463, "Fee", "Amount"), (433, "Filing", "120000")]:
                pdf.drawString(45, y, left)
                pdf.drawString(159, y, right)
            pdf.showPage()
            pdf.setPageSize((600, 420))
            pdf.drawString(35, 375, "Figure 2")
            pdf.save()
            digest = hashlib.sha256(source.read_bytes()).digest()
            editable = root / "editable.docx"
            layout = root / "layout.docx"
            convert_pdf(source, editable, "editable")
            convert_pdf(source, layout, "layout")
            self.assertEqual(Document(editable).tables[0].cell(1, 1).text, "120000")
            self.assertEqual(compare_word(layout)["drawings"], 2)
            self.assertEqual(Document(layout).sections[1].page_width.pt, 600)
            self.assertTrue(compare_word(editable, required=["1-2026-00001", "120000"])["passed"])
            self.assertFalse(compare_word(editable, required=["1-2026-00002"])["passed"])
            self.assertFalse(compare_word(editable, required=["00001"])["passed"])
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), digest)
            before = editable.read_bytes()
            with self.assertRaises(FileExistsError):
                convert_pdf(source, editable, "layout")
            self.assertEqual(editable.read_bytes(), before)
