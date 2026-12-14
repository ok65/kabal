"""Cable drawing layout shared by the desktop preview, PDF and SVG."""

from base64 import b64decode
from collections import deque
from colorsys import hsv_to_rgb
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from re import split
from textwrap import wrap
from tkinter import PhotoImage
from xml.etree import ElementTree as ET

from cable_project import (DEFAULT_CABLE_TYPE, DEFAULT_NOTES_TITLE, bundle_lookup,
                           detailed_connectors, page_dimensions, resolve_pin, source_index)
from bom import automatic_items
from curve_antialias import antialiased_curve
from updater import VERSION
from wire_routes import BUNDLE_LEFT, BUNDLE_RIGHT, bend_lanes, bundle_outline, staggered_bend


WIDTH = 960
TITLE_SIZE = 28
TITLE_EDIT_WIDTH = 753 - 44
END_WIDTH = 210
END_MARGIN = 44
END_HEADER = 30
END_GAP = 26
NODE_DIAMETER = 22
INK = "#172433"
MUTED = "#47596c"
RULE = "#b9c5d0"
PALE = "#eef3f7"
ACCENT = "#215774"
WHITE = "#ffffff"
DESK = "#e5ebf1"
UNITS_PER_MM = WIDTH / 210
PAGE_GAP = 24
PAGE_TOP = 46
PAGE_FOOTER = 68
WIRE_COLORS = {
    "black": "#161616", "white": "#ffffff", "red": "#d53d30",
    "green": "#23834b", "blue": "#2865b1", "yellow": "#e8c034",
    "orange": "#eb832e", "brown": "#805035", "gray": "#88919a",
    "grey": "#88919a", "purple": "#8057a6", "violet": "#8057a6",
    "pink": "#e47fa5", "shield": "#9ea7af",
}
DIAGRAM_PALETTE = ("#b32636", "#007cc0", "#158448", "#db6c12", "#774bb1", "#008c89",
                   "#b33278", "#966d00", "#3e4bbf", "#914b2e", "#586c24", "#317682")


def preview_font(scale, size=14, bold=False):
    return "Courier New", -max(1, round(size * scale)), "bold" if bold else "normal"


@lru_cache(maxsize=64)
def _embedded_size(data):
    from PIL import Image
    with Image.open(BytesIO(b64decode(data))) as image:
        return image.size


def _image_size(record):
    return _embedded_size(record["data"])


def _fit_image(record, width, height):
    w, h = _image_size(record)
    scale = min(width / w, height / h)
    return w * scale, h * scale


@lru_cache(maxsize=12)
def _thumbnail(data, width, height):
    from PIL import Image
    from image_assets import decode_image
    return decode_image({"data": data}).resize((width, height), Image.Resampling.LANCZOS)


class _CanvasDrawing:
    def __init__(self, canvas, scale_x, scale_y, bundle_images, x=0, y=0):
        self.canvas = canvas
        self.scale_x = scale_x
        self.scale_y = scale_y
        self.bundle_images = bundle_images
        self.x = x
        self.y = y

    def section(self, x, y, scale_x=1, scale_y=1):
        return _CanvasDrawing(self.canvas, self.scale_x * scale_x, self.scale_y * scale_y,
                              self.bundle_images, self.x + x * self.scale_x, self.y + y * self.scale_y)

    def image(self, x, y, width, height, record):
        from PIL import ImageTk
        w, h = _fit_image(record, width * self.scale_x, height * self.scale_y)
        thumbnail = _thumbnail(record["data"], max(1, round(w)), max(1, round(h)))
        photo = ImageTk.PhotoImage(thumbnail, master=self.canvas)
        self.bundle_images.append(photo)
        self.canvas.create_image(self.x + (x + width / 2) * self.scale_x,
                                 self.y + (y + height / 2) * self.scale_y, image=photo)

    def rect(self, x, y, width, height, fill, stroke=""):
        return self.canvas.create_rectangle(
            self.x + x * self.scale_x, self.y + y * self.scale_y,
            self.x + (x + width) * self.scale_x, self.y + (y + height) * self.scale_y,
            fill=fill, outline=stroke, width=self.scale_y,
        )

    def circle(self, x, y, diameter):
        radius = diameter / 2
        center_x = self.x + (x + radius) * self.scale_x
        drawn_radius = radius * self.scale_y
        self.canvas.create_oval(center_x - drawn_radius, self.y + y * self.scale_y,
                                center_x + drawn_radius, self.y + (y + diameter) * self.scale_y,
                                fill="#000000", outline="")

    def polygon(self, points, fill, stroke):
        coords = [value for x, y in points
                  for value in (self.x + x * self.scale_x, self.y + y * self.scale_y)]
        self.canvas.create_polygon(*coords, fill=fill, outline=stroke, width=self.scale_y)

    def line(self, x1, y1, x2, y2, color=RULE, width=1):
        self.canvas.create_line(
            self.x + x1 * self.scale_x, self.y + y1 * self.scale_y,
            self.x + x2 * self.scale_x, self.y + y2 * self.scale_y,
            fill=color, width=width * self.scale_y,
        )

    def curve(self, points, color=INK, width=3):
        coordinates = tuple((self.x + x * self.scale_x, self.y + y * self.scale_y) for x, y in points)
        left, top, png = antialiased_curve(coordinates, width * self.scale_y, color)
        image = PhotoImage(master=self.canvas, data=png, format="png")
        self.bundle_images.append(image)
        self.canvas.create_image(left, top, anchor="nw", image=image)

    def text(self, x, y, value, size=14, bold=False, color=INK):
        self.canvas.create_text(
            self.x + x * self.scale_x, self.y + y * self.scale_y, text=value, anchor="nw", fill=color,
            font=preview_font(self.scale_y, size, bold),
        )


