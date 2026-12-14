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
