"""Regression checks for the detailed cable diagram."""
import unittest
from datetime import date
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import drawing
from cable_project import new_section, parse_project


class DocumentTests(unittest.TestCase):
    def test_bom_recalculates_and_keeps_manual_indices_across_pages(self):
        bom, cable, pinout = (new_section(kind) for kind in ("bom", "cable", "pinout"))
        cable["ends"][0]["connector"] = "M12"
        bundle = cable["bundles"][0]
        bundle["length"] = "300"
        pinout["connections"] = [
            dict(bundle="W1", pin_a=i, pin_b=i, signal="", gauge="14 AWG", color="")
            for i in ("1", "2")
        ]
        bom["items"] = [dict(description=f"Extra {i}", part_number="", quantity="1",
                             unit="pcs", references="") for i in range(20)]
        project = {"sections": [bom, cable, pinout]}
        for length, total in [("300", "0.6"), ("250", "0.5")]:
            bundle["length"] = length
            layout = drawing._page_layout(project, 960, 440)
            svg = drawing._SvgDrawing()
            boxes = drawing._draw(svg.section, project, layout, 960, 440, 0, 0, 0)
            labels = [node.text for node in svg.root.findall(".//text")]
            self.assertGreater(labels.count("BILL OF MATERIALS"), 1)
            self.assertFalse({"SOURCE", "AUTO", "MANUAL"}.intersection(labels))
            self.assertLess(labels.index(total), labels.index("M12"))
            self.assertLess(labels.index("M12"), labels.index("Extra 0"))
            self.assertEqual([row for section, row, field, *_ in boxes
                              if section == 0 and field == "description"], list(range(20)))

    def test_created_date_format(self):
        self.assertEqual(drawing._display_date("2012-12-12"), "12 Dec 2012")
        self.assertEqual(drawing._display_date("2026-09-03"), "3 Sep 2026")
        self.assertEqual(drawing._display_date("Unknown"), "Unknown")

    def test_creation_date_and_footer(self):
        title = new_section("title")
        self.assertEqual(title["created"], date.today().isoformat())
        title["created"] = "2020-02-29"
        pinout = new_section("pinout")
        pinout["connections"] = [
            dict(bundle="W1", pin_a=pin, pin_b=pin, signal="", gauge="", color="")
            for pin in ("1", "2")
        ]
        data = {"version": 3, "sections": [title, new_section("cable"), pinout]}
        project = parse_project(data)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "drawing.svg"
            drawing.export_svg(path, project)
            labels = [node.text for node in ET.parse(path).findall(".//{*}text")]
        self.assertIn("29 Feb 2020", labels)
        self.assertIn(f"Kabal v{drawing.VERSION}", labels)
        self.assertFalse(any("connections" in label.lower() for label in labels if label))
        del title["created"]
        self.assertEqual(parse_project(data)["sections"][0]["created"], date.today().isoformat())


