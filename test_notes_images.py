"""Image placement and pagination in assembly notes."""

import unittest
from base64 import b64encode
from io import BytesIO

from PIL import Image

import drawing
from cable_project import new_section


def picture(width, caption="", size=(20, 10)):
    output = BytesIO()
    Image.new("RGB", size).save(output, "PNG")
    return dict(data=b64encode(output.getvalue()).decode(), width=width, caption=caption, source="")


class NotesImageTests(unittest.TestCase):
    def render(self, notes, images, width=960, height=1200):
        section = new_section("notes")
        section.update(notes=notes, images=images)
        project = {"sections": [section]}
        layout = drawing._page_layout(project, width, height)
        svg = drawing._SvgDrawing()
        boxes = drawing._draw(svg.section, project, layout, width, height, 0, 0, 0)
        return svg.root, {b[2]: b[3:] for b in boxes}, len(layout[0])

    def test_wrap_and_caption_bounds(self):
        svg, boxes, pages = self.render("Assembly instruction",
                                        [picture(400, "Front"), picture(400), picture(400, "Rear")])
        self.assertEqual(pages, 1)
        first, second, third = [boxes[f"notes_image:{i}"] for i in range(3)]
        self.assertGreater(first[1], boxes["section:notes"][3])
        self.assertEqual(first[1], second[1])
        self.assertLess(first[2], second[0])
        self.assertGreater(first[3], second[3])
        self.assertLess(first[3], third[1])
        self.assertEqual(len(svg.findall(".//image")), 3)
        self.assertIn("Front", [t.text for t in svg.findall(".//text")])

    def test_tall_pictures_keep_captions_on_their_page(self):
        images = [picture(832, label, (10, 200)) for label in ("Left", "Right")]
        svg, boxes, pages = self.render("", images, height=600)
        self.assertEqual(pages, 2)
        self.assertIn("section:notes", boxes)
        for index, page in enumerate(svg.findall("g")):
            image_box = boxes[f"notes_image:{index}"]
            self.assertGreater(image_box[1], index * 600 + drawing.PAGE_TOP)
            self.assertLess(image_box[3], (index + 1) * 600 - drawing.PAGE_FOOTER)
            self.assertIn(images[index]["caption"], [node.text for node in page.findall(".//text")])

    def test_landscape_preserves_picture_aspect(self):
        svg, _, _ = self.render("", [picture(240)], width=1440)
        image = svg.find(".//image")
        self.assertAlmostEqual(float(image.get("width")) / float(image.get("height")), 2)
