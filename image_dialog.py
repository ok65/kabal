"""Modal editor for embedded connector and assembly-note images."""

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from PIL import Image, ImageTk

from dialog_position import centered_native
from image_assets import MAX_CAPTION, decode_image, import_image


def edit_images(parent, images, connector=False, selected=0):
    """Edit a private copy. Only Apply returns changes to the caller."""
    owner = parent.winfo_toplevel()
    dialog = _ImageDialog(owner, images, connector, selected)
    dialog.update_idletasks()
    x = owner.winfo_rootx() + (owner.winfo_width() - dialog.winfo_reqwidth()) // 2
    y = owner.winfo_rooty() + (owner.winfo_height() - dialog.winfo_reqheight()) // 2
    dialog.geometry(f"+{x}+{y}")
    dialog.deiconify()
    if not dialog.winfo_viewable():
        dialog.wait_visibility()
    dialog.grab_set()
    dialog.focus_set()
    dialog.wait_window()
    return dialog.result


class _ImageDialog(tk.Toplevel):
    def __init__(self, owner, images, connector, selected):
        super().__init__(owner, padx=14, pady=12)
        self.withdraw()
        self.transient(owner)
        self.title("Connector image" if connector else "Notes images")
        self.result = None
        self.images = [image.copy() for image in images]
        self.limit = 186 if connector else 832
        self.poll = None
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self.bind("<Escape>", self.cancel)
        self.columnconfigure(1, weight=1)

        toolbar = ttk.Frame(self)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.add = self.source_menu(toolbar, "Add image", False)
        self.replace = self.source_menu(toolbar, "Replace", True)
        self.refresh = ttk.Button(toolbar, text="Refresh", command=self.refresh_image)
        self.refresh.pack(side="left", padx=(0, 6))
        self.remove = ttk.Button(toolbar, text="Remove", command=self.remove_image)
        self.remove.pack(side="left")
        if not connector:
            self.up = ttk.Button(toolbar, text="Move up", command=lambda: self.move(-1))
            self.down = ttk.Button(toolbar, text="Move down", command=lambda: self.move(1))
            self.down.pack(side="right")
            self.up.pack(side="right", padx=(16, 6))
            panel = ttk.Frame(self)
            panel.grid(row=1, column=0, sticky="nsew", padx=(0, 10))
            self.items = tk.Listbox(panel, width=25, height=9, exportselection=False,
                                    background="#292929", foreground="white", selectbackground="#587995")
            scroll = ttk.Scrollbar(panel, command=self.items.yview)
            self.items.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            self.items.pack(fill="both", expand=True)
            self.items.bind("<<ListboxSelect>>", self.select)

        self.preview = tk.Canvas(self, width=370, height=205, background="white", highlightthickness=0)
        self.preview.grid(row=1, column=1, sticky="ew")
        self.preview.bind("<Configure>", self.draw_preview)
        fields = ttk.Frame(self)
        fields.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        fields.columnconfigure(1, weight=1)
        self.source = tk.StringVar(self)
        self.caption = tk.StringVar(self)
        self.width = tk.IntVar(self)
        self.width_label = tk.StringVar(self)
        for row, label in enumerate(("Source", "Caption", "Width")):
            ttk.Label(fields, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
        style = ttk.Style(self)
        style.map("Source.TEntry", fieldbackground=[("readonly", "#e4e8ec")],
                  foreground=[("readonly", "#162338")])
        ttk.Entry(fields, textvariable=self.source, state="readonly", style="Source.TEntry").grid(
            row=0, column=1, columnspan=2, sticky="ew")
        self.entry = ttk.Entry(fields, textvariable=self.caption, validate="key",
                               validatecommand=(self.register(self.valid_caption), "%P"))
        self.entry.grid(row=1, column=1, columnspan=2, sticky="ew")
        self.scale = ttk.Scale(fields, from_=40, to=self.limit, variable=self.width, command=self.draw_preview)
        self.scale.grid(row=2, column=1, sticky="ew")
        ttk.Label(fields, textvariable=self.width_label, width=11, anchor="e").grid(row=2, column=2)
        actions = ttk.Frame(self)
        actions.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.apply = ttk.Button(actions, text="Apply", command=self.accept)
        self.apply.pack(side="right")
        ttk.Button(actions, text="Cancel", command=self.cancel).pack(side="right", padx=6)
        self.status = ttk.Label(actions, foreground="#cbddeb")
        self.status.pack(side="left")
        self.show(selected)

    def valid_caption(self, value):
        valid = len(value) <= MAX_CAPTION and "\r" not in value and "\n" not in value
        self.status.configure(text="" if valid else f"One line, up to {MAX_CAPTION} characters.")
        return valid

    def source_menu(self, parent, title, replace):
        button = ttk.Menubutton(parent, text=title)
        menu = tk.Menu(button, tearoff=False)
        for label, kind in (("Browse files…", "file"), ("Enter path or URL…", "path"), ("Paste image", "clipboard")):
            menu.add_command(label=label, command=lambda k=kind: self.choose(k, replace))
        button.configure(menu=menu)
        button.pack(side="left", padx=(0, 6))
        return button

    def choose(self, kind, replace):
        source = None
        if kind == "file":
            source = centered_native(self, filedialog.askopenfilename, title="Choose image",
                                     filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        elif kind == "path":
            source = simpledialog.askstring("Import image", "Local file path or image URL", parent=self)
            # simpledialog replaces our grab and does not reinstate it on close.
            self.grab_set()
            if source:
                source = source.strip().strip('"')
        if source or kind == "clipboard":
            self.load_image(source, replace)

    def refresh_image(self):
        source = self.source.get()
        if centered_native(self, messagebox.askyesno, "Refresh image",
                           f"Load a fresh copy from this source?\n\n{source}"):
            self.load_image(source, True)

    def load_image(self, source, replace):
        # No Tk operations in the worker. Closing discards any pending result.
        width = self.width.get() if replace else min(260, self.limit)
        results = queue.SimpleQueue()

        def run():
            try:
                results.put(import_image(source, width))
            except Exception as error:
                results.put(error)

        def finish():
            try:
                result = results.get_nowait()
            except queue.Empty:
                self.poll = self.after(50, finish)
                return
            self.poll = None
            self.status.configure(text="")
            self.controls()
            if isinstance(result, Exception):
                centered_native(self, messagebox.showerror, "Cannot import image", str(result))
                return
            self.store_fields()
            if replace:
                result["caption"] = self.caption.get()
                self.images[self.index] = result
                self.show(self.index)
            else:
                self.images.append(result)
                self.show(len(self.images) - 1)

        self.controls(busy=True)
        self.status.configure(text="Loading image…")
        threading.Thread(target=run, daemon=True).start()
        finish()

    def controls(self, busy=False):
        def enable(widget, allowed=True):
            widget.configure(state="normal" if allowed and not busy else "disabled")

        enable(self.apply)
        enable(self.add, not self.images or hasattr(self, "items"))
        enable(self.refresh, self.images and self.images[self.index]["source"])
        for widget in (self.replace, self.remove, self.entry, self.scale):
            enable(widget, self.images)
        if hasattr(self, "items"):
            enable(self.items)
            enable(self.up, self.index > 0)
            enable(self.down, self.index < len(self.images) - 1)

    def show(self, index):
        self.index = min(max(index, 0), len(self.images) - 1)
        record = self.images[self.index] if self.images else None
        self.source.set((record["source"] or "Clipboard") if record else "")
        self.caption.set(record["caption"] if record else "")
        self.width.set(record["width"] if record else self.limit)
        self.original = decode_image(record) if record else None
        if hasattr(self, "items"):
            self.items.delete(0, "end")
            for n, image in enumerate(self.images, 1):
                name = image["source"].replace("\\", "/").rsplit("/", 1)[-1]
                self.items.insert("end", f'{n}. {image["caption"] or name or "Clipboard"}')
            if self.images:
                self.items.selection_set(self.index)
                self.items.activate(self.index)
                self.items.see(self.index)
        self.controls()
        self.draw_preview()

    def draw_preview(self, *_):
        self.preview.delete("all")
        x, y = self.preview.winfo_width() / 2, self.preview.winfo_height() / 2
        if not self.original:
            self.width_label.set("")
            self.preview.create_text(x, y, text="Use Add image to import a picture", fill="#526477")
            return
        self.width_label.set(f"{self.width.get()} / {self.limit}")
        w, h = self.original.size
        factor = min((2*x - 12) * self.width.get() / self.limit / w, (2*y - 12) / h)
        size = max(1, round(w * factor)), max(1, round(h * factor))
        self.photo = ImageTk.PhotoImage(self.original.resize(size, Image.Resampling.LANCZOS), master=self)
        self.preview.create_image(x, y, image=self.photo)

    def store_fields(self):
        if self.images:
            self.images[self.index].update(caption=self.caption.get(), width=self.width.get())

    def select(self, event):
        selection = self.items.curselection()
        if selection and selection[0] != self.index:
            self.store_fields()
            self.show(selection[0])

    def move(self, offset):
        self.store_fields()
        target = self.index + offset
        self.images.insert(target, self.images.pop(self.index))
        self.show(target)

    def remove_image(self):
        self.images.pop(self.index)
        self.show(self.index)

    def accept(self):
        self.store_fields()
        self.result = self.images
        self.destroy()

    def cancel(self, event=None):
        if self.poll is not None:
            self.after_cancel(self.poll)
        self.destroy()
