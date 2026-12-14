"""Edit the cable and its wire list independently of the sheets displaying them."""

from copy import deepcopy
from itertools import count
import tkinter as tk
from tkinter import messagebox, ttk

from cable_project import (
    BUNDLE_FIELDS, CONNECTION_FIELDS, FIELD_SUGGESTIONS, UNITS,
    new_bundle, new_end, new_node, next_end_id, next_node_id, resolve_pin,
)
from dialog_position import centered_native
from image_dialog import edit_images


_TABS = {
    "connectors": ("Connector", ("id", "connector", "notes")),
    "nodes": ("Node", ("id",)),
    "bundles": ("Bundle", BUNDLE_FIELDS),
    "connections": ("Connection", CONNECTION_FIELDS),
}
_LABELS = {
    "id": "ID", "connector": "Connector type", "jacket": "Jacket / cable type",
    "pin_a": "From pin", "pin_b": "To pin", "gauge": "Wire size", "color": "Wire colour",
}


def edit_definition(parent, cable, pinout, other_bundle_ids, focus="connections", connector=None, add=False):
    """Return edited copies on Apply. No live changes are made while the dialog is open."""
    owner = parent.winfo_toplevel()
    dialog = _DefinitionDialog(owner, cable, pinout, other_bundle_ids)
    tab = dialog.tabs[focus]
    dialog.book.select(tab)
    if connector is not None:
        for i, row in enumerate(tab.rows):
            if row.get("id") == connector:
                tab.select(i)
                break
    if add:
        tab.add()
    dialog.update_idletasks()
    x = owner.winfo_rootx() + (owner.winfo_width() - dialog.winfo_reqwidth()) // 2
    y = owner.winfo_rooty() + (owner.winfo_height() - dialog.winfo_reqheight()) // 2
    dialog.geometry(f"+{x}+{y}")
    dialog.deiconify()
    if not dialog.winfo_viewable():
        dialog.wait_visibility()
    dialog.grab_set()
    tab.focus_editor()
    dialog.wait_window()
    return dialog.result


class _DefinitionDialog(tk.Toplevel):
    def __init__(self, owner, cable, pinout, other_bundle_ids):
        super().__init__(owner, padx=14, pady=12)
        self.withdraw()
        self.title("Cable definition")
        self.transient(owner)
        self.result = None
        self.cable = deepcopy(cable)
        self.pinout = deepcopy(pinout)
        self.other_ids = tuple(other_bundle_ids)
        self.reserved = set(self.other_ids).union(b["id"] for b in self.cable["bundles"])
        self.bind("<Escape>", lambda event: self.destroy())
        self.book = ttk.Notebook(self)
        self.book.pack(fill="both", expand=True)
        self.tabs = {}
        for name, (label, fields) in _TABS.items():
            if name == "connections":
                rows = self.pinout["connections"]
            else:
                rows = self.cable["ends" if name == "connectors" else name]
            tab = _Table(self, name, label, fields, rows)
            self.book.add(tab, text=label + "s", padding=10)
            self.tabs[name] = tab
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(12, 0))
        self.status = ttk.Label(actions, wraplength=460, foreground="#ffbbbb")
        self.status.pack(side="left")
        ttk.Button(actions, text="Apply", command=self.accept).pack(side="right")
        ttk.Button(actions, text="Cancel", command=self.destroy).pack(side="right", padx=6)
        self.refresh_choices()

    def refresh_choices(self):
        self.points = [item["id"] for group in ("ends", "nodes") for item in self.cable[group]]
        self.bundle_ids = [b["id"] for b in self.cable["bundles"]] + list(self.other_ids)
        for field in ("from", "to"):
            self.tabs["bundles"].editors[field].configure(values=self.points)
        self.tabs["connections"].editors["bundle"].configure(values=["Unassigned", *self.bundle_ids])

    def accept(self):
        for i, bundle in enumerate(self.cable["bundles"]):
            if bundle["from"] == bundle["to"]:
                tab = self.tabs["bundles"]
                self.book.select(tab)
                tab.select(i)
                self.status.configure(text=f"Choose different ends for {bundle['id']}.")
                return
        self.result = self.cable, self.pinout
        self.destroy()