class DetailedCableTests(unittest.TestCase):
    def render(self, *pins):
        rows = []
        bundles = {}
        for index, (left, right) in enumerate(pins, 1):
            bundle = f"W{index}"
            bundles[bundle] = {"from": "A", "to": "B"}
            signal = "No Connection" if "NC" in (left, right) else ""
            row = dict(bundle=bundle, pin_a=left, pin_b=right, signal=signal, gauge="", color="Red")
            rows.append((row, drawing.WIRE_COLORS["red"]))
        svg = drawing._SvgDrawing()
        drawing._detailed_cable(svg, drawing._detailed_layout(rows, bundles, {}))
        return svg.root

    def test_bundle_ends_before_wires_fan_out(self):
        rows = [(dict(bundle="W1", pin_a=a, pin_b=b, signal="", gauge="", color=""), "black")
                for a, b in [("1", "5"), ("2", "3"), ("NC", "4")]]
        layout = drawing._detailed_layout(rows, {"W1": {"from": "A", "to": "B"}}, {})
        svg = drawing._SvgDrawing()
        drawing._detailed_cable(svg, layout)
        points = svg.root.find("polygon").get("points").split()
        tl, tr, br, bl = [tuple(map(float, point.split(","))) for point in points]
        self.assertEqual((tl[0], tr[0]), (bl[0], br[0]))
        self.assertEqual((tl[1], bl[1]), (tr[1], br[1]))
        self.assertGreaterEqual(tl[0], 355)
        self.assertLessEqual(tr[0], 605)

    def test_numeric_bridges_only(self):
        for label, count in [("1", 1), ("D+", 1), ("A+B", 1), ("1+2", 2), ("1+2+3", 3)]:
            with self.subTest(label=label):
                self.assertEqual(drawing._bridge_count(label), count)

    def test_steep_parallel_bends_keep_wire_spacing(self):
        ports = ({}, {})
        wires = []
        for i in range(2):
            pins = [("A", str(i + 1)), ("B", str(i + 1))]
            y = 300 + i * 25
            ports[0][pins[0]], ports[1][pins[1]] = y - 250, y + 250
            wire = drawing._DetailedWire(pins, [], y, "black", "W1")
            wires.append(wire)
        routes = drawing._detailed_routes(wires, ports)

        def samples(segment):
            if len(segment) == 2:
                segment = (segment[0], segment[0], segment[1], segment[1])
            for step in range(201):
                t = step / 200
                u = 1 - t
                yield tuple(u**3 * a + 3*u*u*t * b + 3*u*t*t * c + t**3 * d
                            for a, b, c, d in zip(*segment))

        for side in (slice(0, 3), slice(2, 5)):
            with self.subTest(side=side):
                first, second = [[point for segment in route[side] for point in samples(segment)]
                                 for route in routes]
                self.assertGreaterEqual(min(dist(a, b) for a in first for b in second), 9.9)

    def test_bends_clear_unused_pins_on_both_sides(self):
        svg = self.render(("1", "5"), ("2", "3"), ("NC", "4"), ("3", "NC"))
        for edge, direction in [(208, 1), (752, -1)]:
            runs = []
            for line in svg.findall("line"):
                x1, y1, x2, y2 = (float(line.get(k)) for k in ("x1", "y1", "x2", "y2"))
                if edge in (x1, x2):
                    self.assertEqual(y1, y2)
                    runs.append(direction * ((x2 if x1 == edge else x1) - edge))
            self.assertEqual(len(runs), 2)
            self.assertGreaterEqual(min(runs), 32)

    def test_bridge_retains_label_and_forks_only_at_selected_end(self):
        for left, right in [("1", "2+3"), ("2+3", "1")]:
            svg = self.render((left, right))
            labels = [text.text for text in svg.findall("text")]
            self.assertIn(f"A.{left}", labels)
            self.assertIn(f"B.{right}", labels)
            for edge, pin in [("208", left), ("752", right)]:
                contacts = {
                    line.get("y" + end)
                    for line in svg.findall("line") for end in ("1", "2")
                    if line.get("x" + end) == edge and line.get("stroke") == drawing.WIRE_COLORS["red"]
                }
                # A curved wire may meet an unbridged terminal directly.
                if pin == "2+3":
                    self.assertEqual(len(contacts), 2)
                else:
                    self.assertLessEqual(len(contacts), 1)

    def test_three_bundles_have_distinct_backgrounds(self):
        svg = self.render(("1", "1"), ("2", "2"), ("3", "3"))
        self.assertEqual(len({shape.get("fill") for shape in svg.findall("polygon")}), 3)

    def test_unused_pin_has_only_a_cross_at_its_connector(self):
        for pins, label, edge in [(("NC", "1"), "B.1", 752), (("2", "NC"), "A.2", 208)]:
            with self.subTest(pins=pins):
                svg = self.render(pins)
                labels = [text.text for text in svg.findall("text")]
                self.assertIn(label, labels)
                self.assertIn("No Connection", labels)
                self.assertNotIn("From: NC", " ".join(labels))
                self.assertNotIn("To: NC", " ".join(labels))
                self.assertFalse(svg.findall("path"))
                self.assertFalse(svg.findall("polygon"))
                lines = svg.findall("line")
                self.assertEqual(len(lines), 2)
                slopes = []
                for line in lines:
                    x1, y1, x2, y2 = (float(line.get(k)) for k in ("x1", "y1", "x2", "y2"))
                    self.assertLess(max(abs(x1 - edge), abs(x2 - edge)), 30)
                    slopes.append((x2 - x1) * (y2 - y1))
                self.assertLess(slopes[0] * slopes[1], 0)

    def test_unused_pin_does_not_add_another_wire_or_bundle(self):
        svg = self.render(("NC", "1"), ("2", "3"))
        labels = [text.text for text in svg.findall("text")]
        for label in ("B.1", "No Connection", "A.2", "B.3", "W2"):
            self.assertIn(label, labels)
        self.assertNotIn("W1", labels)
        self.assertEqual(len(svg.findall("polygon")), 1)
        self.assertEqual(len(svg.findall("path")), 2)

    def test_pinout_diagram_marks_only_the_numbered_end(self):
        svg = drawing._SvgDrawing()
        row = dict(bundle="", pin_a=" nc ", pin_b="B.4", signal="No Connection")
        drawing._pinout_diagram(svg, [row], 0, {}, 0)
        lines = svg.root.findall("line")
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertGreater(float(line.get("x1")), 750)
            self.assertNotEqual(line.get("y1"), line.get("y2"))
