"""Derive purchasing quantities from the drawing without modifying its sections."""

from decimal import Decimal
import re

from cable_project import DEFAULT_CABLE_TYPE, bundle_lookup


_METRES = {"mm": Decimal("0.001"), "cm": Decimal("0.01"), "m": 1,
           "in": Decimal("0.0254"), "ft": Decimal("0.3048")}
_NO_PART = {"", "flying leads", "flying lead", "no connector", "none", "bare wires"}


def _gauge(text):
    text = " ".join(text.split())
    awg = re.fullmatch(r"(?:awg\s*(\d+)|(\d+)\s*awg)", text, re.I)
    if awg:
        return f"{awg[1] or awg[2]} AWG"
    metric = re.fullmatch(r"(\d+(?:[.,]\d+)?|[.,]\d+)\s*mm(?:²|2|\^2)", text, re.I)
    if metric:
        area = format(Decimal(metric[1].replace(",", ".")), "f")
        if "." in area:
            area = area.rstrip("0").rstrip(".")
        return f"{area} mm²"
    return text


def _length(bundle):
    text = bundle.get("length", "").strip()
    # Length is an editable string. Treat incomplete entries as unknown during edits.
    if not re.fullmatch(r"(?:\d{1,15}(?:\.\d{0,8})?|\.\d{1,8})", text):
        return None
    return Decimal(text) * _METRES[bundle["unit"]] or None


def _summarise(groups, unit):
    for name, entries in groups.values():
        total = sum((amount for _, amount in entries if amount), Decimal(0))
        qty = format(total, "f")
        if "." in qty:
            qty = qty.rstrip("0").rstrip(".")
        if any(not amount for _, amount in entries):
            qty = f"{qty} + TBD" if total else "TBD"
        refs = dict.fromkeys(ref for ref, _ in entries)
        yield dict(description=name, part_number="", quantity=qty,
                   unit=unit, references=", ".join(refs))


def automatic_items(sections):
    """Count one cut per populated pinout row, including one cut for a bridged wire."""
    cables = [s for s in sections if s["type"] == "cable"]
    bundles = bundle_lookup(cables)
    wires, parts = {}, {}
    used = set()

    def add_cut(bundle, gauge):
        jacket = " ".join(bundle.get("jacket", "").split()) or DEFAULT_CABLE_TYPE
        key = gauge.casefold(), jacket.casefold()
        name = f"Wire, {gauge}" if gauge else "Wire (gauge unspecified)"
        name += f", {jacket}"
        _, cuts = wires.setdefault(key, (name, []))
        cuts.append((bundle.get("id", "Unassigned"), _length(bundle)))

    for section in sections:
        if section["type"] != "pinout":
            continue
        for row in section["connections"]:
            pins = (row["pin_a"].strip(), row["pin_b"].strip())
            if not any(pins):
                continue
            used.add(row["bundle"])
            if any(pin.upper() == "NC" for pin in pins):
                continue
            add_cut(bundles.get(row["bundle"], {}), _gauge(row["gauge"]))

    for section in cables:
        for bundle in section["bundles"]:
            if bundle["id"] not in used and (bundle["length"].strip() or
                                              bundle["jacket"].strip() not in ("", DEFAULT_CABLE_TYPE)):
                add_cut(bundle, "")
        for end in section["ends"]:
            name = " ".join(end["connector"].split())
            key = name.casefold()
            if key in _NO_PART or re.search(r"\bferrules?\b", key):
                continue
            _, quantities = parts.setdefault(key, (name, []))
            quantities.append((end["id"], 1))

    return [*_summarise(wires, "m"), *_summarise(parts, "pcs")]
