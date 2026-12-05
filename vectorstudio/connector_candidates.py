"""Suggest paired endpoint associations without modifying source geometry."""

import math


def _endpoints(shape):
    y, x, _, _, kind, _, stroke, points = shape
    if kind == "line":
        local = points
    elif kind == "arrow":
        start, end = points[0], points[-1]
        local = [((start[0] + end[0]) / 2, (start[1] + end[1]) / 2), points[3]]
    else:
        return None
    absolute = [(x + dx, y + dy) for dx, dy in local]
    axis = int(abs(absolute[1][1] - absolute[0][1]) > abs(absolute[1][0] - absolute[0][0]))
    sign = 1 if absolute[1][axis] > absolute[0][axis] else -1
    return absolute, axis, sign, stroke


def suggest_links(shapes):
    """Return only pairs with exactly one facing shape for each endpoint."""
    nodes = [(idx, shape) for idx, shape in enumerate(shapes, 1)
             if shape[4] in {"rect", "circle", "ellipse"}]
    links = {}
    for idx, shape in enumerate(shapes, 1):
        geometry = _endpoints(shape)
        if geometry is None:
            continue
        (start, finish), axis, sign, stroke = geometry
        near = _neighbors(nodes, start, axis, -sign, stroke)
        far = _neighbors(nodes, finish, axis, sign, stroke)
        if len(near) == 1 and len(far) == 1 and near[0] != far[0]:
            links[idx] = near[0], far[0]
    return links


def _neighbors(nodes, endpoint, axis, travel, stroke):
    matched = []
    for idx, (y, x, w, h, kind, _, _, _) in nodes:
        size = (w, h)
        center = (x + w / 2, y + h / 2)
        offset = abs(endpoint[1 - axis] - center[1 - axis]) / (size[1 - axis] / 2)
        if offset > 0.55:
            continue
        radius = size[axis] / 2
        if kind != "rect":
            radius *= math.sqrt(1 - offset**2)
        boundary = center[axis] - travel * radius
        gap = (boundary - endpoint[axis]) * travel
        max_gap = min(14, max(6, 0.16 * min(w, h), 1.5 * stroke))
        if 1 <= gap <= max_gap:
            matched.append(idx)
            if len(matched) == 2:
                break
    return matched
