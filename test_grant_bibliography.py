"""Granting export regression for bibliography labels and IPC run formatting."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))
from granting_core import GrantData, _generate_english

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def visible_text(paragraph):
    return "".join(t.text or "" for t in paragraph.iter(W + "t"))


class GrantBibliographyTests(unittest.TestCase):
    def exported_rows(self, grant_type, edition):
        data = GrantData(
            grant_type=grant_type, patent_no="58774" if grant_type == "invention" else "4933",
            application_no="1-2024-00123" if grant_type == "invention" else "2-2024-00123",
            grant_date_numeric="25/09/2026", filing_date_numeric="20/06/2024",
            national_phase_date="19/12/2024", divisional_application_no="1-2022-12345",
            pct_application_no="PCT/MY2022/050051", pct_filing_date="20/06/2024",
            pct_publication_no="WO/2022/271006", pct_publication_date="29/12/2024",
            priority_no="PI2021003519", title_en="TEST TITLE", owner_name="TEST OWNER",
            inventors=["TEST INVENTOR"], ipc_edition=edition, ipc_class="F24F 13/22",
        )
        with TemporaryDirectory() as temp:
            output = Path(temp) / "registration.docx"
            _generate_english(data, output)
            with ZipFile(output) as archive:
                self.assertIsNone(archive.testzip())
                root = etree.fromstring(archive.read("word/document.xml"))
        rows = list(root.iter(W + "p"))
        start = next(i for i, row in enumerate(rows) if visible_text(row).startswith("(11)"))
        return rows[start:]

    def test_bibliography_has_colons_and_keeps_values(self):
        for kind, labels in (
            ("invention", ("Owner", "Inventor(s)", "Title of invention")),
            ("utility_solution", ("Owners", "List of inventors")),
        ):
            with self.subTest(kind=kind):
                rows = self.exported_rows(kind, "2023.01")
                text = "\n".join(visible_text(p) for p in rows)
                for label in (
                    "Registration No.", "Application No.", "Granting date", "Filing date",
                    "Date of national phase entry of the PCT application" if kind == "invention"
                    else "The date of national phase entry of the PCT application",
                    "Original application of the divisional application",
                    "Original application of the converted application",
                    "PCT application No.", "PCT filing date", "PCT publication No.",
                    "PCT publication date", "Priority application No.", "Application publication date",
                    "Patent publication date", "Representative", *labels,
                ):
                    self.assertIn(label + ":", text)
                    self.assertNotIn(label + "::", text)
                self.assertIn("1-2022-12345", text)
                self.assertIn("PCT/MY2022/050051", text)
                self.assertIn("WO/2022/271006", text)

    def test_only_bracketed_edition_is_superscript(self):
        for kind in ("invention", "utility_solution"):
            with self.subTest(kind=kind):
                rows = self.exported_rows(kind, "[2023.01]")
                ipc = next(p for p in rows if "[2023.01]" in visible_text(p))
                for run in ipc.iter(W + "r"):
                    text = "".join(t.text or "" for t in run.iter(W + "t")).strip()
                    alignment = run.find(f"{W}rPr/{W}vertAlign")
                    if text == "[2023.01]":
                        self.assertIsNotNone(alignment)
                        self.assertEqual(alignment.get(W + "val"), "superscript")
                    elif text:
                        self.assertIsNone(alignment)
                self.assertRegex(visible_text(ipc), r"\[2023\.01\]:")

    def test_blank_edition_has_no_brackets(self):
        for kind in ("invention", "utility_solution"):
            rows = self.exported_rows(kind, "")
            text = "\n".join(visible_text(p) for p in rows)
            self.assertRegex(text, r"(?m)IPC(?: application)?:")
            self.assertNotIn("[]", text)