class _SvgDrawing:
    def image(self, x, y, width, height, record):
        data = record["data"]
        mime = "image/png" if data.startswith("iVBOR") else "image/jpeg"
        ET.SubElement(self.root, "image", x=f"{x * self.scale_x:g}", y=f"{y * self.scale_y:g}",
                      width=f"{width * self.scale_x:g}", height=f"{height * self.scale_y:g}",
                      preserveAspectRatio="xMidYMid meet", href=f"data:{mime};base64,{data}")

    def __init__(self, root=None, scale_x=1, scale_y=1):
        self.root = root if root is not None else ET.Element("svg", xmlns="http://www.w3.org/2000/svg", role="img")
        self.scale_x = scale_x
        self.scale_y = scale_y

    def section(self, x, y, scale_x=1, scale_y=1):
        offset = f"translate({x * self.scale_x:g} {y * self.scale_y:g})"
        group = ET.SubElement(self.root, "g", transform=offset)
        return _SvgDrawing(group, self.scale_x * scale_x, self.scale_y * scale_y)

    def rect(self, x, y, width, height, fill, stroke=""):
        return ET.SubElement(self.root, "rect", x=f"{x * self.scale_x:g}", y=f"{y * self.scale_y:g}",
                             width=f"{width * self.scale_x:g}", height=f"{height * self.scale_y:g}",
                             fill=fill or "none", stroke=stroke or "none",
                             **{"stroke-width": f"{self.scale_y:g}"})

    def circle(self, x, y, diameter):
        radius = diameter / 2
        ET.SubElement(self.root, "circle", cx=f"{(x + radius) * self.scale_x:g}",
                      cy=f"{(y + radius) * self.scale_y:g}", r=f"{radius * self.scale_y:g}", fill="#000000")

    def polygon(self, points, fill, stroke):
        coords = " ".join(f"{x * self.scale_x:g},{y * self.scale_y:g}" for x, y in points)
        ET.SubElement(self.root, "polygon", points=coords, fill=fill, stroke=stroke,
                      **{"stroke-width": f"{self.scale_y:g}"})

    def line(self, x1, y1, x2, y2, color=RULE, width=1):
        ET.SubElement(self.root, "line", x1=f"{x1 * self.scale_x:g}", y1=f"{y1 * self.scale_y:g}",
                      x2=f"{x2 * self.scale_x:g}", y2=f"{y2 * self.scale_y:g}",
                      stroke=color, **{"stroke-width": f"{width * self.scale_y:g}"})

    def curve(self, points, color=INK, width=3):
        start, *controls = [(x * self.scale_x, y * self.scale_y) for x, y in points]
        tail = " ".join(f"{x:g},{y:g}" for x, y in controls)
        ET.SubElement(self.root, "path", d=f"M {start[0]:g},{start[1]:g} C {tail}",
                      stroke=color, fill="none",
                      **{"stroke-width": f"{width * self.scale_y:g}", "stroke-linecap": "round"})

    def text(self, x, y, value, size=14, bold=False, color=INK):
        node = ET.SubElement(
            self.root, "text",
            {"x": f"{x * self.scale_x:g}", "y": f"{(y + round(size * 0.8)) * self.scale_y:g}", "fill": color,
             "font-family": "Courier New, monospace", "font-size": f"{size * self.scale_y:g}",
             "font-weight": "bold" if bold else "normal"},
        )
        node.text = value


def _lines(value, limit):
    lines = []
    for paragraph in str(value or "—").splitlines():
        lines.extend(wrap(paragraph, width=limit) or [""])
    return lines or [""]


def _write_lines(drawing, x, y, lines, size=14, bold=False, color=INK):
    for index, line in enumerate(lines):
        drawing.text(x, y + index * (size + 4), line, size, bold, color)


TABLE_COLUMNS = (
    ("BUNDLE", "bundle", 44, 15),
    ("FROM PIN", "pin_a", 180, 11),
    ("TO PIN", "pin_b", 292, 11),
    ("SIGNAL / FUNCTION", "signal", 404, 23),
    ("WIRE SIZE", "gauge", 612, 13),
    ("WIRE COLOUR", "color", 735, 16),
)
TABLE_RIGHT = 916
BUNDLE_COLUMNS = (
    ("BUNDLE", "id", 44, 16),
    ("LENGTH", "length", 204, 12),
    ("UNIT", "unit", 332, 6),
    ("JACKET / CABLE TYPE", "jacket", 408, 57),
)
BOM_COLUMNS = (
    ("DESCRIPTION", "description", 44, 42),
    ("PART NUMBER", "part_number", 424, 16),
    ("QTY", "quantity", 588, 10),
    ("UNIT", "unit", 698, 6),
    ("REFERENCES", "references", 774, 14),
)


def title_edit_height(title):
    return 3 + len(_lines(title or "Drawing title", 41)) * 32


def _display_date(value):
    if not value:
        return value
    try:
        created = date.fromisoformat(value)
    except ValueError:
        return value
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{created.day} {months[created.month - 1]} {created.year:04d}"


def _title(drawing, section, top, section_index, boxes):
    title = _lines(section.get("title") or "Drawing title", 41)
    part = _lines(section.get("part_number"), 15)
    revision = _lines(section.get("revision"), 15)
    created = _lines(_display_date(section.get("created")), 15)
    title_top = top + 30
    part_top = top + 19
    revision_top = top + 44 + len(part) * 18
    created_top = revision_top + 25 + len(revision) * 18
    bottom = max(title_top + 30 + len(title) * 32, created_top + len(created) * 18 + 29)
    drawing.text(44, top, "CABLE ASSEMBLY DRAWING", 13, True, ACCENT)
    _write_lines(drawing, 44, title_top + 1, title, TITLE_SIZE, True, INK if section.get("title") else MUTED)
    drawing.line(765, top, 765, bottom - 20)
    drawing.text(780, top + 1, "PART NUMBER", 12, True, MUTED)
    _write_lines(drawing, 780, part_top, part, color=INK if section.get("part_number") else MUTED)
    drawing.text(780, top + 26 + len(part) * 18, "REVISION", 12, True, MUTED)
    _write_lines(drawing, 780, revision_top, revision, color=INK if section.get("revision") else MUTED)
    drawing.text(780, created_top - 18, "CREATED", 12, True, MUTED)
    _write_lines(drawing, 780, created_top, created, color=INK if section.get("created") else MUTED)
    boxes.extend((
        (section_index, None, "section:title", 44, title_top, 44 + TITLE_EDIT_WIDTH,
         title_top + title_edit_height(section.get("title"))),
        (section_index, None, "section:part_number", 780, part_top - 1, 916, part_top + len(part) * 18 + 2),
        (section_index, None, "section:revision", 780, revision_top - 1, 916, revision_top + len(revision) * 18 + 2),
    ))
    return bottom


def _end_fields(end):
    return [
        (key, _lines(end.get(key), 22) if end.get(key) else [label])
        for key, label in (("connector", "Connector type"), ("notes", "Notes"))
    ]


@dataclass
class _ConnectorPicture:
    record: dict
    width: float
    height: float
    caption: list

    @property
    def row_height(self):
        return 20 + self.height + len(self.caption) * 16

    def draw(self, drawing, left, top, column):
        drawing.image(left + (column - self.width) / 2, top + 9, self.width, self.height, self.record)
        for i, line in enumerate(self.caption):
            drawing.text(left + (column - len(line) * 7.2) / 2,
                         top + 14 + self.height + i * 16, line, 12, color=INK)


def _connector_picture(end, detailed=False):
    images = end.get("detailed_images" if detailed else "images")
    if not images:
        return None
    record = images[0]
    # Scale the same width slider to the narrower detailed connector column.
    width = record["width"] * (144 / 186 if detailed else 1)
    width, height = _fit_image(record, width, 144 if detailed else 180)
    caption = _lines(record["caption"], 19 if detailed else 25) if record["caption"] else []
    return _ConnectorPicture(record, width, height, caption)


def _connector_height(end):
    height = END_HEADER + sum(10 + len(lines) * 18 for _, lines in _end_fields(end))
    if picture := _connector_picture(end):
        height += picture.row_height
    return height


