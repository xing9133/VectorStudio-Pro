"""Conservative cardinal line/arrow silhouettes for diagram candidates."""

import cv2
import numpy as np


def match_flow(active):
    """Return (kind, local geometry, thickness) or None, not semantic connectivity."""
    h, w = active.shape
    vertical = h > w
    plane = active.T if vertical else active
    minor, major = plane.shape
    if major < 44:
        return None
    if 3 <= minor <= 16 and major >= 9 * minor and np.mean(plane) >= 0.98:
        points = [(0, minor / 2), (major, minor / 2)]
        return "line", _orient(points, major, vertical=vertical, flip=False), minor
    if not (13 <= minor and 2.7 * minor <= major):
        return None
    candidates = []
    for flip in (False, True):
        result = _arrow(plane[:, ::-1] if flip else plane)
        if result is not None:
            candidates.append(_orient(result, major, vertical=vertical, flip=flip))
    if len(candidates) != 1:
        return None
    return "arrow", candidates[0], 0


def _orient(points, major, *, vertical, flip):
    result = []
    for x, y in points:
        x = major - x if flip else x
        result.append((y, x) if vertical else (x, y))
    return result


def _arrow(plane):
    minor, major = plane.shape
    widths = np.count_nonzero(plane, axis=0)
    if not np.all(widths):
        return None
    shaft = int(round(float(np.median(widths[:round(major * 0.5)]))))
    if not (3 <= shaft <= 16 and 0.12 * minor <= shaft <= 0.46 * minor):
        return None
    widening = np.flatnonzero(widths >= max(shaft + 3, round(0.67 * minor)))
    if not len(widening):
        return None
    root = int(widening[0])
    if not (0.53 * major <= root <= 0.85 * major and
            0.48 * minor <= major - root <= 1.4 * minor and
            widths[root] >= 0.82 * minor and widths[-1] <= max(3, round(0.3 * minor))):
        return None
    mid = minor // 2
    top = (minor - shaft) // 2
    bottom = top + shaft - 1
    points = [(0, top), (root, top), (root, 0), (major - 1, mid),
              (root, minor - 1), (root, bottom), (0, bottom)]
    model = np.zeros(plane.shape, dtype=np.uint8)
    cv2.fillPoly(model, [np.asarray(points, dtype=np.int32)], 1)
    fitted = model.astype(bool)
    if np.count_nonzero(fitted & plane) / np.count_nonzero(fitted | plane) < 0.91:
        return None
    # Model used integer pixel centers; SVG geometry uses image-edge coordinates.
    return [(x + 0.5, y + 0.5) for x, y in points]
