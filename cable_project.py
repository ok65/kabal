"""Cable drawing section defaults and saved project validation."""

import re
from itertools import count


UNITS = ("mm", "cm", "m", "in", "ft")
PAPER_SIZES = {
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
}
ORIENTATIONS = ("portrait", "landscape")
DEFAULT_PAGE = {"size": "A4", "orientation": "portrait"}
DEFAULT_NOTES_TITLE = "ASSEMBLY NOTES"
CONNECTION_FIELDS = ("bundle", "pin_a", "pin_b", "signal", "gauge", "color")
SECTION_NAMES = {
    "title": "Title block",
    "cable": "Cable diagram",
    "pinout": "Pinout table",
    "pinout_diagram": "Pinout diagram",
    "notes": "Notes",
}
SECTION_FIELDS = {
    "title": {"title": "Drawing title", "part_number": "Part number", "revision": "Revision"},
    "notes": {"notes": "Assembly notes", "notes_title": "Notes title"},
}
BUNDLE_FIELDS = ("id", "from", "to", "length", "unit", "jacket")
LEGACY_CABLE_FIELDS = ("connector_a", "connector_b", "length", "unit", "jacket")


def page_dimensions(project):
    """Return the oriented paper dimensions in millimetres."""
    page = project.get("page", DEFAULT_PAGE)
    width, height = PAPER_SIZES[page["size"]]
    return (height, width) if page["orientation"] == "landscape" else (width, height)


def new_bundle(bundle_id, from_end, to_end):
    return {"id": bundle_id, "from": from_end, "to": to_end,
            "length": "", "unit": "mm", "jacket": ""}


def new_end(identifier):
    return {"id": identifier, "connector": "", "notes": "", "position": None}


def new_node(identifier):
    return {"id": identifier, "position": None}


def new_section(kind, *, bundle_id="W1"):
    if kind == "cable":
        return {"type": kind, "ends": [new_end("A"), new_end("B")],
                "nodes": [], "bundles": [new_bundle(bundle_id, "A", "B")]}
    if kind == "pinout":
        return {"type": kind, "connections": []}
    defaults = {"title": "Cable assembly", "revision": "A", "notes_title": DEFAULT_NOTES_TITLE}
    return {"type": kind, **{key: defaults.get(key, "") for key in SECTION_FIELDS.get(kind, {})}}


def bundle_lookup(sections):
    return {
        bundle["id"]: bundle
        for section in sections if section["type"] == "cable"
        for bundle in section["bundles"]
    }


def next_bundle_id(sections):
    existing = bundle_lookup(sections)
    return next(label for number in count(1) if (label := f"W{number}") not in existing)


def _end_label(number):
    label = ""
    while number:
        number, letter = divmod(number - 1, 26)
        label = chr(ord("A") + letter) + label
    return label


def next_end_id(ends):
    existing = {end["id"] for end in ends}
    return next(label for number in count(1) if (label := _end_label(number)) not in existing)


def next_node_id(nodes):
    existing = {node["id"] for node in nodes}
    return next(label for number in count(1) if (label := f"N{number}") not in existing)


def _text_fields(record, fields, error):
    if not isinstance(record, dict) or any(not isinstance(record.get(key), str) for key in fields):
        raise ValueError(error)
    return {key: record[key] for key in fields}


def _records(value, error):
    if not isinstance(value, list):
        raise ValueError(error)
    return value


def _section_kind(section):
    kind = section.get("type") if isinstance(section, dict) else None
    if not isinstance(kind, str) or kind not in SECTION_NAMES:
        raise ValueError("The project contains an unknown section.")
    return kind


def _validate_position(position, point):
    if position is None:
        return None
    if not isinstance(position, list) or len(position) != 2 or any(
        type(coordinate) is not int or coordinate < 0 for coordinate in position
    ):
        raise ValueError(f"{point} must have a position with two nonnegative integers.")
    return position.copy()


def _validate_end(record):
    end = _text_fields(record, ("id", "connector"), "The cable diagram contains an invalid connector.")
    notes = record.get("notes", "")
    if not isinstance(notes, str):
        raise ValueError(f"Connector {end['id']} has invalid notes.")
    position = _validate_position(record.get("position"), f"Connector {end['id']}")
    return {**end, "notes": notes, "position": position}


def _validate_node(record):
    node = _text_fields(record, ("id",), "The cable diagram contains an invalid node.")
    position = _validate_position(record.get("position"), f"Node {node['id']}")
    return {**node, "position": position}