def _network_layout(ends, junctions, bundles, top):
    adjacency = {point["id"]: [] for point in (*ends, *junctions)}
    for bundle in bundles:
        start, finish = bundle["from"], bundle["to"]
        adjacency[start].append(finish)
        adjacency[finish].append(start)

    heights = {end["id"]: _connector_height(end) for end in ends}
    junction_ids = {junction["id"] for junction in junctions}
    heights.update(dict.fromkeys(junction_ids, NODE_DIAMETER))
    nodes = {}
    for point in (*ends, *junctions):
        if point.get("position") is not None:
            x, y = point["position"]
            nodes[point["id"]] = (x, top + y, heights[point["id"]])

    def available_y(x, y, width, height):
        for other, (other_x, other_y, other_height) in sorted(nodes.items(), key=lambda item: item[1][1]):
            other_width = NODE_DIAMETER if other in junction_ids else END_WIDTH
            if (x < other_x + other_width + END_GAP and other_x < x + width + END_GAP
                    and other_y < y + height + END_GAP and y < other_y + other_height + END_GAP):
                y = other_y + other_height + END_GAP
        return y

    sides = {}
    columns = (END_MARGIN, WIDTH - END_MARGIN - END_WIDTH)
    for origin in adjacency:
        if origin in sides:
            continue
        sides[origin] = 0
        queue = deque([origin])
        while queue:
            name = queue.popleft()
            side = sides[name]
            for neighbour in adjacency[name]:
                if neighbour not in sides:
                    sides[neighbour] = side if name in junction_ids else 1 - side
                    queue.append(neighbour)
            if name in nodes or name in junction_ids:
                continue
            height = heights[name]
            choices = [(x, available_y(x, top, END_WIDTH, height), height)
                       for x in (columns[side], columns[1 - side])]
            nodes[name] = choices[0] if adjacency[name] else min(choices, key=lambda node: node[1])

    baseline = top
    if ends:
        _, first_y, first_height = nodes[ends[0]["id"]]
        baseline = first_y + (first_height - NODE_DIAMETER) // 2
    x = (WIDTH - NODE_DIAMETER) // 2
    for junction in junctions:
        name = junction["id"]
        if name not in nodes:
            y = available_y(x, baseline, NODE_DIAMETER, NODE_DIAMETER)
            nodes[name] = (x, y, NODE_DIAMETER)
    return nodes


def _network_ports(nodes, junction_ids, bundles):
    groups = {}
    for bundle in bundles:
        start, finish = bundle["from"], bundle["to"]
        x1, y1, h1 = nodes[start]
        x2, y2, h2 = nodes[finish]
        w1 = NODE_DIAMETER if start in junction_ids else END_WIDTH
        w2 = NODE_DIAMETER if finish in junction_ids else END_WIDTH
        x_center1, x_center2 = x1 + w1 / 2, x2 + w2 / 2
        horizontally_separated = x1 + w1 <= x2 or x2 + w2 <= x1
        vertically_overlapping = y1 < y2 + h2 and y2 < y1 + h1
        if horizontally_separated or vertically_overlapping:
            direction = 1 if x_center1 <= x_center2 else -1
            sides = ((direction, 0), (-direction, 0))
            order = (y2 + h2 / 2, y1 + h1 / 2)
        else:
            direction = 1 if y1 < y2 else -1
            sides = ((0, direction), (0, -direction))
            order = (x_center2, x_center1)
        for name, side, target_order in zip((start, finish), sides, order):
            groups.setdefault((name, side), []).append((target_order, bundle["id"]))

    ports = {}
    for (name, (dx, dy)), group in groups.items():
        x, y, height = nodes[name]
        for index, (_, bundle_id) in enumerate(sorted(group), start=1):
            if name in junction_ids:
                px, py = x + NODE_DIAMETER / 2, y + NODE_DIAMETER / 2
            else:
                fraction = index / (len(group) + 1)
                px = x + (END_WIDTH if dx > 0 else 0) if dx else x + END_WIDTH * fraction
                py = y + (height if dy > 0 else 0) if dy else y + height * fraction
            ports[name, bundle_id] = (px, py, dx, dy)
    return ports


def _curve_and_label(start, finish, fraction):
    x1, y1, dx1, dy1 = start
    x2, y2, dx2, dy2 = finish
    run = abs(x2 - x1) if dx1 else abs(y2 - y1)
    offset = abs(y2 - y1) if dx1 else abs(x2 - x1)
    bend = min(run * 0.78, max(run * 0.45, offset * 0.65))
    points = ((x1, y1), (x1 + bend * dx1, y1 + bend * dy1),
              (x2 + bend * dx2, y2 + bend * dy2), (x2, y2))
    remainder = 1 - fraction
    weights = (remainder ** 3, 3 * remainder ** 2 * fraction,
               3 * remainder * fraction ** 2, fraction ** 3)
    label = [round(sum(value * weight for value, weight in zip(axis, weights))) for axis in zip(*points)]
    return points, label


def _network(drawing, ends, junctions, bundles, top, section_index, boxes):
    nodes = _network_layout(ends, junctions, bundles, top)
    ports = _network_ports(nodes, {junction["id"] for junction in junctions}, bundles)
    bottom = max((y + height + 20 for _, y, height in nodes.values()), default=top + 32)
    boxes.append((section_index, None, "network", 0, top, WIDTH, bottom))
    labels = []
    for index, bundle in enumerate(bundles):
        name = bundle["id"]
        start = ports[bundle["from"], name]
        finish = ports[bundle["to"], name]
        points, (label_x, label_y) = _curve_and_label(start, finish, (0.5, 0.56, 0.44)[index % 3])
        drawing.curve(points)
        labels.append((name, label_x, label_y))
    for name, x, y in labels:
        width = max(38, len(name) * 9 + 12)
        left = x - width // 2
        drawing.text(left + 6, y - 23, name, 14, True, ACCENT)
        boxes.append((section_index, None, f"bundle:{name}", left, y - 23, left + width, y + 4))
    for end in ends:
        name = end["id"]
        x, y, height = nodes[name]
        right = x + END_WIDTH
        header_bottom = y + END_HEADER
        drawing.rect(x, y, END_WIDTH, height, WHITE, INK)
        drawing.rect(x, y, END_WIDTH, END_HEADER, PALE, INK)
        drawing.text(x + 10, y + 5, f"CONNECTOR {name}", 15, True, ACCENT)
        boxes.append((section_index, None, f"end:{name}", x, y, right, header_bottom))
        field_top = header_bottom
        for key, lines in _end_fields(end):
            field_bottom = field_top + len(lines) * 18 + 10
            if field_top != header_bottom:
                drawing.line(x, field_top, right, field_top)
            color = INK if end.get(key) else MUTED
            _write_lines(drawing, x + 9, field_top + 5, lines, color=color)
            boxes.append((section_index, None, f"end:{name}:{key}", x, field_top, right, field_bottom))
            field_top = field_bottom
        if picture := _connector_picture(end):
            drawing.line(x, field_top, right, field_top)
            picture.draw(drawing, x, field_top, END_WIDTH)
            boxes.append((section_index, None, f"end_image:{name}", x, field_top, right, y + height))
    for junction in junctions:
        name = junction["id"]
        x, y, _ = nodes[name]
        drawing.circle(x, y, NODE_DIAMETER)
        boxes.append((section_index, None, f"node:{name}", x, y, x + NODE_DIAMETER, y + NODE_DIAMETER))
    if not nodes:
        drawing.text(44, top, "No connectors or nodes defined.", 14, color=MUTED)
    return bottom


