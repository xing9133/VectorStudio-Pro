"""Candidate-only recognition for hollow arrowheads between known colored nodes."""

from dataclasses import dataclass
from itertools import combinations

import cv2
import numpy as np


@dataclass(frozen=True)
class Arrow:
    origin: int
    target: int
    tail: tuple[int, int]
    shoulder_a: tuple[int, int]
    shoulder_b: tuple[int, int]
    stem_end: tuple[int, int]
    tip: tuple[int, int]
    stroke: int
    color: str

    @property
    def bounds(self):
        points = self.tail, self.shoulder_a, self.shoulder_b, self.tip
        x, y = zip(*points)
        pad = self.stroke / 2
        return min(x)-pad, min(y)-pad, max(x)+pad, max(y)+pad

    @property
    def path(self):
        return (f"M{self.tail[0]},{self.tail[1]} L{self.stem_end[0]},{self.stem_end[1]} "
                f"M{self.shoulder_a[0]},{self.shoulder_a[1]} L{self.tip[0]},{self.tip[1]} "
                f"L{self.shoulder_b[0]},{self.shoulder_b[1]} Z")


def _support(distance, a, b, tolerance):
    x1, y1 = a
    x2, y2 = b
    n = max(abs(x2-x1), abs(y2-y1)) + 1
    x = np.rint(np.linspace(x1, x2, n)).astype(int)
    y = np.rint(np.linspace(y1, y2, n)).astype(int)
    return float(np.mean(distance[y, x] <= tolerance))


def _match(mask, center, stroke):
    """Fit an axis-aligned stem, crossbar and two genuinely supported hollow wings."""
    height, length = mask.shape
    d = cv2.distanceTransform(1-mask, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    best = None
    radius = min(4, max(2, stroke//2 + 1))
    for middle in range(max(0, center-4), min(height, center+5)):
        if d[middle, 0] > radius + 1:
            continue
        earliest, latest = max(17, round(0.31*length)), min(length-10, round(0.88*length))
        for root in range(earliest, latest):
            column = np.any(mask[:, root-1:root+2], axis=1)
            if not column[middle]:
                continue
            low, high = middle, middle
            while low > 0 and column[low-1]:
                low -= 1
            while high+1 < height and column[high+1]:
                high += 1
            width = high-low+1
            if not (max(14, 3*stroke) <= width <= min(76, round(0.7*length)) and
                    abs((low+high)/2-middle) <= 3 and
                    0.52*width <= length-1-root <= 1.65*width):
                continue
            a, b = (root, low+stroke//2), (root, high-stroke//2)
            mid = (a[1]+b[1])//2
            if _support(d, (1, middle), (root, mid), radius) < 0.94:
                continue
            for tip_x in range(length-5, length):
                tip = (tip_x, mid)
                wing = min(_support(d, a, tip, radius), _support(d, b, tip, radius))
                if wing < 0.92:
                    continue
                # The head must actually be hollow, not an arrow of another class.
                fill = np.zeros(mask.shape, dtype=np.uint8)
                cv2.fillConvexPoly(fill, np.asarray([a, b, tip], dtype=np.int32), 1)
                eroded = cv2.erode(fill, np.ones((stroke+3, stroke+3), np.uint8)).astype(bool)
                if np.count_nonzero(eroded) < 8 or np.mean(mask[eroded]) > 0.18:
                    continue
                fit = wing - 0.01*abs(middle-center) - 0.004*(length-1-tip_x)
                if best is None or fit > best[0]:
                    best = (fit, (0, middle), a, b, (root, mid), tip)
    return best


def _profile(shape, axis):
    y, x, w, h, kind, _, stroke, style = shape
    starts, sizes = (x, y), (w, h)
    other = 1-axis
    return (starts[axis], starts[axis]+sizes[axis], starts[other]+sizes[other]/2,
            sizes[other], kind, stroke, style["stroke"])


def _edge_delta(kind, offset, orth_size, axial_size):
    return axial_size*abs(offset)/orth_size if kind == "diamond" else 0.0


def recover_attached(rgb, shapes):
    nodes = [(index, node) for index, node in enumerate(shapes, 1)
             if node[4] in {"rect", "rounded_rect", "diamond"} and isinstance(node[7], dict)]
    if len(nodes) > 120:
        return []
    arrows = []
    for (i0, first), (j0, second) in combinations(nodes, 2):
        for axis in (0, 1):
            i, j = i0, j0
            left, right = _profile(first, axis), _profile(second, axis)
            if left[0] > right[0]:
                left, right = right, left
                i, j = j, i
            ls, le, lm, lw, lk, lstroke, color = left
            rs, re, rm, rw, rk, rstroke, right_color = right
            if abs(lm-rm) > min(16, 0.13*min(lw,rw)):
                continue
            samples = np.asarray([tuple(bytes.fromhex(value[1:])) for value in (color, right_color)],
                                 dtype=np.int16)
            if np.max(np.ptp(samples, axis=0)) > 32:
                continue
            ink = np.median(samples, axis=0)
            orth = round((lm+rm)/2)
            start = int(round(le-_edge_delta(lk, orth-lm, lw, le-ls)))
            stop = int(round(rs+_edge_delta(rk, orth-rm, rw, re-rs)))
            if not 32 <= stop-start <= 420:
                continue
            # Do not propose an arrow through a third recognized node.
            if any(a < stop and b > start and abs(m-orth) <= thick/2
                   for k, node in nodes if k not in (i,j)
                   for a, b, m, thick, *_ in [_profile(node, axis)]):
                continue
            gutter = min(45, max(17, round((stop-start)*0.30)))
            oriented = rgb if axis == 0 else rgb.transpose(1,0,2)
            a, b = max(0, orth-gutter), min(oriented.shape[0], orth+gutter+1)
            cut = oriented[a:b, start:stop+1]
            mask = (np.max(np.abs(cut-ink), axis=2) < 65).astype(np.uint8)
            thickness = max(2, int(round((lstroke+rstroke)/2)))
            forward = _match(mask, orth-a, thickness)
            reverse = _match(mask[:, ::-1], orth-a, thickness)
            if (forward is None) == (reverse is None):
                continue
            result = forward or reverse
            points = []
            for x, y in result[1:]:
                x, y = (start+x if forward else stop-x), a+y
                points.append((x,y) if axis == 0 else (y,x))
            arrows.append(Arrow(i if forward else j, j if forward else i,
                                *points, thickness, color))
    return arrows
