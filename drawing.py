"""Vector cable drawings shared by the desktop preview and SVG export."""

from collections import deque
from dataclasses import dataclass
from pathlib import Path
from textwrap import wrap
from tkinter import PhotoImage
from xml.etree import ElementTree as ET

from cable_project import DEFAULT_NOTES_TITLE, bundle_lookup, page_dimensions
from curve_antialias import antialiased_curve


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


def preview_font(scale, size=14, bold=False):
    return "Courier New", -max(1, round(size * scale)), "bold" if bold else "normal"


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

    def line(self, x1, y1, x2, y2, color=RULE, width=1):
        self.canvas.create_line(
            self.x + x1 * self.scale_x, self.y + y1 * self.scale_y,
            self.x + x2 * self.scale_x, self.y + y2 * self.scale_y,
            fill=color, width=width * self.scale_y,
        )

    def curve(self, points):
        coordinates = tuple((self.x + x * self.scale_x, self.y + y * self.scale_y) for x, y in points)
        left, top, png = antialiased_curve(coordinates, 3 * self.scale_y, INK)
        image = PhotoImage(master=self.canvas, data=png, format="png")
        self.bundle_images.append(image)
        self.canvas.create_image(left, top, anchor="nw", image=image)

    def text(self, x, y, value, size=14, bold=False, color=INK):
        self.canvas.create_text(
            self.x + x * self.scale_x, self.y + y * self.scale_y, text=value, anchor="nw", fill=color,
            font=preview_font(self.scale_y, size, bold),
        )


class _SvgDrawing:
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

    def line(self, x1, y1, x2, y2, color=RULE, width=1):
        ET.SubElement(self.root, "line", x1=f"{x1 * self.scale_x:g}", y1=f"{y1 * self.scale_y:g}",
                      x2=f"{x2 * self.scale_x:g}", y2=f"{y2 * self.scale_y:g}",
                      stroke=color, **{"stroke-width": f"{width * self.scale_y:g}"})

    def curve(self, points):
        start, *controls = [(x * self.scale_x, y * self.scale_y) for x, y in points]
        tail = " ".join(f"{x:g},{y:g}" for x, y in controls)
        ET.SubElement(self.root, "path", d=f"M {start[0]:g},{start[1]:g} C {tail}",
                      stroke=INK, fill="none",
                      **{"stroke-width": f"{3 * self.scale_y:g}", "stroke-linecap": "round"})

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


def title_edit_height(title):
    return 3 + len(_lines(title or "Drawing title", 41)) * 32


def _title(drawing, section, top, section_index, boxes):
    title = _lines(section.get("title") or "Drawing title", 41)
    part = _lines(section.get("part_number"), 15)
    revision = _lines(section.get("revision"), 15)
    bottom = top + max(60 + len(title) * 32, 73 + (len(part) + len(revision)) * 18)
    part_top = top + 19
    revision_top = top + 44 + len(part) * 18
    drawing.text(44, top, "CABLE ASSEMBLY DRAWING", 13, True, ACCENT)
    _write_lines(drawing, 44, top + 31, title, TITLE_SIZE, True, INK if section.get("title") else MUTED)
    drawing.line(765, top, 765, bottom - 20)
    drawing.text(780, top + 1, "PART NUMBER", 12, True, MUTED)
    _write_lines(drawing, 780, part_top, part, color=INK if section.get("part_number") else MUTED)
    drawing.text(780, top + 26 + len(part) * 18, "REVISION", 12, True, MUTED)
    _write_lines(drawing, 780, revision_top, revision, color=INK if section.get("revision") else MUTED)
    boxes.extend((
        (section_index, None, "section:title", 44, top + 30, 44 + TITLE_EDIT_WIDTH,
         top + 30 + title_edit_height(section.get("title"))),
        (section_index, None, "section:part_number", 780, part_top - 1, 916, part_top + len(part) * 18 + 2),
        (section_index, None, "section:revision", 780, revision_top - 1, 916, revision_top + len(revision) * 18 + 2),
    ))
    return bottom


def _end_fields(end):
    return [
        (key, _lines(end.get(key), 22) if end.get(key) else [label])
        for key, label in (("connector", "Connector type"), ("notes", "Notes"))
    ]