def _cable(drawing, section, top, section_index, boxes):
    ends = section["ends"]
    junctions = section.get("nodes", [])
    bundles = section["bundles"]
    drawing.text(44, top, "ASSEMBLY OVERVIEW", 13, True, ACCENT)
    return _network(drawing, ends, junctions, bundles, top + 40, section_index, boxes) + 10


def _pin_text(connection, key, bundles):
    value = connection.get(key, "")
    bundle = bundles.get(connection.get("bundle"), {})
    pin = resolve_pin(value, bundle.get("from" if key == "pin_a" else "to"))
    return ".".join(pin) if pin else value


def _pinout_cells(connection, bundles):
    return [[connection.get("bundle") or "—"],
            *(_lines(_pin_text(connection, key, bundles) if key in ("pin_a", "pin_b")
                     else connection.get(key), limit) for _, key, _, limit in TABLE_COLUMNS[1:])]


def _table_header(drawing, top, title, columns):
    drawing.text(44, top, title, 13, True, ACCENT)
    table_top = top + 25
    drawing.rect(44, table_top, 872, 35, INK)
    for label, _, x, _ in columns:
        drawing.text(x + 12, table_top + 10, label, 13, True, WHITE)
    return table_top + 35


def _table_border(drawing, columns, body_top, y, empty_label):
    if y > body_top:
        for _, _, x, _ in columns[1:]:
            drawing.line(x, body_top, x, y)
    else:
        drawing.text(56, y + 8, empty_label, 14, color=MUTED)
        y += 32
    drawing.rect(44, body_top, 872, y - body_top, "", RULE)
    return y + 14


def _bundle_rows(bundles):
    for bundle in bundles:
        display = dict(bundle, id=f"{bundle['id']}  {bundle['from']} → {bundle['to']}",
                       jacket=bundle["jacket"].strip() or DEFAULT_CABLE_TYPE)
        cells = [_lines(display[key], limit) for _, key, _, limit in BUNDLE_COLUMNS]
        yield bundle, cells, max(map(len, cells)) * 18 + 14


def _wire_bundles(drawing, rows, top, section_index, boxes, row_start):
    body_top = y = _table_header(drawing, top, "WIRE BUNDLES", BUNDLE_COLUMNS)
    for offset, (bundle, cells, height) in enumerate(rows):
        fill = PALE if (row_start + offset) % 2 == 0 else WHITE
        drawing.rect(44, y, 872, height, fill)
        for col, lines in enumerate(cells):
            _, key, x, _ = BUNDLE_COLUMNS[col]
            right = BUNDLE_COLUMNS[col + 1][2] if col + 1 < len(BUNDLE_COLUMNS) else TABLE_RIGHT
            field = f"bundle:{bundle['id']}"
            if key != "id":
                field += f":{key}"
            color = ACCENT if key == "id" else INK if bundle[key] else MUTED
            _write_lines(drawing, x + 12, y + 8, lines, bold=key == "id", color=color)
            boxes.append((section_index, None, field, x, y, right, y + height))
        y += height
        drawing.line(44, y, TABLE_RIGHT, y)
    return _table_border(drawing, BUNDLE_COLUMNS, body_top, y, "No wire bundles defined.")


def _bom_rows(sections, manual):
    # Only manual indices address saved records. Calculated rows are read-only.
    for items, automatic in ((automatic_items(sections), True), (manual, False)):
        for index, item in enumerate(items):
            cells = [_lines(item[key], limit) for _, key, _, limit in BOM_COLUMNS]
            yield None if automatic else index, cells, max(map(len, cells)) * 18 + 14


def _bom(drawing, rows, top, section_index, boxes, row_start):
    body_top = y = _table_header(drawing, top, "BILL OF MATERIALS", BOM_COLUMNS)
    for offset, (index, cells, height) in enumerate(rows):
        fill = PALE if (row_start + offset) % 2 == 0 else WHITE
        drawing.rect(44, y, 872, height, fill)
        if index == 0 and offset:
            drawing.line(44, y, TABLE_RIGHT, y, ACCENT, 2)
        for col, lines in enumerate(cells):
            _, key, x, _ = BOM_COLUMNS[col]
            _write_lines(drawing, x + 12, y + 8, lines)
            if index is not None:
                right = BOM_COLUMNS[col + 1][2] if col + 1 < len(BOM_COLUMNS) else TABLE_RIGHT
                boxes.append((section_index, index, key, x, y, right, y + height))
        y += height
        drawing.line(44, y, TABLE_RIGHT, y)
    return _table_border(drawing, BOM_COLUMNS, body_top, y, "No materials listed.")


def _pinout(drawing, connections, top, section_index, boxes, row_start, bundles):
    body_top = y = _table_header(drawing, top, "PINOUT TABLE", TABLE_COLUMNS)
    for offset_index, connection in enumerate(connections):
        row_index = row_start + offset_index
        bundle_id = connection.get("bundle")
        cells = _pinout_cells(connection, bundles)
        row_height = max(map(len, cells)) * 18 + 14
        drawing.rect(44, y, 872, row_height, PALE if row_index % 2 == 0 else WHITE)
        if offset_index and bundle_id != connections[offset_index - 1].get("bundle"):
            drawing.line(44, y, TABLE_RIGHT, y, ACCENT, 2)
        for col_index, ((_, key, x, _), lines) in enumerate(zip(TABLE_COLUMNS, cells)):
            offset = 12
            if key == "color":
                swatch = WIRE_COLORS.get(connection.get(key, "").strip().lower())
                if swatch:
                    drawing.rect(x + 12, y + 10, 12, 12, swatch, MUTED)
                offset = 32
            _write_lines(drawing, x + offset, y + 8, lines)
            right = TABLE_COLUMNS[col_index + 1][2] if col_index + 1 < len(TABLE_COLUMNS) else TABLE_RIGHT
            boxes.append((section_index, row_index, key, x, y, right, y + row_height))
        y += row_height
        drawing.line(44, y, TABLE_RIGHT, y)
    return _table_border(drawing, TABLE_COLUMNS, body_top, y, "No connections defined.")


def _diagram_labels(connection, bundles):
    bundle_id = connection.get("bundle", "")
    left, right = (_lines(_pin_text(connection, key, bundles), 13) for key in ("pin_a", "pin_b"))
    caption = " · ".join(value for value in (bundle_id, connection.get("signal")) if value)
    signal = _lines(caption, 45) if caption else []
    return left, right, signal


def _is_nc(row):
    return any(row[key].strip().upper() == "NC" for key in ("pin_a", "pin_b"))


def _unused_pin(drawing, x, y):
    drawing.line(x - 5, y - 5, x + 5, y + 5, INK, 2)
    drawing.line(x - 5, y + 5, x + 5, y - 5, INK, 2)


