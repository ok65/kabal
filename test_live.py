"""Exercise the CLI's document commands against a hidden Kabal editor."""

import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from app import CableEditor


class LiveCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tk.Tk()
        root.withdraw()
        cls.addClassCleanup(root.destroy)
        home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(home.cleanup)
        with patch.object(Path, "home", return_value=Path(home.name)):
            cls.editor = CableEditor(root)
        root.update_idletasks()

    def setUp(self):
        self.editor.load(self.editor.blank_project())
        self.addCleanup(self.editor.end_edit, False)

    def get(self):
        return self.editor.live_command({"command": "get"})

    def test_bundle_table_moves_edits_and_reopens_independently(self):
        from cable_project import parse_project
        editor = self.editor
        field = "bundle:W1:length"
        self.assertEqual(editor.sections[2]["type"], "wire_bundles")
        self.assertFalse(editor.cell_fragments(1, None, field))
        editor.move_section(2, -1)
        editor.toggle_view(2)
        editor.start_cell(1, None, field)
        editor.cell[4].set("325")
        editor.commit_cell()
        self.assertEqual(editor.sections[2]["bundles"][0]["length"], "325")
        editor.toggle_view(2)
        with patch("app.centered_native", return_value=True):
            editor.remove_section(1)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.json"
            editor.write_project(path)
            editor.load(parse_project(json.loads(path.read_text(encoding="utf-8"))), path)
            self.assertFalse(editor.cell_fragments(1, None, field))
            editor.add_section("wire_bundles", after=0)
            self.assertTrue(editor.cell_fragments(1, None, field))
            self.assertEqual(editor.editable_record(1, None, field)[0]["length"], "325")
            legacy = self.get()["project"]
            legacy["sections"].pop(1)
            editor.load(parse_project(legacy), path)
            self.assertTrue(editor.cell_fragments(2, None, field))
            self.assertFalse(self.get()["dirty"])

    def test_detailed_only_round_trip_and_restored_views(self):
        from bom import automatic_items
        from cable_definition import _DefinitionDialog
        from cable_project import new_section, parse_project
        from drawing import _page_layout

        editor = self.editor
        project = editor.blank_project()
        project["sections"] = [new_section("detailed_cable")]
        editor.load(project)

        def define(parent, cable, pinout, others, **options):
            dialog = _DefinitionDialog(parent, cable, pinout, others)
            dialog.tabs["connectors"].variables["connector"].set("M12")
            dialog.tabs["bundles"].variables["length"].set("300")
            wires = dialog.tabs["connections"]
            wires.add()
            for key, value in (("pin_a", "1"), ("pin_b", "2"), ("gauge", "14 AWG")):
                wires.variables[key].set(value)
            dialog.accept()
            return dialog.result

        def visible():
            pages, _ = _page_layout(editor.project, 960, 1358)
            return [block.kind for page in pages for block in page]

        with patch("cable_definition.edit_definition", return_value=None):
            editor.edit_definition(0)
        self.assertFalse(self.get()["dirty"])
        with patch("cable_definition.edit_definition", side_effect=define):
            editor.edit_definition(0)
        editor.load(parse_project(self.get()["project"]))
        self.assertEqual(visible(), ["detailed_cable"])
        self.assertTrue(editor.cell_fragments(0, None, "detail_image:A"))
        parts = automatic_items(editor.sections)
        self.assertEqual(parts[0]["quantity"], "0.3")
        self.assertEqual(parts[1]["description"], "M12")
        with patch("cable_definition.edit_definition", return_value=None) as edit:
            editor.add_connection()
            self.assertTrue(edit.call_args.kwargs["add"])
        editor.add_section("cable")
        editor.add_section("pinout")
        self.assertEqual(visible(), ["detailed_cable", "cable", "pinout"])
        self.assertEqual(editor.sections[2]["connections"][0]["bundle"], "W1")
        with patch("app.centered_native", return_value=True):
            editor.remove_section(1)
            editor.remove_section(2)
            self.assertEqual(visible(), ["detailed_cable"])
            self.assertEqual(automatic_items(editor.sections), parts)
            editor.toggle_view(1)
            editor.remove_section(0)
        self.assertEqual(visible(), ["cable"])
        self.assertEqual(automatic_items(editor.sections), parts)

    def test_preview_page_break_can_move_and_be_removed(self):
        index = self.editor.add_section("page_break", after=0)
        marker = self.editor.cell_bounds(index, None, None)
        self.assertLess(self.editor.cell_bounds(0, None, None)[3], marker[1])
        self.assertLess(marker[3], self.editor.cell_bounds(2, None, None)[1])
        self.editor.move_section(index, 1)
        self.assertEqual(self.editor.sections[index + 1]["type"], "page_break")
        self.assertLess(self.editor.cell_bounds(index, None, None)[3], marker[1])
        with patch("app.centered_native", return_value=True):
            self.editor.remove_section(index + 1)
        self.assertFalse(self.get()["dirty"])

    def test_creation_date_is_read_only(self):
        self.assertFalse(self.editor.cell_fragments(0, None, "section:created"))
        before = self.get()
        with self.assertRaisesRegex(ValueError, "read-only"):
            self.editor.live_command({"command": "set", "revision": before["revision"],
                                      "path": "/sections/0/created", "value": "2000-01-01"})
        self.assertEqual(self.get(), before)

    def test_connector_and_notes_images_in_preview_and_export(self):
        from PIL import Image
        from cable_project import new_section, parse_project
        from drawing import export_pdf
        from image_assets import import_image

        notes = self.editor.add_section("notes")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "picture.png"
            Image.new("RGBA", (80, 40), (50, 20, 30, 200)).save(path)
            image = dict(import_image(path, 160), caption="Mating face")
        with patch("image_dialog.edit_images", return_value=[image]):
            self.editor.manage_images(1, connector="A")
            self.editor.manage_images(notes)
        snapshot = self.get()
        self.assertTrue(snapshot["dirty"])
        self.editor.load(parse_project(snapshot["project"]))
        self.editor.sections[3]["connections"].append(dict(bundle="W1", pin_a="1", pin_b="1",
                                                           signal="", gauge="", color=""))
        detail = self.editor.add_section("detailed_cable")
        self.assertTrue(self.editor.cell_fragments(detail, None, "detail_image:A"))
        face = dict(image, caption="Contact view")
        with patch("image_dialog.edit_images", return_value=[face]), patch.object(
                self.editor, "hit", return_value=(detail, None, "detail_image:A")):
            self.editor.double_click(None)
        end = self.editor.sections[1]["ends"][0]
        self.assertEqual(end["images"], [image])
        self.assertEqual(end["detailed_images"], [face])
        self.editor.load(parse_project(self.get()["project"]))
        for section, field in [(1, "end_image:A"), (notes, "notes_image:0")]:
            self.assertTrue(self.editor.cell_fragments(section, None, field))
            self.assertFalse(self.editor.is_inline_field(field))
        with tempfile.TemporaryDirectory() as folder:
            pdf = Path(folder) / "drawing.pdf"
            export_pdf(pdf, self.editor.project)
            self.assertIn(b"/Subtype /Image", pdf.read_bytes())
        with patch("image_dialog.edit_images", return_value=None):
            self.editor.manage_images(notes)
        self.assertFalse(self.get()["dirty"])
        with patch("image_dialog.edit_images", return_value=[]):
            self.editor.manage_images(1, connector="A")
        self.assertNotIn("images", self.editor.sections[1]["ends"][0])
        self.assertFalse(self.editor.cell_fragments(1, None, "end_image:A"))

    def set_title(self, revision, value):
        self.editor.live_command({"command": "set", "revision": revision,
                                  "path": "/sections/0/title", "value": value})

    def test_edit_redraws_and_rejects_stale_request(self):
        before = self.get()
        self.assertFalse(before["dirty"])
        self.assertEqual(before["project"]["version"], 3)
        with patch.object(self.editor, "redraw", wraps=self.editor.redraw) as redraw:
            self.set_title(before["revision"], "Moteur été")
            redraw.assert_called()
        after = self.get()
        self.assertTrue(after["dirty"])
        self.assertNotEqual(before["revision"], after["revision"])
        with self.assertRaises(ValueError):
            self.set_title(before["revision"], "Stale edit")
        self.assertEqual(self.editor.sections[0]["title"], "Moteur été")

    def test_gui_edit_invalidates_revision(self):
        before = self.get()
        self.editor.start_cell(0, None, "section:title")
        self.editor.cell[-1].set("Manual edit")
        with self.assertRaises(ValueError):
            self.set_title(before["revision"], "CLI edit")
        self.editor.commit_cell()
        with self.assertRaises(ValueError):
            self.set_title(before["revision"], "Stale edit")
        self.assertEqual(self.editor.sections[0]["title"], "Manual edit")

    def test_identical_new_document_invalidates_revision(self):
        before = self.get()
        self.editor.new_project()
        with self.assertRaises(ValueError):
            self.set_title(before["revision"], "Wrong document")

    def test_external_change_blocks_save(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "drawing.json"
            path.write_text(self.editor.serialized(), encoding="utf-8")
            self.editor.load(self.editor.blank_project(), path)
            path.write_text("external edit", encoding="utf-8")
            os.utime(path, (1000000000, 1000000000))
            with self.assertRaises(ValueError):
                self.editor.live_command({"command": "save", "revision": self.get()["revision"]})
            self.assertEqual(path.read_text(encoding="utf-8"), "external edit")

    def test_apply_validates_whole_project_before_editing(self):
        before = self.get()
        project = before["project"]
        project["page"]["orientation"] = "landscape"
        project["sections"][1]["bundles"][0]["to"] = "UNKNOWN"
        request = {"command": "apply", "revision": before["revision"], "project": project}
        with self.assertRaises(ValueError):
            self.editor.live_command(request)
        self.assertEqual(self.editor.page_choice.get(), "A4 Portrait")
        self.assertFalse(self.get()["dirty"])
        project["sections"][1]["bundles"][0]["to"] = "B"
        self.editor.live_command(request)
        self.assertEqual(self.editor.page_choice.get(), "A4 Landscape")
        self.assertTrue(self.get()["dirty"])

    def test_save_requires_existing_document_and_current_revision(self):
        with patch("app.centered_native", side_effect=AssertionError("Unexpected dialog")):
            with self.assertRaises(ValueError):
                self.editor.live_command({"command": "save", "revision": self.get()["revision"]})
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "drawing.json"
                original = self.editor.serialized()
                path.write_text(original, encoding="utf-8")
                self.editor.load(self.editor.blank_project(), path)
                previous = self.get()["revision"]
                self.set_title(previous, "Saved from CLI")
                with self.assertRaises(ValueError):
                    self.editor.live_command({"command": "save", "revision": previous})
                self.assertEqual(path.read_text(encoding="utf-8"), original)
                self.editor.live_command({"command": "save", "revision": self.get()["revision"]})
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), self.get()["project"])
                self.assertFalse(self.get()["dirty"])


if __name__ == "__main__":
    unittest.main()