def _network_layout(ends, junctions, bundles, top):
    adjacency = {point["id"]: [] for point in (*ends, *junctions)}
    for bundle in bundles:
        start, finish = bundle["from"], bundle["to"]
        adjacency[start].append(finish)
        adjacency[finish].append(start)

    heights = {
        end["id"]: END_HEADER + sum(10 + len(lines) * 18 for _, lines in _end_fields(end))
        for end in ends
    }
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
    y = _network(drawing, ends, junctions, bundles, top + 40, section_index, boxes)
    if bundles:
        y += 7
        for label, x in (("BUNDLE", 44), ("LENGTH", 190), ("UNIT", 318), ("JACKET / CABLE TYPE", 390)):
            drawing.text(x, y, label, 12, True, MUTED)
        y += 20
        for bundle in bundles:
            name, start, finish = bundle["id"], bundle["from"], bundle["to"]
            route = _lines(f"{name}  {start} → {finish}", 15)
            fields = [(key, left, right, _lines(bundle.get(key), limit)) for key, left, right, limit in (
                ("length", 190, 314, 12), ("unit", 318, 386, 6), ("jacket", 390, 916, 59),
            )]
            height = max(len(route), *(len(lines) for _, _, _, lines in fields)) * 18 + 10
            _write_lines(drawing, 52, y + 6, route, bold=True, color=ACCENT)
            boxes.append((section_index, None, f"bundle:{name}", 44, y, 187, y + height))
            for key, left, right, lines in fields:
                _write_lines(drawing, left, y + 6, lines, color=INK if bundle.get(key) else MUTED)
                boxes.append((section_index, None, f"bundle:{name}:{key}", left, y, right, y + height))
            y += height + 4
    return y + 10


def _pinout_cells(connection):
    return [[connection.get("bundle") or "—"],
            *(_lines(connection.get(key), limit) for _, key, _, limit in TABLE_COLUMNS[1:])]


def _pinout(drawing, connections, top, section_index, boxes, row_start):
    drawing.text(44, top, "PINOUT TABLE", 13, True, ACCENT)
    table_top = top + 25
    drawing.rect(44, table_top, 872, 35, INK)
    for label, _, x, _ in TABLE_COLUMNS:
        drawing.text(x + 12, table_top + 10, label, 13, True, WHITE)
    body_top = y = table_top + 35
    for offset_index, connection in enumerate(connections):
        row_index = row_start + offset_index
        bundle_id = connection.get("bundle")
        cells = _pinout_cells(connection)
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
    if connections:
        for _, _, x, _ in TABLE_COLUMNS[1:]:
            drawing.line(x, body_top, x, y)
    else:
        drawing.text(56, y + 8, "No connections defined.", 14, color=MUTED)
        y += 32
    drawing.rect(44, body_top, 872, y - body_top, "", RULE)
    return y + 14


def _diagram_labels(connection, bundles):
    start, finish = (connection.get(key, "") for key in ("pin_a", "pin_b"))
    bundle_id = connection.get("bundle", "")
    bundle = bundles.get(bundle_id)
    left = _lines(f"{bundle['from']}: {start or '—'}" if bundle else start, 13)
    right = _lines(f"{bundle['to']}: {finish or '—'}" if bundle else finish, 13)
    caption = " · ".join(value for value in (bundle_id, connection.get("signal")) if value)
    signal = _lines(caption, 45) if caption else []
    return left, right, signal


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
        x1 = 196 if start.strip().upper() == "NC" else 172
        x2 = 764 if finish.strip().upper() == "NC" else 788
        colour = WIRE_COLORS.get(connection.get("color", "").strip().lower(), ACCENT)
        if colour == WHITE:
            colour = RULE
        drawing.line(x1, center_y, x2, center_y, colour)
        for x in (x1, x2):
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


def _notes_heading(section):
    return _lines(section.get("notes_title") or DEFAULT_NOTES_TITLE, 108)


def _notes_body_offset(heading):
    return len(heading) * 17 + 7


def _notes(drawing, lines, heading, top, section_index, boxes):
    muted = not lines
    if muted:
        lines = ["—"]
    body_top = top + _notes_body_offset(heading)
    bottom = body_top + max(56, len(lines) * 18 + 6)
    _write_lines(drawing, 44, top, heading, 13, True, ACCENT)
    _write_lines(drawing, 44, body_top, lines, color=MUTED if muted else INK)
    boxes.append((section_index, None, "section:notes_title", 44, top, 916, body_top - 1))
    boxes.append((section_index, None, "section:notes", 44, body_top - 1, 916, bottom))
    return bottom + 7