def _pinout_diagram(drawing, connections, top, bundles, row_start):
    drawing.text(44, top, "PINOUT DIAGRAM", 13, True, ACCENT)
    if not connections:
        drawing.text(44, top + 27, "No connections available.", 14, color=MUTED)
        return top + 62
    drawing.text(44, top + 28, "FROM PIN", 12, True, MUTED)
    drawing.text(804, top + 28, "TO PIN", 12, True, MUTED)
    y = top + 52
    for index, connection in enumerate(connections):
        start, finish = (connection.get(key, "") for key in ("pin_a", "pin_b"))
        bundle_id = connection.get("bundle", "")
        left, right, signal = _diagram_labels(connection, bundles)
        row_height = max(len(left), len(right), len(signal)) * 18 + 16
        fill = PALE if (row_start + index) % 2 == 0 else WHITE
        drawing.rect(44, y, 872, row_height, fill)
        if index and bundle_id != connections[index - 1].get("bundle"):
            drawing.line(44, y, TABLE_RIGHT, y, ACCENT, 2)
        center_y = y + row_height // 2
        if _is_nc(connection):
            for x, pin in ((172, start), (788, finish)):
                if pin.strip() and pin.strip().upper() != "NC":
                    _unused_pin(drawing, x, center_y)
        else:
            colour = WIRE_COLORS.get(connection.get("color", "").strip().lower(), ACCENT)
            if colour == WHITE:
                colour = RULE
            drawing.line(172, center_y, 788, center_y, colour)
            for x in (172, 788):
                drawing.rect(x - 3, center_y - 3, 6, 6, fill, colour)
        _write_lines(drawing, 56, y + 7, left)
        _write_lines(drawing, 802, y + 7, right)
        if signal:
            label_width = round(max(map(len, signal)) * 8.4) + 20
            label_x = (WIDTH - label_width) // 2
            drawing.rect(label_x, y + 4, label_width, row_height - 8, fill)
            _write_lines(drawing, label_x + 10, y + 7, signal)
        y += row_height
    return y + 14


def _pin_order(label):
    return [(0, int(part)) if part.isascii() and part.isdigit() and len(part) < 30
            else (1, part.casefold()) for part in split(r"(\d+)", label)]


