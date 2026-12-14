"""Interactive desktop editor for point-to-point cable drawings."""

import hashlib
import json
import os
import secrets
import queue
import threading
import tkinter as tk
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import updater
from live_bridge import LiveBridge
from cable_project import (
    BOM_FIELDS, CONNECTION_FIELDS, DEFAULT_PAGE, ORIENTATIONS, SECTION_FIELDS, SECTION_NAMES, UNITS,
    FIELD_SUGGESTIONS, bundle_lookup, detailed_connectors, new_bundle, new_end, new_node, new_section,
    next_bundle_id, next_end_id, next_node_id, parse_project, source_index,
)
from dialog_position import centered_native
from drawing import (
    END_HEADER, END_MARGIN, NODE_DIAMETER, TITLE_SIZE, WIDTH,
    export_pdf, preview_font, render_preview, title_edit_height,
)


CHARCOAL = "#383838"
DESK = "#292929"
ACCENT = "#587995"


def configure_theme(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=CHARCOAL, foreground="#f2f2f2",
                    bordercolor="#202020", lightcolor="#555555", darkcolor="#303030")
    for widget in ("TButton", "TMenubutton"):
        style.configure(widget, background="#464646", padding=(9, 4), width=-1,
                        arrowcolor="white")
        style.map(widget, background=[("pressed", ACCENT), ("active", "#555555")],
                  bordercolor=[("focus", "#96bad7")])
    style.configure("TScrollbar", background="#505050", troughcolor=DESK, arrowcolor="white")
    style.map("TScrollbar", background=[("active", "#666666")])
    style.configure("Dark.TCombobox", arrowcolor="white", padding=4)
    style.map("Dark.TCombobox", fieldbackground=[("readonly", DESK)],
              foreground=[("readonly", "white")], background=[("active", ACCENT), ("!disabled", "#484848")],
              selectbackground=[("focus", ACCENT), ("!focus", DESK)], selectforeground=[("readonly", "white")])
    for widget in ("TEntry", "TCombobox"):
        style.configure(widget, foreground="#162338", fieldbackground="white", insertcolor="#162338")
    for widget in ("Menu", "TCombobox*Listbox"):
        root.option_add(f"*{widget}.background", CHARCOAL)
        root.option_add(f"*{widget}.foreground", "white")
    root.option_add("*Menu.activeBackground", ACCENT)
    root.option_add("*Menu.activeForeground", "white")
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*Toplevel.background", CHARCOAL)
    icon = Path(__file__).with_name("kabal.ico")
    if root.tk.call("tk", "windowingsystem") == "win32" and icon.exists():
        root.iconbitmap(default=str(icon))


@dataclass
class PointDrag:
    section: int
    point: dict
    pointer: tuple[float, float]
    position: tuple[int, int]
    scale: tuple[float, float]
    width: int
    moved: bool = False


