"""Separate connector illustrations in the overview and detailed diagram."""
import unittest
from base64 import b64encode
from io import BytesIO

from PIL import Image

import drawing
from cable_project import new_section, parse_project


def picture(color, caption):
    output = BytesIO()
    Image.new("RGB", (10, 30), color).save(output, "PNG")
    return dict(data=b64encode(output.getvalue()).decode(), source="", width=140, caption=caption)


class DetailedImageTests(unittest.TestCase):
    def setUp(self):
        cable, detail, pins = map(new_section, ("cable", "detailed_cable", "pinout"))
        pins["connections"].append(dict(bundle="W1", pin_a="1", pin_b="2",
                                        signal="GND", gauge="", color="Black"))
        self.project = dict(version=3, sections=[cable, detail, pins])
        self.left, self.right = cable["ends"]
        self.left["images"] = [picture("blue", "Housing")]

    def render(self):
        layout = drawing._page_layout(self.project, 960, 1500)
        svg = drawing._SvgDrawing()
        drawing._draw(svg.section, self.project, layout, 960, 1500, 0, 0, 0)
        groups = {group.findtext("text"): group for group in svg.root.findall(".//g")}
        return groups["ASSEMBLY OVERVIEW"], groups["DETAILED CABLE DIAGRAM"]

    def test_one_independent_image_per_view(self):
        self.left["detailed_images"] = [picture("red", "Pin face")]
        self.assertEqual(parse_project(self.project)["sections"], self.project["sections"])
        self.left["detailed_images"].append(picture("green", "Extra"))
        with self.assertRaises(ValueError):
            parse_project(self.project)

    def test_overview_picture_is_not_repeated(self):
        overview, detail = self.render()
        self.assertEqual(len(overview.findall(".//image")), 1)
        self.assertFalse(detail.findall(".//image"))

    def test_detailed_pictures_fit_both_connector_columns(self):
        self.left["detailed_images"] = [picture("red", "Pin face")]
        self.right["detailed_images"] = [picture("green", "Rear view")]
        overview, detail = self.render()
        self.assertEqual([i.get("href").split(",")[1] for i in overview.findall(".//image")],
                         [self.left["images"][0]["data"]])
        labels = {node.text: float(node.get("y")) for node in detail.findall(".//text")}
        self.assertNotIn("Housing", labels)
        self.assertTrue({"A.1", "B.2"}.issubset(labels))
        pictures = detail.findall(".//image")
        self.assertEqual(len(pictures), 2)
        bottom = next(float(line.get("y1")) for line in detail.findall("line")
                      if line.get("x1") == "44" and line.get("x2") == "916")
        for end, left in ((self.left, 44), (self.right, 752)):
            record = end["detailed_images"][0]
            image = next(i for i in pictures if i.get("href").endswith(record["data"]))
            x, y, w, h = (float(image.get(k)) for k in ("x", "y", "width", "height"))
            self.assertGreaterEqual(x, left)
            self.assertLessEqual(x + w, left + 164)
            self.assertGreaterEqual(y, 0)
            self.assertLess(y + h, bottom)
            self.assertLess(labels[record["caption"]], bottom)