def _detailed_rows(connections):
    """Group wires by bundle while assigning stable colours for unspecified wires."""
    explicit = [None if _is_nc(row) else WIRE_COLORS.get(row["color"].strip().lower()) for row in connections]
    used_colors = set(explicit)
    sequence = 0
    grouped = {}
    for connection, color in zip(connections, explicit):
        if not (connection["pin_a"] or connection["pin_b"]):
            continue
        if color is None and not _is_nc(connection):
            while color is None or color in used_colors:
                if sequence < len(DIAGRAM_PALETTE):
                    color = DIAGRAM_PALETTE[sequence]
                else:
                    band = sequence // 360
                    channels = hsv_to_rgb((sequence * 0.618034) % 1,
                                          0.55 + (band % 8) * 0.05,
                                          0.62 + ((band // 8) % 6) * 0.05)
                    color = "#" + "".join(f"{round(channel * 255):02x}" for channel in channels)
                sequence += 1
            used_colors.add(color)
        grouped.setdefault(connection["bundle"], []).append((connection, color))
    return [row for group in grouped.values() for row in group]


@dataclass
class _DetailedWire:
    pins: list
    caption: list
    y: float
    color: str
    bundle: str
    heading: str = ""


def _bridge_count(label):
    parts = label.split("+")
    return len(parts) if all(part.strip().isdecimal() for part in parts) else 1


@dataclass
class _DetailedConnector:
    name: str
    rows: list
    picture: _ConnectorPicture | None


def _detailed_layout(rows, bundles, connectors, standalone=False):
    banks = ({}, {})
    wires = []
    y = 34
    last_bundle = None
    for connection, color in rows:
        bundle = connection["bundle"]
        endpoints = [_pin_text(connection, key, bundles) for key in ("pin_a", "pin_b")]
        pins = [resolve_pin(endpoint) for endpoint in endpoints]
        signal = connection["signal"].strip()
        for bank, pin in zip(banks, pins):
            if pin:
                connector, pin_id = pin
                signals = bank.setdefault(connector, {}).setdefault(pin_id, {})
                if signal:
                    signals[signal] = None
        # NC contributes a connector row but takes no space in the wire bundle.
        if _is_nc(connection):
            continue
        heading = bundle if bundle and bundle != last_bundle else ""
        if heading:
            y += 23
        last_bundle = bundle
        label = " · ".join(value for value in (
            signal if not any(pins) else "", connection["gauge"], connection["color"],
        ) if value)
        missing = [f"{side}: {endpoint or '?'}" for side, endpoint, pin in zip(("From", "To"), endpoints, pins)
                   if not pin]
        if missing:
            label = " · ".join(part for part in (label, *missing) if part)
        text = _lines(label, 36) if label else []
        y += len(text) * 14 + 8
        wires.append(_DetailedWire(pins, text, y, color, bundle, heading))
        y += 17

    boxes = ([], [])
    ports = ({}, {})
    height = y
    for bank, side_boxes, side_ports in zip(banks, boxes, ports):
        cursor = 34
        for connector, pins in sorted(bank.items(), key=lambda item: _pin_order(item[0])):
            heading = _lines(f"Connector {connector}", 19)
            end = connectors.get(connector, {})
            if description := end.get("connector"):
                heading.extend(_lines(description, 19))
            if standalone and end.get("notes"):
                heading.extend(_lines(end["notes"], 19))
            heading_height = len(heading) * 15 + 10
            picture = _connector_picture(end, detailed=True)
            box = _DetailedConnector(connector, [(cursor, heading, [], True, heading_height)], picture)
            side_boxes.append(box)
            cursor += heading_height
            for pin in sorted(pins, key=_pin_order):
                text = _lines(f"{connector}.{pin}", 7)
                signals = [line for signal in pins[pin] for line in _lines(signal, 14)]
                row_height = max(max(len(text), len(signals)) * 15 + 10, 14 * _bridge_count(pin))
                box.rows.append((cursor, text, signals, False, row_height))
                side_ports[connector, pin] = cursor + row_height / 2
                cursor += row_height
            if picture:
                cursor += picture.row_height
            cursor += 12
        height = max(height, cursor)
    return wires, boxes, ports, height + 12


def _detailed_routes(wires, ports):
    def terminal_y(wire, side):
        pin = wire.pins[side]
        if not pin:
            return wire.y
        return ports[side][pin] - 7 * (_bridge_count(pin[1]) - 1)

    heights = [(terminal_y(w, 0), w.y, terminal_y(w, 1)) for w in wires]
    incoming = bend_lanes([(a, y) for a, y, b in heights])
    outgoing = bend_lanes([(y, b) for a, y, b in heights])
    return [_detailed_route(wire, ends, left_lane, right_lane) if any(wire.pins) else ()
            for wire, ends, left_lane, right_lane in zip(wires, heights, incoming, outgoing)]


def _detailed_route(wire, heights, left_lane, right_lane):
    left_y, y, right_y = heights
    start, finish = wire.pins
    left, right = (208 if start else 244), (752 if finish else 716)
    # Reserve straight shoulders for NC marks and bridge forks on both sides.
    shoulder = 32
    fan_in = staggered_bend(left + shoulder if start else left, left_y, BUNDLE_LEFT, y, *left_lane)
    fan_out = staggered_bend(BUNDLE_RIGHT, y, right - shoulder if finish else right, right_y, *right_lane)
    return (
        ((left, left_y), fan_in[0]), fan_in,
        (fan_in[-1], fan_out[0]), fan_out, (fan_out[-1], (right, right_y)),
    )


def _bridge_segments(wire, route):
    for pin, (x, y), direction in zip(wire.pins, (route[0][0], route[-1][-1]), (1, -1)):
        if pin and (count := _bridge_count(pin[1])) > 1:
            fork = x + direction * 26
            yield (fork, y), (fork, y + 14 * (count - 1))
            for i in range(1, count):
                yield (fork, y + i * 14), (x, y + i * 14)


def _stroke_route(drawing, route, color, width):
    for segment in route:
        if segment[0] != segment[-1]:
            if len(segment) == 2:
                drawing.line(*segment[0], *segment[1], color, width)
            else:
                drawing.curve(segment, color, width)


def _detailed_cable(drawing, layout, section_index=None, cells=None):
    wires, boxes, ports, _ = layout
    drawing.text(44, 0, "DETAILED CABLE DIAGRAM", 13, True, ACCENT)
    if not wires and not any(ports):
        drawing.text(44, 27, "Double-click to define connectors, bundles and connections.", 14, color=MUTED)
        return

    routes = _detailed_routes(wires, ports)
    groups = {}
    for wire, route in zip(wires, routes):
        if wire.bundle:
            groups.setdefault(wire.bundle, []).append((wire, route))
    for index, group in enumerate(groups.values()):
        outline = bundle_outline([route for _, route in group if route])
        if outline:
            fill = ("#c6cdd4", "#edf0f3", "#d6dbe0", "#b4bdc6")[index % 4]
            drawing.polygon(outline, fill, "#a7b1bc")

    for wire, route in zip(wires, routes):
        if route:
            route = (*route, *_bridge_segments(wire, route))
            if wire.color == WHITE:
                _stroke_route(drawing, route, INK, 4.4)
            _stroke_route(drawing, route, wire.color, 2.6)
            for pin, stub_x in zip(wire.pins, (244, 716)):
                if not pin:
                    drawing.rect(stub_x - 3, wire.y - 3, 6, 6, WHITE, MUTED)
        for offset, line in enumerate(wire.caption):
            drawing.text(480 - len(line) * 3.3, wire.y - 6 - (len(wire.caption) - offset) * 14,
                         line, 11, color=INK)
        if wire.heading:
            y = wire.y - 14 * len(wire.caption) - 26
            drawing.text(480 - len(wire.heading) * 3.6, y, wire.heading, 12, True, ACCENT)

    for side, (left, side_boxes) in enumerate(zip((44, 752), boxes)):
        connected = {wire.pins[side] for wire in wires}
        for pin, center in ports[side].items():
            if pin not in connected:
                _unused_pin(drawing, 218 if side == 0 else 742, center)
        for box in side_boxes:
            for y, lines, signals, heading, height in box.rows:
                drawing.rect(left, y, 164, height, PALE if heading else WHITE, RULE)
                text_y = y + (height - max(len(lines), len(signals)) * 15 - 10) / 2 + 4
                _write_lines(drawing, left + 8, text_y, lines, 11, heading, ACCENT if heading else INK)
                _write_lines(drawing, left + 61, text_y, signals, 11, bold=True)
            bottom = y + height
            if box.picture:
                drawing.rect(left, bottom, 164, box.picture.row_height, WHITE, RULE)
                box.picture.draw(drawing, left, bottom, 164)
                bottom += box.picture.row_height
            if cells is not None:
                cells.append((section_index, None, f"detail_image:{box.name}",
                              left, box.rows[0][0], left + 164, bottom))


def _notes_heading(section):
    return _lines(section.get("notes_title") or DEFAULT_NOTES_TITLE, 108)


def _notes_body_offset(heading):
    return len(heading) * 17 + 7


@dataclass
class _NotesImageRow:
    items: list
    height: float = 0


def _notes_image_rows(images, max_height, aspect):
    """Pack each row as a single pagination unit, including its captions."""
    row = _NotesImageRow([])
    x = 64
    for index, record in enumerate(images):
        width = record["width"]
        caption = record.get("caption", "")
        # A narrow picture can still have a legible, centered caption.
        column = max(width, 144 if caption else 0)
        if x + column > WIDTH - 64:
            yield row
            row = _NotesImageRow([])
            x = 64
        lines = _lines(caption, int(column * aspect / 7.2)) if caption else []
        padding = 16 + len(lines) * 16
        _, height = _fit_image(record, width * aspect, max(1, max_height - padding))
        row.items.append((index, record, x, column, height, lines))
        row.height = max(row.height, height + padding)
        x += column + 20
    if row.items:
        yield row


def _notes(drawing, rows, heading, top, section_index, boxes, aspect=1):
    lines = [row for row in rows if isinstance(row, str)]
    images = rows[len(lines):]
    body_top = top + _notes_body_offset(heading)
    _write_lines(drawing, 44, top, heading, 13, True, ACCENT)
    boxes.append((section_index, None, "section:notes_title", 44, top, 916, body_top - 1))
    y = body_top + len(lines) * 18
    if lines or not images:
        _write_lines(drawing, 44, body_top, lines or ["—"], color=INK if lines else MUTED)
        bottom = y if images else max(y, body_top + 50) + 6
        boxes.append((section_index, None, "section:notes", 44, body_top - 1, 916, bottom))
    for row in images:
        for index, record, x, column, height, caption in row.items:
            center = x + column / 2
            width = record["width"]
            drawing.image(center - width / 2, y + 8, width, height, record)
            for i, line in enumerate(caption):
                drawing.text(center - len(line) * 3.6 / aspect, y + height + 12 + i * 16, line, 12)
            boxes.append((section_index, None, f"notes_image:{index}", x, y + 8, x + column,
                          y + height + 12 + len(caption) * 16))
        y += row.height
    return max(y, body_top + 50) + 13


class _MeasureDrawing:
    def rect(self, *args, **kwargs):
        pass

    circle = line = curve = text = image = rect


@dataclass
class _PageBlock:
    index: int
    kind: str
    contents: object
    start: int
    height: float
    top: float
    scale: float


def _page_layout(project, width, height):
    sections = project["sections"]
    bundles = bundle_lookup(sections)
    pages = [[]]
    top = PAGE_TOP
    limit = height - PAGE_FOOTER
    content_scale = min(1, width / WIDTH)

    def new_page():
        nonlocal top
        pages.append([])
        top = PAGE_TOP

    def place(index, kind, contents, block_height, start=0):
        nonlocal top
        if pages[-1] and top + block_height * content_scale > limit:
            new_page()
        scale = min(content_scale, (limit - PAGE_TOP) / block_height)
        pages[-1].append(_PageBlock(index, kind, contents, start, block_height, top, scale))
        top += block_height * scale + 18

    def place_rows(index, kind, rows, heights, header, empty_height, min_rows_height=0):
        if not rows:
            place(index, kind, rows, empty_height)
            return
        start = 0
        while start < len(rows):
            available = (limit - top) / content_scale - header
            end = start
            used = 0
            while end < len(rows) and max(min_rows_height, used + heights[end]) <= available:
                used += heights[end]
                end += 1
            if end == start:
                if pages[-1]:
                    new_page()
                    continue
                # Keep a single very tall row intact by scaling its whole fragment.
                used = heights[end]
                end += 1
            place(index, kind, rows[start:end], header + max(min_rows_height, used), start)
            start = end
            if start < len(rows):
                new_page()

    def place_detailed(index, rows, connectors, standalone=False):
        if not rows:
            block = _detailed_layout([], bundles, connectors, standalone)
            place(index, "detailed_cable", block, block[-1] + 16)
            return
        start = 0
        while start < len(rows):
            end = start + 1
            block = _detailed_layout(rows[start:end], bundles, connectors, standalone)
            if pages[-1] and top + block[-1] * content_scale > limit:
                new_page()
            while end < len(rows):
                expanded = _detailed_layout(rows[start:end + 1], bundles, connectors, standalone)
                if top + expanded[-1] * content_scale > limit:
                    break
                block = expanded
                end += 1
            place(index, "detailed_cable", block, block[-1], start)
            start = end
            if start < len(rows):
                new_page()

    for index, section in enumerate(sections):
        kind = section["type"]
        if section.get("hidden"):
            continue
        if kind in ("detailed_cable", "pinout_diagram"):
            table = source_index(sections, index, "pinout")
            connections = sections[table]["connections"] if table is not None else []
        if kind == "page_break":
            if pages[-1]:
                new_page()
        elif kind in ("title", "cable"):
            draw_section = _title if kind == "title" else _cable
            size = draw_section(_MeasureDrawing(), section, 0, index, [])
            place(index, kind, section, size)
        elif kind == "wire_bundles":
            rows = list(_bundle_rows(bundles.values()))
            place_rows(index, kind, rows, [row[2] for row in rows], 74, 106)
        elif kind == "bom":
            rows = list(_bom_rows(sections, section["items"]))
            place_rows(index, kind, rows, [row[2] for row in rows], 74, 106)
        elif kind == "pinout":
            rows = section["connections"]
            heights = [max(map(len, _pinout_cells(connection, bundles))) * 18 + 14 for connection in rows]
            place_rows(index, kind, rows, heights, 74, 106)
        elif kind == "pinout_diagram":
            rows = connections
            heights = [max(map(len, _diagram_labels(connection, bundles))) * 18 + 16 for connection in rows]
            place_rows(index, kind, rows, heights, 66, 62)
        elif kind == "detailed_cable":
            assembly = source_index(sections, index, "cable")
            standalone = assembly is None or sections[assembly].get("hidden", False)
            place_detailed(index, _detailed_rows(connections), detailed_connectors(sections, index), standalone)
        elif kind == "notes":
            lines = _lines(section["notes"], 101) if section["notes"] else []
            body_offset = _notes_body_offset(_notes_heading(section))
            # Keep an editable text line above pictures even in an otherwise empty section.
            if section.get("images") and not lines:
                lines.append("")
            max_height = (limit - PAGE_TOP) / content_scale - body_offset - 13
            images = list(_notes_image_rows(section.get("images", []), max_height - 18,
                                            width / WIDTH / content_scale))
            if images and not section["notes"] and pages[-1]:
                first_height = body_offset + 13 + 18 + images[0].height
                if top + first_height * content_scale > limit:
                    new_page()
            heights = [18] * len(lines) + [row.height for row in images]
            place_rows(index, kind, lines + images, heights, body_offset + 13,
                       body_offset + 63, min_rows_height=50)
    if len(pages) > 1 and not pages[-1]:
        pages.pop()
    return pages, bundles


def _draw(make_page, project, layout, width, height, left, top, gap):
    pages, bundles = layout
    version_label = f"Kabal v{VERSION}"
    width_scale = width / WIDTH
    decoration_scale = min(1, width_scale)
    last_block = {block.index: block for blocks in pages for block in blocks}
    boxes = []

    for page_number, blocks in enumerate(pages, start=1):
        page_y = top + (page_number - 1) * (height + gap)
        page = make_page(left, page_y)
        page.rect(0, 0, width, height, WHITE, RULE)
        decoration = page.section(0, 0, width_scale, decoration_scale)
        decoration.rect(20, 20, WIDTH - 40, 6, ACCENT)
        for block in blocks:
            content = page.section(0, block.top, width_scale, block.scale)
            cells = []
            if block.kind == "title":
                _title(content, block.contents, 0, block.index, cells)
            elif block.kind == "cable":
                _cable(content, block.contents, 0, block.index, cells)
            elif block.kind == "wire_bundles":
                _wire_bundles(content, block.contents, 0, block.index, cells, block.start)
            elif block.kind == "bom":
                _bom(content, block.contents, 0, block.index, cells, block.start)
            elif block.kind == "pinout":
                _pinout(content, block.contents, 0, block.index, cells, block.start, bundles)
            elif block.kind == "pinout_diagram":
                _pinout_diagram(content, block.contents, 0, bundles, block.start)
            elif block.kind == "detailed_cable":
                _detailed_cable(content, block.contents, block.index, cells)
            elif block.kind == "notes":
                _notes(content, block.contents, _notes_heading(project["sections"][block.index]),
                       0, block.index, cells, width_scale / block.scale)
            if block is last_block[block.index]:
                content.line(44, block.height, 916, block.height)
                cells.append((block.index, None, "section_break", 44, block.height - 5,
                              916, block.height + 5))
            cells.insert(0, (block.index, None, None, 20, -10, WIDTH - 20, block.height))
            boxes.extend(
                (section, row, field, left + x1 * width_scale, page_y + block.top + y1 * block.scale,
                 left + x2 * width_scale, page_y + block.top + y2 * block.scale)
                for section, row, field, x1, y1, x2, y2 in cells
            )
        if not blocks:
            decoration.text(44, PAGE_TOP / decoration_scale, "Empty drawing", 20, True, ACCENT)
            empty_rule_y = PAGE_TOP / decoration_scale + 38
            decoration.line(44, empty_rule_y, 916, empty_rule_y)
            boxes.append((None, None, "section_break",
                          left + 44 * width_scale, page_y + (empty_rule_y - 5) * decoration_scale,
                          left + 916 * width_scale, page_y + (empty_rule_y + 5) * decoration_scale))
        footer_top = (height - PAGE_FOOTER + 12) / decoration_scale
        decoration.line(44, footer_top, 916, footer_top)
        decoration.text(44, footer_top + 10, "SCHEMATIC • NOT TO SCALE", 12, True, MUTED)
        version_width = len(version_label) * 7.2 * decoration_scale / width_scale
        decoration.text((WIDTH - version_width) / 2, footer_top + 10, version_label, 12, True, MUTED)
        page_label = f"Page {page_number} of {len(pages)}"
        label_width = len(page_label) * 7.2 * decoration_scale / width_scale
        decoration.text(916 - label_width, footer_top + 10, page_label, 12, True, MUTED)
    return boxes


def render_preview(canvas, project):
    """Render paginated sheets and return section and cell bounds in canvas coordinates."""
    width, height = (length * UNITS_PER_MM for length in page_dimensions(project))
    scale = max(1, canvas.winfo_width() - 2 * PAGE_GAP) / width
    layout = _page_layout(project, width, height)
    pages, _ = layout
    # Place editable break markers in the desk gaps, outside printable sheets.
    last_page = {block.index: number for number, page in enumerate(pages, 1) for block in page}
    markers = {}
    boundary = 0
    for index, section in enumerate(project["sections"]):
        if section.get("hidden"):
            continue
        if section["type"] == "page_break":
            markers.setdefault(boundary, []).append(index)
        else:
            boundary = last_page[index]
    gap = PAGE_GAP * max(map(len, markers.values()), default=1) / scale
    desk_width = max(canvas.winfo_width() / scale, width + 2 * PAGE_GAP / scale)
    total_height = len(pages) * height + (len(pages) + 1) * gap
    canvas.delete("!cell_editor")
    # Tk keeps the image names, so keep their Python objects alive until the next render.
    canvas.bundle_images = []
    boxes = _draw(_CanvasDrawing(canvas, scale, scale, canvas.bundle_images).section, project, layout, width, height,
                  (desk_width - width) / 2, gap, gap)
    left = (desk_width - width) / 2
    for boundary, indices in markers.items():
        for row, index in enumerate(indices):
            y = boundary * (height + gap) + row * PAGE_GAP / scale
            center = y * scale + PAGE_GAP / 2
            canvas.create_line(left * scale, center, (left + width) * scale, center,
                               fill=ACCENT, dash=(5, 4))
            x = desk_width * scale / 2
            canvas.create_rectangle(x - 55, center - 10, x + 55, center + 10, fill=DESK, outline="")
            canvas.create_text(x, center, text="PAGE BREAK", fill=ACCENT, font=preview_font(1, 12, True))
            boxes.append((index, None, None, left, y, left + width, y + PAGE_GAP / scale))
    canvas.configure(scrollregion=(0, 0, desk_width * scale, total_height * scale))
    return [
        (section, row, field, x1 * scale, y1 * scale, x2 * scale, y2 * scale)
        for section, row, field, x1, y1, x2, y2 in boxes
    ]


def export_svg(path, project):
    """Write a self-contained SVG of the paginated drawing."""
    drawing = _SvgDrawing()
    title = next((section.get("title") for section in project["sections"] if section["type"] == "title"), None)
    ET.SubElement(drawing.root, "title").text = title or "Cable assembly"
    width_mm, height_mm = page_dimensions(project)
    width, height = width_mm * UNITS_PER_MM, height_mm * UNITS_PER_MM
    layout = _page_layout(project, width, height)
    pages, _ = layout
    total_height = len(pages) * height + (len(pages) - 1) * PAGE_GAP
    if len(pages) > 1:
        drawing.rect(0, 0, width, total_height, DESK)
    _draw(drawing.section, project, layout, width, height, 0, 0, PAGE_GAP)
    drawing.root.attrib.update({
        "viewBox": f"0 0 {width:g} {total_height:g}",
        "width": f"{width_mm:g}mm", "height": f"{total_height / UNITS_PER_MM:g}mm",
    })
    ET.indent(drawing.root)
    Path(path).write_bytes(ET.tostring(drawing.root, encoding="utf-8", xml_declaration=True))

@dataclass
class _PdfDrawing:
    canvas: object
    fonts: tuple
    left: float = 0
    top: float = 0
    sx: float = 1
    sy: float = 1

    def point(self, x, y):
        return self.left + x * self.sx, self.top + y * self.sy

    def image(self, x, y, width, height, record):
        from reportlab.lib.utils import ImageReader
        image = ImageReader(BytesIO(b64decode(record["data"])))
        w, h = _fit_image(record, width * self.sx, height * self.sy)
        cx, cy = self.point(x + width / 2, y + height / 2)
        # The page uses downward Y coordinates, PDF image data uses upward Y.
        self.canvas.saveState()
        self.canvas.translate(cx - w / 2, cy + h / 2)
        self.canvas.scale(1, -1)
        self.canvas.drawImage(image, 0, 0, w, h, mask="auto")
        self.canvas.restoreState()

    def section(self, x, y, scale_x=1, scale_y=1):
        return _PdfDrawing(self.canvas, self.fonts, *self.point(x, y), self.sx * scale_x, self.sy * scale_y)

    def _stroke(self, color, width):
        self.canvas.setStrokeColor(color)
        self.canvas.setLineWidth(width * self.sy)

    def rect(self, x, y, width, height, fill, stroke=""):
        if fill:
            self.canvas.setFillColor(fill)
        if stroke:
            self._stroke(stroke, 1)
        self.canvas.rect(*self.point(x, y), width * self.sx, height * self.sy,
                         fill=int(bool(fill)), stroke=int(bool(stroke)))

    def circle(self, x, y, diameter):
        r = diameter / 2
        self.canvas.setFillColor("#000000")
        self.canvas.circle(*self.point(x + r, y + r), r * self.sy, fill=1, stroke=0)

    def polygon(self, points, fill, stroke):
        path = self.canvas.beginPath()
        path.moveTo(*self.point(*points[0]))
        for point in points[1:]:
            path.lineTo(*self.point(*point))
        path.close()
        self.canvas.setFillColor(fill)
        self._stroke(stroke, 1)
        self.canvas.drawPath(path, fill=1, stroke=1)

    def line(self, x1, y1, x2, y2, color=RULE, width=1):
        self._stroke(color, width)
        self.canvas.line(*self.point(x1, y1), *self.point(x2, y2))

    def curve(self, points, color=INK, width=3):
        self._stroke(color, width)
        self.canvas.bezier(*(v for point in points for v in self.point(*point)))

    def text(self, x, y, value, size=14, bold=False, color=INK):
        self.canvas.setFont(self.fonts[bool(bold)], size * self.sy)
        self.canvas.setFillColor(color)
        self.canvas.drawString(*self.point(x, y + round(size * 0.8)), value)


def export_pdf(path, project):
    """Render the preview layout as individual, physically sized vector sheets."""
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont, TTFError
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.lib.units import mm
    except ImportError as error:
        raise ValueError("PDF export requires ReportLab. In Kabal's Python environment, run "
                         "python -m pip install -r requirements.txt") from error

    # Embed a monospace font so engineering symbols survive printing.
    fonts = ("Courier", "Courier-Bold")
    for regular, bold in (("cour.ttf", "courbd.ttf"), ("DejaVuSansMono.ttf", "DejaVuSansMono-Bold.ttf")):
        try:
            for name in (regular, bold):
                if name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(name, name))
        except TTFError:
            continue
        fonts = (regular, bold)
        break
    w, h = page_dimensions(project)
    width, height = w * UNITS_PER_MM, h * UNITS_PER_MM
    layout = _page_layout(project, width, height)
    pdf = Canvas(str(path), pagesize=(w * mm, h * mm), bottomup=0)
    pdf.setCreator(f"Kabal v{VERSION}")
    pdf.setTitle(next((s["title"] for s in project["sections"] if s["type"] == "title"), "Cable assembly"))

    def make_page(left, top):
        # The preview stacks pages vertically. Each PDF sheet starts at its own origin.
        if top:
            pdf.showPage()
        pdf.scale(mm / UNITS_PER_MM, mm / UNITS_PER_MM)
        pdf.setLineCap(1)
        return _PdfDrawing(pdf, fonts)

    _draw(make_page, project, layout, width, height, 0, 0, 0)
    pdf.save()