class CableEditor(ttk.Frame):
    def __init__(self, root):
        configure_theme(root)
        super().__init__(root)
        self.root = root
        self.pack(fill="both", expand=True)
        self.path = None
        self.saved = ""
        self.project = {}
        self.hit_boxes = []
        self.hovered_break = None
        self.active_table = None
        self.cell = None
        self.drag = None
        self.message_timer = None

        root.geometry("1080x760")
        root.minsize(670, 490)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-s>", lambda event: self.save())
        root.bind("<Control-o>", lambda event: self.open_project())
        self.page_choice = tk.StringVar()

        toolbar = ttk.Frame(self, padding=(10, 6))
        toolbar.pack(fill="x")
        file_button = ttk.Menubutton(toolbar, text="File")
        files = tk.Menu(file_button, tearoff=False)
        files.add_command(label="New", command=self.new_project)
        files.add_command(label="Open…", command=self.open_project, accelerator="Ctrl+O")
        files.add_separator()
        files.add_command(label="Save", command=self.save, accelerator="Ctrl+S")
        files.add_command(label="Save as…", command=lambda: self.save(save_as=True))
        files.add_separator()
        self.update_check = None
        self.startup_flag = Path.home() / ".kabal-check-updates"
        self.auto_check = tk.BooleanVar(value=self.startup_flag.is_file())
        files.add_command(label=f"Check for updates… (v{updater.VERSION})", command=self.check_updates)
        files.add_checkbutton(label="Check for updates on startup", variable=self.auto_check,
                              command=self.toggle_startup_check)
        file_button.configure(menu=files)
        file_button.pack(side="left")
        ttk.Button(toolbar, text="Save", command=self.save).pack(side="left", padx=6)
        add_button = ttk.Menubutton(toolbar, text="+ Add")
        additions = self.section_menu(add_button)
        additions.insert_separator(0)
        additions.insert_command(0, label="Connection", command=self.add_connection)
        add_button.configure(menu=additions)
        add_button.pack(side="left")
        ttk.Button(toolbar, text="Export PDF", command=self.export).pack(side="right")
        page_selector = ttk.Combobox(
            toolbar, textvariable=self.page_choice, state="readonly", width=14, style="Dark.TCombobox",
            values=[f"{size} {orientation.title()}" for size in ("A3", "A4", "A5")
                    for orientation in ORIENTATIONS],
        )
        page_selector.pack(side="right", padx=8)
        page_selector.bind("<<ComboboxSelected>>", lambda event: self.change_page())
        toolbar.bind("<Configure>", lambda event: root.minsize(max(670, toolbar.winfo_reqwidth() + 28), 490))

        panel = ttk.Frame(self)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(panel, background=DESK, highlightthickness=0)
        vertical = ttk.Scrollbar(panel, orient="vertical", command=self.canvas.yview)
        horizontal = ttk.Scrollbar(panel, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self.canvas.bind("<Configure>", lambda event: self.resize_preview())
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<B1-Motion>", self.move_point)
        self.canvas.bind("<ButtonRelease-1>", self.finish_drag)
        self.canvas.bind("<Motion>", self.update_cursor)
        self.canvas.bind("<Leave>", lambda event: self.highlight_break(None))
        self.canvas.bind("<Double-Button-1>", self.double_click)
        self.canvas.bind("<Button-3>", self.context_menu)
        self.canvas.bind("<MouseWheel>", self.wheel)
        self.canvas.bind("<Button-4>", lambda event: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind("<Button-5>", lambda event: self.canvas.yview_scroll(1, "units"))
        self.message = ttk.Label(toolbar, width=1, anchor="center", foreground="#cbddeb")
        self.message.pack(fill="x", expand=True, padx=6)
        self.load(self.blank_project())
        if self.auto_check.get():
            self.after(800, lambda: self.check_updates(silent=True))

    def toggle_startup_check(self):
        try:
            if self.auto_check.get():
                updater.release_head(updater.ROOT)
                self.startup_flag.touch()
            else:
                self.startup_flag.unlink(missing_ok=True)
        except (OSError, updater.UpdateError) as error:
            self.auto_check.set(self.startup_flag.is_file())
            centered_native(self.root, messagebox.showerror, "Kabal updates", str(error))

    def check_updates(self, silent=False):
        if self.update_check is not None:
            self.notify("Already checking for updates…")
            return
        results = queue.SimpleQueue()
        self.update_check = results
        if not silent:
            self.notify("Checking for updates…")

        def fetch():
            try:
                results.put(updater.check(updater.ROOT))
            except updater.UpdateError as error:
                results.put(error)

        threading.Thread(target=fetch, daemon=True).start()
        self.after(150, self.finish_update_check, silent)

    def finish_update_check(self, silent):
        if self.update_check.empty() or self.grab_current() or self.drag is not None:
            self.after(150, self.finish_update_check, silent)
            return
        result = self.update_check.get()
        self.update_check = None
        self.message.configure(text="")
        if isinstance(result, updater.UpdateError):
            if not silent:
                centered_native(self.root, messagebox.showerror, "Kabal updates", str(result))
            return
        if result is None:
            if not silent:
                centered_native(self.root, messagebox.showinfo, "Kabal updates",
                                f"Kabal v{updater.VERSION} is up to date.")
            return
        prompt = (f"Kabal v{updater.VERSION} → v{result.version}\n\n{result.notes[:600]}"
                  "\n\nInstall this update and restart Kabal?")
        if not centered_native(self.root, messagebox.askyesno, "Update available", prompt):
            return
        if not self.confirm_leave():
            return
        try:
            updater.ready(updater.ROOT, result.previous)
            self.update_process = updater.launch(result)
        except (OSError, updater.UpdateError) as error:
            centered_native(self.root, messagebox.showerror, "Kabal updates", str(error))
            return
        self.root.destroy()

    def notify(self, text):
        if self.message_timer is not None:
            self.after_cancel(self.message_timer)
        self.message.configure(text=text)
        self.message_timer = self.after(3500, lambda: self.message.configure(text=""))

    @staticmethod
    def blank_project():
        return {
            "page": DEFAULT_PAGE.copy(),
            "sections": [new_section(kind) for kind in ("title", "cable", "wire_bundles", "pinout")],
        }

    def change_page(self):
        self.commit_cell()
        self.drag = None
        size, orientation = self.page_choice.get().split()
        self.project["page"] = {"size": size, "orientation": orientation.lower()}
        self.redraw()

    @property
    def sections(self):
        return self.project["sections"]

    def redraw(self):
        self.hit_boxes = render_preview(self.canvas, self.project)
        self.hovered_break = None

    def resize_preview(self):
        if self.drag is not None:
            return
        if self.cell is None:
            self.redraw()
            return
        index, row, field, _, _ = self.cell
        old_y = self.canvas.coords("cell_editor")[1] - 1
        fragments = self.cell_fragments(index, row, field)
        active = min(range(len(fragments)), key=lambda i: abs(fragments[i][1] - old_y))
        self.redraw()
        self.place_editor(self.cell_fragments(index, row, field)[active])

    def canvas_point(self, event):
        x = self.canvas.canvasx(event.x_root - self.canvas.winfo_rootx())
        y = self.canvas.canvasy(event.y_root - self.canvas.winfo_rooty())
        return x, y

    def hit(self, event):
        x, y = self.canvas_point(event)
        for box in reversed(self.hit_boxes):
            if box[3] <= x < box[5] and box[4] <= y < box[6]:
                return box[:3]
        return None, None, None

    def click(self, event):
        index, row, field = self.hit(event)
        if row is not None or self.is_inline_field(field):
            self.start_cell(index, row, field, near=self.canvas_point(event)[1])
        else:
            self.commit_cell()
            if self.is_point_handle(field):
                self.start_drag(index, field, event)
            if index is not None and self.sections[index]["type"] == "pinout":
                self.active_table = index
            self.canvas.focus_set()

    def double_click(self, event):
        index, row, field = self.hit(event)
        if index is not None and row is None:
            if field and field.startswith(("end_image:", "detail_image:", "notes_image:")):
                kind, key = field.split(":")
                self.commit_cell()
                if kind in ("end_image", "detail_image"):
                    self.manage_images(index, connector=key)
                else:
                    self.manage_images(index, selected=int(key))
                return
            kind = self.sections[index]["type"]
            if kind == "detailed_cable" and field != "section_break":
                self.edit_definition(index)
                return
            if kind in SECTION_FIELDS:
                if self.cell is None:
                    field = field if self.is_inline_field(field) else self.first_section_field(kind)
                    self.start_cell(index, None, field, near=self.canvas_point(event)[1])
            elif kind == "pinout" and not self.sections[index]["connections"]:
                self.add_connection(index)
            elif kind == "bom" and field is None and not self.sections[index]["items"]:
                self.add_bom_item(index)

    def cell_fragments(self, index, row, field):
        return [box[3:] for box in self.hit_boxes if box[:3] == (index, row, field)]

    def cell_bounds(self, index, row, field, near=None):
        matches = self.cell_fragments(index, row, field)
        if near is None:
            return matches[0] if matches else None
        return min(matches, key=lambda box: abs((box[1] + box[3]) / 2 - near), default=None)

    @staticmethod
    def is_point_handle(field):
        return field is not None and field.startswith(("end:", "node:")) and field.count(":") == 1

    def update_cursor(self, event):
        index, row, field = self.hit(event)
        bounds = self.cell_bounds(index, None, field) if field == "section_break" and self.drag is None else None
        self.highlight_break(bounds)
        if self.drag or self.is_point_handle(field):
            cursor = "fleur"
        elif field == "section_break" or (field and field.startswith(("end_image:", "detail_image:", "notes_image:"))):
            cursor = "hand2"
        elif row is not None or self.is_inline_field(field):
            cursor = "xterm"
        else:
            cursor = ""
        if self.canvas.cget("cursor") != cursor:
            self.canvas.configure(cursor=cursor)

    def highlight_break(self, bounds):
        if bounds == self.hovered_break:
            return
        self.canvas.delete("break_highlight")
        self.hovered_break = bounds
        if bounds is not None:
            x1, y1, x2, y2 = bounds
            y = (y1 + y2) / 2
            self.canvas.create_line(x1, y, x2, y, fill="#1769aa", width=3, tags="break_highlight")

    def point_layout(self, index, field):
        left, top, right, _ = self.cell_bounds(index, None, "network")
        x, y, x2, y2 = self.cell_bounds(index, None, field)
        handle_height = NODE_DIAMETER if field.startswith("node:") else END_HEADER
        x_scale, y_scale = (right - left) / WIDTH, (y2 - y) / handle_height
        position = round((x - left) / x_scale), round((y - top) / y_scale)
        return position, (x_scale, y_scale), round((x2 - x) / x_scale)

    def keep_point_positions(self, index):
        section = self.sections[index]
        if section.get("hidden"):
            return
        for kind in ("end", "node"):
            for point in section[f"{kind}s"]:
                if point["position"] is None:
                    position, _, _ = self.point_layout(index, f"{kind}:{point['id']}")
                    point["position"] = list(position)

    def start_drag(self, index, field, event):
        kind, identifier = field.split(":")
        point = next(point for point in self.sections[index][f"{kind}s"] if point["id"] == identifier)
        position, scale, width = self.point_layout(index, field)
        self.drag = PointDrag(index, point, self.canvas_point(event), position, scale, width)

    def move_point(self, event):
        drag = self.drag
        if drag is None:
            return
        x, y = self.canvas_point(event)
        dx, dy = x - drag.pointer[0], y - drag.pointer[1]
        if not drag.moved:
            if max(abs(dx), abs(dy)) < 4:
                return
            self.keep_point_positions(drag.section)
            drag.moved = True
        x_scale, y_scale = drag.scale
        new_x = round(drag.position[0] + dx / x_scale)
        new_y = round(drag.position[1] + dy / y_scale)
        position = [max(END_MARGIN, min(WIDTH - END_MARGIN - drag.width, new_x)), max(0, new_y)]
        if drag.point["position"] != position:
            drag.point["position"] = position
            self.redraw()

    def finish_drag(self, event):
        if self.drag is not None:
            self.move_point(event)
            self.drag = None
            self.redraw()
            self.update_cursor(event)

    @staticmethod
    def is_inline_field(field):
        return field is not None and (field.startswith("section:") or field.count(":") == 2)

    @staticmethod
    def first_section_field(kind):
        return f"section:{next(iter(SECTION_FIELDS[kind]))}"

    def editable_record(self, index, row, field):
        section = self.sections[index]
        if row is not None:
            rows = section["items"] if section["type"] == "bom" else section["connections"]
            return rows[row], field
        if field.startswith("section:"):
            return section, field.split(":")[1]
        kind, identifier, key = field.split(":")
        if kind == "bundle":
            return bundle_lookup(self.sections)[identifier], key
        records = section["ends"] if kind == "end" else section["bundles"]
        return next(record for record in records if record["id"] == identifier), key

    def place_editor(self, bounds):
        index, _, field, editor, _ = self.cell
        x1, y1, x2, y2 = bounds
        if field == "section:title":
            title = self.sections[index]["title"]
            editor.configure(font=preview_font((y2 - y1) / title_edit_height(title), TITLE_SIZE, bold=True))
            y2 = max(y2, y1 + editor.winfo_reqheight() + 2)
        elif field == "section:notes":
            y2 = y1 + min(max(110, y2 - y1), self.canvas.winfo_height() - 12)
        width, height = max(1, x2 - x1 - 2), max(1, y2 - y1 - 2)
        if self.canvas.find_withtag("cell_editor"):
            self.canvas.coords("cell_editor", x1 + 1, y1 + 1)
            self.canvas.itemconfigure("cell_editor", width=width, height=height)
        else:
            self.canvas.create_window(x1 + 1, y1 + 1, window=editor, anchor="nw",
                                      width=width, height=height, tags="cell_editor")
        self.reveal(y1, y2)
        self.reveal(x1, x2, horizontal=True)

    def reveal(self, start, end, horizontal=False):
        _, _, width, height = map(float, self.canvas.cget("scrollregion").split())
        if horizontal:
            offset, viewport, extent = self.canvas.canvasx(0), self.canvas.winfo_width(), width
            move = self.canvas.xview_moveto
        else:
            offset, viewport, extent = self.canvas.canvasy(0), self.canvas.winfo_height(), height
            move = self.canvas.yview_moveto
        if start < offset:
            move(start / extent)
        elif end > offset + viewport:
            move(min(start, end - viewport + 10) / extent)

    def start_cell(self, index, row, field, near=None):
        self.commit_cell()
        bounds = self.cell_bounds(index, row, field, near)
        if bounds is None:
            return
        if row is not None and self.sections[index]["type"] == "pinout":
            self.active_table = index
            if field in ("pin_a", "pin_b"):
                self.notify("Pin example A.2 · NC for unconnected")
        record, key = self.editable_record(index, row, field)
        multiline = field == "section:notes"
        if multiline:
            value = None
            editor = tk.Text(self.canvas, wrap="word", undo=True, padx=5, pady=4)
            editor.insert("1.0", record[key])
            editor.mark_set("insert", "end-1c")
            editor.bind("<FocusOut>", lambda event: self.commit_cell())
            editor.bind("<Control-Return>", lambda event: self.end_edit(apply=True))
        elif key == "bundle" or (key == "unit" and row is None) or key in FIELD_SUGGESTIONS:
            value = tk.StringVar(value="Unassigned" if key == "bundle" and not record[key] else record[key])
            if key == "bundle":
                choices = ("Unassigned", *bundle_lookup(self.sections))
            elif key == "unit":
                choices = UNITS
            else:
                choices = FIELD_SUGGESTIONS[key]
            editor = ttk.Combobox(self.canvas, textvariable=value, values=choices,
                                  state="normal" if key in FIELD_SUGGESTIONS else "readonly")
            editor.bind("<<ComboboxSelected>>", lambda event: self.commit_cell())
        else:
            value = tk.StringVar(value=record[key])
            editor = ttk.Entry(self.canvas, textvariable=value)
            editor.bind("<FocusOut>", lambda event: self.commit_cell())
        self.cell = index, row, field, editor, value
        self.place_editor(bounds)
        editor.bind("<Button-3>", self.context_menu)
        editor.bind("<Escape>", lambda event: self.end_edit(apply=False))
        editor.bind("<Tab>", lambda event: self.advance_cell())
        editor.bind("<Shift-Tab>", lambda event: self.advance_cell(backward=True))
        editor.focus_set()
        if not multiline:
            editor.bind("<MouseWheel>", self.wheel)
            editor.bind("<Return>", lambda event: self.advance_cell(vertical=True))
            editor.selection_range(0, "end")

    def end_edit(self, apply):
        if self.cell is not None:
            index, row, field, editor, value = self.cell
            self.cell = None
            if apply:
                record, key = self.editable_record(index, row, field)
                text = (editor.get("1.0", "end-1c") if value is None else value.get()).strip()
                record[key] = "" if key == "bundle" and text == "Unassigned" else text
            self.canvas.delete("cell_editor")
            editor.destroy()
            self.redraw()
        return "break"

    def commit_cell(self):
        self.end_edit(apply=True)

    def advance_cell(self, vertical=False, backward=False):
        index, row, field, _, _ = self.cell
        if row is None:
            fields = list(dict.fromkeys(
                box[2] for box in self.hit_boxes if box[0] == index and self.is_inline_field(box[2])
            ))
            position = fields.index(field) + (-1 if backward else 1)
            if not vertical and 0 <= position < len(fields):
                self.start_cell(index, None, fields[position])
            else:
                self.commit_cell()
            return "break"
        section = self.sections[index]
        if section["type"] == "bom":
            fields, count = BOM_FIELDS, len(section["items"])
        else:
            fields, count = CONNECTION_FIELDS, len(section["connections"])
        if vertical:
            if row + 1 < count:
                self.start_cell(index, row + 1, field)
            else:
                self.commit_cell()
        else:
            position = row * len(fields) + fields.index(field) + (-1 if backward else 1)
            if 0 <= position < count * len(fields):
                next_row, column = divmod(position, len(fields))
                self.start_cell(index, next_row, fields[column])
            else:
                self.commit_cell()
        return "break"

    def wheel(self, event):
        self.canvas.yview_scroll(-(1 if event.delta > 0 else -1) * max(1, abs(event.delta) // 120),
                                 "units")

    def section_menu(self, parent, after=None):
        menu = tk.Menu(parent, tearoff=False)
        for kind, label in SECTION_NAMES.items():
            menu.add_command(label=label, command=lambda kind=kind: self.add_section(kind, after))
        return menu

    def context_menu(self, event):
        index, row, field = self.hit(event)
        self.commit_cell()
        menu = tk.Menu(self.canvas, tearoff=False)
        if field == "section_break":
            self.highlight_break(self.cell_bounds(index, None, field))
            menu.add_cascade(label="Add section", menu=self.section_menu(menu, index))
        elif index is not None:
            kind = self.sections[index]["type"]
            if kind == "page_break":
                menu.add_cascade(label="Add section", menu=self.section_menu(menu, index))
            if kind in ("detailed_cable", "cable"):
                connector = None
                if field and field.startswith(("detail_image:", "end:", "end_image:")):
                    connector = field.split(":")[1]
                menu.add_command(label="Edit cable…", command=lambda: self.edit_definition(
                    index, focus="connectors" if connector else "connections", connector=connector))
                if kind == "detailed_cable":
                    menu.add_command(label="Add connection…", command=lambda: self.edit_definition(index, add=True))
                self.view_menu(menu, index)
            if kind == "detailed_cable" and field and field.startswith("detail_image:"):
                identifier = field.split(":")[1]
                end = detailed_connectors(self.sections, index).get(identifier)
                if end:
                    label = "Manage image…" if end.get("detailed_images") else "Add image…"
                    menu.add_command(label=label, command=lambda: self.manage_images(index, connector=identifier))
            if kind in SECTION_FIELDS:
                y = self.canvas_point(event)[1]
                menu.add_command(label=f"Edit {SECTION_NAMES[kind].lower()}…",
                                 command=lambda: self.start_cell(index, None, self.first_section_field(kind), near=y))
                if kind == "notes":
                    menu.add_command(label="Rename notes title…",
                                     command=lambda: self.start_cell(index, None, "section:notes_title", near=y))
                    selected = int(field.split(":")[1]) if field and field.startswith("notes_image:") else 0
                    label = "Manage images…" if self.sections[index].get("images") else "Add image…"
                    menu.add_command(label=label, command=lambda: self.manage_images(index, selected=selected))
            if kind == "cable":
                self.cable_actions(menu, index, field)
            if kind == "wire_bundles":
                self.bundle_actions(menu, index, field)
            if kind == "bom":
                menu.add_command(label="Add manual item", command=lambda: self.add_bom_item(index))
                if row is not None:
                    menu.add_command(label="Insert item below", command=lambda: self.add_bom_item(index, row))
                    menu.add_command(label="Remove item", command=lambda: self.remove_bom_item(index, row))
            if kind == "pinout":
                self.active_table = index
                menu.add_command(label="Add connection", command=lambda: self.add_connection(index, row))
                quantities = tk.Menu(menu, tearoff=False)
                for count in range(2, 11):
                    quantities.add_command(label=str(count),
                                           command=lambda count=count: self.add_connection(index, row, count=count))
                menu.add_cascade(label="Add connections", menu=quantities)
                if row is not None:
                    menu.add_command(label="Remove connection", command=lambda: self.remove_connection(index, row))
                if self.sections[index]["connections"]:
                    menu.add_command(label="Group connections by wire bundle",
                                     command=lambda: self.group_connections(index))
            menu.add_command(label="Move section up", state="normal" if self.adjacent_section(index, -1) is not None else "disabled",
                             command=lambda: self.move_section(index, -1))
            menu.add_command(label="Move section down",
                             state="normal" if self.adjacent_section(index, 1) is not None else "disabled",
                             command=lambda: self.move_section(index, 1))
            menu.add_command(label="Remove section…", command=lambda: self.remove_section(index))
        else:
            menu.destroy()
            return
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def view_menu(self, menu, index):
        views = tk.Menu(menu, tearoff=False)
        for kind, label in (("cable", "Assembly overview"), ("wire_bundles", "Wire bundles"),
                            ("detailed_cable", "Detailed cable diagram"),
                            ("pinout", "Pinout table")):
            target = source_index(self.sections, index, kind)
            if kind == "detailed_cable" and self.sections[index]["type"] == "cable":
                target = next((i for i, s in enumerate(self.sections) if s["type"] == kind
                               and source_index(self.sections, i, "cable") == index), None)
            if target is None:
                views.add_command(label=f"Show {label.lower()}",
                                  command=lambda k=kind: self.add_section(k, after=index))
            else:
                visible = not self.sections[target].get("hidden")
                views.add_command(label=f"{'Hide' if visible else 'Show'} {label.lower()}",
                                  command=lambda i=target: self.toggle_view(i))
        menu.add_cascade(label="Diagram views", menu=views)

    def toggle_view(self, index):
        self.commit_cell()
        section = self.sections[index]
        if section["type"] == "detailed_cable":
            # Detailed sections are views only. Their records stay with the source.
            del self.sections[index]
        elif not section.pop("hidden", False):
            section["hidden"] = True
        self.active_table = None
        self.redraw()

    def edit_definition(self, index, focus="connections", connector=None, add=False):
        """Edit the same records used by the overview, pinout, diagrams and BOM."""
        from cable_definition import edit_definition
        self.commit_cell()
        cable_index = source_index(self.sections, index, "cable")
        table_index = source_index(self.sections, index, "pinout")
        cable = (self.sections[cable_index] if cable_index is not None else
                 dict(new_section("cable", bundle_id=next_bundle_id(self.sections)), hidden=True))
        table = (self.sections[table_index] if table_index is not None else
                 dict(new_section("pinout"), hidden=True))
        owned = set(bundle_lookup([cable]))
        others = set(bundle_lookup(self.sections)) - owned
        result = edit_definition(self.root, cable, table, others, focus=focus, connector=connector, add=add)
        if result is None:
            return
        edited, pinout = result
        sections = self.sections.copy()
        for position, record in ((cable_index, edited), (table_index, pinout)):
            if position is None:
                sections.append(record)
            else:
                sections[position] = record
        removed = owned - set(bundle_lookup([edited]))
        if removed:
            affected = [i for i, s in enumerate(sections) if s["type"] == "pinout" and s is not pinout
                        and any(row["bundle"] in removed for row in s["connections"])]
            if affected and not centered_native(self.root, messagebox.askyesno, "Remove bundles",
                    "Other pinout tables use these bundles. Unassign their affected connections?"):
                return
            for i in affected:
                sections[i] = dict(sections[i], connections=[
                    dict(row, bundle="") if row["bundle"] in removed else row
                    for row in sections[i]["connections"]])
        try:
            checked = parse_project({"version": 3, "page": self.project["page"], "sections": sections})
        except ValueError as error:
            centered_native(self.root, messagebox.showerror, "Cannot update cable", str(error))
            return
        self.project = checked
        self.active_table = None
        self.redraw()

    def manage_images(self, index, connector=None, selected=0):
        from image_dialog import edit_images
        owner = self.sections[index]
        field = "images"
        if owner["type"] == "detailed_cable":
            field = "detailed_images"
            owner = detailed_connectors(self.sections, index).get(connector)
            if owner is None:
                self.notify(f"Use Edit cable to define connector {connector} first.")
                return
        elif connector is not None:
            owner = next(end for end in owner["ends"] if end["id"] == connector)
        images = edit_images(self.root, owner.get(field, []), connector=connector is not None,
                             selected=selected)
        if images is None or images == owner.get(field, []):
            return
        if images:
            owner[field] = images
        else:
            owner.pop(field, None)
        self.redraw()

    def bundle_actions(self, menu, index, field):
        owner = source_index(self.sections, index, "cable")
        if field and field.startswith("bundle:"):
            name = field.split(":")[1]
            owner = next(i for i, section in enumerate(self.sections)
                         if any(b["id"] == name for b in section.get("bundles", [])))
            menu.add_command(label=f"Change wire bundle {name} routing…",
                             command=lambda: self.edit_bundle(owner, name))
            menu.add_command(label=f"Remove wire bundle {name}",
                             command=lambda: self.remove_cable_component(owner, "bundle", name))
        menu.add_command(label="Edit bundles…", command=lambda: self.edit_definition(
            index if owner is None else owner, focus="bundles"))
        if owner is not None:
            cable = self.sections[owner]
            if len(cable["ends"]) + len(cable["nodes"]) >= 2:
                menu.add_command(label="Add wire bundle…", command=lambda: self.edit_bundle(owner))

    def cable_actions(self, menu, index, field):
        kind, _, identifier = (field or "").partition(":")
        if kind == "end_image":
            kind = "end"
        identifier = identifier.split(":")[0]
        start = identifier if kind in ("end", "node") else None
        menu.add_command(label="Add connector", command=lambda: self.add_cable_point(index, "end"))
        menu.add_command(label="Add node", command=lambda: self.add_cable_point(index, "node"))
        section = self.sections[index]
        if kind == "end":
            end = next(end for end in section["ends"] if end["id"] == identifier)
            label = "Manage image…" if end.get("images") else "Add image…"
            menu.add_command(label=label, command=lambda: self.manage_images(index, connector=identifier))
        if len(section["ends"]) + len(section["nodes"]) >= 2:
            menu.add_command(label="Add wire bundle…", command=lambda: self.edit_bundle(index, start=start))
        if start:
            name = "connector" if kind == "end" else "node"
            menu.add_command(label=f"Remove {name} {start}…",
                             command=lambda: self.remove_cable_component(index, kind, start))
        elif kind == "bundle":
            menu.add_command(label=f"Change wire bundle {identifier} routing…",
                             command=lambda: self.edit_bundle(index, identifier))
            menu.add_command(label=f"Remove wire bundle {identifier}",
                             command=lambda: self.remove_cable_component(index, "bundle", identifier))
        if kind != "bundle" and section["bundles"]:
            bundles = tk.Menu(menu, tearoff=False)
            for bundle in section["bundles"]:
                name = bundle["id"]
                bundles.add_command(
                    label=f"{name} ({bundle['from']} → {bundle['to']})",
                    command=lambda name=name: self.remove_cable_component(index, "bundle", name),
                )
            menu.add_cascade(label="Remove wire bundle", menu=bundles)

    def topology_dialog(self, title, choices, submit, note=None):
        dialog = tk.Toplevel(self.root, padx=16, pady=14)
        dialog.withdraw()
        dialog.title(title)
        dialog.transient(self.root)
        dialog.columnconfigure(1, weight=1)
        values = []
        selectors = []
        for row, (label, options, initial) in enumerate(choices):
            ttk.Label(dialog, text=label).grid(row=row, column=0, sticky="w", padx=(0, 14), pady=5)
            value = tk.StringVar(value=initial)
            selector = ttk.Combobox(dialog, textvariable=value, values=options, state="readonly", style="Dark.TCombobox")
            selector.grid(row=row, column=1, sticky="ew", pady=5)
            selectors.append(selector)
            values.append(value)
        if note:
            ttk.Label(dialog, text=note, wraplength=350).grid(
                row=len(choices), column=0, columnspan=2, sticky="w", pady=5)
        error = tk.StringVar()
        ttk.Label(dialog, textvariable=error, foreground="#ffaaaa").grid(
            row=len(choices) + 1, column=0, columnspan=2, sticky="w")

        def apply(event=None):
            problem = submit(*(value.get() for value in values))
            if problem:
                error.set(problem)
                self.center_popup(dialog)
            else:
                dialog.destroy()

        buttons = ttk.Frame(dialog)
        buttons.grid(row=len(choices) + 2, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Apply", command=apply).pack(side="left")
        dialog.bind("<Return>", apply)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        self.center_popup(dialog)
        dialog.deiconify()
        if not dialog.winfo_viewable():
            dialog.wait_visibility()
        dialog.grab_set()
        selectors[0].focus_set()

    def center_popup(self, dialog):
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_reqheight()) // 2
        dialog.geometry(f"+{x}+{y}")

    def add_cable_point(self, index, kind):
        self.commit_cell()
        points = self.sections[index][f"{kind}s"]
        point = new_end(next_end_id(points)) if kind == "end" else new_node(next_node_id(points))
        self.keep_point_positions(index)
        points.append(point)
        self.redraw()
        bounds = self.cell_bounds(index, None, f"{kind}:{point['id']}")
        self.reveal(bounds[1], bounds[3])
        self.reveal(bounds[0], bounds[2], horizontal=True)
        handle = "its header" if kind == "end" else "the black dot"
        name = "connector" if kind == "end" else "node"
        self.notify(f"Added {name} {point['id']}. Drag {handle} to position it.")

    def edit_bundle(self, index, identifier=None, start=None):
        section = self.sections[index]
        points = tuple(point["id"] for point in (*section["ends"], *section["nodes"]))
        bundle = next((item for item in section["bundles"] if item["id"] == identifier), None)
        if bundle is None:
            first = start or points[0]
            second = next(point for point in points if point != first)
            title = "Add wire bundle"
            note = None
        else:
            first, second = bundle["from"], bundle["to"]
            title = f"Change wire bundle {identifier} routing"
            note = "Pinout connections assigned to this bundle will follow the selected connectors or nodes."

        def submit(source, target):
            if source == target:
                return "Choose two different connectors or nodes."
            self.keep_point_positions(index)
            if bundle is None:
                section["bundles"].append(new_bundle(next_bundle_id(self.sections), source, target))
            else:
                bundle.update({"from": source, "to": target})
            self.redraw()
            self.reveal_section(index)
            return None

        self.topology_dialog(title, (("From connector or node", points, first),
                                     ("To connector or node", points, second)), submit, note)

    def prepare_removal(self, title, question, bundles):
        removed = {bundle["id"] for bundle in bundles}
        affected = [
            connection for section in self.sections for connection in section.get("connections", [])
            if connection["bundle"] in removed
        ]
        if question is not None:
            if affected:
                question += "\n\nConnections assigned to removed bundles will become unassigned."
            if not centered_native(self.root, messagebox.askyesno, title, question):
                return False
        for connection in affected:
            connection["bundle"] = ""
        return True

    def remove_cable_component(self, index, kind, identifier):
        section = self.sections[index]
        if kind in ("end", "node"):
            removed = [bundle for bundle in section["bundles"] if identifier in (bundle["from"], bundle["to"])]
            name = "connector" if kind == "end" else "node"
            question = f"Remove {name} {identifier} and any wire bundles attached to it?"
        else:
            removed = [bundle for bundle in section["bundles"] if bundle["id"] == identifier]
            question = None
        if self.prepare_removal("Remove cable component", question, removed):
            self.keep_point_positions(index)
            for bundle in removed:
                section["bundles"].remove(bundle)
            if kind in ("end", "node"):
                section[f"{kind}s"] = [point for point in section[f"{kind}s"] if point["id"] != identifier]
            self.redraw()

    def add_section(self, kind, after=None):
        self.commit_cell()
        index = len(self.sections) if after is None else after + 1
        hidden = next((i for i, s in enumerate(self.sections)
                       if s["type"] == kind and s.get("hidden")), None)
        if hidden is not None:
            section = self.sections.pop(hidden)
            section.pop("hidden")
            # Preserve source order when several definitions of one kind coexist.
            if any(s["type"] == kind for s in self.sections):
                index = hidden
            elif hidden < index:
                index -= 1
        elif kind == "cable":
            section = new_section(kind, bundle_id=next_bundle_id(self.sections))
        else:
            section = new_section(kind)
        if kind == "title":
            section["created"] = self.created
        self.sections.insert(index, section)
        self.active_table = index if kind == "pinout" else None
        self.redraw()
        self.reveal_section(index)
        return index

    def reveal_section(self, index):
        bounds = self.cell_bounds(index, None, None)
        if bounds:
            self.reveal(bounds[1], bounds[1] + 35)

    def adjacent_section(self, index, direction):
        target = index + direction
        while 0 <= target < len(self.sections):
            if not self.sections[target].get("hidden"):
                return target
            target += direction
        return None

    def move_section(self, index, direction):
        self.commit_cell()
        target = self.adjacent_section(index, direction)
        if target is None:
            return
        self.sections.insert(target, self.sections.pop(index))
        self.active_table = target if self.sections[target]["type"] == "pinout" else None
        self.redraw()
        self.reveal_section(target)

    def remove_section(self, index):
        self.commit_cell()
        section = self.sections[index]
        kind = section["type"]
        label = SECTION_NAMES[kind].lower()
        keep_data = kind in ("cable", "pinout", "wire_bundles")
        question = f"Remove this {label}?"
        if keep_data:
            question += " The cable data will stay in this drawing. Add the section again to show it."
        if not centered_native(self.root, messagebox.askyesno, "Remove section", question):
            return
        if keep_data:
            return self.toggle_view(index)
        del self.sections[index]
        self.active_table = None
        self.redraw()

    def add_bom_item(self, index, after=None):
        self.commit_cell()
        items = self.sections[index]["items"]
        row = len(items) if after is None else after + 1
        items.insert(row, dict.fromkeys(BOM_FIELDS, ""))
        self.redraw()
        self.start_cell(index, row, "description")

    def remove_bom_item(self, index, row):
        self.commit_cell()
        del self.sections[index]["items"][row]
        self.redraw()

    def add_connection(self, index=None, after=None, *, count=1):
        self.commit_cell()
        if index is None:
            index = self.active_table
        if index is None:
            index = next((pos for pos, section in enumerate(self.sections)
                          if section["type"] == "pinout" and not section.get("hidden")), None)
        if index is None:
            diagram = next((i for i, s in enumerate(self.sections) if s["type"] == "detailed_cable"), None)
            if diagram is not None:
                self.edit_definition(diagram, add=True)
                return
        if index is None:
            index = self.add_section("pinout")
        connections = self.sections[index]["connections"]
        row = len(connections) if after is None else after + 1
        if after is not None:
            group = connections[after]["bundle"]
        else:
            groups = bundle_lookup(self.sections)
            group = next(iter(groups)) if len(groups) == 1 else ""
        connections[row:row] = [dict.fromkeys(CONNECTION_FIELDS, "") | {"bundle": group}
                                for _ in range(count)]
        self.redraw()
        self.start_cell(index, row, "pin_a")

    def remove_connection(self, index, row):
        self.commit_cell()
        del self.sections[index]["connections"][row]
        self.redraw()

    def group_connections(self, index):
        self.commit_cell()
        self.sections[index]["connections"].sort(
            key=lambda connection: int(connection["bundle"][1:]) if connection["bundle"] else float("inf")
        )
        self.redraw()

    def serialized(self):
        return json.dumps({"version": 3, **self.project}, ensure_ascii=False, indent=2) + "\n"

    def live_command(self, request):
        """Run on Tk's thread. Never commit an in-progress human edit."""
        command = request.get("command")
        busy = bool(self.cell or self.drag or self.grab_current() or
                    getattr(self.root, "native_dialog_open", False))
        data = self.serialized()
        revision = hashlib.sha256((self.document_id + data).encode()).hexdigest()
        status = dict(pid=os.getpid(), path=str(self.path) if self.path else None,
                      revision=revision, dirty=data != self.saved, busy=busy)
        if command == "status":
            return status
        if busy:
            raise ValueError("Finish the current edit, drag or dialog first.")
        if command == "get":
            return dict(status, project=json.loads(data))
        if request.get("revision") != revision:
            raise ValueError("Drawing changed. Read it again before writing.")
        if command == "save":
            if not self.path:
                raise ValueError("Choose a filename with Save as in Kabal first.")
            if self.path.stat().st_mtime_ns != self.file_time:
                raise ValueError("File changed on disk. Review it in Kabal first.")
            self.write_project(self.path)
        elif command in ("apply", "set"):
            candidate = request.get("project")
            if command == "set":
                candidate = json.loads(data)
                set_text(candidate, request.get("path"), request.get("value"))
            if not isinstance(candidate, dict) or candidate.get("version") != 3:
                raise ValueError("Expected a version 3 project.")
            project = parse_project(candidate)
            # Older drawings can contain title blocks created on different days.
            dates = {s["created"] for s in self.sections if s["type"] == "title"}
            dates.add(self.created)
            if any(s["created"] not in dates for s in project["sections"] if s["type"] == "title"):
                raise ValueError("The drawing creation date is read-only.")
            if {"version": 3, **project} != candidate:
                raise ValueError("Unexpected or missing fields. Start with the output of get.")
            previous = self.project
            self.project = project
            try:
                self.redraw()
            except Exception:
                self.project = previous
                self.redraw()
                raise
            self.active_table = None
            self.sync_page()
            self.notify("Drawing updated via CLI")
        else:
            raise ValueError("Unknown drawing command.")
        return self.live_command({"command": "status"})

    def sync_page(self):
        page = self.project["page"]
        self.page_choice.set(f"{page['size']} {page['orientation'].title()}")

    def load(self, project, path=None):
        # Drawings saved before the split included the bundle table in the overview.
        # A hidden table records an intentional removal and must stay hidden.
        sections = project["sections"]
        if path and not any(s["type"] == "wire_bundles" for s in sections):
            for i, section in enumerate(sections):
                if section["type"] == "cable" and not section.get("hidden") and section["bundles"]:
                    sections.insert(i + 1, new_section("wire_bundles"))
                    break
        self.document_id = secrets.token_hex(16)
        self.created = next((s["created"] for s in project["sections"] if s["type"] == "title"),
                            date.today().isoformat())
        try:
            self.file_time = path.stat().st_mtime_ns if path else None
        except OSError:
            self.file_time = None  # The CLI must not recreate a removed file.
        self.project = project
        self.path = path
        self.active_table = None
        self.drag = None
        self.sync_page()
        self.saved = self.serialized()
        self.root.title(f"Kabal — {path.name if path else 'Untitled'}")
        self.redraw()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.message.configure(text="")

    def save(self, save_as=False):
        self.commit_cell()
        path = self.path
        if path is None or save_as:
            chosen = centered_native(
                self.root, filedialog.asksaveasfilename, title="Save cable project", defaultextension=".json",
                initialfile=path.name if path else "cable-project.json",
                filetypes=[("Cable project", "*.json")],
            )
            if not chosen:
                return False
            path = Path(chosen)
        try:
            self.write_project(path)
        except (OSError, ValueError) as error:
            centered_native(self.root, messagebox.showerror, "Could not save project", str(error))
            return False
        return True

    def write_project(self, path):
        data = self.serialized()
        path.write_text(data, encoding="utf-8")
        if path != self.path:
            self.document_id = secrets.token_hex(16)
        self.file_time = path.stat().st_mtime_ns
        self.path, self.saved = path, data
        self.root.title(f"Kabal — {path.name}")
        self.notify(f"Saved {path.name}")

    def open_project(self):
        self.commit_cell()
        chosen = centered_native(self.root, filedialog.askopenfilename, title="Open cable project",
                                 filetypes=[("Cable project", "*.json")])
        if not chosen:
            return
        path = Path(chosen)
        same_file = self.path == path
        if same_file and not self.confirm_leave():
            return
        try:
            project = parse_project(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as error:
            centered_native(self.root, messagebox.showerror, "Could not open project", str(error))
            return
        if same_file or self.confirm_leave():
            self.load(project, path)

    def export(self):
        self.commit_cell()
        chosen = centered_native(
            self.root, filedialog.asksaveasfilename, title="Export cable drawing", defaultextension=".pdf",
            initialfile=f"{self.path.stem}.pdf" if self.path else "cable-drawing.pdf",
            filetypes=[("PDF document", "*.pdf")],
        )
        if chosen:
            try:
                export_pdf(chosen, self.project)
            except (OSError, ValueError) as error:
                centered_native(self.root, messagebox.showerror, "Export failed", str(error))
            else:
                self.notify(f"Exported {Path(chosen).name}")

    def confirm_leave(self):
        self.commit_cell()
        if self.serialized() == self.saved:
            return True
        answer = centered_native(
            self.root, messagebox.askyesnocancel, "Unsaved changes", "Save your cable project before leaving it?")
        if answer is True:
            return self.save()
        return answer is False

    def new_project(self):
        if self.confirm_leave():
            self.load(self.blank_project())

    def close(self):
        if self.confirm_leave():
            self.root.destroy()


def set_text(project, pointer, value):
    if not isinstance(pointer, str) or not pointer.startswith("/") or not isinstance(value, str):
        raise ValueError("Expected a JSON Pointer and a text value.")
    parts = [key.replace("~1", "/").replace("~0", "~") for key in pointer[1:].split("/")]
    record = project
    for key in parts[:-1]:
        if isinstance(record, list) and key.isdecimal() and int(key) < len(record):
            record = record[int(key)]
        elif isinstance(record, dict) and key in record:
            record = record[key]
        else:
            raise ValueError("Unknown project path.")
    if not isinstance(record, dict) or not isinstance(record.get(parts[-1]), str):
        raise ValueError("Path must point to an existing text field.")
    record[parts[-1]] = value


def main():
    root = tk.Tk()
    editor = CableEditor(root)
    try:
        bridge = LiveBridge(editor)
    except OSError as error:
        editor.notify(f"CLI unavailable: {error}")
        bridge = None
    try:
        root.mainloop()
    finally:
        if bridge:
            bridge.close()


if __name__ == "__main__":
    main()
