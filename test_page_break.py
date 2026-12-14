"""Manual page breaks in saved projects, sheet layout and PDF output."""
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import drawing
from cable_project import new_section, parse_project


class PageBreakTests(unittest.TestCase):
    def test_break_survives_project_validation(self):
        section = new_section("page_break")
        self.assertEqual(section, {"type": "page_break"})
        sections = [new_section("title"), section, new_section("notes")]
        project = parse_project({"version": 3, "sections": sections})
        self.assertEqual(project["sections"], sections)

    def test_only_breaks_between_content_start_another_sheet(self):
        for kinds, expected in [
            (["title", "title"], [[0, 1]]),
            (["title", "page_break", "title"], [[0], [2]]),
            (["page_break", "title", "page_break"], [[1]]),
            (["title", "page_break", "page_break", "title"], [[0], [3]]),
        ]:
            with self.subTest(kinds=kinds):
                project = {"sections": [new_section(kind) for kind in kinds]}
                pages, _ = drawing._page_layout(project, 960, 1358)
                self.assertEqual([[b.index for b in page if b.kind == "title"] for page in pages],
                                 expected)
                for page in pages:
                    first = next(b for b in page if b.kind == "title")
                    self.assertEqual(first.top, drawing.PAGE_TOP)

    def test_pdf_has_two_sheets_after_manual_break(self):
        sections = [new_section(kind) for kind in ("title", "page_break", "title")]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "drawing.pdf"
            drawing.export_pdf(path, {"sections": sections})
            self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", path.read_bytes())), 2)
