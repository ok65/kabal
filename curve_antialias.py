"""Rasterize antialiased Bézier strokes for the Tk drawing preview."""

from functools import lru_cache
from math import ceil, floor, hypot, sqrt
from struct import pack
from zlib import compress, crc32


def _polyline(points):
    start, first_control, second_control, end = points
    length = sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(points, points[1:]))
    curvature = max(
        hypot(a[0] - 2 * b[0] + c[0], a[1] - 2 * b[1] + c[1])
        for a, b, c in zip(points, points[1:], points[2:])
    )
    # The second-derivative bound keeps the chord error below an eighth of a
    # pixel. Short chords also keep each stroke's pixel search area small.
    intervals = max(1, ceil(sqrt(6 * curvature)), ceil(length / 10))
    vertices = [start]
    for step in range(1, intervals):
        t = step / intervals
        u = 1 - t
        a, b, c, d = u**3, 3 * u * u * t, 3 * u * t * t, t**3
        vertices.append((
            a * start[0] + b * first_control[0] + c * second_control[0] + d * end[0],
            a * start[1] + b * first_control[1] + c * second_control[1] + d * end[1],
        ))
    vertices.append(end)
    return vertices


def _png_chunk(kind, payload):
    return pack(">I", len(payload)) + kind + payload + pack(">I", crc32(kind + payload))


@lru_cache(maxsize=128)
def antialiased_curve(points, width, color):
    """Return the pixel origin and transparent PNG for a round-capped stroke."""
    vertices = _polyline(points)
    edge_radius = width / 2 + 0.5
    edge_radius_squared = edge_radius**2
    max_alpha = min(255, round(255 * width))
    left = floor(min(x for x, _ in vertices) - edge_radius)
    right = ceil(max(x for x, _ in vertices) + edge_radius)
    top = floor(min(y for _, y in vertices) - edge_radius)
    bottom = ceil(max(y for _, y in vertices) + edge_radius)
    columns, rows = right - left, bottom - top
    stride = columns * 4 + 1
    # The leading zero in each scanline selects PNG's unfiltered row format.
    pixels = bytearray(stride * rows)
    rgb = bytes.fromhex(color.removeprefix("#"))

    for (x1, y1), (x2, y2) in zip(vertices, vertices[1:]):
        x_start = floor(min(x1, x2) - edge_radius)
        x_stop = ceil(max(x1, x2) + edge_radius)
        y_start = floor(min(y1, y2) - edge_radius)
        y_stop = ceil(max(y1, y2) + edge_radius)
        dx, dy = x2 - x1, y2 - y1
        length_squared = dx * dx + dy * dy
        reciprocal_length = 1 / length_squared if length_squared else 0
        for y in range(y_start, y_stop):
            offset = (y - top) * stride + 1 + (x_start - left) * 4
            py = y + 0.5 - y1
            for x in range(x_start, x_stop):
                px = x + 0.5 - x1
                along = (px * dx + py * dy) * reciprocal_length
                if along <= 0:
                    ox, oy = px, py
                elif along >= 1:
                    ox, oy = px - dx, py - dy
                else:
                    ox, oy = px - along * dx, py - along * dy
                distance_squared = ox * ox + oy * oy
                if distance_squared < edge_radius_squared:
                    alpha = min(max_alpha, round(255 * (edge_radius - sqrt(distance_squared))))
                    if alpha > pixels[offset + 3]:
                        pixels[offset:offset + 3] = rgb
                        pixels[offset + 3] = alpha
                offset += 4

    header = pack(">IIBBBBB", columns, rows, 8, 6, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", header)
           + _png_chunk(b"IDAT", compress(pixels, level=1)) + _png_chunk(b"IEND", b""))
    return left, top, png
