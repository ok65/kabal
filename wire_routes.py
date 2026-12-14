"""Routing geometry for the detailed cable drawing."""


WIRE_SPACING = 10  # Centreline clearance in drawing units, about 2.2 mm on A4.
BUNDLE_LEFT, BUNDLE_RIGHT = 355, 605


def bend_lanes(intervals):
    """Share horizontal space between bends whose vertical ranges overlap.

    Intervals follow the wire order in the middle of the drawing. Bends in
    opposite directions can cross, so plan their lanes independently.
    """
    lanes = [(0, 1)] * len(intervals)
    for direction in (-1, 1):
        ranges = sorted((min(a, b), max(a, b), i) for i, (a, b) in enumerate(intervals)
                        if (b - a) * direction > 0)
        group = []
        bottom = 0
        for low, high, i in ranges:
            if group and low >= bottom + WIRE_SPACING:
                _assign_lanes(lanes, group, direction)
                group = []
            group.append(i)
            bottom = max(bottom, high)
        _assign_lanes(lanes, group, direction)
    return lanes


def _assign_lanes(lanes, group, direction):
    # Heading down, the lower wire must turn first. Heading up, the upper one must.
    for rank, i in enumerate(sorted(group, reverse=direction > 0)):
        lanes[i] = (rank, len(group))


def staggered_bend(x_start, y_start, x_end, y_end, index, count):
    """Round each turn, reserving extra lane spacing for the curved shoulders."""
    span = x_end - x_start
    pitch = min(WIRE_SPACING * 2.6, (span - 24) / max(1, count - 1))
    spread = pitch * (count - 1)
    radius = min(36, (span - spread) / 2)
    center = (x_start + x_end - spread) / 2 + index * pitch
    return ((center - radius, y_start), (center + radius * 0.6, y_start),
            (center - radius * 0.6, y_end), (center + radius, y_end))


def bundle_outline(routes, padding=7):
    """Shade only the common straight run between the two fan-out bends."""
    spans = [route[2] for route in routes if route]
    if not spans:
        return ()
    left = max(BUNDLE_LEFT, *(start[0] for start, end in spans))
    right = min(BUNDLE_RIGHT, *(end[0] for start, end in spans))
    if left >= right:
        return ()
    heights = [start[1] for start, end in spans]
    top, bottom = min(heights) - padding, max(heights) + padding
    return ((left, top), (right, top), (right, bottom), (left, bottom))