def _upgrade_legacy(sections):
    upgraded = []
    cable_count = 0
    kinds = [_section_kind(section) for section in sections]
    bundle_id = "W1" if "cable" in kinds else ""
    for kind, section in zip(kinds, sections):
        if kind == "cable":
            values = _text_fields(section, LEGACY_CABLE_FIELDS, "The cable diagram contains invalid text.")
            cable_count += 1
            bundle_id = f"W{cable_count}"
            cable = new_section(kind, bundle_id=bundle_id)
            cable["ends"][0]["connector"] = values["connector_a"]
            cable["ends"][1]["connector"] = values["connector_b"]
            cable["bundles"][0].update(length=values["length"], unit=values["unit"], jacket=values["jacket"])
            upgraded.append(cable)
        elif kind == "pinout":
            rows = _records(section.get("wires"), "The project contains an invalid pinout table.")
            connections = [
                _text_fields(row, CONNECTION_FIELDS[1:], "The project contains an invalid pinout connection.")
                for row in rows
            ]
            upgraded.append({"type": kind, "connections": [
                {"bundle": bundle_id, **connection} for connection in connections
            ]})
        else:
            upgraded.append(section)
    return upgraded


def _validate_sections(sections):
    result = []
    bundle_ids = set()
    for section in sections:
        kind = _section_kind(section)
        if kind == "notes" and "notes_title" not in section:
            section = {**section, "notes_title": DEFAULT_NOTES_TITLE}
        checked = {"type": kind, **_text_fields(
            section, SECTION_FIELDS.get(kind, {}), f"The {SECTION_NAMES[kind].lower()} contains invalid text."
        )}
        if kind == "cable":
            ends = [
                _validate_end(end)
                for end in _records(section.get("ends"), "The cable diagram contains invalid connectors.")
            ]
            end_ids = {end["id"] for end in ends}
            if len(end_ids) != len(ends) or any(not re.fullmatch(r"[A-Z]+", label) for label in end_ids):
                raise ValueError("Cable diagram connectors must have unique letter IDs.")
            nodes = [
                _validate_node(node)
                for node in _records(section.get("nodes", []), "The cable diagram contains invalid nodes.")
            ]
            node_ids = {node["id"] for node in nodes}
            if len(node_ids) != len(nodes) or any(not re.fullmatch(r"N[1-9][0-9]*", label) for label in node_ids):
                raise ValueError("Cable diagram nodes must have unique N IDs.")
            point_ids = end_ids | node_ids
            bundles = [
                _text_fields(bundle, BUNDLE_FIELDS, "The cable diagram contains an invalid bundle.")
                for bundle in _records(section.get("bundles"), "The cable diagram contains invalid bundles.")
            ]
            for bundle in bundles:
                label = bundle["id"]
                if label in bundle_ids or not re.fullmatch(r"W[1-9][0-9]*", label):
                    raise ValueError("Cable bundles must have unique W IDs.")
                if bundle["from"] == bundle["to"] or {bundle["from"], bundle["to"]} - point_ids:
                    raise ValueError(f"Bundle {label} must connect two different connectors or nodes in its cable diagram.")
                if bundle["unit"] not in UNITS:
                    raise ValueError(f"Bundle {label} has an invalid length unit.")
                bundle_ids.add(label)
            checked.update(ends=ends, nodes=nodes, bundles=bundles)
        elif kind == "pinout":
            checked["connections"] = [
                _text_fields(row, CONNECTION_FIELDS, "The project contains an invalid pinout connection.")
                for row in _records(section.get("connections"), "The project contains an invalid pinout table.")
            ]
        result.append(checked)

    for section in result:
        if section["type"] == "pinout":
            for connection in section["connections"]:
                label = connection["bundle"]
                if label and label not in bundle_ids:
                    raise ValueError(f"A pinout connection references unknown bundle {label}.")
    return result


def parse_project(data):
    if not isinstance(data, dict) or type(data.get("version")) is not int:
        raise ValueError("This file is not a cable project.")
    version = data["version"]
    if version == 1:
        title = {key: data.get(key, "") for key in SECTION_FIELDS["title"]}
        cable = {key: data.get(key, "") for key in LEGACY_CABLE_FIELDS}
        sections = [{"type": "title", **title}, {"type": "cable", **cable},
                    {"type": "pinout", "wires": data.get("wires")}]
        if data.get("notes"):
            sections.append({"type": "notes", "notes": data["notes"]})
    elif version in (2, 3) and isinstance(data.get("sections"), list):
        sections = data["sections"]
    else:
        raise ValueError("This cable project format is not supported.")
    page = data.get("page", DEFAULT_PAGE)
    if not isinstance(page, dict):
        raise ValueError("The project contains invalid page settings.")
    size, orientation = page.get("size"), page.get("orientation")
    if not isinstance(size, str) or size not in PAPER_SIZES or orientation not in ORIENTATIONS:
        raise ValueError("The project contains an unsupported paper size or orientation.")
    return {
        "page": {"size": size, "orientation": orientation},
        "sections": _validate_sections(_upgrade_legacy(sections) if version < 3 else sections),
    }
