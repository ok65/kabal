"""Check the page dictionaries written by Kabal's PDF exporter."""
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import drawing
from cable_project import new_section


class PdfExportTests(unittest.TestCase):
    def test_sheet_size_and_pagination(self):
        notes = new_section("notes")
        notes["notes"] = "\n".join(f"Note {i}" for i in range(50))
        # These notes fit one portrait sheet but require two landscape sheets.
        for orientation, count, width, height in (("portrait", 1, 210, 297), ("landscape", 2, 297, 210)):
            with self.subTest(orientation=orientation), TemporaryDirectory() as folder:
                path = Path(folder) / "drawing.pdf"
                page = {"size": "A4", "orientation": orientation}
                drawing.export_pdf(path, {"page": page, "sections": [notes]})
                pdf = path.read_bytes()
                self.assertTrue(pdf.startswith(b"%PDF-"))
                self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
                self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", pdf)), count)
                boxes = re.findall(rb"/MediaBox\s*\[([^\]]+)\]", pdf)
                self.assertEqual(len(boxes), count)
                for box in boxes:
                    x1, y1, x2, y2 = map(float, box.split())
                    self.assertAlmostEqual((x2 - x1) * 25.4 / 72, width, places=2)
                    self.assertAlmostEqual((y2 - y1) * 25.4 / 72, height, places=2)
