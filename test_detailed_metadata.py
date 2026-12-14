"""Cable specifications in standalone detailed diagrams."""
import unittest

import drawing
from cable_project import new_section


class DetailMetadataTests(unittest.TestCase):
    def test_only_bundle_ids_and_wire_labels_in_both_views(self):
        cable = new_section("cable")
        cable["ends"][0]["notes"] = "Shield at this end only"
        connectors = {end["id"]: end for end in cable["ends"]}
        bundles = {name: dict(cable["bundles"][0], id=name, length="1200",
                              jacket="Extra flexible screened twisted pair")
                   for name in ("W1", "W2")}
        rows = drawing._detailed_rows([
            dict(bundle=name, pin_a=pin, pin_b=pin, signal="", gauge="22 AWG", color="Blue")
            for name, pin in [("W1", "1"), ("W1", "2"), ("W2", "3")]
        ])
        for standalone in (False, True):
            layout = drawing._detailed_layout(rows, bundles, connectors, standalone)
            svg = drawing._SvgDrawing()
            drawing._detailed_cable(svg, layout)
            labels = " ".join(t.text for t in svg.root.findall("text"))
            self.assertNotIn("1200", labels)
            self.assertNotIn("Extra flexible", labels)
            self.assertEqual(labels.count("W1"), 1)
            self.assertEqual(labels.count("W2"), 1)
            self.assertEqual(labels.count("22 AWG · Blue"), 3)
            self.assertEqual("Shield at this end only" in labels, standalone)