class _Table(ttk.Frame):
    def __init__(self, dialog, kind, label, fields, rows):
        super().__init__(dialog.book)
        self.dialog, self.kind, self.fields, self.rows = dialog, kind, fields, rows
        self.index = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        style = ttk.Style(self)
        style.configure("Definition.Treeview", background="#292929", fieldbackground="#292929",
                        foreground="white", rowheight=26)
        style.map("Definition.Treeview", background=[("selected", "#587995")])
        self.tree = ttk.Treeview(self, columns=fields, show="headings", height=8,
                                 selectmode="browse", style="Definition.Treeview")
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Double-1>", self.focus_column)
        actions = ttk.Frame(self)
        actions.grid(row=1, column=0, columnspan=2, sticky="ew", pady=8)
        ttk.Button(actions, text=f"Add {label.lower()}", command=self.add).pack(side="left")
        self.remove_btn = ttk.Button(actions, text="Remove", command=self.remove)
        self.remove_btn.pack(side="left", padx=6)
        if kind == "connectors":
            self.image_btn = ttk.Button(actions, text="Detail image…", command=self.picture)
            self.image_btn.pack(side="right")
        if kind == "connections":
            ttk.Label(actions, text="Pin examples   1   A.2   1+2   NC").pack(side="right")
        form = ttk.Frame(self)
        form.grid(row=2, column=0, columnspan=2, sticky="ew")
        form.columnconfigure((1, 3), weight=1)
        self.variables, self.editors = {}, {}
        for field in fields:
            title = _LABELS.get(field, field.capitalize())
            self.tree.heading(field, text=title, anchor="w")
            width = {"id": 55, "connector": 235, "notes": 355, "jacket": 205, "signal": 152}
            self.tree.column(field, width=width.get(field, 105), anchor="w")
            if field == "id":
                continue
            row, column = divmod(len(self.editors), 2)
            ttk.Label(form, text=title).grid(row=row, column=2*column, sticky="w", padx=(0, 10))
            value = tk.StringVar(self)
            self.variables[field] = value
            if field in ("bundle", "from", "to", "unit") or field in FIELD_SUGGESTIONS:
                choices = UNITS if field == "unit" else FIELD_SUGGESTIONS.get(field, ())
                editor = ttk.Combobox(form, textvariable=value, values=choices, width=21,
                                      style="TCombobox" if field in FIELD_SUGGESTIONS else "Dark.TCombobox")
            else:
                editor = ttk.Entry(form, textvariable=value, width=21)
            editor.grid(row=row, column=2*column+1, sticky="ew", pady=4, padx=(0, 12))
            self.editors[field] = editor
            value.trace_add("write", lambda *_, key=field: self.change(key))
        self.reload(0)

    def reload(self, index):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=[row[key] for key in self.fields])
        self.select(min(index, len(self.rows)-1))

    def select(self, index):
        self.index = None  # Loading a selection must not trigger edits.
        row = self.rows[index] if index >= 0 else None
        for field, editor in self.editors.items():
            state = "readonly" if field in ("from", "to", "unit", "bundle") else "normal"
            editor.configure(state=state if row else "disabled")
            value = row[field] if row else ""
            self.variables[field].set("Unassigned" if row and field == "bundle" and not value else value)
        self.remove_btn.configure(state="normal" if row else "disabled")
        if self.kind == "connectors":
            self.image_btn.configure(state="normal" if row else "disabled")
        if row:
            self.index = index
            self.tree.selection_set(str(index))
            self.tree.see(str(index))

    def on_select(self, event):
        selection = self.tree.selection()
        if selection and self.index != int(selection[0]):
            self.select(int(selection[0]))

    def focus_column(self, event):
        column = self.tree.identify_column(event.x)
        if column and self.tree.identify_row(event.y):
            self.focus_editor(self.fields[int(column[1:])-1])

    def focus_editor(self, field=None):
        if self.index is None or not self.editors:
            self.tree.focus_set()
            return
        field = field if field in self.editors else ("pin_a" if self.kind == "connections" else next(iter(self.editors)))
        self.editors[field].focus_set()
        self.editors[field].selection_range(0, "end")

    def change(self, key):
        if self.index is not None:
            value = self.variables[key].get().strip()
            if key == "bundle" and value == "Unassigned":
                value = ""
            self.rows[self.index][key] = value
            self.tree.set(str(self.index), key, value)
            self.dialog.status.configure(text="")

    def add(self):
        dlg = self.dialog
        dlg.status.configure(text="")
        if self.kind == "connectors":
            item = new_end(next_end_id(self.rows))
        elif self.kind == "nodes":
            item = new_node(next_node_id(self.rows))
        elif self.kind == "bundles":
            if len(dlg.points) < 2:
                dlg.status.configure(text="Add at least two connectors or nodes first.")
                return
            name = next(f"W{i}" for i in count(1) if f"W{i}" not in dlg.reserved)
            dlg.reserved.add(name)
            item = new_bundle(name, *dlg.points[:2])
        else:
            item = dict.fromkeys(CONNECTION_FIELDS, "")
            if self.index is not None:
                item["bundle"] = self.rows[self.index]["bundle"]
            elif dlg.bundle_ids:
                item["bundle"] = dlg.bundle_ids[0]
        self.rows.append(item)
        self.reload(len(self.rows)-1)
        dlg.refresh_choices()
        self.focus_editor()

    def picture(self):
        row = self.rows[self.index]
        images = edit_images(self.dialog, row.get("detailed_images", []), connector=True)
        self.dialog.grab_set()
        if images:
            row["detailed_images"] = images
        elif images == []:
            row.pop("detailed_images", None)

    def remove(self):
        dlg = self.dialog
        row = self.rows[self.index]
        dlg.status.configure(text="")
        if self.kind in ("connectors", "nodes"):
            point = row["id"]
            if any(point in (b["from"], b["to"]) for b in dlg.cable["bundles"]):
                dlg.status.configure(text=f"Reroute or remove the bundles attached to {point} first.")
                return
            for wire in dlg.pinout["connections"]:
                if any((resolve_pin(wire[key]) or (None,))[0] == point for key in ("pin_a", "pin_b")):
                    dlg.status.configure(text=f"Change the pins referencing {point} first.")
                    return
        elif self.kind == "bundles":
            affected = [w for w in dlg.pinout["connections"] if w["bundle"] == row["id"]]
            if affected:
                if not centered_native(dlg, messagebox.askyesno, "Remove wire bundle",
                                       "Keep the connections but unassign them from this bundle?"):
                    return
                for wire in affected:
                    wire["bundle"] = ""
                dlg.tabs["connections"].reload(dlg.tabs["connections"].index)
        del self.rows[self.index]
        self.reload(self.index)
        dlg.refresh_choices()