class _MeasureDrawing:
    def rect(self, *args):
        pass

    circle = line = curve = text = rect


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
    source = next((section for section in sections if section["type"] == "pinout"), None)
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

    for index, section in enumerate(sections):
        kind = section["type"]
        if kind in ("title", "cable"):
            draw_section = _title if kind == "title" else _cable
            size = draw_section(_MeasureDrawing(), section, 0, index, [])
            place(index, kind, section, size)
        elif kind == "pinout":
            source = section
            rows = section["connections"]
            heights = [max(map(len, _pinout_cells(connection))) * 18 + 14 for connection in rows]
            place_rows(index, kind, rows, heights, 74, 106)
        elif kind == "pinout_diagram":
            rows = source["connections"] if source else []
            heights = [max(map(len, _diagram_labels(connection, bundles))) * 18 + 16 for connection in rows]
            place_rows(index, kind, rows, heights, 66, 62)
        elif kind == "notes":
            lines = _lines(section["notes"], 101) if section["notes"] else []
            body_offset = _notes_body_offset(_notes_heading(section))
            place_rows(index, kind, lines, [18] * len(lines), body_offset + 13,
                       body_offset + 63, min_rows_height=50)
    return pages, bundles


def _draw(drawing, project, layout, width, height, left, top, gap):
    pages, bundles = layout
    count = sum(len(section["connections"]) for section in project["sections"] if section["type"] == "pinout")
    count_label = "connection" if count == 1 else "connections"
    width_scale = width / WIDTH
    decoration_scale = min(1, width_scale)
    last_block = {block.index: block for blocks in pages for block in blocks}
    boxes = []

    for page_number, blocks in enumerate(pages, start=1):
        page_y = top + (page_number - 1) * (height + gap)
        page = drawing.section(left, page_y)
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
            elif block.kind == "pinout":
                _pinout(content, block.contents, 0, block.index, cells, block.start)
            elif block.kind == "pinout_diagram":
                _pinout_diagram(content, block.contents, 0, bundles, block.start)
            elif block.kind == "notes":
                _notes(content, block.contents, _notes_heading(project["sections"][block.index]),
                       0, block.index, cells)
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
        if not project["sections"]:
            decoration.text(44, PAGE_TOP / decoration_scale, "Empty drawing", 20, True, ACCENT)
            empty_rule_y = PAGE_TOP / decoration_scale + 38
            decoration.line(44, empty_rule_y, 916, empty_rule_y)
            boxes.append((None, None, "section_break",
                          left + 44 * width_scale, page_y + (empty_rule_y - 5) * decoration_scale,
                          left + 916 * width_scale, page_y + (empty_rule_y + 5) * decoration_scale))
        footer_top = (height - PAGE_FOOTER + 12) / decoration_scale
        decoration.line(44, footer_top, 916, footer_top)
        decoration.text(44, footer_top + 10, "SCHEMATIC • NOT TO SCALE", 12, True, MUTED)
        decoration.text(420, footer_top + 10, f"{count} {count_label}", 12, True, MUTED)
        page_label = f"Page {page_number} of {len(pages)}"
        label_width = len(page_label) * 7.2 * decoration_scale / width_scale
        decoration.text(916 - label_width, footer_top + 10, page_label, 12, True, MUTED)
    return boxes


def render_preview(canvas, project):
    """Render paginated sheets and return section and cell bounds in canvas coordinates."""
    width, height = (length * UNITS_PER_MM for length in page_dimensions(project))
    scale = max(1, canvas.winfo_width() - 2 * PAGE_GAP) / width
    gap = PAGE_GAP / scale
    desk_width = max(canvas.winfo_width() / scale, width + 2 * gap)
    layout = _page_layout(project, width, height)
    pages, _ = layout
    total_height = len(pages) * height + (len(pages) + 1) * gap
    canvas.delete("!cell_editor")
    # Tk keeps the image names, so keep their Python objects alive until the next render.
    canvas.bundle_images = []
    boxes = _draw(_CanvasDrawing(canvas, scale, scale, canvas.bundle_images), project, layout, width, height,
                  (desk_width - width) / 2, gap, gap)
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
    _draw(drawing, project, layout, width, height, 0, 0, PAGE_GAP)
    drawing.root.attrib.update({
        "viewBox": f"0 0 {width:g} {total_height:g}",
        "width": f"{width_mm:g}mm", "height": f"{total_height / UNITS_PER_MM:g}mm",
    })
    ET.indent(drawing.root)
    Path(path).write_bytes(ET.tostring(drawing.root, encoding="utf-8", xml_declaration=True))
