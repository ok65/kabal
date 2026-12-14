"""Manual bill of materials editing in a hidden Kabal editor."""

import json
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from app import CableEditor
from cable_project import BOM_FIELDS, parse_project


class BomEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tk.Tk()
        root.withdraw()
        cls.addClassCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as home, patch.object(Path, "home", return_value=Path(home)):
            cls.editor = CableEditor(root)
        root.update_idletasks()

    def setUp(self):
        self.editor.load(self.editor.blank_project())
        self.addCleanup(self.editor.end_edit, False)
        self.index = self.editor.add_section("bom")
        self.items = self.editor.sections[self.index]["items"]

    def test_tab_edit_persistence_and_independent_pinout(self):
        self.editor.sections[1]["ends"][0]["connector"] = "M12"
        self.editor.add_bom_item(self.index)
        values = dict(description="Cable ties", part_number="CT1", quantity="3", unit="packs", references="W1")
        for field in BOM_FIELDS:
            self.assertEqual(self.editor.cell[:3], (self.index, 0, field))
            self.assertIsInstance(self.editor.cell[3], ttk.Entry)
            self.editor.cell[4].set(values[field])
            self.editor.advance_cell()
        self.assertIsNone(self.editor.cell)
        self.assertEqual(self.items, [values])
        self.editor.add_connection()
        self.assertEqual(self.editor.sections[self.editor.cell[0]]["type"], "pinout")
        self.assertEqual(self.editor.cell[1:3], (0, "pin_a"))
        self.editor.commit_cell()
        project = parse_project(json.loads(self.editor.serialized()))
        self.assertEqual(project["sections"][self.index]["items"], [values])

    def test_add_insert_navigate_remove(self):
        with patch.object(self.editor, "hit", return_value=(self.index, None, None)):
            self.editor.double_click(None)
        self.editor.cell[4].set("First")
        self.editor.add_bom_item(self.index)
        self.editor.cell[4].set("Last")
        self.editor.add_bom_item(self.index, after=0)
        self.editor.cell[4].set("Middle")
        self.editor.advance_cell(vertical=True)
        self.assertEqual(self.editor.cell[:3], (self.index, 2, "description"))
        self.assertEqual([r["description"] for r in self.items], ["First", "Middle", "Last"])
        self.editor.advance_cell(backward=True)
        self.assertEqual(self.editor.cell[:3], (self.index, 1, BOM_FIELDS[-1]))
        self.editor.remove_bom_item(self.index, 1)
        self.assertEqual([r["description"] for r in self.items], ["First", "Last"])
