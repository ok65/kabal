"""Automatic BOM quantities for wires and connector terminations."""
import unittest

from bom import automatic_items
from cable_project import new_bundle, new_section


def wire(a="1", b="1", gauge="22 AWG", bundle="W1", color="Blue"):
    return dict(pin_a=a, pin_b=b, gauge=gauge, bundle=bundle, color=color, signal="")


class AutomaticItemsTests(unittest.TestCase):
    def setUp(self):
        self.cable = new_section("cable")
        self.bundles = self.cable["bundles"]
        self.bundles[0].update(length="200", jacket="PVC")
        self.pinout = new_section("pinout")
        self.sections = [self.pinout, self.cable]

    def test_lengths_across_tables_by_gauge_and_type(self):
        self.bundles.append(dict(new_bundle("W2", "A", "B"), length=".5", unit="m", jacket="pvc"))
        self.bundles.append(dict(new_bundle("W3", "A", "B"), length="2", unit="in", jacket="PTFE"))
        self.pinout["connections"] = [
            wire(), wire("2", "2+3", gauge="22awg", color="Black"), wire("NC", "4"),
            wire("5", " nc "), wire("", ""), wire("6", "6", gauge="14 AWG"),
        ]
        self.sections.append(dict(type="pinout", connections=[
            wire("7", "7", gauge="AWG 22", bundle="W2"), wire("8", "8", bundle="W3")]))
        items = automatic_items(self.sections)
        self.assertEqual([i["quantity"] for i in items], ["0.9", "0.2", "0.0508"])
        self.assertEqual(items[0]["references"], "W1, W2")
        self.assertTrue(all(i["unit"] == "m" for i in items))
        self.bundles[0]["length"] = "100"
        self.assertEqual(automatic_items(self.sections)[0]["quantity"], "0.7")

    def test_metric_spellings_are_grouped(self):
        self.pinout["connections"] = [wire(gauge="0.50 mm²"), wire("2", "2", gauge="0,5mm2")]
        items = automatic_items(self.sections)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["quantity"], "0.4")

    def test_blank_and_default_hookup_wire_share_a_metre_total(self):
        self.bundles[0].update(length="300", jacket="")
        self.bundles.append(dict(new_bundle("W2", "A", "B"), length="30", unit="cm"))
        self.pinout["connections"] = [wire(), wire(bundle="W2")]
        item, = automatic_items(self.sections)
        self.assertIn("Standard Hook-up Wire", item["description"])
        self.assertEqual((item["quantity"], item["unit"]), ("0.6", "m"))

    def test_connector_grouping_and_ferrules(self):
        a, b = self.cable["ends"]
        a["connector"], b["connector"] = "M12 male", "m12   MALE"
        self.pinout["connections"] = [wire(), wire("A.1", "B.2"), wire("3", "NC")]
        item = automatic_items(self.sections)[1]
        self.assertEqual((item["quantity"], item["references"]), ("2", "A, B"))
        a["connector"], b["connector"] = "Ferrules", "Ferrule"
        self.assertEqual(len(automatic_items(self.sections)), 1)
        a["connector"], b["connector"] = "14 AWG Ferrules", "M12 male"
        self.assertEqual(automatic_items(self.sections)[1:], [item | dict(quantity="1", references="B")])
        a["connector"], b["connector"] = "Flying leads", "No connector"
        self.assertEqual(len(automatic_items(self.sections)), 1)

    def test_unspecified_lengths_and_unassigned_wires(self):
        self.bundles.append(dict(new_bundle("W2", "A", "B"), length="invalid", jacket="PVC"))
        self.pinout["connections"] = [wire(), wire("2", "2", bundle="W2"), wire(bundle="")]
        first, second = automatic_items(self.sections)
        self.assertEqual(first["quantity"], "0.2 + TBD")
        self.assertEqual((second["quantity"], second["references"]), ("TBD", "Unassigned"))

    def test_bundle_without_pinout_and_nc_only_bundle(self):
        self.assertEqual(automatic_items(self.sections)[0]["quantity"], "0.2")
        self.pinout["connections"] = [wire("NC", "1")]
        self.assertEqual(automatic_items(self.sections), [])
        self.assertEqual(automatic_items([new_section("cable")]), [])
