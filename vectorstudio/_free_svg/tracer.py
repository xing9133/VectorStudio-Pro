"""Trace a PNG to editable SVG colour faces, true holes and continuous
seams using the input PNG. Optional native gradients require a spatial fit to the PNG.
"""


import argparse
import bisect
import heapq
import io
import itertools
import os
import re
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import resvg_py
from PIL import Image
from scipy import ndimage as ndi
from scipy import sparse
from scipy.optimize import least_squares
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from scipy.special import ndtr
from skimage.color import deltaE_ciede2000
from skimage.measure import find_contours, label
from skimage.morphology import h_minima
from skimage.segmentation import watershed

from .edit_groups import svg_path_data as _skia_path_data
from .microtexture import finish_microtexture, render_rgba, with_microtexture_review
from .opaque_faces import finish_opaque_faces
from .paint_metrics import face_ownership, paint_errors as _paint_errors, paint_score as _paint_score, to_hex
from .svg_metadata import EDIT_FACE_COUNT


NS = "{http://www.w3.org/2000/svg}"
# Changes recorded during one PNG fit, including calls through the conservative
# partitioner. Separate concurrent traces never share a decision or counters.
_PAINT_REVIEW = ContextVar("trace_paint_review", default=None)

# Geometry, colour sampling, and symbol helpers.


def _edges(faces, nf):
    """4 邻接区域对 + 共享边界长度"""
    a = faces[:, :-1].ravel()
    b = faces[:, 1:].ravel()
    c = faces[:-1, :].ravel()
    d = faces[1:, :].ravel()
    A = np.concatenate([a, c])
    B = np.concatenate([b, d])
    m = A != B
    A = A[m]
    B = B[m]
    lo = np.minimum(A, B).astype(np.int64)
    hi = np.maximum(A, B).astype(np.int64)
    key = lo * (nf + 2) + hi
    uk, cnt = np.unique(key, return_counts=True)
    return (uk // (nf + 2)).astype(np.int32), (uk % (nf + 2)).astype(np.int32), cnt


def merge_rd(
    faces,
    rgb,
    nf,
    target=None,
    lam=None,
    lam2=None,
    trace=None,
    shape_alpha=0.0,
    protect=None,
    sigma=None,
    rmse=None,
    slope_stop=None,
    thin=None,
    thin_pen=8.0,
    obj_cost=None,
):
    """按精确 SSE 增量做贪心凝聚合并。

    合并代价（三通道求和）：
        ΔSSE(a,b) = |S_a|²/n_a + |S_b|²/n_b − |S_a+S_b|²/(n_a+n_b)

    停止条件：
        target  合并到剩余 N 个区域
        lam2    使用 ΔSSE / 共享边界长度（推荐）
        lam     使用绝对 SSE（兼容旧结果）
        trace   记录合并过程曲线

    排序键与判据保持一致，避免漏掉长边界、低单位代价的合并。"""
    t0 = time.time()
    flat = faces.ravel()
    f64 = rgb.astype(np.float64)
    n_arr = np.bincount(flat, minlength=nf + 1).astype(np.float64)
    s_arr = np.stack(
        [
            np.bincount(flat, weights=f64[..., k].ravel(), minlength=nf + 1)
            for k in range(3)
        ],
        1,
    )
    q_arr = np.stack(
        [
            np.bincount(flat, weights=(f64[..., k] ** 2).ravel(), minlength=nf + 1)
            for k in range(3)
        ],
        1,
    )
    ea, eb, elen = _edges(faces, nf)

    n_ = n_arr.tolist()
    s0 = s_arr[:, 0].tolist()
    s1 = s_arr[:, 1].tolist()
    s2 = s_arr[:, 2].tolist()
    q0 = q_arr[:, 0].tolist()
    q1 = q_arr[:, 1].tolist()
    q2 = q_arr[:, 2].tolist()
    n_[0] = 0.0
    # 把长度也转成 Python 标量，热循环里不碰 numpy
    el = elen.tolist()

    def sse(i):
        n = n_[i]
        if n <= 0.0:
            return 0.0
        a0, a1, a2 = s0[i], s1[i], s2[i]
        return (q0[i] - a0 * a0 / n) + (q1[i] - a1 * a1 / n) + (q2[i] - a2 * a2 / n)

    def sse2(i, j):
        n = n_[i] + n_[j]
        if n <= 0.0:
            return 0.0
        a0 = s0[i] + s0[j]
        a1 = s1[i] + s1[j]
        a2 = s2[i] + s2[j]
        return (
            ((q0[i] + q0[j]) - a0 * a0 / n)
            + ((q1[i] + q1[j]) - a1 * a1 / n)
            + ((q2[i] + q2[j]) - a2 * a2 / n)
        )

    parent = list(range(nf + 1))

    def find(x):
        p = parent
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    nbr = {}  # 邻接（集合）
    blen = {}  # 共享边界长度，(小,大) -> 像素数
    heap = []
    ap = heap.append
    for a_, b_, l_ in zip(ea.tolist(), eb.tolist(), el):
        if a_ == b_:
            continue
        nbr.setdefault(a_, set()).add(b_)
        nbr.setdefault(b_, set()).add(a_)
        k = (a_, b_) if a_ < b_ else (b_, a_)
        blen[k] = blen.get(k, 0) + l_

    # ★★「软保护」：细结构与非细结构之间的合并代价放大 thin_pen 倍，
    #   细↔细 之间不惩罚。
    #   为什么不用「硬保护」（protect）：硬保护让细区域完全不参与合并，
    #   于是 8,000 个孤立碎片各自保持错误颜色，实测 SSIM −15.6‰。
    #   软保护只阻止「细丝被周围大色块吞掉」这一件事，而细丝彼此之间
    #   照常合并 —— 于是每一条细丝成为一个完整的、颜色正确的对象。
    _thin = thin
    _tpen = float(thin_pen)

    def crit(i, j):
        k = (i, j) if i < j else (j, i)
        sl = blen.get(k, 0)
        d = sse2(i, j) - sse(i) - sse(j)
        if sl <= 0:
            return d
        c = d / sl if shape_alpha >= 0.999 else d / (sl**shape_alpha)
        if _thin is not None and _tpen > 1.0 and (_thin[i] != _thin[j]):
            c *= _tpen
        return c

    if obj_cost is not None:
        # ★★ 按对象计费：目标 = Σ SSE + λ·(区域数)
        #   合并 A,B 的收益是「少一个对象」= λ，代价是「误差涨 ΔSSE」，
        #   所以只有在 ΔSSE < λ 时才值得合。
        #   判据必须用【绝对 ΔSSE】，不能再除边界长度 —— 除长度等于
        #   「每单位边界换多少误差」，那是纯保真的说法，没有对象成本的概念。
        def crit(i, j):  # noqa: F811
            d = sse2(i, j) - sse(i) - sse(j)
            if _thin is not None and _tpen > 1.0 and (_thin[i] != _thin[j]):
                d *= _tpen
            return d

        stop = float(obj_cost)
    elif sigma is not None:

        def crit(i, j):  # noqa: F811
            n = n_[i] + n_[j]
            return sse2(i, j) / n if n > 0 else 0.0

        stop = 3.0 * float(sigma) * float(sigma)
    else:
        stop = lam2

    # rmse 模式：全局质量目标，一个数决定一切。
    #  约束「整幅图平均每像素色差 ≤ rmse」，在此约束下尽可能多合并。
    #  acc = ΣΔSSE ⇒ sqrt(acc/npix/3) 就是单通道 RMSE（Lab ΔE 量纲）。
    #  ⇒ 判据 acc > 3·rmse²·npix。rmse 单位 [ΔE]，JND ≈ 2.3。
    #   为什么它天然自适应而单一 σ 阈值不行：
    #    简单图（大色块）要并很多次、丢掉很多小区域，误差才累积到 2；
    #    复杂图（密集纹理）并几次就到 2，于是自动保留更多区域。
    #    「度」由图像自身的信息量决定，与图是什么类型无关 —— 这正是
    #    「复杂的图区域多、简单的图区域少」的机制，不需要分类器。
    _budget = (
        3.0 * float(rmse) * float(rmse) * float(faces.size)
        if rmse is not None
        else None
    )

    _srec = []  # [(cnt, mse, parent 快照)]

    # 受保护的区域（图元）不参与合并：既不入堆，也不被别人的合并吞掉。
    #  这样 <circle> 才能活到输出阶段。
    _prot = protect
    for a_, b_ in zip(ea.tolist(), eb.tolist()):
        if a_ == b_:
            continue
        if _prot is not None and (_prot[a_] or _prot[b_]):
            continue
        ap((crit(a_, b_), a_, b_))
    heapq.heapify(heap)

    cnt = nf
    merges = 0
    npix = float(faces.size)
    acc = 0.0
    if trace is not None:
        trace.append((nf, 0.0))
    mark = nf >> 1
    _sm = int(nf * 0.8)  # 斜率采样更密：每 0.8 倍一档
    pop = heapq.heappop
    push = heapq.heappush

    while heap:
        cost, a_, b_ = pop(heap)
        ra, rb = find(a_), find(b_)
        if ra == rb:
            continue
        if _prot is not None and (_prot[ra] or _prot[rb]):
            continue
        c = crit(ra, rb)
        if c > cost + 1e-9:
            push(heap, (c, ra, rb))
            continue
        if stop is not None and c > stop:
            break
        if target is not None and cnt <= target:
            break
        real = sse2(ra, rb) - sse(ra) - sse(rb)
        if _budget is not None and acc + real > _budget:
            break
        acc += real
        oa, ob = n_[ra], n_[rb]
        if oa < ob:
            ra, rb = rb, ra
            oa, ob = ob, oa
        parent[rb] = ra
        n_[ra] = oa + ob
        s0[ra] += s0[rb]
        s1[ra] += s1[rb]
        s2[ra] += s2[rb]
        q0[ra] += q0[rb]
        q1[ra] += q1[rb]
        q2[ra] += q2[rb]
        n_[rb] = 0.0
        s0[rb] = s1[rb] = s2[rb] = 0.0
        q0[rb] = q1[rb] = q2[rb] = 0.0
        sa = nbr.setdefault(ra, set())
        sb = nbr.setdefault(rb, set())
        for t in sb:
            if t != ra:
                if _prot is not None and _prot[t]:
                    continue
                nbr.setdefault(t, set()).discard(rb)
                nbr.setdefault(t, set()).add(ra)
                k1 = (rb, t) if rb < t else (t, rb)
                L1 = blen.pop(k1, 0)
                if L1:
                    k2 = (ra, t) if ra < t else (t, ra)
                    blen[k2] = blen.get(k2, 0) + L1
                rt = find(t)
                if rt != ra:
                    push(heap, (crit(ra, rt), ra, rt))
        sa |= sb
        sa.discard(ra)
        sa.discard(rb)
        nbr[rb] = set()
        cnt -= 1
        merges += 1
        if trace is not None:
            while cnt <= mark and mark >= 2:
                trace.append((cnt, acc / npix))
                mark >>= 1
        # 边际收益：每减半记一档，斜率已进平台就退回上一档
        if slope_stop is not None and cnt <= _sm and _sm >= 4:
            while cnt <= _sm and _sm >= 8:
                _srec.append((cnt, acc / npix, parent.copy()))
                _sm = int(_sm * 0.8)
            if len(_srec) >= 2:
                _n0, _m0, _p0 = _srec[-2]
                _n1, _m1, _p1 = _srec[-1]
                if _n0 > _n1 > 0 and _m1 > 1e-12:
                    _sl = (np.log(_m1) - np.log(max(_m0, 1e-12))) / (
                        np.log(_n1) - np.log(_n0)
                    )
                    if os.environ.get("HV_DEBUG"):
                        print(
                            f"    [slope] {_n0}->{_n1} mse {_m0:.3g}->{_m1:.3g} "
                            f"sl={_sl:.2f}",
                            flush=True,
                        )
                    if _sl > -float(slope_stop):
                        parent = _p0  # 退回斜率尚合格的那一档
                        cnt = _n0
                        break

    root = np.array([find(i) for i in range(nf + 1)], np.int64)
    root[0] = 0
    uniq, inv = np.unique(root, return_inverse=True)
    remap = np.zeros(len(uniq), np.int32)
    remap[uniq > 0] = np.arange(1, int((uniq > 0).sum()) + 1)
    newfaces = remap[inv[faces]].astype(np.int32)
    if os.environ.get("HV_DEBUG"):
        print(
            f"    [merge] {nf} -> {cnt} 并 {merges}  {time.time() - t0:.1f}s",
            flush=True,
        )
    return newfaces, int(newfaces.max()), merges


def _unit(v):
    n = (v[0] * v[0] + v[1] * v[1]) ** 0.5
    return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)


def _bez(p0, p1, p2, p3, t):
    """三次贝塞尔在参数 t 处的值"""
    mt = 1.0 - t
    a = mt * mt * mt
    b = 3 * mt * mt * t
    c = 3 * mt * t * t
    d = t * t * t
    return (
        a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
        a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1],
    )


def _fit_cubic(P, i0, i1, t0, t1):
    """用固定端点 + 给定切向做最小二乘，求两个控制点的手柄长度"""
    p0, p3 = P[i0], P[i1]
    n = i1 - i0
    if n < 1:
        return None
    # 弦长参数化
    u = [0.0] * (n + 1)
    for k in range(1, n + 1):
        d = (
            (P[i0 + k][0] - P[i0 + k - 1][0]) ** 2
            + (P[i0 + k][1] - P[i0 + k - 1][1]) ** 2
        ) ** 0.5
        u[k] = u[k - 1] + d
    if u[-1] <= 1e-12:
        return None
    u = [x / u[-1] for x in u]

    c00 = c01 = c11 = x0 = x1 = 0.0
    for k in range(n + 1):
        t = u[k]
        mt = 1.0 - t
        b0 = mt * mt * mt
        b1 = 3 * mt * mt * t
        b2 = 3 * mt * t * t
        b3 = t * t * t
        a1 = (t0[0] * b1, t0[1] * b1)
        a2 = (t1[0] * b2, t1[1] * b2)
        tmp = (
            P[i0 + k][0] - (p0[0] * (b0 + b1) + p3[0] * (b2 + b3)),
            P[i0 + k][1] - (p0[1] * (b0 + b1) + p3[1] * (b2 + b3)),
        )
        c00 += a1[0] * a1[0] + a1[1] * a1[1]
        c01 += a1[0] * a2[0] + a1[1] * a2[1]
        c11 += a2[0] * a2[0] + a2[1] * a2[1]
        x0 += a1[0] * tmp[0] + a1[1] * tmp[1]
        x1 += a2[0] * tmp[0] + a2[1] * tmp[1]
    det = c00 * c11 - c01 * c01
    if abs(det) < 1e-12:
        al = be = (((p3[0] - p0[0]) ** 2 + (p3[1] - p0[1]) ** 2) ** 0.5) / 3.0
    else:
        al = (x0 * c11 - x1 * c01) / det
        be = (c00 * x1 - c01 * x0) / det
    seg = ((p3[0] - p0[0]) ** 2 + (p3[1] - p0[1]) ** 2) ** 0.5
    lo = seg / 12.0
    hi = seg * 0.5  # 手柄上限 = 弦长一半
    al = min(max(al, lo), hi)
    be = min(max(be, lo), hi)
    # 两段手柄之和不得超过弦长，否则曲线会 S 形自交
    if al + be > seg:
        k_ = seg / (al + be)
        al *= k_
        be *= k_
    return (
        (p0[0] + t0[0] * al, p0[1] + t0[1] * al),
        (p3[0] + t1[0] * be, p3[1] + t1[1] * be),
    )


def _max_err(P, i0, i1, c1, c2, tol):
    worst = -1.0
    wi = i0
    n = i1 - i0
    for k in range(1, n):
        t = k / n
        q = _bez(P[i0], c1, c2, P[i1], t)
        d = ((q[0] - P[i0 + k][0]) ** 2 + (q[1] - P[i0 + k][1]) ** 2) ** 0.5
        if d > worst:
            worst = d
            wi = i0 + k
    return worst, wi


def _resample(P, step=1.5):
    """按弧长等距离重采样折线 —— 曲线拟合的必要前置。

    为什么必须做
    ------------
    格点边界是「走一格、拐个弯」的序列，顶点间距 1px 且方向只取 8 个值。
    直接在上面拟合，最小二乘会被大量重复方向拉偏，端点切向也是错的。
    等距重采样把这个「台阶序列」变成「均匀采样的曲线」，
    之后的角点检测和贝塞尔拟合才有意义。
    """
    n = len(P)
    if n < 2:
        return list(P)
    seg = []
    tot = 0.0
    for i in range(n - 1):
        d = ((P[i + 1][0] - P[i][0]) ** 2 + (P[i + 1][1] - P[i][1]) ** 2) ** 0.5
        seg.append(d)
        tot += d
    if tot < 1e-9:
        return [P[0], P[-1]]
    m = max(2, int(round(tot / step)) + 1)
    out = [P[0]]
    acc = 0.0
    j = 0
    for t in range(1, m - 1):
        target = tot * t / (m - 1)
        while j < len(seg) - 1 and acc + seg[j] < target:
            acc += seg[j]
            j += 1
        r = (target - acc) / seg[j] if seg[j] > 1e-12 else 0.0
        r = min(max(r, 0.0), 1.0)
        out.append(
            (
                P[j][0] + (P[j + 1][0] - P[j][0]) * r,
                P[j][1] + (P[j + 1][1] - P[j][1]) * r,
            )
        )
    out.append(P[-1])
    return out


def _corner_idx(P, thresh_deg=28.0, span=2):
    """角点下标：用跨 span 点的切向夹角判定，不在单步上判（台阶会全是角）。"""
    n = len(P)
    if n < 2 * span + 1:
        return []
    import math

    out = []
    for i in range(span, n - span):
        a, b = P[i - span], P[i + span]
        v1 = (P[i][0] - a[0], P[i][1] - a[1])
        v2 = (b[0] - P[i][0], b[1] - P[i][1])
        l1 = math.hypot(*v1)
        l2 = math.hypot(*v2)
        if l1 < 1e-9 or l2 < 1e-9:
            continue
        c = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
        c = max(-1.0, min(1.0, c))
        if math.degrees(math.acos(c)) > thresh_deg:
            out.append(i)
    # 合并过近的角点（同一个角会连续命中）
    merged = []
    for i in out:
        if not merged or i - merged[-1] > span:
            merged.append(i)
    return merged


def fit_piecewise(P, tol, corner_deg=28.0, step=1.5):
    """角点感知的分段拟合：平滑段内用三次贝塞尔，角点保持折点。

    流程：等距重采样 → 角点检测 → 按角点切段 → 段内 RDP → 段内贝塞尔。
    段间保持折点，避免曲线跨角点鼓出。"""
    n = len(P)
    if n < 2:
        return []
    if n == 2:
        return [("L", P[1][0], P[1][1])]
    Q = _resample(P, step)
    if len(Q) < 3:
        return [("L", P[-1][0], P[-1][1])]
    ci = [0] + _corner_idx(Q, corner_deg) + [len(Q) - 1]
    closed = (
        len(Q) > 4 and abs(Q[0][0] - Q[-1][0]) < 1e-9 and abs(Q[0][1] - Q[-1][1]) < 1e-9
    )
    if closed:
        x0_, y0_ = Q[0]
        far, far_d = 1, -1.0
        for m_ in range(1, len(Q) - 1):
            dm = (Q[m_][0] - x0_) ** 2 + (Q[m_][1] - y0_) ** 2
            if dm > far_d:
                far_d, far = dm, m_
        ci.append(far)
    ci = sorted(set(ci))
    out = []
    for k in range(len(ci) - 1):
        seg = Q[ci[k] : ci[k + 1] + 1]
        if len(seg) < 2:
            continue
        if len(seg) == 2:
            if abs(seg[1][0] - seg[0][0]) > 1e-9 or abs(seg[1][1] - seg[0][1]) > 1e-9:
                out.append(("L", seg[1][0], seg[1][1]))
            continue
        Pp = [(float(a), float(b)) for a, b in seg]
        if len(Pp) < 3:
            for t in range(1, len(Pp)):
                out.append(("L", Pp[t][0], Pp[t][1]))
            continue
        out.extend(fit_curve(Pp, tol))
    return out


def fit_curve(P, tol, depth=0):
    """把一条折线拟合成 L / C 混合。返回 [(cmd, ...), ...]，端点为原首尾点不变。

    ★ 这是本轮唯一能同时降字节和提 SSIM 的改动：像素台阶在 1× 渲染下是锯齿，
      每条边界要一个顶点/像素；而曲线把 20-30 个台阶压成 2-3 段，
      既平滑（SSIM 偏爱平滑边缘）又短。
    """
    n = len(P) - 1
    if n < 1:
        return []
    p0, p3 = P[0], P[-1]
    d = ((p3[0] - p0[0]) ** 2 + (p3[1] - p0[1]) ** 2) ** 0.5
    # 近乎直线：直接 L
    if n <= 2 or d < 1e-9:
        return [("L", p3[0], p3[1])]
    maxdev = 0.0
    for k in range(1, n):
        x, y = P[k]
        cross = abs((p3[0] - p0[0]) * (y - p0[1]) - (p3[1] - p0[1]) * (x - p0[0])) / d
        if cross > maxdev:
            maxdev = cross
    if maxdev <= tol * 0.7:
        return [("L", p3[0], p3[1])]

    # 端点切向：用前/后若干点估计
    t0 = _unit((P[min(1, n)][0] - p0[0], P[min(1, n)][1] - p0[1]))
    t1 = _unit((p3[0] - P[n - 1][0], p3[1] - P[n - 1][1]))
    fit = _fit_cubic(P, 0, n, t0, (-t1[0], -t1[1]))
    if fit is None:
        return [("L", p3[0], p3[1])]
    c1, c2 = fit
    err, wi = _max_err(P, 0, n, c1, c2, tol)
    if err <= tol or depth >= 5 or wi <= 0 or wi >= n:
        if err <= tol or depth >= 5:
            return [("C", c1[0], c1[1], c2[0], c2[1], p3[0], p3[1])]
    a = fit_curve(P[: wi + 1], tol, depth + 1)
    b = fit_curve(P[wi:], tol, depth + 1)
    return a + b


def interior_median(pixels):
    """Per-channel median of RGB samples selected inside a filled region."""
    return np.median(pixels, axis=0)


def hexcolor(rgb):
    return "#" + bytes(np.rint(np.clip(rgb, 0, 255)).astype(np.uint8)).hex()


def fit_ink_ring(points, smooth=0.45, tol=0.18):
    ring = np.vstack([points, points[0]])
    dist = np.r_[0, np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1))]
    size = max(12, round(dist[-1] / 0.32))
    arc = np.linspace(0, dist[-1], size, endpoint=False)
    xy = np.column_stack([np.interp(arc, dist, c) for c in ring.T])
    xy = ndi.gaussian_filter1d(
        xy, smooth * size / max(dist[-1], 0.1), axis=0, mode="wrap"
    )
    xy = np.vstack([xy, xy[0]])
    pieces = np.linspace(0, size, max(3, int(np.ceil(dist[-1] / 14))) + 1, dtype=int)
    commands = []
    for left, right in itertools.pairwise(pieces):
        commands += fit_piecewise(
            xy[left : right + 1].tolist(), tol, corner_deg=42, step=0.42
        )
    return Curve(tuple(xy[0]), [(c[0], tuple(c[1:])) for c in commands])


def path_loop(points, smooth=0.45, tol=0.18):
    return fit_ink_ring(points, smooth, tol).data() + " Z"


def filleted_polygon(vertices, radius):
    """Replace each corner by a tangent circular arc with the same radius."""
    incoming = np.roll(vertices, 1, axis=0) - vertices
    outgoing = np.roll(vertices, -1, axis=0) - vertices
    lengths = np.linalg.norm(outgoing, axis=1)
    incoming /= np.roll(lengths, 1)[:, None]
    outgoing /= lengths[:, None]
    cosine = np.einsum("ij,ij->i", incoming, outgoing).clip(-1, 1)
    trim = 1 / np.tan(np.arccos(cosine) / 2)
    radius = min(radius, 0.98 * np.min(lengths / (trim + np.roll(trim, -1))))
    enter = vertices + incoming * (radius * trim)[:, None]
    leave = vertices + outgoing * (radius * trim)[:, None]
    sweep = (incoming[:, 1] * outgoing[:, 0] - incoming[:, 0] * outgoing[:, 1]) > 0
    commands = []
    for i in range(len(vertices)):
        commands.append(("A", (radius, radius, 0, 0, int(sweep[i]), *leave[i])))
        commands.append(("L", tuple(enter[(i + 1) % len(vertices)])))
    return Curve(tuple(enter[0]), commands)


def connector_sections(contour, axis):
    """Cross sections of a single measured silhouette in its longitudinal frame."""
    normal = np.array([-axis[1], axis[0]])
    u, v = contour @ axis, contour @ normal
    end_u, end_v = np.roll(u, -1), np.roll(v, -1)
    stations = np.linspace(u.min(), u.max(), 65)[1:-1]
    centers, widths = [], []
    for t in stations:
        cross = (u > t) != (end_u > t)
        values = v[cross] + (t - u[cross]) * (end_v[cross] - v[cross]) / (
            end_u[cross] - u[cross]
        )
        if len(values) < 2:
            return None
        centers.append((values.min() + values.max()) / 2)
        widths.append(np.ptp(values))
    return u, np.asarray(centers), np.asarray(widths), stations


def fit_connector(alpha, contour, offset, *, error_limit=0.115, local=False):
    """Try a single straight arrow or terminal bar; validate the head and tail separately."""
    y, x = np.nonzero(alpha > 0.5)
    if len(x) < 12 or len(contour) < 8:
        return None
    cloud = np.column_stack((x + 0.5, y + 0.5))
    axis = np.linalg.eigh(np.cov(cloud.T))[1][:, -1]
    sec = connector_sections(contour, axis)
    if sec is None:
        return None
    u, centers, widths, ts = sec
    if np.ptp(u) < (1.0 if local else 1.55) * widths.max():
        return None
    if widths[:24].max() > widths[-24:].max():
        axis = -axis
        sec = connector_sections(contour, axis)
        if sec is None:
            return None
        u, centers, widths, ts = sec
    shaft = slice(5, 26) if local and np.ptp(u) < 2 * widths.max() else slice(6, 35)
    slope, intercept = np.polyfit(ts[shaft], centers[shaft], 1)
    if np.max(abs(centers[shaft] - (ts[shaft] * slope + intercept))) > 0.65:
        return None
    axis = axis + slope * np.array([-axis[1], axis[0]])
    axis /= np.linalg.norm(axis)
    normal = np.array([-axis[1], axis[0]])
    sec = connector_sections(contour, axis)
    if sec is None:
        return None
    u, centers, widths, ts = sec
    length = np.ptp(u)
    stem = np.median(widths[shaft])
    span = widths.max()
    if (
        stem < 0.8
        or span < 1.65 * stem
        or np.ptp(widths[shaft]) > max(0.9, stem * 0.35)
    ):
        return None
    center = np.median(centers[shaft])
    if np.max(abs(centers[shaft] - center)) > max(0.48, 0.17 * stem):
        return None
    head = np.flatnonzero(widths > stem + 0.40 * (span - stem))
    if len(head) == 0 or ts[head[0]] < u.min() + (0.34 if local else 0.52) * length:
        return None
    origin = axis * u.min() + normal * center
    # A bar stays broad up to the distal end, while an arrow tapers to a point.
    is_bar = widths[-1] > 0.67 * span
    depth = (u.max() - ts[head[0]]) if is_bar else (u.max() - ts[widths.argmax()])
    depth = np.clip(depth, 1.0, (0.68 if local else 0.48) * length)
    yy, xx = np.where(ndi.binary_dilation(alpha > 0.20, iterations=3))
    pixels = np.column_stack((xx + 0.5, yy + 0.5)) - origin
    px, py = pixels @ axis, pixels @ normal
    val = alpha[yy, xx]

    # Parameterize in a local frame; the source can point in any direction.
    def polygon(p):
        total_length, stem_width, head_width, head_length, notch = p[3:8]
        if is_bar:
            return np.array(
                [
                    [0, -stem_width / 2],
                    [total_length - head_length, -stem_width / 2],
                    [total_length - head_length, -head_width / 2],
                    [total_length, -head_width / 2],
                    [total_length, head_width / 2],
                    [total_length - head_length, head_width / 2],
                    [total_length - head_length, stem_width / 2],
                    [0, stem_width / 2],
                ]
            )
        return np.array(
            [
                [0, -stem_width / 2],
                [total_length - head_length + notch, -stem_width / 2],
                [total_length - head_length, -head_width / 2],
                [total_length, 0],
                [total_length - head_length, head_width / 2],
                [total_length - head_length + notch, stem_width / 2],
                [0, stem_width / 2],
            ]
        )

    initial = np.array(
        [
            0.0,
            0.0,
            0.0,
            length,
            stem,
            span,
            depth,
            0.0 if is_bar else 0.14 * depth,
            0.48,
            1.0,
        ]
    )
    scale = max(0.65, 0.25 * stem)
    lower = np.array(
        [
            -1.8,
            -scale,
            -0.08,
            length - 3,
            max(0.65, 0.60 * stem),
            0.72 * span,
            max(0.6, 0.45 * depth),
            -0.10 * depth,
            0.30,
            0.78,
        ]
    )
    upper = np.array(
        [
            1.8,
            scale,
            0.08,
            length + 3,
            1.5 * stem,
            1.45 * span,
            min(length * (0.72 if local else 0.5), depth * 1.8 + 1),
            0.60 * depth,
            0.76,
            1.25,
        ]
    )
    if np.any(lower >= upper):
        return None
    active = np.ones(10, dtype=bool)
    active[7] = not is_bar
    # Integrate the longitudinal extent at a given transverse offset against
    # a separable Gaussian. This uses fractional coverage from the PNG.
    quad, weights = np.polynomial.legendre.leggauss(8)

    def residual(q):
        p = initial.copy()
        p[active] = q
        (
            dx,
            dy,
            angle,
            total_length,
            stem_width,
            head_width,
            head_length,
            notch,
            blur,
            gain,
        ) = p
        co, si = np.cos(angle), np.sin(angle)
        u_pixel = (px - dx) * co + (py - dy) * si
        v_pixel = -(px - dx) * si + (py - dy) * co

        def cdf_u(x):
            return ndtr((x - u_pixel) / blur)

        def cdf_v(y):
            return ndtr((y - v_pixel) / blur)

        if is_bar:
            joint = cdf_u(total_length - head_length)
            pred = (joint - cdf_u(0)) * (
                cdf_v(stem_width / 2) - cdf_v(-stem_width / 2)
            ) + (cdf_u(total_length) - joint) * (
                cdf_v(head_width / 2) - cdf_v(-head_width / 2)
            )
        else:
            pred = np.zeros_like(u_pixel)
            for lo, hi, wing in [
                (-head_width / 2, -stem_width / 2, True),
                (-stem_width / 2, 0, False),
                (0, stem_width / 2, False),
                (stem_width / 2, head_width / 2, True),
            ]:
                a = np.maximum(-4.5, (lo - v_pixel) / blur)
                b = np.minimum(4.5, (hi - v_pixel) / blur)
                ix = b > a
                half = (b[ix] - a[ix]) / 2
                z = (a[ix] + b[ix])[:, None] / 2 + half[:, None] * quad
                v = np.abs(v_pixel[ix, None] + blur * z)
                right = total_length - head_length * 2 * v / head_width
                left = (
                    total_length
                    - head_length
                    + notch
                    - notch
                    * (v - stem_width / 2)
                    / max(0.01, (head_width - stem_width) / 2)
                    if wing
                    else 0.0
                )
                integral = ndtr((right - u_pixel[ix, None]) / blur) - ndtr(
                    (left - u_pixel[ix, None]) / blur
                )
                pred[ix] += (
                    half
                    * ((integral * np.exp(-0.5 * z * z)) @ weights)
                    / np.sqrt(2 * np.pi)
                )
        return gain * pred - val

    sol = least_squares(
        residual,
        np.clip(initial[active], lower[active], upper[active]),
        bounds=(lower[active], upper[active]),
        max_nfev=45,
    )
    p = initial.copy()
    p[active] = sol.x
    if not sol.success or p[5] < 1.6 * p[4] or p[6] >= (0.72 if local else 0.5) * p[3]:
        return None
    for zone in [px < 2.5, px > length - depth - 2, np.ones(len(px), bool)]:
        if not zone.any() or np.sqrt(np.mean(sol.fun[zone] ** 2)) > error_limit:
            return None
    dx, dy, angle = p[:3]
    stem_width = p[4]
    co, si = np.cos(angle), np.sin(angle)
    basis = np.stack([co * axis + si * normal, -si * axis + co * normal])
    vertices = polygon(p) @ basis + origin + dx * axis + dy * normal + offset
    # Subpixel corners are weakly identified by RGB. A small stroke-relative
    # fillet leaves a visible flat end; its size is an export style choice.
    curve = filleted_polygon(vertices, (0.18 if is_bar else 0.14) * stem_width)
    return choose_corner_model(
        vertices,
        curve,
        alpha,
        offset,
        tail_pair=None if is_bar else (0, 6),
        keep_unresolved=not local,
    )


def extract_ink(img, outlines=None, modeled=None):
    r, g, b = img.astype("int16").transpose(2, 0, 1)
    seed = (r < 80) & (g < 110) & (b < 140) & (b - r > 32) & (b - g > 12)
    groups, _ = ndi.label(ndi.binary_dilation(seed, iterations=1))
    removed = np.zeros(seed.shape, "uint8")
    layer = []
    for i, sl in enumerate(ndi.find_objects(groups), 1):
        y, x = sl
        if max(y.stop - y.start, x.stop - x.start) < 10:
            continue
        roi = tuple(
            slice(max(0, q.start - 5), min(s, q.stop + 5))
            for q, s in zip(sl, seed.shape)
        )
        core = seed[roi] & (groups[roi] == i)
        if core.sum() < 12:
            continue
        patch = img[roi].copy()
        values = patch[core]
        if np.median(values[:, 2]) > 115:
            continue
        color = np.median(
            values[values[:, 1] <= np.quantile(values[:, 1], 0.38)], axis=0
        )
        support = ndi.binary_dilation(core, iterations=4)
        base = cv2.inpaint(patch, support.astype("uint8"), 3, cv2.INPAINT_NS).astype(
            "f"
        )
        diff = base - color
        alpha = ((base - patch) * diff).sum(2) / np.maximum((diff**2).sum(2), 1)
        prediction = base - alpha[:, :, None] * diff
        error = np.linalg.norm(prediction - patch, axis=2)
        valid = support & (error < 35)
        alpha = np.clip(alpha * valid, 0, 1)
        hires = cv2.resize(
            alpha.astype("f"), None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC
        )
        rings = []
        touches_border = False
        for contour in find_contours(hires, 0.48):
            touches_border |= not np.array_equal(contour[0], contour[-1])
            points = (contour[:-1, ::-1] + 0.5) / 4 + [roi[1].start, roi[0].start]
            if cv2.contourArea(points.astype("f")) > 1.0:
                rings.append((fit_ink_ring(points, 0.3, 0.12), points))
        if not rings:
            continue
        curves = [curve for curve, _ in rings]
        if len(rings) == 1 and not touches_border:
            offset = np.array([roi[1].start, roi[0].start])
            model = fit_connector(alpha, rings[0][1] - offset, offset)
            if model is not None:
                curves = [model]
                if modeled is not None:
                    modeled.append((color, model))
        if outlines is not None and not touches_border:
            outlines.extend(curves)
        layer.append(
            ET.Element(
                NS + "path",
                d=" ".join(curve.data() + " Z" for curve in curves),
                fill=hexcolor(color),
                attrib={},
            )
        )
        removed[roi] |= (valid & (alpha > 0.014)).astype("uint8")
    return removed, layer


def line_profile(grey, neutral, vertical, start, end, pos):
    if vertical:
        grey, neutral = grey.T, neutral.T
    positions = np.arange(max(0, pos - 3), min(grey.shape[0], pos + 4))
    values = grey[positions, start + 3 : end - 2]
    allowed = neutral[positions, start + 3 : end - 2].any(0)
    if not allowed.any():
        return pos + 0.5, 1, 160
    profile = np.median(values[:, allowed], axis=1)
    bg = np.interp(positions, [positions[0], positions[-1]], [profile[0], profile[-1]])
    strength = np.maximum(bg - profile, 0)
    center = np.average(positions + 0.5, weights=strength + 0.0001)
    return center, strength.sum(), profile.min()


def frame_corners(grey, left, top, right, bottom, width, ink):
    """Compare sharp and rounded corner coverage of an already detected frame."""
    # Use four local patches so corner estimates reflect the figure, not the
    # frame's length. Use the median score to downweight individual corner outliers.
    samples = []
    reach = int(np.ceil(3 * width)) + 2
    if min(right - left, bottom - top) < 2 * reach:
        return 0.0
    sub = (np.arange(12) + 0.5) / 12 - 0.5
    for x, y, sx, sy in [
        (left, top, 1, 1),
        (right, top, -1, 1),
        (right, bottom, -1, -1),
        (left, bottom, 1, -1),
    ]:
        col, row = int(x), int(y)
        if (
            min(row, col) < reach
            or row + reach >= grey.shape[0]
            or col + reach >= grey.shape[1]
        ):
            continue
        patch = grey[row - reach : row + reach + 1, col - reach : col + reach + 1]
        bg = np.percentile(patch, 85)
        if bg - ink < 35:
            continue
        X = (np.arange(col - reach, col + reach + 1)[:, None] + 0.5 + sub - x) * sx
        Y = (np.arange(row - reach, row + reach + 1)[:, None] + 0.5 + sub - y) * sy
        samples.append(
            (
                X[None, :, None, :],
                Y[:, None, :, None],
                ((bg - patch) / (bg - ink)).clip(0, 1),
            )
        )
    if len(samples) < 2:
        return 0.0

    def coverage(x, y, margin, radius):
        xx = x + margin
        yy = y + margin
        if radius == 0:
            return (xx >= 0) & (yy >= 0)
        return (
            np.maximum(radius - xx, 0) ** 2 + np.maximum(radius - yy, 0) ** 2
            <= radius**2
        )

    radii = np.r_[0.0, np.linspace(0.2, 2.1, 12) * width]
    errors = []
    for r in radii:
        scores = []
        for x, y, observed in samples:
            outer = coverage(x, y, width / 2, r + width / 2 if r else 0.0)
            inner = coverage(x, y, -width / 2, max(0.0, r - width / 2))
            model = (outer & ~inner).mean(axis=(2, 3))
            model = cv2.GaussianBlur(model, (3, 3), 0.40)
            scores.append(np.mean((model - observed) ** 2))
        errors.append(np.median(scores))
    best = int(np.argmin(errors))
    return float(radii[best]) if errors[best] < 0.995 * errors[0] else 0.0


def frame_rings(frame):
    """Analytic inner and outer boundaries of a complete axis-aligned frame."""
    x, y, w, h, stroke = [
        float(frame.attrib[key])
        for key in ("x", "y", "width", "height", "stroke-width")
    ]
    r = float(frame.get("rx", 0))
    for margin in [stroke / 2, -stroke / 2]:
        corners = np.array(
            [
                (x - margin, y - margin),
                (x + w + margin, y - margin),
                (x + w + margin, y + h + margin),
                (x - margin, y + h + margin),
            ]
        )
        radius = max(0.0, r + margin) if r else 0.0
        if radius > 0.01:
            ring = filleted_polygon(corners, radius)
        else:
            ring = Curve(
                tuple(corners[0]),
                [("L", tuple(v)) for v in np.roll(corners, -1, axis=0)],
            )
        ring.primitive = (
            "rect",
            {
                "x": x - margin,
                "y": y - margin,
                "width": w + 2 * margin,
                "height": h + 2 * margin,
                "rx": radius,
            },
        )
        yield ring


def extract_frames(img):
    grey = img.mean(2)
    spread = img.max(2) - img.min(2)
    neutral = (spread < 16) & (grey < 205)
    vert = cv2.morphologyEx(
        neutral.astype("uint8"), cv2.MORPH_OPEN, np.ones((19, 1), "uint8")
    )
    stats = cv2.connectedComponentsWithStats(vert)[2][1:]
    sides = [(x + (w - 1) // 2, y, y + h - 1) for x, y, w, h, a in stats if w <= 3]

    def horizontal(y, left, right):
        rows = np.arange(max(0, y - 2), min(len(neutral), y + 3))
        counts = neutral[rows, left : right + 1].sum(1)
        return rows[counts.argmax()], counts.max() / (right - left)

    candidates = []
    for l, t0, b0 in sides:
        for r, t1, b1 in sides:
            if r - l < 22 or max(abs(t0 - t1), abs(b0 - b1)) > 10:
                continue

            t, qt = horizontal(min(t0, t1), l, r)
            b, qb = horizontal(max(b0, b1), l, r)
            if min(qt, qb) > 0.52:
                candidates.append((r - l, l, t, r, b))
    removed = np.zeros(img.shape[:2], "uint8")
    layer = []
    used = set()
    for _, l, t, r, b in sorted(candidates):
        if (l, t) in used or (r, t) in used:
            continue
        used.update([(l, t), (r, t)])
        specs = [(False, l, r, t), (False, l, r, b), (True, t, b, l), (True, t, b, r)]
        profiles = [line_profile(grey, neutral, *args) for args in specs]
        top, bottom, left, right = [p[0] for p in profiles]
        # Optical coverage governs the product of ink contrast and line width.
        # A shared width and colour tie the four sides of one box together.
        color = int(np.clip(min(p[2] for p in profiles) - 8, 60, 180))
        width = np.clip(np.median([p[1] for p in profiles]) / (254 - color), 0.65, 2)
        attrs = {
            "fill": "none",
            "stroke": hexcolor([color] * 3),
            "attrib": {"stroke-width": f"{width:.2f}"},
        }
        d = []
        complete = True
        for (vertical, start, end, pos), (coord, _, _) in zip(specs, profiles):
            orientation = neutral.T if vertical else neutral
            ok = orientation[max(0, pos - 1) : pos + 3, start : end + 1].any(0)
            ok = ndi.binary_closing(
                np.pad(ok, 2, constant_values=True), structure=np.ones(4)
            )[2:-2]
            windows = ndi.find_objects(ndi.label(ok)[0])
            for (span,) in windows:
                lo, hi = start + span.start, start + span.stop
                a0 = (top if vertical else left) if lo <= start + 1 else lo
                a1 = (bottom if vertical else right) if hi >= end else hi
                d.append(
                    f"M{coord:.2f} {a0:.2f}V{a1:.2f}"
                    if vertical
                    else f"M{a0:.2f} {coord:.2f}H{a1:.2f}"
                )
                region = removed.T if vertical else removed
                region[max(0, pos - 2) : pos + 4, lo:hi] = 1
            if not ok.all():
                complete = False
        if complete:
            radius = frame_corners(grey, left, top, right, bottom, width, color)
            if radius > 0:
                attrs["rx"] = f"{radius:.2f}"
            layer.append(
                ET.Element(
                    NS + "rect",
                    x=f"{left:.2f}",
                    y=f"{top:.2f}",
                    width=f"{right - left:.2f}",
                    height=f"{bottom - top:.2f}",
                    **attrs,
                )
            )
        else:
            layer.append(ET.Element(NS + "path", d=" ".join(d), **attrs))
    return removed, layer


def split_graphics(img, outlines=None):
    ink, arrows = extract_ink(img, outlines)
    frames, boxes = extract_frames(img)
    mask = (ink | frames).astype("uint8")
    bare = cv2.inpaint(img, mask, 3, cv2.INPAINT_NS)
    return bare, arrows, boxes


def ink_masks(arrows, frames, w, h, s):
    masks = []
    for items in [arrows, frames]:
        if not items:
            continue
        root = ET.Element(
            "svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {w} {h}"
        )
        values = []
        for elem in items:
            a = elem.attrib.copy()
            key = "stroke" if "stroke" in a else "fill"
            values.append(bytes.fromhex(a[key][1:]))
            a[key] = "white"
            ET.SubElement(root, elem.tag.split("}")[-1], a)
        data = resvg_py.svg_to_bytes(
            svg_string=ET.tostring(root, encoding="unicode"), width=w * s, height=h * s
        )
        alpha = np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))[:, :, 3]
        color = np.median([list(v) for v in values], axis=0).round().astype("uint8")
        masks.append((alpha >= 120, color))
    return masks


def watershed_basins(img, s):
    """Watershed of the upsampled RGB gradient, seeded by prominent local minima."""
    clean = cv2.bilateralFilter(img, 5, 11, 1.4)
    clean[clean.min(2) > 249] = 255
    sm = cv2.resize(clean, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    f = sm.astype("f")
    dx = cv2.Sobel(f, cv2.CV_32F, 1, 0, ksize=3) * s / 8
    dy = cv2.Sobel(f, cv2.CV_32F, 0, 1, ksize=3) * s / 8
    grad = np.sqrt((dx * dx + dy * dy).sum(2))
    # Bound local minima by gradient prominence; flat background needs only one basin.
    relief = np.uint16(np.round(grad * 8))
    markers, _n = ndi.label(h_minima(relief, 25))
    labels = watershed(relief, markers)
    return labels


def interior_map(reg, img, s, sample_paints=False):
    n = reg.max()
    rgb = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    r = reg.astype("f")
    kernel = np.ones((3, 3), "uint8")
    depth = (
        cv2.distanceTransform(
            (cv2.erode(r, kernel) == cv2.dilate(r, kernel)).astype("uint8"),
            cv2.DIST_L2,
            5,
        )
        / s
    )
    # Integrate blurred one-hot labels over source pixels, fitting ink coverage.
    pixel_ids = []
    basin_ids = []
    coverages = []
    med = []
    samples = []
    radii = []
    areas = []
    bounds = ndi.find_objects(reg)
    rng = np.random.default_rng(131)
    surface = np.empty_like(rgb)
    for i, sl in enumerate(bounds, 1):
        m = reg[sl] == i
        dy, dx = tuple(
            slice(max(0, (v.start // s - 2) * s), min((v.stop // s + 3) * s, h))
            for v, h in zip(sl, reg.shape)
        )
        patch = np.float32(reg[dy, dx] == i)
        alpha = cv2.resize(
            cv2.GaussianBlur(patch, (0, 0), 0.48 * s, borderType=cv2.BORDER_REPLICATE),
            None,
            fx=1 / s,
            fy=1 / s,
            interpolation=cv2.INTER_AREA,
        )
        yy, xx = np.where(alpha > 0.003)
        pixel_ids.append((yy + dy.start // s) * img.shape[1] + xx + dx.start // s)
        basin_ids.append(np.full(len(xx), i - 1, "int32"))
        coverages.append(alpha[yy, xx])
        v = rgb[sl][m]
        d = depth[sl][m]
        radii.append(d.max())
        area = len(v) / s**2
        areas.append(area)
        vals = v[d >= min(1.6, np.quantile(d, 0.72))]
        c = interior_median(vals)
        med.append(c)
        sample_n = round(np.clip(area, 1, 100000) ** 0.66 * 7)
        if sample_paints:
            samples.append(vals[rng.integers(len(vals), size=sample_n)])
        if d.max() < 2.8 or area < 110:
            surface[sl][m] = c
            continue
        inside = m & (depth[sl] >= min(1.5, d.max() * 0.45))
        den = cv2.GaussianBlur(inside.astype("f"), (0, 0), 3 * s)
        field = cv2.GaussianBlur(
            rgb[sl].astype("f") * inside[:, :, None], (0, 0), 3 * s
        ) / np.maximum(den[:, :, None], 0.001)
        field[den < 0.012] = c
        surface[sl][m] = np.clip(field[m], 0, 255)
    mat = sparse.coo_matrix(
        (
            np.concatenate(coverages),
            (np.concatenate(pixel_ids), np.concatenate(basin_ids)),
        ),
        shape=(img.shape[0] * img.shape[1], n),
    ).tocsr()
    med = np.array(med)
    diag = np.minimum(8.0, np.array(areas) * 0.04 + 0.4)
    vals = spsolve(
        (mat.T @ mat + sparse.diags(diag)).tocsc(),
        mat.T @ img.reshape(-1, 3).astype("d") + diag[:, None] * med,
    ).clip(0, 255)
    return np.array(areas), np.array(radii), med, vals, samples, surface


def features(rgb):
    v = rgb.astype("f")
    delta = v - v.mean(-1, keepdims=True)
    return np.concatenate(
        [v, 53 * delta / (np.linalg.norm(delta, axis=-1, keepdims=True) + 9)], axis=-1
    )


def learn_palette(samples, col, k):
    data = np.vstack(samples).astype("uint8")
    rng = np.random.default_rng(7)
    data = np.vstack([data, np.repeat(col, 14, axis=0)]).astype("uint8")
    bins = data.astype("int32") // 18
    keys = bins[:, 0] * 225 + bins[:, 1] * 15 + bins[:, 2]
    weights = np.bincount(keys)[keys].astype(float) ** -0.13
    j = rng.choice(len(data), 75000, p=weights / weights.sum())
    raw = data[j]
    f = features(raw)
    cv2.setRNGSeed(2)
    _, ix, _centers = cv2.kmeans(f, k, None, (3, 50, 0.1), 6, cv2.KMEANS_PP_CENTERS)
    rgb = np.array([np.median(raw[ix.ravel() == j], axis=0) for j in range(k)])
    white = np.linalg.norm(rgb - 255, axis=1).argmin()
    if np.mean(raw.min(axis=1) >= 249) > 0.002:
        rgb[white] = 255
    return rgb.astype("uint8")


def assign_materials(reg, img, s, pal, penalty, region_inks=False):
    ar, rad, med, vals, samples, surface = interior_map(reg, img, s, region_inks)
    # Pool colours by region. Use the coverage fit only for thin, mixed samples.
    mix = np.clip((1.4 - rad) / 1.3, 0, 0.8)[:, None]
    col = med * (1 - mix) + vals * mix
    if region_inks:
        for i in np.flatnonzero(mix[:, 0] > 0.15):
            samples[i] = np.tile(col[i], (len(samples[i]), 1))
        pal = learn_palette(samples, col, min(len(pal), len(col)))
    f = features(col)
    fp = features(pal)
    # Avoid a faces x colours x features temporary on very dense images.
    unary = np.empty((len(f), len(fp)), dtype="f")
    for start in range(0, len(f), 512):
        sl = slice(start, start + 512)
        unary[sl] = np.sum((f[sl, None, :] - fp) ** 2, axis=2) * ar[sl, None]
    u, v, bl = _edges(reg, reg.max())
    adj = [[] for _ in ar]
    for i, j, l in zip(u - 1, v - 1, bl / s):
        adj[i].append((j, l))
        adj[j].append((i, l))
    assigns = unary.argmin(1)
    for _ in range(5):
        changed = 0
        for i in np.argsort(ar):
            cost = unary[i].copy()
            for j, l in adj[i]:
                cost[assigns[j]] -= penalty * l
            j = cost.argmin()
            changed += assigns[i] != j
            assigns[i] = j
        if not changed:
            break
    labs = assigns[reg - 1].astype(label_dtype(len(pal) + 2))
    for i, sl in enumerate(ndi.find_objects(reg)):
        if ar[i] < 450 or rad[i] < 5:
            continue
        m = reg[sl] == i + 1
        px = surface[sl][m]
        dist = np.linalg.norm(features(px) - f[i], axis=1)
        valid = np.linalg.norm(fp - f[i], axis=1) < max(
            23, np.percentile(dist, 98) + 12
        )
        valid[assigns[i]] = True
        ix = np.flatnonzero(valid)
        if len(ix) == 1:
            continue
        # Require a clear and spatially coherent improvement over the basin paint.
        best = cKDTree(fp[ix]).query(features(px))[1]
        alt = ix[best]
        roi = labs[sl].copy()
        roi[m] = alt
        comps = label(
            np.where(m, roi.astype("int32"), -1), background=-1, connectivity=1
        )
        counts = np.bincount(comps.ravel())
        ok = m & (counts[comps] > max(35, min(120, ar[i] * 0.021)) * s * s)
        labs[sl][ok] = roi[ok]
    return labs, pal


def prune_faces(labs, pal, s, target, *, locked=frozenset(), detail=None):
    faces = label(labs, background=-1, connectivity=1).astype("int32")
    nf = faces.max()
    areas = np.bincount(faces.ravel()).astype(float) / s**2
    if detail is not None:
        native = faces[s // 2 :: s, s // 2 :: s]
        sample = np.bincount(native.ravel(), minlength=nf + 1)
        amount = np.bincount(native.ravel(), weights=detail.ravel(), minlength=nf + 1)
        relative = np.divide(
            amount, sample, out=np.full_like(amount, 0.22), where=sample > 0
        )
        areas *= np.clip(0.55 + 2.8 * relative, 0.55, 2.2)
    _, idx = np.unique(faces, return_index=True)
    colors = np.r_[0, labs.ravel()[idx]].astype(int)
    roots = np.arange(nf + 1)
    u, v, count = _edges(faces, nf)
    adj = [{} for _ in roots]
    for i, j, n in zip(u.tolist(), v.tolist(), (count / s).tolist()):
        adj[i][j] = adj[j][i] = n
    dist = ((pal.astype(float)[:, None] - pal.astype(float)) ** 2).sum(2)
    heap = []
    revision = np.zeros_like(roots)

    def queue(i):
        if not adj[i] or not areas[i] or colors[i] in locked:
            return
        outline = sum(adj[i].values())
        weights = defaultdict(float)
        for j, n in adj[i].items():
            if colors[j] not in locked:
                weights[colors[j]] += n
        if not weights:
            return
        color, score = min(
            (
                (c, dist[c, colors[i]] / (0.35 + 0.65 * n / outline))
                for c, n in weights.items()
            ),
            key=lambda item: item[1],
        )
        cost = areas[i] * score
        # A saturated dot in a uniform surround is a repeatable feature, even
        # if smaller than its neighbours. Isolated nearly circular holes stay.
        if len(weights) == 1 and areas[i] > 2:
            cost *= 3
        heapq.heappush(heap, (cost, i, color, revision[i]))

    for i in range(1, nf + 1):
        queue(i)
    while nf > target and heap:
        _, i, color, rev = heapq.heappop(heap)
        if revision[i] != rev or not areas[i]:
            continue
        nbs = [j for j in adj[i] if colors[j] == color]
        keep = max(nbs, key=lambda j: areas[j])
        touched = set()
        for j in [i] + [v for v in nbs if v != keep]:
            for k, n in list(adj[j].items()):
                adj[k].pop(j)
                if k != keep:
                    amount = adj[keep].get(k, 0) + n
                    adj[keep][k] = amount
                    adj[k][keep] = amount
                    touched.add(k)
            areas[keep] += areas[j]
            areas[j] = 0
            adj[j].clear()
            roots[j] = keep
            nf -= 1
        for v in touched | {keep}:
            revision[v] += 1
            queue(v)
    while np.any(roots != roots[roots]):
        roots = roots[roots]
    return colors[roots[faces]].astype(label_dtype(len(pal)))


def simplify_paint_regions(labs, pal, s, protected):
    """Remove a boundary when its colour-error cost is small for its length.

    Work in original pixel units. Grow only into the same or a larger region,
    measure against every absorbed pixel via running moments and never replace
    an extracted symbol. Exact flat-colour artwork takes a separate route.
    """
    components = label(labs, connectivity=1, background=-1).astype("int32")
    n = int(components.max())
    ids, first = np.unique(components, return_index=True)
    paints = np.zeros(n + 1, int)
    paints[ids] = labs.ravel()[first]
    lab = cv2.cvtColor(pal.astype("f").reshape(-1, 1, 3) / 255, cv2.COLOR_RGB2Lab)[
        :, 0
    ].astype(float)
    area = np.bincount(components.ravel(), minlength=n + 1).astype(float) / s**2
    mass = lab[paints] * area[:, None]
    u, v, length = _edges(components, n)
    neighbours = [dict() for _ in area]
    for a, b, w in zip(u.tolist(), v.tolist(), (length / s).tolist()):
        neighbours[a][b] = neighbours[b][a] = w
    owners = np.arange(n + 1)
    locked = {int(i) for i, _ in (protected or []) if isinstance(i, (int, np.integer))}
    # Prefer the closest adjacent paint. Cost is the increase in squared
    # perceptual error relative to the saved shared edge and per-object cost.
    for i in np.argsort(area, kind="stable"):
        if not neighbours[i] or paints[i] in locked:
            continue
        old = lab[paints[i]]
        mean = mass[i] / area[i]
        best, cost = None, 1.0
        for j, shared in neighbours[i].items():
            if area[j] < area[i] or paints[j] in locked:
                continue
            delta = lab[paints[j]] - old
            error = delta @ delta
            # Preserve even small isolated, high-contrast features.
            if error > 15**2:
                continue
            loss = area[i] * (error + 2 * (old - mean) @ delta)
            price = loss / (42.0 * shared + 72.0)
            if price < cost:
                best, cost = j, price
        if best is None:
            continue
        j = best
        for k, w in neighbours[i].items():
            neighbours[k].pop(i)
            if k != j:
                neighbours[k][j] = neighbours[j][k] = neighbours[j].get(k, 0) + w
        neighbours[i].clear()
        owners[i] = j
        area[j] += area[i]
        mass[j] += mass[i]
    while np.any(owners[owners] != owners):
        owners = owners[owners]
    return paints[owners[components]].astype(labs.dtype)


def repaint_ink_wedges(labs, pal, s, max_area=150.0, darkness=110):
    """Give a small face inside ink the paint of the ink around it.

    Watershed returns one basin per local maximum, so wherever two ink strokes
    meet a third small basin is left in the corner between them. Its paint is a
    near-black blend -- those few pixels are fully covered, they are not a third
    colour the artwork uses -- but the index differs, so ``label`` keeps it as a
    face. Rendered, it is a dark speck with a light halo at every junction, and
    the strokes leaving that corner are coloured from it instead of from the ink
    they belong to, which is why one ring arrives in two tones.

    These wedges cannot be found by colour distance: dark paints in a compressed
    source vary continuously, so any threshold either misses them or eats real
    detail. Nor by "surrounded by ink", because a corner between two strokes is
    always open to the paper on one side. What marks them is size together with
    darkness: small enough to be a corner, dark in every channel, and touching a
    much larger dark face.

    Only the paint index is reassigned. No boundary moves and no area changes, so
    the fills stay exactly where the segmentation put them, while the seam
    between the wedge and its neighbour becomes ink-on-ink instead of a halo.
    """
    faces = label(labs, background=-1, connectivity=1).astype("int32")
    nf = int(faces.max())
    if nf < 2:
        return labs, 0
    ids, idx = np.unique(faces, return_index=True)
    paint = np.zeros(nf + 1, int)
    paint[ids] = labs.ravel()[idx]
    area = np.bincount(faces.ravel(), minlength=nf + 1).astype(float) / s**2
    right, left, count = _edges(faces, nf)
    share = defaultdict(dict)
    for a, b, n in zip(right.tolist(), left.tolist(), count.tolist()):
        if a and b:
            share[a][b] = share[a].get(b, 0.0) + n
            share[b][a] = share[b].get(a, 0.0) + n
    ink = pal.max(1) < darkness
    changed = 0
    for i in range(1, nf + 1):
        if not ink[paint[i]] or area[i] > max_area or area[i] < 1:
            continue
        near = [(j, n) for j, n in share[i].items() if n > 0 and ink[paint[j]]]
        if not near:
            continue
        big = max(near, key=lambda kv: (kv[1], area[kv[0]]))[0]
        if area[big] < area[i]:
            continue
        if paint[big] == paint[i]:
            continue
        labs[faces == i] = paint[big]
        paint[i] = paint[big]
        changed += 1
    return labs, changed


def unify_ink_families(labs, pal, darkness=72, tolerance=27):
    """Give every ink family a single paint entry.

    A two pixel outline crosses antialiasing ramps, so the segmentation splits it
    into pieces and each piece settles on a slightly different dark entry. The
    result reads as mottling along a line that has one colour in the artwork.
    Dark entries that sit within a small colour distance describe the same ink;
    merging them restores one colour per outline and leaves every outline
    distinct from its neighbours.
    """
    n = len(pal)
    ink = [i for i in range(n) if int(pal[i].max()) < darkness]
    if len(ink) < 2:
        return labs, pal
    parent = {i: i for i in ink}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    colours = pal.astype("f")
    for u, a in enumerate(ink):
        for b in ink[u + 1 :]:
            if np.linalg.norm(colours[a] - colours[b]) < tolerance:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
    groups = defaultdict(list)
    for i in ink:
        groups[find(i)].append(i)
    weight = np.bincount(labs.ravel(), minlength=n).astype("f")
    remap = np.arange(n)
    merged = 0
    for members in groups.values():
        if len(members) < 2:
            continue
        w = np.array([max(weight[i], 1.0) for i in members])
        keep = members[int(np.argmax(w))]
        pal[keep] = np.clip(
            np.round((colours[members] * w[:, None]).sum(0) / w.sum()), 0, 255
        ).astype("uint8")
        for i in members:
            if i != keep:
                remap[i] = keep
        merged += len(members) - 1
    if merged:
        labs = remap[labs].astype(labs.dtype)
    return labs, pal


def absorb_ramp_slivers(
    labs,
    pal,
    s,
    max_radius=1.05,
    max_off=18.0,
    lo_t=0.12,
    hi_t=0.88,
    min_contrast=120.0,
):
    """Split a narrow intermediate tint between two actual, bordering paints."""
    faces = label(labs, background=-1, connectivity=1).astype("int32")
    nf = int(faces.max())
    if nf < 3:
        return labs, 0
    ids, idx = np.unique(faces, return_index=True)
    paint = np.zeros(nf + 1, int)
    paint[ids] = labs.ravel()[idx]
    area = np.bincount(faces.ravel(), minlength=nf + 1).astype(float) / s**2
    bounds = ndi.find_objects(faces)
    radius = np.zeros(nf + 1, "f")
    for i, sl in enumerate(bounds, 1):
        if sl is None:
            continue
        m = faces[sl] == i
        # The mask is cropped to its own bounding box, so pixels of the shape
        # touch the crop border and the nearest background pixel may lie just
        # outside it. Measuring the transform on the crop therefore reports the
        # distance to the far corner of the box instead of the stroke width: a
        # 1.5 px strip scores 6.4 px, and a mask that fills its box altogether
        # returns FLT_MAX. Pad by one pixel so the transform sees the boundary.
        radius[i] = (
            cv2.distanceTransform(np.pad(m.astype("uint8"), 1), cv2.DIST_L2, 3).max()
            / s
        )
    right, left, count = _edges(faces, nf)
    share = defaultdict(dict)
    for a, b, n in zip(right.tolist(), left.tolist(), (count / s).tolist()):
        if a and b:
            share[a][b] = share[a].get(b, 0.0) + n
            share[b][a] = share[b].get(a, 0.0) + n
    colours = pal.astype("f")
    taken = set()
    absorbed = 0
    # Widest first: absorbing a wide sliver cannot create a new sliver.
    for i in np.argsort(-radius[1:]) + 1:
        i = int(i)
        if i in taken or radius[i] > max_radius or area[i] < 1:
            continue
        near = sorted(share[i].items(), key=lambda kv: -kv[1])[:5]
        near = [(j, n) for j, n in near if j not in taken]
        if len(near) < 2:
            continue
        best = None
        for u in range(len(near)):
            for v in range(u + 1, len(near)):
                a, b = near[u][0], near[v][0]
                p, q = colours[paint[a]], colours[paint[b]]
                span = q - p
                extent = float(span @ span)
                # Two similar paints cannot produce a visible ramp, so a strip
                # sitting between them is a real intermediate tone and must stay.
                # Only a high-contrast pair generates a strip whose colour exists
                # nowhere in the artwork.
                if extent < 900 or np.abs(q - p).max() < min_contrast:
                    continue
                t = float((colours[paint[i]] - p) @ span / extent)
                if not (lo_t < t < hi_t):
                    continue
                off = float(np.linalg.norm(colours[paint[i]] - (p + t * span)))
                if off > max_off:
                    continue
                common = near[u][1] + near[v][1]
                border = sum(share[i].values())
                if (
                    common < 0.72 * border
                    or min(near[u][1], near[v][1]) < 0.14 * border
                ):
                    continue
                score = off / (common / border)
                if best is None or score < best[0]:
                    best = (score, a, b, t)
        if best is None:
            continue
        _, a, b, t = best
        roi = tuple(
            slice(max(0, z.start - 1), min(end, z.stop + 1))
            for z, end in zip(bounds[i - 1], faces.shape)
        )
        region = faces[roi]
        inside = region == i
        # Locate the shared edge inside the old ramp, retaining its measured
        # proportion of light and dark paint instead of thickening the ink.
        da = (
            cv2.distanceTransform((region != a).astype("uint8"), cv2.DIST_L2, 5)[inside]
            - 0.5
        )
        db = (
            cv2.distanceTransform((region != b).astype("uint8"), cv2.DIST_L2, 5)[inside]
            - 0.5
        )
        labs[roi][inside] = np.where(t * da <= (1 - t) * db, paint[a], paint[b])
        taken.add(i)
        absorbed += 1
    return labs, absorbed


def pooled_colors(img, labs, pal, s):
    """Estimate shared paint from fully covered pixels, easing noisy thin-line estimates."""
    for i in np.unique(labs):
        if pal[i].min() >= 250:
            continue
        band = (labs == i).astype("f")
        coverage = cv2.resize(
            cv2.GaussianBlur(band, (0, 0), s * 0.50),
            None,
            fx=1 / s,
            fy=1 / s,
            interpolation=cv2.INTER_AREA,
        )
        # Only pixels the face covers completely carry its paint. Anything
        # less is a mixture of this paint and whatever is beside it, and a
        # partly covered pixel at the edge of a two pixel stroke is mostly the
        # neighbour. Relaxing the threshold to gather more samples therefore
        # measures the surroundings rather than the face: on flat art that is
        # how a black bond came back navy, because its interior was too thin to
        # contain a single fully covered pixel and the samples taken instead
        # came from the coloured regions it runs between.
        #
        # A face with no interior has no measurable paint of its own, so the
        # estimate from the palette is kept. The renderer reproduces the lighter
        # appearance of a thin stroke by covering it only partly, which is the
        # same mechanism that made the source pixels pale.
        mask = coverage > 0.9
        if mask.sum() > 3:
            pal[i] = np.round(0.72 * interior_median(img[mask]) + 0.28 * pal[i])
    return pal


def recover_marks(labs, pal, img, s, contrast=15):
    # Fine candidates are proposed by local extrema of the source, never by the SVG.
    h, w = img.shape[:2]
    clean = cv2.bilateralFilter(img, 5, 11, 1.4).astype("f")
    src = cv2.GaussianBlur(clean, (0, 0), 0.52)
    detail = src - cv2.GaussianBlur(clean, (0, 0), 2.1)
    strength = np.linalg.norm(detail, axis=2)
    smooth = cv2.GaussianBlur(strength, (0, 0), 0.55)
    peaks = (smooth >= cv2.dilate(smooth, np.ones((5, 5), "uint8"))) & (
        smooth > contrast
    )
    y, x = np.where(peaks)
    # Avoid treating both sides of a through-going edge as separate ink dots.
    up = cv2.resize(src, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    tree = cKDTree(pal)
    candidates = 0
    for i in np.argsort(-smooth[y, x], kind="stable"):
        cy, cx = y[i], x[i]
        if min(cx, cy) < 5 or cx >= w - 5 or cy >= h - 5:
            continue
        sl = np.s_[(cy - 5) * s : (cy + 6) * s, (cx - 5) * s : (cx + 6) * s]
        patch = labs[sl]
        v = up[sl]
        center = src[cy, cx]
        direction = detail[cy, cx] / strength[cy, cx]
        # Estimate the local surroundings from the perimeter. If the edge runs
        # across the window, its threshold component touches the frame.
        surround = np.median(np.vstack((v[0], v[-1], v[:, 0], v[:, -1])), axis=0)
        amp = (center - surround) @ direction
        if amp < contrast:
            continue
        proj = (v - surround) @ direction
        mask = np.uint8(proj > amp * 0.47)
        n, cc, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        j = cc[5 * s + s // 2, 5 * s + s // 2]
        if j == 0:
            continue
        left, top, rw, rh, area = stats[j]
        if (
            min(left, top) == 0
            or left + rw == mask.shape[1]
            or top + rh == mask.shape[0]
        ):
            continue
        if area / s**2 < 1.1 or area / s**2 > 65 or max(rw, rh) > 5 * min(rw, rh):
            continue
        inside = cc == j
        ink = proj > amp * 0.8
        if not np.any(inside & ink):
            continue
        picked = np.median(v[inside & ink], axis=0)
        _, best = tree.query(picked)
        orig = pal[patch[inside]].astype("f")
        values = v[inside]
        # Evaluate the photometric improvement relative to the current drawing.
        # Most of the proposed interior must already be in the same face, and
        # the foreground palette colour must explain the central samples.
        gain = np.mean(
            np.sum((orig - values) ** 2, 1) - np.sum((pal[best] - values) ** 2, 1)
        )
        if gain < max(63, 0.09 * amp**2) or np.mean(patch[inside] == best) > 0.55:
            continue
        votes = np.bincount(patch[inside])
        parent = votes.argmax()
        if (
            votes[parent] < 0.86 * area
            or np.mean((patch[inside] == parent) | (patch[inside] == best)) < 0.98
        ):
            continue
        # Do not cut an existing thin strand in two.
        painted = inside & (patch == parent)
        leftover = (patch == parent) & ~painted
        if ndi.label(leftover)[1] > ndi.label(patch == parent)[1]:
            continue
        patch[painted] = best
        candidates += 1
    return labs, candidates


# Face budgets and flat-paint helpers.
def packed_rgb(rgb):
    r, g, b = rgb.astype(np.uint32).reshape(-1, 3).T
    return (r << 16) | (g << 8) | b


def unpack_rgb(keys):
    return np.column_stack((keys >> 16, (keys >> 8) & 255, keys & 255)).astype(np.uint8)


def flat_palette(rgb):
    """Recover plateau colours only if most of the image has exact solid interiors."""
    area = rgb.shape[0] * rgb.shape[1]
    if area <= 4096:
        unique = np.unique(packed_rgb(rgb))
        if len(unique) <= min(32, max(2, round(area**0.5))):
            return unpack_rgb(unique)
    flat = (cv2.erode(rgb, None) == cv2.dilate(rgb, None)).all(2)
    if flat.mean() < 0.76:
        # Dense small swatches can cover less than 76% with 3x3 interiors.
        # Exact membership of every pixel in observed plateau colours is
        # stronger evidence of discrete paint than the interior area fraction.
        sample = np.unique(packed_rgb(rgb[::4, ::4]))
        if len(sample) <= 512 and flat.any():
            plateaus = np.unique(packed_rgb(rgb[flat]))
            if len(plateaus) <= 512 and np.isin(sample, plateaus).all():
                if np.isin(packed_rgb(rgb), plateaus).all():
                    return unpack_rgb(plateaus)
        return None
    keys, counts = np.unique(packed_rgb(rgb[flat]), return_counts=True)
    chosen = keys[counts >= max(1, int(area / 2_000_000))]
    if not len(chosen) or len(chosen) > 512:
        return None
    pal = unpack_rgb(chosen)
    # Learn recurring thin inks missing from the 3x3 interior sample. Test all
    # two-paint mixtures for small palettes, even when neither endpoint is nearby.
    edge = rgb[~flat]
    if not len(edge):
        return pal
    keys, counts = np.unique(packed_rgb(edge), return_counts=True)

    def unexplained(points, paints):
        points = points.astype(float)
        paints = paints.astype(float)
        residual = np.full(len(points), np.inf)
        if len(paints) == 1:
            return np.linalg.norm(points - paints[0], axis=1)
        if len(paints) <= 32:
            for i, base in enumerate(paints[:-1]):
                delta = paints[i + 1 :] - base
                frac = np.clip(
                    ((points - base) @ delta.T) / np.maximum(1, (delta**2).sum(1)), 0, 1
                )
                err = np.sum(
                    ((points - base)[:, None, :] - frac[:, :, None] * delta) ** 2,
                    axis=2,
                )
                residual = np.minimum(residual, err.min(1))
        else:
            ids = cKDTree(paints).query(points, k=6)[1]
            for i in range(6):
                base = paints[ids[:, i]]
                for j in range(i):
                    delta = paints[ids[:, j]] - base
                    frac = np.clip(
                        ((points - base) * delta).sum(1)
                        / np.maximum(1, (delta**2).sum(1)),
                        0,
                        1,
                    )
                    residual = np.minimum(
                        residual, ((points - base - frac[:, None] * delta) ** 2).sum(1)
                    )
        return np.sqrt(residual)

    for i in np.argsort(-counts)[:48]:
        if counts[i] < max(12, len(edge) * 0.006):
            break
        v = unpack_rgb(keys[i : i + 1])
        if unexplained(v, pal)[0] > 12:
            pal = np.vstack([pal, v])
    sample = unpack_rgb(keys)
    errors = np.concatenate(
        [
            unexplained(chunk, pal)
            for chunk in np.array_split(sample, 1 + len(sample) // 1024)
        ]
    )
    if (
        np.average(errors > 16, weights=counts) > 0.03
        or np.sqrt(np.average(errors**2, weights=counts) / 3) > 4
    ):
        return None
    return pal
    edge = edge[:: max(1, len(edge) // 50000)].astype(float)
    if len(pal) == 1:
        return None
    # Unexplained within-inset pixels will not lie on a local pair of AA colours.
    tree = cKDTree(pal)
    nearest = tree.query(edge, k=min(5, len(pal)))[1]
    base = pal[nearest[:, 0]].astype(float)
    res = np.sum((base - edge) ** 2, axis=1)
    for ix in range(1, nearest.shape[1]):
        delta = pal[nearest[:, ix]].astype(float) - base
        mix = np.clip(
            np.sum((edge - base) * delta, axis=1)
            / np.maximum(1, np.sum(delta**2, axis=1)),
            0,
            1,
        )
        res = np.minimum(res, np.sum((base + mix[:, None] * delta - edge) ** 2, axis=1))
    if np.mean(res > 16**2) > 0.03 or np.sqrt(res.mean() / 3) > 4:
        return None
    return pal


def split_palette(rgb, quality, requested=None, pigments=None, *, distortion=None):
    """Split the most costly colour cluster; choose K by validation distortion.

    Disjoint deterministic pixel samples train and score each palette. The stopping
    tolerance is measured in an approximately perceptual colour space with units
    comparable to 8-bit RGB, not inferred from the training-set filename.
    """
    smooth = cv2.bilateralFilter(rgb, 5, 9, 1.25)
    pixels = smooth.reshape(-1, 3)
    rng = np.random.default_rng(315)
    ids = rng.permutation(len(pixels))[: min(len(pixels), 120000)]
    train = pixels[ids[::2]]
    if pigments is not None:
        # Weight stable basin interiors above their anti-aliased shoulders.
        train = np.vstack((train[::2], pigments))
    test = pixels[ids[1::2]]
    if not len(test):
        test = train

    # Weight rare colours when they recur, without giving isolated noisy samples
    # the same importance as the interior of an object.
    def cloud(raw):
        colors, counts = np.unique(packed_rgb(raw), return_counts=True)
        px = unpack_rgb(colors)
        bins = (px.astype("int32") // 16) @ np.array([256, 16, 1])
        weights = (
            counts / np.maximum(1, np.bincount(bins, weights=counts)[bins]) ** 0.32
        )
        feat = cv2.cvtColor(px[:, None, :].astype("f") / 255, cv2.COLOR_RGB2Lab)[
            :, 0
        ].astype(float)
        feat *= np.array([1.2, 1.3, 1.3])
        return px, feat, weights

    px, f, w = cloud(train)
    _, vf, vw = cloud(test)
    limit = min(requested or (384 if quality == "fidelity" else 256), len(px))
    live = {}
    queue = []

    def add(indices, key):
        v, m = f[indices], w[indices]
        center = np.average(v, axis=0, weights=m)
        d = v - center
        cov = (d.T * m) @ d
        live[key] = (indices, center)
        if len(indices) > 1:
            eig, basis = np.linalg.eigh(cov)
            heapq.heappush(queue, (-eig[-1], key, basis[:, -1]))

    add(np.arange(len(px)), 0)
    serial = 1
    ladder = {
        min(limit, k)
        for k in (4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 160, 192, 256, 320, 384)
    }
    ladder.add(limit)
    tol = {"compact": 4.3, "balanced": 2.85, "fidelity": 1.85}[quality]
    if distortion is not None:
        tol = distortion
        ladder.update(range(24, limit, 8))
    record = []
    while True:
        k = len(live)
        if k in ladder or not queue:
            centers = np.array([v[1] for v in live.values()])
            distances = cKDTree(centers).query(vf)[0]
            rmse = np.sqrt(np.average(distances**2, weights=vw) / 3)
            record.append((k, float(rmse)))
            if k >= limit or (requested is None and rmse <= tol) or not queue:
                break
        _, key, axis = heapq.heappop(queue)
        idx, center = live.pop(key)
        order = idx[np.argsort(f[idx] @ axis, kind="stable")]
        vals = f[order]
        m = w[order]
        mass = m.cumsum()[:-1]
        total = m.sum()
        # Exact weighted squared-error gain for every split along the principal axis.
        lhs = np.cumsum((vals - center) * m[:, None], axis=0)[:-1]
        gain = np.sum(lhs**2, axis=1) * (1 / mass + 1 / (total - mass))
        cut = int(gain.argmax()) + 1
        add(order[:cut], serial)
        add(order[cut:], serial + 1)
        serial += 2
    centers = np.array([v[1] for v in live.values()])
    # Lloyd refinement and weighted means in RGB eliminate the median-cut bias.
    for _ in range(4):
        parts = cKDTree(centers).query(f)[1]
        mass = np.bincount(parts, weights=w, minlength=len(centers))
        nonempty = mass > 0
        centers = np.column_stack(
            [
                np.bincount(parts, weights=w * c, minlength=len(mass))[nonempty]
                / mass[nonempty]
                for c in f.T
            ]
        )
    parts = cKDTree(centers).query(f)[1]
    mass = np.bincount(parts, weights=w, minlength=len(centers))
    present = mass > 0
    pal = (
        np.column_stack(
            [
                np.bincount(parts, weights=w * c, minlength=len(mass))[present]
                / mass[present]
                for c in px.T
            ]
        )
        .round()
        .clip(0, 255)
        .astype("uint8")
    )
    if np.mean(pixels.min(1) >= 252) > 0.015:
        pal[np.linalg.norm(pal.astype(float) - 255, axis=1).argmin()] = 255
    return np.unique(pal, axis=0), record


def nearest_labels(rgb, palette):
    """Exact RGB nearest colour, bounded memory even on a supersampled canvas."""
    tree = cKDTree(palette)
    result = np.empty(rgb.shape[:2], dtype=label_dtype(len(palette)))
    for top in range(0, len(rgb), 96):
        sl = slice(top, top + 96)
        keys, inv = np.unique(packed_rgb(rgb[sl]), return_inverse=True)
        index = tree.query(unpack_rgb(keys), workers=1)[1]
        result[sl] = index[inv].reshape(result[sl].shape)
    return result


def binary_ink(img, s):
    px = img[::2, ::2].reshape(-1, 3).astype("f")
    lo, hi = np.percentile(px.mean(1), [0.3, 85])
    bg = np.median(px[px.mean(1) >= hi], axis=0)
    if bg.min() < 210 or (abs(px - bg).max(1) < 12).mean() < 0.61 or hi - lo < 80:
        return None
    diff = bg - px
    S = np.linalg.eigvalsh((diff.T @ diff) / len(px))
    if S[:-1].sum() / max(S[-1], 1) > 0.012:
        return None
    y = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    dark = y <= np.percentile(y, 0.025)
    fg = np.median(img[dark], axis=0)
    bright = y >= np.percentile(y, 85)
    bg = np.median(img[bright], axis=0)
    d = bg - fg
    alpha = np.clip(((bg - img.astype("f")) @ d) / max(d @ d, 1), 0, 1).astype("f")
    broad = cv2.erode(alpha, np.ones((5, 5), "uint8"))
    if (broad > 0.25).sum() > 0.075 * max(1, (alpha > 0.22).sum()):
        return None
    high = cv2.resize(alpha, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    ridge = cv2.dilate(alpha, np.ones((5, 5), "uint8"))
    threshold = cv2.resize(
        np.clip(ridge * 0.56, 0.12, 0.52),
        None,
        fx=s,
        fy=s,
        interpolation=cv2.INTER_LINEAR,
    )
    level = high - threshold
    support = high > 0.06
    for _ in range(10):
        cover = np.clip(level / 0.14 + 0.5, 0, 1)
        predicted = cv2.resize(
            cover, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_AREA
        )
        predicted = cv2.GaussianBlur(predicted, (0, 0), 0.48)
        residual = alpha - predicted
        correction = cv2.resize(
            residual, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR
        )
        level[support] += 0.65 * correction[support]
    binary = np.uint8((level > 0) & support)
    # One native pixel of oriented closing repairs interruptions due to sampling.
    # Wider closing joins distinct crossing lines and changes the drawing.
    fixed = binary.copy()
    radius = int(np.ceil(s / 2))
    for angle in np.arange(0, 180, 15):
        direction = np.array([np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))])
        offset = np.rint(direction * s / 2).astype(int)
        kernel = np.zeros((2 * radius + 1, 2 * radius + 1), np.uint8)
        cv2.line(kernel, tuple(radius - offset), tuple(radius + offset), 1, 1)
        fixed |= cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
    return fixed, np.uint8([bg, fg])


def coloured_ink(im, s):
    px = im[::2, ::2]
    y = cv2.cvtColor(px, cv2.COLOR_RGB2GRAY)
    q = np.percentile(y, [0.8, 50, 85])
    bg = np.median(px[(y >= q[1]) & (y <= q[2])], axis=0)
    fg = np.median(px[y <= q[0]], axis=0)
    d = bg - fg
    if np.linalg.norm(d) < 75 or np.ptp(bg) < 20:
        return None
    a = (((bg - px.astype("f")) @ d) / (d @ d)).astype("f")
    if (abs(a) < 0.13).mean() < 0.58 or np.percentile(
        np.max(abs((bg - a[:, :, None] * d) - px), axis=2), 80
    ) > 6:
        return None
    density = (((bg - im.astype("f")) @ d) / (d @ d)).astype("f")
    if (cv2.erode(density, np.ones((5, 5), "uint8")) > 0.35).sum() > 0.12 * max(
        1, (density > 0.35).sum()
    ):
        return None
    # Estimate ink from narrow dark ridges independently of the background area.
    maxima = cv2.dilate(density, np.ones((3, 3), "uint8"))
    ridges = (density == maxima) & (density > 0.23)
    if ridges.sum() < 16:
        return None
    points = density[ridges]
    mid = np.median(points[points <= np.median(points)])
    dark = np.median(points[points >= np.percentile(points, 80)])
    peak = np.median(im[ridges & (density >= np.percentile(points, 80))], axis=0)
    low = np.median(im[ridges & (density <= np.median(points))], axis=0)
    if mid >= dark * 0.85:
        return None
    # Reject tiny contrast fluctuations before tracing the three radiometric levels.
    filtered = cv2.bilateralFilter(density, 5, 0.065, 1.2)
    hi = cv2.resize(filtered, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    labels = (hi > mid * 0.52).astype("uint8") + (hi > (mid + dark) * 0.5).astype(
        "uint8"
    )
    return labels, np.rint([bg, low, peak]).clip(0, 255).astype("uint8")


def flat_labels(im, pal, s):
    low = nearest_labels(im, pal)
    if np.array_equal(pal[low], im) and len(
        np.unique(low[(cv2.erode(im, None) == cv2.dilate(im, None)).all(2)])
    ) == len(np.unique(low)):
        # Resampling exact labels as RGB invents intermediate paint at hard
        # corners and can leave a white sliver along a transparent boundary.
        return np.repeat(np.repeat(low, s, axis=0), s, axis=1)

    # Interpolate class support instead of blended RGB. Mixed edge RGB can be
    # closer to a completely unrelated paint than either adjacent interior.
    err = np.linalg.norm(im.astype("f") - pal[low].astype("f"), axis=2)
    trusted = err < 3.0
    # Distance to high-confidence samples within each paint, combined with the
    # colour residual, restricts where a colour may occur.
    hi = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC).astype("f")
    best = np.full(hi.shape[:2], np.inf, "f")
    result = np.zeros(hi.shape[:2], label_dtype(len(pal)))
    for k, c in enumerate(pal):
        seeds = (low == k) & trusted
        if not seeds.any():
            continue
        x, y, w, h = cv2.boundingRect(seeds.astype("uint8"))
        x0 = max(0, x - 5)
        y0 = max(0, y - 5)
        x1 = min(im.shape[1], x + w + 5)
        y1 = min(im.shape[0], y + h + 5)
        dist = cv2.distanceTransform(np.uint8(~seeds[y0:y1, x0:x1]), cv2.DIST_L2, 5)
        sl = np.s_[y0 * s : y1 * s, x0 * s : x1 * s]
        d = cv2.resize(dist, None, fx=s, fy=s, interpolation=cv2.INTER_LINEAR)
        diff = hi[sl] - c
        score = np.sum(diff**2, axis=2) + 100 * np.maximum(0, d - 0.65) ** 2
        win = (score < best[sl]) & (d < 3.25)
        result[sl][win] = k
        best[sl][win] = score[win]
    unseen = ~np.isfinite(best)
    if unseen.any():
        result[unseen] = nearest_labels(hi.clip(0, 255).astype("uint8"), pal)[unseen]
    # Subpixel islands at acute corners have less than one pixel of native ink.
    for _ in range(3):
        cc = label(result.astype("int32"), background=-1, connectivity=1)
        counts = np.bincount(cc.ravel())
        small = counts[cc] < 1.25 * s * s
        if not small.any() or small.all():
            break
        # Local components are sparse. Fill each from the longest adjacent side.
        slices = ndi.find_objects(cc)
        for j in np.flatnonzero((counts > 0) & (counts < 1.25 * s * s)):
            a, b = slices[j - 1]
            roi = np.s_[
                max(a.start - 1, 0) : a.stop + 1, max(b.start - 1, 0) : b.stop + 1
            ]
            m = cc[roi] == j
            ring = ndi.binary_dilation(m) & ~m
            if ring.any():
                result[roi][m] = np.bincount(result[roi][ring]).argmax()
    return result


def recover_flat_hairlines(rgb, labels, palette, scale, color_cap):
    """Recover faint strokes that never reach the nearest-ink decision boundary.

    Restrict recovery to isolated, effectively one-ink components on uniform paper.
    Infer fractional coverage from the PNG. Weak ink receives a shared half-tone
    when the paint budget permits; otherwise retain the measured full ink.
    """
    if len(palette) < 2:
        return labels, palette
    native = labels[scale // 2 :: scale, scale // 2 :: scale]
    paper = int(np.bincount(native.ravel()).argmax())
    if (native == paper).mean() < 0.55:
        return labels, palette
    bg = palette[paper].astype(float)
    diff = bg - rgb.astype("f")
    mask = np.max(abs(diff), axis=2) > 11
    n, cc, stats, _ = cv2.connectedComponentsWithStats(
        mask.astype("uint8"), connectivity=8
    )
    source_paints = palette.copy()
    ink_ids = np.delete(np.arange(len(palette)), paper)
    vectors = bg - source_paints[ink_ids].astype(float)
    for j in range(1, n):
        x, y, w, h, area = stats[j]
        if area < 2 or area > max(3600, rgb.shape[0] * rgb.shape[1] * 0.002):
            continue
        sl = np.s_[max(y - 2, 0) : y + h + 2, max(x - 2, 0) : x + w + 2]
        roi = cc[sl] == j
        native_ink = (native[sl][roi] != paper).mean()
        if native_ink > 0.52:
            continue
        vals = diff[sl][roi]
        power = np.sum(vals**2, axis=1)
        v = vals[power >= np.percentile(power, 75)].mean(0)
        amp = (vectors @ v) / np.maximum(1, np.sum(vectors**2, axis=1))
        # Prefer the matching hue with the smallest necessary opacity correction.
        cost = np.linalg.norm(v - amp.clip(0, 1)[:, None] * vectors, axis=1) + 3 * abs(
            1 - amp
        )
        ix = int(cost.argmin())
        ink = ink_ids[ix]
        delta = vectors[ix]
        norm = max(1, delta @ delta)
        coverage = (diff[sl] @ delta / norm).clip(0, 1)
        residual = np.linalg.norm(vals - coverage[roi, None] * delta, axis=1)
        if np.percentile(residual, 80) > max(8, 0.12 * np.linalg.norm(v)):
            continue
        contrast = np.percentile(coverage[roi], 92)
        if contrast < 0.035:
            continue
        opacity = 0.5 if contrast < 0.57 else 1.0
        append_shade = False
        if opacity < 1:
            shade = np.rint(bg - opacity * delta).astype("uint8")
            distances = np.linalg.norm(palette.astype("f") - shade, axis=1)
            if distances.min() < 8:
                ink = int(distances.argmin())
            elif len(palette) < color_cap:
                ink = len(palette)
                append_shade = True
            else:
                opacity = 1.0
        if ink == paper:
            continue
        a = np.where(roi, coverage / opacity, 0).clip(0, 1).astype("f")
        hi = cv2.resize(a, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        maximum = cv2.resize(
            cv2.dilate(a, None),
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_LINEAR,
        )
        inside = hi > np.maximum(0.10, 0.47 * maximum)
        highslice = tuple(slice(z.start * scale, z.stop * scale) for z in sl)
        patch = labels[highslice]
        old = patch != paper
        # Compare integrated ink at native resolution. A candidate must
        # explain the measured local coverage and improve on the existing shape.
        previous = (bg - palette[patch]).astype("f") @ delta / norm
        combined = np.where(inside, np.maximum(previous, opacity), previous).astype("f")

        def error(level):
            low = cv2.resize(
                level.astype("f"), a.shape[::-1], interpolation=cv2.INTER_AREA
            )
            return np.mean((low - coverage) ** 2)

        if error(combined) < 0.96 * error(previous):
            if append_shade:
                palette = np.vstack([palette, shade])
                if ink == 256:
                    labels = labels.astype("uint16")
                    patch = labels[highslice]
            patch[inside & ~old] = ink
    return labels, palette


def label_dtype(count):
    return np.uint16 if count > 256 else np.uint8


def source_face_budget(rgb, quality):
    """Price losing one adjacent region in native-pixel RGB squared error."""
    scale_cost = {"compact": 8500.0, "balanced": 1650.0, "fidelity": 700.0}[quality]
    pilot = watershed_basins(rgb, 1)
    n = int(pilot.max())
    if n < 2:
        return max(1, n)
    _, count, _ = merge_rd(pilot, rgb, n, obj_cost=scale_cost)
    return int(count)


CORNER_DEG = 42.0
CORNER_SPAN = 4
SPAN_PX = 32.0
LINE_SAGITTA = 0.35
CHAIN_TOL = 0.37
BUDGET_FACES = 1.0
BUDGET_COLORS = 1.0


def border_cost(labels, means, pixels, neighbors, scale):
    residual = means[labels] - pixels
    return np.einsum("ij,ij->i", residual, residual) + 125 * scale * (
        labels != neighbors
    ).sum(0)


def refine_borders(reg, img, s, passes=3):
    """Move uncertain border pixels to a neighbouring face at lower colour and perimeter cost."""
    hi = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    n = int(reg.max()) + 1
    for _ in range(passes):
        ids = reg.ravel()
        area = np.maximum(np.bincount(ids, minlength=n), 1)
        means = np.column_stack(
            [
                np.bincount(ids, weights=channel.ravel(), minlength=n) / area
                for channel in hi.transpose(2, 0, 1)
            ]
        )
        for parity in (0, 1):
            levels = reg.astype("f")
            y, x = np.nonzero(cv2.dilate(levels, None) != cv2.erode(levels, None))
            use = (y + x) % 2 == parity
            y, x = y[use], x[use]
            if not len(x):
                continue
            here = reg[y, x]
            pixel = hi[y, x]
            neighbors = np.stack(
                [
                    reg[
                        (y + dy).clip(0, reg.shape[0] - 1),
                        (x + dx).clip(0, reg.shape[1] - 1),
                    ]
                    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0))
                ]
            )

            best = border_cost(here, means, pixel, neighbors, s)
            choice = here.copy()
            for other in neighbors:
                score = border_cost(other, means, pixel, neighbors, s)
                win = score + 15 < best
                choice[win] = other[win]
                best[win] = score[win]
            reg[y, x] = choice
    return label(reg, background=-1, connectivity=1).astype("int32")


def select_faces(labels, palette, scale, prior, source, density=None, detail=None):
    """Choose a nested segmentation using a measured loss allowance on this PNG."""
    # Use one shared fine partition: changing a budget does not change the initial
    # evidence available to a candidate. The measurement is before SVG curve fitting.
    src = source.astype("f")
    a = cv2.blur(src, (7, 7))
    va = np.maximum(0, cv2.blur(src * src, (7, 7)) - a * a)

    if density is not None:
        activity = np.sqrt(va.mean(2))
        content_weight = 0.22 + np.clip(activity / 16.0, 0.0, 1.0)
        norm = content_weight.mean()

    def score(g):
        got = cv2.resize(
            palette[g], source.shape[1::-1], interpolation=cv2.INTER_AREA
        ).astype("f")
        # Channelwise SSIM proxy on a regular 7x7 window.
        b = cv2.blur(got, (7, 7))
        vb = np.maximum(0, cv2.blur(got * got, (7, 7)) - b * b)
        cov = cv2.blur(src * got, (7, 7)) - a * b
        sim = ((2 * a * b + 6.5025) * (2 * cov + 58.5225)) / (
            (a * a + b * b + 6.5025) * (va + vb + 58.5225)
        )
        if density is not None:
            return float((sim.mean(2) * content_weight).mean() / norm)
        return float(sim.mean())

    best = None
    best_score = -np.inf
    curve = []
    for target in sorted(
        {max(2, round(prior * f)) for f in (1.0, 0.73, 0.52, 0.43, 0.34, 0.25, 0.19)},
        reverse=True,
    ):
        labels = prune_faces(labels, palette, scale, target, detail=detail)
        n = int(label(labels, background=-1, connectivity=1).max())
        if curve and curve[-1][0] == n:
            continue
        sim = score(labels)
        curve.append((n, sim))
        # Follow the measured rate-distortion curve. The budget supplies an
        # upper bound while this stopping rule can choose a much simpler image.
        best_score = max(sim, best_score)
        # If even the finest candidate cannot reproduce the source well,
        # protect its remaining structural detail rather than spending the
        # full simplification allowance on a difficult image.
        allowance = min(
            0.038,
            0.0068 + 0.62 * max(0.0, 0.976 - best_score),
            max(0.008, best_score - 0.90),
        )
        if density is not None:
            allowance = 0.007 + 0.088 * density
        limit = best_score - allowance
        if best is not None and sim < limit:
            # Interpolate inside the measured interval, then verify the actual
            # candidate. A coarse step should not determine thousands of faces.
            previous_n, previous_sim = curve[-2]
            fraction = (limit - sim) / max(1e-6, previous_sim - sim)
            trial_n = round(n + np.clip(fraction, 0, 1) * (previous_n - n))
            if n < trial_n < previous_n:
                trial = prune_faces(best, palette, scale, trial_n, detail=detail)
                trial_score = score(trial)
                curve.append(
                    (
                        int(label(trial, background=-1, connectivity=1).max()),
                        trial_score,
                    )
                )
                if trial_score >= limit - 0.0006:
                    best = trial
            break
        best = labels
    return best, curve


def segmentation(
    img,
    s,
    palette,
    budget,
    protected=None,
    *,
    style=False,
    region_inks=False,
    auto_faces=False,
    diagnostics=None,
    density=None,
    detail=None,
):
    # The symbol extractor uses a navy-on-light model. Apply it only to sparse
    # diagrams with substantial paper, not to densely painted tissue or cells.
    sparse_diagram = (np.min(img, axis=2) > 246).mean() > 0.48 and (
        np.ptp(img, axis=2) > 50
    ).mean() < 0.23
    if sparse_diagram:
        outlines = []
        base, arrows, frames = split_graphics(img, outlines)
        masks = ink_masks(arrows, frames, img.shape[1], img.shape[0], s)
    else:
        base = img
        masks = []
    regions = watershed_basins(cv2.bilateralFilter(base, 5, 9, 1.5), s)
    n = int(regions.max())
    initial_budget = max(8, round((3.1 if style else 2.25) * budget))
    if region_inks:
        initial_budget = max(8, round(2.45 * budget))
    if n > initial_budget:
        hires = cv2.resize(base, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        regions, n, _ = merge_rd(
            regions, hires, n, target=initial_budget, shape_alpha=0.66
        )
        del hires
    if n <= 1:
        if region_inks:
            palette, _ = split_palette(base, "compact", len(palette))
        high = cv2.resize(base, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        pal = palette
        labs = nearest_labels(high, pal)
    else:
        regions = refine_borders(regions, base, s)
        n = int(regions.max())
        if style and not region_inks:
            # Learn candidate paints on measured region interiors; preserve high-
            # coverage narrow strokes which a full-image histogram underweights.
            sample_ids = regions[s // 2 :: s, s // 2 :: s].ravel()
            sizes = np.bincount(sample_ids, minlength=n + 1)
            valid = sizes > 0
            means = np.column_stack(
                [
                    np.bincount(sample_ids, weights=c.ravel(), minlength=n + 1)[valid]
                    / sizes[valid]
                    for c in base.transpose(2, 0, 1)
                ]
            )
            weights = sizes[valid].astype(float) ** 0.65
            rng = np.random.default_rng(118)
            picks = rng.choice(len(means), 40000, p=weights / weights.sum())
            paint_samples = means[picks].round().clip(0, 255).astype("uint8")
            palette, _ = split_palette(
                base, "compact", len(palette), pigments=paint_samples
            )
        available = max(1, len(palette) - len(masks)) if region_inks else len(palette)
        labs, pal = assign_materials(
            regions,
            base,
            s,
            palette[:available],
            200 if region_inks or not style else 250,
            region_inks,
        )
    # Reserve palette entries for recovered vectors without exceeding the cap.
    n_extra = max(0, len(pal) + len(masks) - len(palette))
    if masks and n_extra and len(pal) > 1:
        # Relabel least represented non-ink colours before adding symbol paints.
        freq = np.bincount(labs.ravel(), minlength=len(pal))
        keep = np.argsort(-freq.astype(float), kind="stable")[
            : max(1, len(pal) - n_extra)
        ]
        remap = cKDTree(pal[keep]).query(pal)[1]
        labs = remap[labs].astype(label_dtype(len(palette)))
        pal = pal[keep]
    for mask, col in masks:
        if len(pal) < len(palette):
            paint_id = len(pal)
            pal = np.vstack([pal, col])
        else:
            paint_id = int(cKDTree(pal).query(col)[1])
        labs[mask] = paint_id
        if protected is not None:
            if arrows and mask is masks[0][0]:
                protected.extend((paint_id, curve) for curve in outlines)
            else:
                protected.extend(
                    (paint_id, curve)
                    for frame in frames
                    if frame.tag == NS + "rect"
                    for curve in frame_rings(frame)
                )
    if auto_faces:
        labs, face_curve = select_faces(labs, pal, s, budget, img, density, detail)
        if diagnostics is not None:
            diagnostics["face_curve"] = face_curve
        selected = int(label(labs, background=-1, connectivity=1).max())
    else:
        labs = prune_faces(labs, pal, s, budget)
        selected = budget
    labs, _ = recover_marks(labs, pal, img, s, contrast=18)
    if style and not region_inks:
        labs = prune_faces(labs, pal, s, max(selected + 4, round(1.12 * selected)))
    labs, slivers = absorb_ramp_slivers(labs, pal, s)
    pal = pooled_colors(img, labs, pal, s)
    labs, pal = unify_ink_families(labs, pal)
    labs, wedges = repaint_ink_wedges(labs, pal, s)
    if auto_faces:
        labs = simplify_paint_regions(labs, pal, s, protected)
    if diagnostics is not None:
        diagnostics.update(ramp_slivers=slivers, ink_wedges=wedges)
    return labs, pal


def number(v):
    return f"{float(v):.2f}"


def coords(values):
    return " ".join(map(number, values))


@dataclass
class Curve:
    start: tuple
    commands: list
    primitive: tuple | None = None
    # Identity is shared only by pieces of one complete, verified analytic ring.
    parent_primitive: tuple | None = None

    def backwards(self):
        reverse = []
        previous = self.start
        for cmd, params in self.commands:
            if cmd == "C":
                rev = params[2:4] + params[:2] + previous
            elif cmd == "Q":
                rev = params[:2] + previous
            elif cmd == "A":
                rev = params[:4] + (1 - params[4],) + previous
            else:
                rev = previous
            reverse.append((cmd, rev))
            previous = params[-2:]
        return Curve(previous, reverse[::-1], parent_primitive=self.parent_primitive)

    def data(self, move=True):
        commands = ["M " + coords(self.start)] if move else []
        for cmd, params in self.commands:
            if cmd == "A":
                rx, ry, angle, large, sweep, x, y = params
                values = (
                    f"{rx:.2f} {ry:.2f} {angle:.1f} {large:d} {sweep:d} {x:.2f} {y:.2f}"
                )
            else:
                values = coords(params)
            commands.append(cmd + " " + values)
        return "".join("\n  " + command for command in commands)


def rounded_rectangle(points, ellipse_error=None):
    """Fit one oriented rounded rectangle to a closed interface, including its four shared arcs.

    ``ellipse_error`` is the competing ellipse model's residual and is only used
    for model selection. Pass None when no ellipse was fitted; passing a made-up
    constant there turns that constant into the binding tolerance, which rejects
    every straight cap and connector in flat artwork.
    """
    (cx, cy), (w, h), deg = cv2.minAreaRect(points.astype("f"))
    if min(w, h) < 0.85 or len(points) < 8:
        return None
    ang = np.deg2rad(deg)
    co, si = np.cos(ang), np.sin(ang)
    dx, dy = (points - [cx, cy]).T
    xy = np.column_stack([co * dx + si * dy, -si * dx + co * dy])
    extent = np.array([w, h]) / 2

    def residual(r):
        q = np.abs(xy) - extent + r
        return np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0) - r

    best = None
    for r in np.linspace(0.0, extent.min(), 11):
        err = residual(r)
        mse = np.mean(err * err)
        if best is None or mse < best[0]:
            best = (mse, r, abs(err).max())
    rmse, r, worst = best
    rmse = rmse**0.5
    # A contour read from a raster is localisable only to about half a source
    # pixel, so demanding sub-0.2 px agreement asks the model to be more precise
    # than the evidence. The tight cap rejected 842 of 869 candidates on flat art
    # and left every straight bar, cap and connector as a free-form path. The
    # worst-deviation test below still refuses an organic blob with multi-pixel
    # wiggle, so only genuinely straight-sided regions pass.
    if (
        rmse > min(0.55, 0.30 + 0.06 * min(w, h))
        or worst > min(1.25, 0.45 * min(w, h))
        # Model selection must favour the simpler description. A rounded
        # rectangle has four free extents plus a corner radius and can mimic a
        # disc, so it may only displace the ellipse model when it explains the
        # same edge markedly better. An equality test let every near-circular
        # blob come out as a rounded rectangle.
        or (ellipse_error is not None and rmse > 0.80 * ellipse_error)
    ):
        return None
    # Do not turn a nearly circular ellipse into a rounded square.
    if 0.84 < w / h < 1.18 and r > extent.min() * 0.83:
        return None
    c = rounded_box_curve((cx, cy), (co, si), w, h, r)
    if cv2.contourArea(points.astype("f"), oriented=True) < 0:
        rev = c.backwards()
        rev.primitive = c.primitive
        return rev
    return c


def rounded_box_curve(center, axis, w, h, radius):
    """One oriented primitive and its identical line/arc boundary."""
    cx, cy = center
    co, si = axis
    deg = np.degrees(np.arctan2(si, co))
    u, v = w / 2, h / 2
    r = max(0.0, min(radius, min(u, v) - 0.001))
    # Below a fifth of a pixel the corner arc is indistinguishable from the
    # corner itself, and emitting it doubles the command count of every plain
    # rectangle without moving a single point.
    sharp = r < 0.2
    if sharp:
        r = 0.0

    def world(x, y):
        return (cx + co * x - si * y, cy + si * x + co * y)

    start = world(-u, -v)
    commands = []
    for straight, bend in [
        ((u - r, -v), (u, -v + r)),
        ((u, v - r), (u - r, v)),
        ((-u + r, v), (-u, v - r)),
        ((-u, -v + r), (-u + r, -v)),
    ]:
        commands.append(("L", world(*straight)))
        if not sharp:
            commands.append(("A", (r, r, 0.0, 0, 1, *world(*bend))))
    attrs = {
        "x": -u,
        "y": -v,
        "width": w,
        "height": h,
        "rx": r,
        "transform": f"translate({coords((cx, cy))}) rotate({number(deg)})",
    }
    # A squat capsule without appreciable flat sides is poorly identified as
    # a rectangle. Keep the same accurate arc outline as a path in that case.
    identifiable = max(w, h) / min(w, h) >= 2.0 or r < 0.43 * min(w, h)
    return Curve(start, commands, ("rect", attrs) if identifiable else None)


def fit_span(points, tolerance):
    """Compress an arc-length sampled span with bounded line, circular arc, Q or C residual."""
    if len(points) < 3:
        return [("L", tuple(points[-1]))]
    p0, p1 = points[0], points[-1]
    chord = p1 - p0
    length = np.linalg.norm(chord)
    if length < 0.12:
        m = len(points) // 2
        return fit_span(points[: m + 1], tolerance) + fit_span(points[m:], tolerance)
    axis = chord / length
    normal = np.array([-axis[1], axis[0]])
    local = points - (p0 + p1) * 0.5
    x, y = local @ axis, local @ normal
    # A chord is the right model only when the boundary really is straight.
    # "Within tolerance" answers a different question: measured against its own
    # chord, a gentle arc is always within tolerance because its sagitta grows
    # with the square of the span. On a 100 px radius a chord may reach 14 px and
    # still pass, so a large smooth curve could come back as a run of long
    # straight edges while the same boundary was accepted as an arc whenever it
    # happened to be cut into shorter pieces.
    #
    # The signal that separates the two is which side of the chord the boundary
    # sits on. An arc bulges to one side throughout, so its signed deviations add
    # up to nearly their absolute sum; a straight run is noise about the chord and
    # cancels. Take the line only when there is no consistent bulge and let the
    # arc and Bezier models below describe the rest.
    bulge = abs(float(y.sum())) / max(1e-9, float(np.abs(y).sum()))
    sagitta = float(abs(y).max())
    # Subpixel deviations alone give unreliable signs; accept a straight
    # segment if its measured sagitta is smaller than the straightness bound.
    if (
        sagitta < tolerance * 0.70
        and np.max(abs(x)) <= length * 0.5 + tolerance * 0.4
        and (bulge < 0.55 or sagitta < tolerance * LINE_SAGITTA)
    ):
        return [("L", tuple(p1))]
    # A circle constrained to the chord endpoints has only one free parameter.
    yy = y @ y
    if yy > 1e-7 and len(points) >= 4:
        height = (y @ (x * x + y * y - length**2 * 0.25)) / (2 * yy)
        radius = np.hypot(length * 0.5, height)
        theta = np.unwrap(np.arctan2(y - height, x))
        swept = theta[-1] - theta[0]
        residual = abs(np.hypot(x, y - height) - radius)
        if (
            0.90 < abs(swept) < 5.7
            and residual.max() < tolerance * 0.78
            and np.min(np.diff(theta) * np.sign(swept)) > -0.04
        ):
            return [
                ("A", (radius, radius, 0, int(abs(swept) > np.pi), int(swept > 0), *p1))
            ]
    # Fit the quadratic control to the measured points; reproject samples by
    # Newton's method so a change of speed along a Bezier is not a geometry error.
    t = np.linspace(0, 1, len(points))[:, None]
    b = 2 * t * (1 - t)
    control = ((points - ((1 - t) ** 2 * p0 + t * t * p1)) * b).sum(0) / np.maximum(
        (b * b).sum(), 1e-9
    )
    for _ in range(2):
        fit = (1 - t) ** 2 * p0 + 2 * t * (1 - t) * control + t * t * p1
        vel = 2 * ((1 - t) * (control - p0) + t * (p1 - control))
        t = np.clip(
            t
            - ((fit - points) * vel).sum(1, keepdims=True)
            / np.maximum((vel * vel).sum(1, keepdims=True), 0.001),
            0,
            1,
        )
    fitted = (1 - t) ** 2 * p0 + 2 * t * (1 - t) * control + t * t * p1
    err = np.linalg.norm(fitted - points, axis=1)
    if err.max() < tolerance and np.min(np.diff(t[:, 0])) >= -0.012:
        return [("Q", (*control, *p1))]
    n = len(points)
    span = min(2, n - 1)
    tang0 = points[span] - p0
    tang1 = p1 - points[-1 - span]
    tang0 /= max(np.linalg.norm(tang0), 0.00001)
    tang1 /= max(np.linalg.norm(tang1), 0.00001)
    t = np.linspace(0, 1, n)[:, None]
    u = 1 - t
    b0 = 3 * u * u * t
    b1 = 3 * u * t * t
    residual = points - ((u**3 + b0) * p0 + (t**3 + b1) * p1)
    design = np.column_stack([(b0 * tang0).ravel(), (-b1 * tang1).ravel()])
    handle = np.linalg.lstsq(design, residual.ravel(), rcond=None)[0]
    handle = np.clip(handle, 0, 0.76 * length)
    c1 = p0 + handle[0] * tang0
    c2 = p1 - handle[1] * tang1
    fit = u**3 * p0 + b0 * c1 + b1 * c2 + t**3 * p1
    err = np.linalg.norm(fit - points, axis=1)
    if err.max() < tolerance * 0.97:
        return [("C", (*c1, *c2, *p1))]
    split = int(np.clip(err.argmax(), max(1, n // 6), min(n - 2, n - n // 6)))
    return fit_span(points[: split + 1], tolerance) + fit_span(
        points[split:], tolerance
    )


def primitive_curve(points, *, verify_corners=False):
    """Accept an analytic shape only when the complete closed edge fits it."""
    x, y = points.min(0)
    X, Y = points.max(0)
    w, h = X - x, Y - y
    area = cv2.contourArea(points.astype("f"))
    if min(w, h) <= 1:
        return None
    if (
        min(w, h) >= 3
        and area / (w * h) > 0.978
        and (not verify_corners or supported_square_corners(points))
    ):
        start = (x, y)
        vertices = [(X, y), (X, Y), (x, Y)]
        if cv2.contourArea(points.astype("f"), oriented=True) < 0:
            vertices.reverse()
        commands = [("L", q) for q in [*vertices, start]]
        return Curve(
            start, commands, ("rect", {"x": x, "y": y, "width": w, "height": h})
        )
    if len(points) < 8:
        return None
    if min(w, h) < 2.4:
        return rounded_rectangle(points)
    (cx, cy), (d1, d2), angle = cv2.fitEllipse(points.astype("f"))
    a, b = d1 / 2, d2 / 2
    if a <= 0 or b <= 0:
        return None
    theta = np.deg2rad(angle)
    c, s = np.cos(theta), np.sin(theta)
    dx, dy = (points - [cx, cy]).T
    radius = np.hypot((c * dx + s * dy) / a, (c * dy - s * dx) / b)
    # Orthogonal first-order distance on the ellipse, comparable to the
    # signed distance used for the competing rounded-rectangle model.
    ex = (c * dx + s * dy) / a
    ey = (-s * dx + c * dy) / b
    ed = abs(radius - 1) / np.maximum(
        0.00001, np.hypot(ex / a, ey / b) / np.maximum(0.0001, radius)
    )
    rect = rounded_rectangle(points, np.sqrt(np.mean(ed * ed)))
    if rect is not None:
        return rect
    if b / a > 4 or abs(area / (np.pi * a * b) - 1) > 0.065:
        return None
    if np.quantile(abs(radius - 1) * a, 0.94) > 0.23 + min(0.11, 0.015 * a):
        return None
    # A raster disc never fits an ellipse with exactly equal axes: antialiasing
    # and the watershed boundary leave a one or two percent difference. Judge by
    # how well a single radius explains the samples instead of by the raw axis
    # gap, so a drawn circle stays a circle and is not rotated arbitrarily.
    disc = np.sqrt(a * b)
    radial = np.hypot(dx, dy)
    circle_residual = float(np.quantile(np.abs(radial - disc), 0.94))
    near = np.clip(radius, 0.5, 2.0)
    ellipse_residual = float(np.quantile(np.abs(radial * (1 - 1 / near)), 0.94))
    if (
        circle_residual <= 0.34 + 0.012 * disc
        and circle_residual <= ellipse_residual + 0.06
    ):
        a = b = disc
        angle = 0
        c, s = 1.0, 0.0
        native = ("circle", {"cx": cx, "cy": cy, "r": a})
    else:
        native = (
            "ellipse",
            {
                "cx": 0.0,
                "cy": 0.0,
                "rx": a,
                "ry": b,
                "transform": f"translate({coords((cx, cy))}) rotate({number(angle)})",
            },
        )
    start = (cx + a * c, cy + a * s)
    opp = (cx - a * c, cy - a * s)
    # Respect input winding so the common arc also closes the neighbouring hole.
    sweep = int(cv2.contourArea(points.astype("f"), oriented=True) > 0)
    arc = (a, b, angle, 0, sweep)
    return Curve(start, [("A", arc + opp), ("A", arc + start)], native)


def simple_edge(points, tol):
    """Choose a whole line or a constant-curvature arc inside a subpixel error tube."""
    chord = points[-1] - points[0]
    length = np.linalg.norm(chord)
    if length < 2.0:
        return None
    direction = chord / length
    normal = np.array([-direction[1], direction[0]])
    rel = points - (points[0] + points[-1]) * 0.5
    x, y = rel @ direction, rel @ normal
    if np.min(np.diff(x)) < -0.07:
        return None
    if np.max(abs(y)) <= tol and np.mean(y * y) <= (tol * 0.65) ** 2:
        return ("L", tuple(points[-1]))
    if len(points) < 5 or length < 3.2 or y @ y < 1e-6:
        return None
    offset = y @ (x * x + y * y - 0.25 * length**2) / (2 * (y @ y))
    radius = np.hypot(length * 0.5, offset)
    angle = np.unwrap(np.arctan2(y - offset, x))
    sweep = angle[-1] - angle[0]
    if not 0.18 < abs(sweep) < 2.95 or np.min(np.sign(sweep) * np.diff(angle)) < -0.012:
        return None
    dev = abs(np.hypot(x, y - offset) - radius)
    if dev.max() > 0.82 * tol or np.mean(dev * dev) > (tol * 0.42) ** 2:
        return None
    return ("A", (radius, radius, 0, 0, int(sweep > 0), *points[-1]))


def simplify_fitted_runs(points, commands):
    """Join neighbouring fitted spans only where their original sampled contour agrees."""
    if len(commands) < 2:
        return commands
    # fit_span endpoints are samples in path order. Resolve repeated coordinates
    # using the nearest following index, including the closing duplicate.
    index = defaultdict(list)
    for k, pt in enumerate(points):
        index[tuple(pt)].append(k)
    ends = [0]
    for cmd, args in commands:
        options = index.get(tuple(args[-2:]), ())
        nxt = next((k for k in options if k > ends[-1]), None)
        if nxt is None:
            return commands
        ends.append(nxt)
    if ends[-1] != len(points) - 1:
        return commands
    out = []
    i = 0
    while i < len(commands):
        for j in range(min(len(commands), i + 7), i + 1, -1):
            part = points[ends[i] : ends[j] + 1]
            if len(part) < 5:
                continue
            # Keep genuine corners: a local change of direction over 2 px must
            # be consistent with the fitted primitive, not an isolated turn.
            step = min(2, (len(part) - 1) // 2)
            left = part[step:-step] - part[: -2 * step]
            right = part[2 * step :] - part[step:-step]
            if np.any(
                np.sum(left * right, axis=1)
                < 0.79 * np.linalg.norm(left, axis=1) * np.linalg.norm(right, axis=1)
            ):
                continue
            primitive = simple_edge(part, 0.37)
            if primitive is not None:
                out.append(primitive)
                i = j
                break
        else:
            out.append(commands[i])
            i += 1
    return out


def boundary_profile(points, closed, source, paints):
    """Locate a two-paint transition in the PNG along the fitted grid normals."""
    a, b = np.asarray(paints, dtype=float)
    delta = b - a
    contrast = np.linalg.norm(delta)
    if contrast < 4 or len(points) < 9:
        return points, 0.0
    tangents = ndi.gaussian_filter1d(
        points, 1.8, order=1, axis=0, mode="wrap" if closed else "nearest"
    )
    norm = np.maximum(1.0e-5, np.linalg.norm(tangents, axis=1))
    normals = np.column_stack((-tangents[:, 1], tangents[:, 0])) / norm[:, None]
    sample_at = (
        points[:, None, :]
        + normals[:, None, :] * np.array([-1.35, -0.55, 0, 0.55, 1.35])[None, :, None]
        - 0.5
    )
    # Index the local pixels directly; OpenCV remap has a 32767-row limit.
    xy = np.clip(sample_at, 0, np.array(source.shape[1::-1]) - 1)
    ij = xy.astype(np.intp)
    x, y = ij.transpose(2, 0, 1)
    X = np.minimum(x + 1, source.shape[1] - 1)
    Y = np.minimum(y + 1, source.shape[0] - 1)
    fx, fy = (xy - ij).transpose(2, 0, 1)[:, :, :, None]
    rgb = (1 - fy) * ((1 - fx) * source[y, x] + fx * source[y, X]) + fy * (
        (1 - fx) * source[Y, x] + fx * source[Y, X]
    )
    fractions = ((rgb - a) @ delta) / (contrast * contrast)
    across = abs(fractions[:, -1] - fractions[:, 0])
    soft = (
        float(np.clip((0.32 - np.median(across)) / 0.26, 0, 1))
        if contrast < 80
        else 0.0
    )
    slope = (fractions[:, 3] - fractions[:, 1]) / 1.10
    ok = (
        (across > 0.30)
        & (abs(slope) > 0.12)
        & (np.min(fractions[:, [0, -1]], axis=1) < 0.47)
        & (np.max(fractions[:, [0, -1]], axis=1) > 0.53)
    )
    # Reject a third pigment or the other edge of a thin stroke.
    error = np.linalg.norm(rgb[:, 2] - a - fractions[:, 2, None] * delta, axis=1)
    ok &= error < max(10, 0.22 * contrast)
    offset = np.zeros(len(points))
    offset[ok] = np.clip((0.5 - fractions[ok, 2]) / slope[ok], -0.80, 0.80)
    offset = ndi.gaussian_filter1d(offset, 1.65, mode="wrap" if closed else "nearest")
    if not closed:
        offset *= np.clip(
            np.minimum(np.arange(len(points)), np.arange(len(points))[::-1]) / 5, 0, 1
        )
    return points + normals * offset[:, None], soft


def align_tonal_boundary(points, closed, image, faces, pair, paints):
    """Follow a long shading transition to the equal-colour contour in the PNG.

    Move only where the normal crosses a monotonic colour ramp and the whole
    search interval stays inside these two faces. Short junctions and narrow
    foreground details therefore cannot be crossed by a shading boundary.
    """
    delta = np.subtract(paints[1], paints[0], dtype=float)
    span = delta @ delta
    if len(points) < 65 or not 36 < span < 80**2:
        return points
    mode = "wrap" if closed else "nearest"
    tangent = ndi.gaussian_filter1d(points, 4.0, order=1, axis=0, mode=mode)
    normal = np.column_stack((-tangent[:, 1], tangent[:, 0])) / np.maximum(
        1.0e-6, np.linalg.norm(tangent, axis=1)[:, None]
    )
    offsets = np.arange(-6.0, 7.0, 2.0)
    xy = points[:, None, :] + normal[:, None, :] * offsets[None, :, None]
    scale = faces.shape[0] // image.shape[0]
    # Check material ownership at fine-grid spacing, including narrow third
    # faces between the native RGB samples and repeated crossings of one face.
    limit = np.array(faces.shape[1::-1]) - 1
    clear = np.ones(len(points), bool)
    transitions = np.zeros(len(points), int)
    previous = None
    for t in np.linspace(offsets[0], offsets[-1], 12 * scale + 1):
        ij = np.clip(np.floor((points + t * normal) * scale).astype(int), 0, limit)
        owner = faces[ij[:, 1], ij[:, 0]]
        clear &= (owner == pair[0]) | (owner == pair[1])
        if previous is not None:
            transitions += previous != owner
        previous = owner
    clear &= transitions == 1
    if not clear.any():
        return points
    # Bilinear evaluation on an optically smoothed copy of the source suppresses
    # sampling-phase jitter without changing the working coordinate system.
    loc = np.clip(xy - 0.5, 0, np.array(image.shape[1::-1]) - 1)
    ij = loc.astype(int)
    x, y = ij.transpose(2, 0, 1)
    fx, fy = (loc - ij).transpose(2, 0, 1)[:, :, :, None]
    X = np.minimum(x + 1, image.shape[1] - 1)
    Y = np.minimum(y + 1, image.shape[0] - 1)
    rgb = (1 - fy) * ((1 - fx) * image[y, x] + fx * image[y, X]) + fy * (
        (1 - fx) * image[Y, x] + fx * image[Y, X]
    )
    fraction = (rgb - paints[0]) @ delta / span
    frac = np.where((fraction[:, 0] < fraction[:, -1])[:, None], fraction, 1 - fraction)
    steps = np.diff(frac, axis=1)
    valid = (
        clear
        & (frac[:, 0] < 0.47)
        & (frac[:, -1] > 0.53)
        & (steps.min(1) > -0.045)
        & (steps.max(1) < 0.46)
    )
    chroma_error = np.linalg.norm(
        rgb[:, 3] - paints[0] - fraction[:, 3, None] * delta, axis=1
    )
    valid &= chroma_error < max(5.0, 0.30 * np.sqrt(span))
    row = np.arange(len(points))
    left = ((frac < 0.5).sum(1) - 1).clip(0, len(offsets) - 2)
    cross = offsets[left] + 2.0 * (0.5 - frac[row, left]) / np.maximum(
        0.015, steps[row, left]
    )
    movement = ndi.gaussian_filter1d(
        np.where(valid, cross.clip(-3.0, 3.0), 0.0), 4.0, mode=mode
    )
    movement[~valid] = 0.0
    if not closed:
        movement *= np.clip(np.minimum(row, row[::-1]) / 14.0, 0, 1)
    return points + normal * movement[:, None]


def smooth_interface(points, sigma, closed):
    """Smooth an open curve with odd reflection to keep both junctions fixed."""
    if closed:
        return ndi.gaussian_filter1d(points, sigma, axis=0, mode="wrap")
    pad = min(len(points) - 1, max(1, int(np.ceil(4 * sigma))))
    padded = np.pad(points, ((pad, pad), (0, 0)), mode="reflect", reflect_type="odd")
    return ndi.gaussian_filter1d(padded, sigma, axis=0)[pad:-pad]


def supported_square_corners(points):
    """Check the four corners individually before snapping a contour to a box."""
    lo = points.min(0)
    hi = points.max(0)
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            if np.min(np.hypot(points[:, 0] - x, points[:, 1] - y)) > 0.85:
                return False
    return True


def fit_chain(
    points,
    closed,
    contrast,
    *,
    measured=False,
    source=None,
    paints=None,
    tone=None,
    verify_corners=False,
):
    """Fit lines and Beziers once per interface; junctions are fixed endpoints."""

    if len(points) < 3:
        return Curve(tuple(points[0]), [("L", tuple(points[-1]))])
    p = points[:-1] if closed else points
    dist = np.r_[0, np.linalg.norm(np.diff(points, axis=0), axis=1).cumsum()]
    length = dist[-1]
    if length < 1.5 and not closed:
        return Curve(tuple(p[0]), [("L", tuple(p[-1]))])
    n = max(4, round(length / (0.25 if measured else 0.34)))
    arc = np.linspace(0, length, n, endpoint=not closed)
    points = np.column_stack([np.interp(arc, dist, c) for c in points.T])
    soft = 0.0
    if source is not None:
        points, soft = boundary_profile(points, closed, source, paints)
    if tone is not None and soft > 0.15:
        points = align_tonal_boundary(points, closed, *tone, paints)
    # At a well-defined physical edge only remove sampling-scale stairs.
    # A boundary separating two quantised shades of a smooth ramp can move
    # further without cutting through an actual edge.
    radius = 0.64 + soft * min(3.5, length * 0.024)
    if measured:
        # A retained high-resolution ink boundary needs less smoothing than
        # the ordinary stair-stepped segmentation contour.
        radius = 0.20
    sigma = radius * len(points) / length
    smooth = ndi.gaussian_filter1d(
        points, sigma, axis=0, mode="wrap" if closed else "nearest"
    )
    fair = (
        float(np.clip((95.0 - contrast) / 75.0, 0.0, 1.0))
        if tone is not None and not measured
        else 0.0
    )
    fair = (
        max(fair, soft) * min(1.0, max(0.0, (length - 7.0) / 14.0))
        if tone is not None
        else 0.0
    )
    if fair > 0:
        # Suppress short reversals, while limiting displacement and preserving
        # a sharp turn visible at both the fine and coarser scale.
        fine = smooth_interface(points, sigma, closed)
        broad = smooth_interface(
            points,
            max(sigma, min(2.4 + 4.0 * soft, length * 0.09) * len(points) / length),
            closed,
        )
        movement = broad - fine
        displacement = np.linalg.norm(movement, axis=1)
        span = min(5, (len(fine) - 1) // 2)
        before = np.roll(fine, span, axis=0)
        after = np.roll(fine, -span, axis=0)
        l, r = fine - before, after - fine
        cosine = (l * r).sum(1) / np.maximum(
            1e-8, np.linalg.norm(l, axis=1) * np.linalg.norm(r, axis=1)
        )
        weight = np.clip((cosine - 0.35) / 0.55, 0.0, 1.0)
        if not closed:
            weight[:span] = weight[-span:] = 1.0
        cap = 0.42 + 1.5 * soft
        candidate = (
            fine
            + movement
            * (weight * np.minimum(1.0, cap / np.maximum(displacement, 1e-8)))[:, None]
        )
        smooth = smooth * (1 - fair) + candidate * fair
    if closed:
        prim = primitive_curve(smooth, verify_corners=verify_corners)
        if prim:
            return prim
        smooth = np.vstack([smooth, smooth[0]])
    else:
        smooth[0] = p[0]
        smooth[-1] = p[-1]
    # Long spans are attempted before subdividing; close loops have at least
    # two spans. Curvature, not a fixed number of vertices, controls the split.
    sampled = smooth[::2]
    if not np.array_equal(sampled[-1], smooth[-1]):
        sampled = np.vstack([sampled, smooth[-1]])
    n = len(sampled) - 1
    tolerance = 0.26 if measured else CHAIN_TOL + 0.55 * soft
    if source is not None and not measured:
        tolerance += 0.15 * fair
    cuts = np.unique(
        np.linspace(
            0, n, max(2 if closed else 1, int(np.ceil(length / SPAN_PX))) + 1, dtype=int
        )
    )
    # Arc length alone cannot see a corner: a 60 px span that crosses three sides
    # of a small rectangle can be fitted with one curve across its corners.
    # Anchor sustained turns before fitting the spans.
    if CORNER_DEG > 0.0 and not measured:
        # Look for corners on ``smooth``, not on ``sampled``: sampled is every
        # other point (0.68 px), so span=2 spans 2.72 px and steps straight over
        # the corner of a 1.5 px wide bar.
        hit = _corner_idx(list(smooth), CORNER_DEG, CORNER_SPAN)
        if hit:
            extra = np.asarray([min(n, max(0, h // 2)) for h in hit], dtype=int)
            cuts = np.unique(np.r_[cuts, extra])
    commands = []
    for i, j in itertools.pairwise(cuts):
        commands.extend(fit_span(sampled[i : j + 1], tolerance))
    return Curve(tuple(smooth[0]), simplify_fitted_runs(sampled, commands))


def edge_groups(faces):
    """Grid edges oriented so the smaller component ID is on the right."""
    _h, w = faces.shape
    stride = w + 1
    pad = np.pad(faces, 1)
    top, bottom = pad[:-1, 1:-1], pad[1:, 1:-1]
    y, x = np.nonzero(top != bottom)
    a = y * stride + x
    left, right = pad[1:-1, :-1], pad[1:-1, 1:]
    v, u = np.nonzero(left != right)
    b = v * stride + u
    head = np.r_[a, b]
    tail = np.r_[a + 1, b + stride]
    rhs = np.r_[bottom[y, x], left[v, u]]
    lhs = np.r_[top[y, x], right[v, u]]
    swap = rhs > lhs
    starts = np.where(swap, tail, head)
    ends = np.where(swap, head, tail)
    radix = int(faces.max()) + 1
    keys = np.minimum(rhs, lhs).astype("int64") * radix + np.maximum(rhs, lhs)
    order = np.argsort(keys, kind="stable")
    for ids in np.split(order, np.flatnonzero(np.diff(keys[order])) + 1):
        pair = divmod(int(keys[ids[0]]), radix)
        yield pair, starts[ids].tolist(), ends[ids].tolist()


def chains(starts, ends):
    outgoing = defaultdict(list)
    incoming = Counter(ends)
    for i, x in enumerate(starts):
        outgoing[x].append(i)
    used = set()

    def junction(v):
        return len(outgoing[v]) != 1 or incoming[v] != 1

    for i in [i for i, v in enumerate(starts) if junction(v)] + list(
        range(len(starts))
    ):
        if i in used:
            continue
        points = [starts[i]]
        while i not in used:
            used.add(i)
            v = ends[i]
            points.append(v)
            if junction(v):
                break
            i = outgoing[v][0]
        yield points


def curve_part(start, command, lo, hi):
    """Exact subcurve on [lo,hi] of an ink line, Bezier or circular fillet."""
    kind, args = command
    end = np.asarray(args[-2:])
    if kind == "A":
        radius, _, _, large, sweep, _, _ = args
        chord = end - start
        length = np.linalg.norm(chord)
        normal = np.array([-chord[1], chord[0]]) / max(length, 1e-15)
        center = (start + end) / 2 + (1 if large != sweep else -1) * normal * np.sqrt(
            max(0, radius**2 - (length / 2) ** 2)
        )
        angle = np.arctan2(*(start - center)[::-1])
        end_angle = np.arctan2(*(end - center)[::-1])
        span = (
            (end_angle - angle) % (2 * np.pi)
            if sweep
            else -((angle - end_angle) % (2 * np.pi))
        )

        def point(t):
            theta = angle + span * t
            return center + radius * np.stack((np.cos(theta), np.sin(theta)), axis=-1)

        a, b = point(lo), point(hi)
        return a, (
            "A",
            (radius, radius, 0, int(abs(span * (hi - lo)) > np.pi), sweep, *b),
        )
    controls = np.vstack((start, np.reshape(args, (-1, 2))))

    def bezier(c, t):
        while len(c) > 1:
            c = (1 - t) * c[:-1] + t * c[1:]
        return c[0]

    a, b = bezier(controls, lo), bezier(controls, hi)
    if kind == "L":
        return a, ("L", tuple(b))
    tangents = np.diff(controls, axis=0)
    first = a + (hi - lo) * bezier(tangents, lo)
    if kind == "Q":
        return a, ("Q", (*first, *b))
    last = b - (hi - lo) * bezier(tangents, hi)
    return a, ("C", (*first, *last, *b))


class InkRing:
    """Sample only for matching grid vertices. SVG geometry comes from the original commands."""

    def __init__(self, curve):
        self.curve = curve
        self.starts = [
            np.asarray(p)
            for p in [curve.start, *[c[1][-2:] for c in curve.commands[:-1]]]
        ]
        samples = []
        params = []
        for i, ((kind, args), start) in enumerate(zip(curve.commands, self.starts)):
            if kind == "A":
                length = np.pi * 2 * args[0]
            else:
                polygon = np.vstack([start, np.reshape(args, (-1, 2))])
                length = np.linalg.norm(np.diff(polygon, axis=0), axis=1).sum()
            count = max(2, int(np.ceil(length / 0.16)))
            ts = np.arange(count) / count
            params.extend(i + ts)
            if kind == "L":
                samples.extend(start + ts[:, None] * (np.asarray(args) - start))
            elif kind in ("C", "Q"):
                controls = np.vstack([start, np.reshape(args, (-1, 2))])[:, None, :]
                while len(controls) > 1:
                    controls = (1 - ts[:, None]) * controls[:-1] + ts[
                        :, None
                    ] * controls[1:]
                samples.extend(controls[0])
            else:
                for t in ts:
                    samples.append(curve_part(start, (kind, args), t, t)[0])
        self.samples = np.array(samples)
        self.params = np.array(params)
        self.tree = cKDTree(self.samples)

    def piece(self, lo, hi):
        n = len(self.curve.commands)
        if hi <= lo:
            hi += n
        commands = []
        for k in range(int(lo), int(np.ceil(hi))):
            i = k % n
            first, last = max(0.0, lo - k), min(1.0, hi - k)
            if first == 0 and last == 1:
                pt, cmd = self.starts[i], self.curve.commands[i]
            else:
                pt, cmd = curve_part(
                    self.starts[i], self.curve.commands[i], first, last
                )
            if not commands:
                start = tuple(pt)
            commands.append(cmd)
        return Curve(start, commands)


def ink_interfaces(chains_with_faces, face_paints, protected, grid_shape, scale):
    """Map grid topology onto preserved ring geometry, including multi-colour junctions.

    Require one complete cycle and a two-way proximity check before replacing
    any part of a ring. Collisions, pruning and broken cycles use the grid tracer.
    """
    h, w = grid_shape
    rings = [InkRing(c) for _, c in protected]
    material_sets = [
        paint if isinstance(paint, frozenset) else frozenset([paint])
        for paint, _ in protected
    ]
    paints = frozenset().union(*material_sets)
    pts = np.vstack([r.samples for r in rings])
    owners = np.repeat(np.arange(len(rings)), [len(r.samples) for r in rings])
    tree = cKDTree(pts)
    by_ring = defaultdict(list)
    junctions = set()
    for idx, (right, left, seq) in enumerate(chains_with_faces):
        if seq[0] != seq[-1]:
            junctions.update((seq[0], seq[-1]))
        if not right:
            continue
        side = face_paints[right] in paints
        if side == (face_paints[left] in paints):
            continue
        oriented = seq if side else seq[::-1]
        yy, xx = np.divmod(oriented, w + 1)
        xy = np.column_stack([xx, yy]) / scale
        dist, near = tree.query(xy)
        owner = int(owners[near[len(near) // 2]])
        ink_paint = face_paints[right if side else left]
        if (
            ink_paint in material_sets[owner]
            and (owners[near] == owner).all()
            and dist.max() < 0.58 + 0.85 / scale
        ):
            by_ring[owner].append((idx, oriented[0], oriented[-1], side, xy))

    # A connector spanning different background fills must be split at their
    # junctions. Split the true curve and move the adjacent chains' endpoints.
    proposals = []
    for owner, items in by_ring.items():
        outgoing = {v[1]: v for v in items}
        ends = {v[2] for v in items}
        if len(outgoing) != len(items) or set(outgoing) != ends:
            continue
        ordered = [items[0]]
        while len(ordered) < len(items):
            nxt = outgoing[ordered[-1][2]]
            if nxt[0] == ordered[0][0]:
                break
            ordered.append(nxt)
        if len(ordered) != len(items) or ordered[-1][2] != ordered[0][1]:
            continue
        xy = np.vstack([it[-1][:-1] for it in ordered])
        ring = rings[owner]
        if np.max(cKDTree(xy).query(ring.samples)[0]) > 0.58 + 0.85 / scale:
            continue

        def winding(v):
            return np.sign(cv2.contourArea(v.astype("f"), oriented=True))

        if winding(xy) != winding(ring.samples):
            ring = InkRing(ring.curve.backwards())
        cut = ring.tree.query([it[-1][0] for it in ordered])[1]
        if len(cut) > 1:
            steps = (np.roll(cut, -1) - cut) % len(ring.samples)
            if np.any(steps == 0) or steps.sum() != len(ring.samples):
                continue
        replacements = {}
        moved = {}
        for j, (idx, node, _, side, _) in enumerate(ordered):
            if len(ordered) == 1 and node not in junctions:
                seg = ring.curve
            else:
                seg = ring.piece(
                    ring.params[cut[j]], ring.params[cut[(j + 1) % len(cut)]]
                )
                moved[node] = seg.start
            result = seg if side else seg.backwards()
            result.parent_primitive = rings[owner].curve.primitive
            if len(ordered) == 1 and node not in junctions:
                result.primitive = rings[owner].curve.primitive
            replacements[idx] = result
        proposals.append((replacements, moved))
    collisions = Counter(node for _, moves in proposals for node in moves)
    replacement = {}
    positions = {}
    for repl, moves in proposals:
        if any(
            collisions[n] > 1 or n % (w + 1) in (0, w) or n // (w + 1) in (0, h)
            for n in moves
        ):
            continue
        replacement.update(repl)
        positions.update(moves)
    return replacement, positions


def tonal_interfaces(faces, colors, scale, source):
    """Measure each boundary's support by cross sections of the original PNG."""
    radix = int(faces.max()) + 1
    soft_source = cv2.GaussianBlur(source, (0, 0), 0.55)
    keys, support, trusted = [], [], []
    for transposed in (False, True):
        field = faces.T if transposed else faces
        image = soft_source.transpose(1, 0, 2) if transposed else soft_source
        y, x = np.nonzero(field[:, :-1] != field[:, 1:])
        a, b = field[y, x], field[y, x + 1]
        keys.append(np.minimum(a, b).astype("int64") * radix + np.maximum(a, b))
        left = np.maximum(x - scale, 0)
        right = np.minimum(x + 1 + scale, field.shape[1] - 1)
        valid = (field[y, left] == a) & (field[y, right] == b)
        # Pixel centres are half-integers on both the native and the fine grid.
        sy = np.clip((y + 0.5) / scale - 0.5, 0, image.shape[0] - 1)
        iy = sy.astype(int)
        iy1 = np.minimum(iy + 1, image.shape[0] - 1)
        fy = (sy - iy)[:, None]

        def samples(fine_x):
            sx = np.clip((fine_x + 0.5) / scale - 0.5, 0, image.shape[1] - 1)
            ix = sx.astype(int)
            ix1 = np.minimum(ix + 1, image.shape[1] - 1)
            fx = (sx - ix)[:, None]
            return (1 - fy) * ((1 - fx) * image[iy, ix] + fx * image[iy, ix1]) + fy * (
                (1 - fx) * image[iy1, ix] + fx * image[iy1, ix1]
            )

        delta = colors[b] - colors[a]
        measured = samples(right) - samples(left)
        projection = np.sum(measured * delta, axis=1) / np.maximum(
            36.0, np.sum(delta * delta, axis=1)
        )
        support.append(valid & (projection >= 0.48))
        trusted.append(valid)
    keys, inverse, length = np.unique(
        np.concatenate(keys), return_inverse=True, return_counts=True
    )
    good = np.bincount(inverse, weights=np.concatenate(trusted), minlength=len(keys))
    sharp = np.bincount(inverse, weights=np.concatenate(support), minlength=len(keys))
    # A sample crossing a third face is inconclusive. In a narrow ink stroke
    # most samples may be of this kind, so err towards retaining its boundary.
    supported = (sharp + 0.75 * (length - good)) / scale
    return keys // radix, keys % radix, length / scale, supported


def region_paint_estimates(faces, paint, palette, scale, source):
    """Estimate face colours from the residual of the antialiased partition.

    At a boundary a source pixel may contain several paints. Projecting its
    *residual* back in proportion to coverage avoids interpreting the light
    edge of a dark stroke as the interior colour of that stroke.
    """
    native_size = source.shape[1::-1]
    predicted = cv2.resize(
        palette[paint[faces]], native_size, interpolation=cv2.INTER_AREA
    ).astype("f")
    predicted = cv2.GaussianBlur(predicted, (3, 3), 0.40)
    residual = source.astype("f") - predicted
    # Flat panels are sensitive to banding. Texture masks small colour changes.
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY).astype("f")
    mean = cv2.blur(gray, (7, 7))
    sigma = np.sqrt(np.maximum(0.0, cv2.blur(gray * gray, (7, 7)) - mean * mean))
    weight = np.clip(20.0 / (9.0 + sigma), 0.35, 2.0).astype("f")
    # The smaller eigenvalue of the local gradient tensor distinguishes fine
    # two-directional texture from an isolated, oriented contour.
    dx = cv2.Sobel(gray, -1, 1, 0, ksize=3, scale=1 / 8)
    dy = cv2.Sobel(gray, -1, 0, 1, ksize=3, scale=1 / 8)
    xx, yy, xy = (cv2.GaussianBlur(z, (0, 0), 1.6) for z in (dx * dx, dy * dy, dx * dy))
    fine = np.sqrt(np.maximum(0.0, 0.5 * (xx + yy - np.hypot(xx - yy, 2.0 * xy))))
    texture = np.clip((fine - 2.0) / 8.0, 0.0, 1.0)
    weight *= 1.0 - 0.35 * texture

    # Accumulate source-pixel evidence over the actual subpixel ownership.
    def project(values):
        up = np.repeat(np.repeat(values, scale, axis=0), scale, axis=1)
        return (
            np.bincount(faces.ravel(), weights=up.ravel(), minlength=len(paint))
            / scale**2
        )

    mass = project(weight)
    mean_residual = np.column_stack(
        [project(weight * r) for r in residual.transpose(2, 0, 1)]
    )
    appearance = np.clip(
        palette[paint] + 0.92 * mean_residual / np.maximum(mass[:, None], 1.0), 0, 255
    )
    return (
        mass,
        appearance,
        predicted,
        project(weight * texture) / np.maximum(mass, 1.0e-8),
        float(texture.mean()),
    )


def coalesce_tonal_faces(labels, palette, scale, source, protected):
    """Simplify weak shared tonal boundaries under a PNG reconstruction limit."""
    faces = label(labels, connectivity=1, background=-1).astype("int32")
    count = int(faces.max())
    if count < 2:
        return labels, palette
    ids, first = np.unique(faces, return_index=True)
    paint = np.zeros(count + 1, dtype=int)
    paint[ids] = labels.ravel()[first]
    reserved = set()
    for owner, _ in protected or ():
        if isinstance(owner, (int, np.integer)):
            reserved.add(int(owner))
        else:
            reserved.update(owner)
    fixed = np.isin(paint, list(reserved))
    palette = palette.copy()
    mass, appearance, baseline, local_texture, texture_fraction = (
        region_paint_estimates(faces, paint, palette, scale, source)
    )
    channels = np.sqrt([0.27, 0.52, 0.21])
    available = np.array(sorted(set(paint[ids]) - reserved), dtype=int)
    if len(available) < 2:
        return labels, palette
    # Private connector labels can repeat a public paint. Keep one mutable
    # representative per RGB value, avoiding artificial colour proliferation.
    _, representative = np.unique(palette[available], axis=0, return_index=True)
    available = np.sort(available[representative])
    a, b, length, support = tonal_interfaces(
        faces, palette[paint].astype(float), scale, source
    )
    degree = np.bincount(np.r_[a, b], minlength=count + 1)
    for u, v in ((a, b), (b, a)):
        # A small closed detail can have a strongly mixed RGB mean. Preserve
        # its original paint assignment even when it has no wide interior.
        isolated = (
            (degree[u] == 1)
            & (mass[u] < mass[v])
            & (
                np.max(abs(palette[paint[u]].astype(int) - palette[paint[v]]), axis=1)
                > 26
            )
        )
        fixed[u[isolated]] = True
    mesh = np.clip((len(a) / count - 1.70) / 0.95, 0.0, 1.0)
    # An inexpensive, bounded palette update for the current partition. Keep
    # reserved geometry's paint and every requested exact-palette input intact.
    model = appearance * channels
    original_palette = palette.copy()
    for iteration in range(3):
        tree = cKDTree(palette[available] * channels)
        pick = available[tree.query(model)[1]]
        paint[~fixed] = pick[~fixed]
        weights = np.bincount(paint, weights=mass, minlength=len(palette))
        update = np.column_stack(
            [
                np.bincount(paint, weights=mass * c, minlength=len(palette))
                for c in appearance.T
            ]
        )
        used = available[weights[available] > 0]
        centre = update[used] / weights[used, None]
        delta = np.clip(centre - original_palette[used], -12.0, 12.0)
        palette[used] = (
            np.rint(original_palette[used] + delta).clip(0, 255).astype("uint8")
        )
    rgb = palette * channels
    tree = cKDTree(rgb[available])
    paint[~fixed] = available[tree.query(model[~fixed])[1]]
    lab = cv2.cvtColor(palette.astype("f").reshape(-1, 1, 3) / 255, cv2.COLOR_RGB2Lab)[
        :, 0
    ]
    distance = deltaE_ciede2000(lab[:, None, :], lab[None, :, :])
    adjacent = [{} for _ in range(count + 1)]
    for i, j, l, h in zip(a.tolist(), b.tolist(), length.tolist(), support.tolist()):
        adjacent[i][j] = adjacent[j][i] = (l, h)

    parent = np.arange(count + 1)
    revision = np.zeros(count + 1, dtype=int)
    heap = []
    # Derive a fine-detail allowance from the input's own response to a one-pixel
    # blur. Use both luminance structure and RGB error; either may veto a merge level.
    raw = source.astype("f")
    gray = cv2.cvtColor(raw, cv2.COLOR_RGB2GRAY)
    mu = cv2.blur(gray, (7, 7))
    variance = np.maximum(0, cv2.blur(gray * gray, (7, 7)) - mu * mu)

    def scores(image):
        gray_image = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
        g = cv2.blur(gray_image, (7, 7))
        var = np.maximum(0, cv2.blur(gray_image * gray_image, (7, 7)) - g * g)
        cov = cv2.blur(gray * gray_image, (7, 7)) - mu * g
        sim = ((2 * mu * g + 6.5025) * (2 * cov + 58.5225)) / (
            (mu * mu + g * g + 6.5025) * (variance + var + 58.5225)
        )
        return float(sim.mean()), float(np.abs(image - raw).mean())

    full_ssim, full_mae = scores(baseline)
    blur_ssim, blur_mae = scores(cv2.GaussianBlur(raw, (0, 0), 1.0))
    # When the existing partition already models the source accurately,
    # require an unusually small loss before removing any more components.
    detail_budget = float(np.clip((1.0 - full_ssim) / 0.11, 0.12, 1.0))
    min_ssim = full_ssim - (
        0.001
        + detail_budget**2
        * min(
            0.044,
            0.001
            + (0.08 + 0.11 * mesh) * (1 - blur_ssim)
            + 0.035 * mesh * texture_fraction,
        )
    )
    max_mae = (
        full_mae
        + 0.10
        + detail_budget
        * min(1.90, 0.08 + (0.06 + 0.14 * mesh) * blur_mae + mesh * texture_fraction)
    )

    def coarse_loss(image):
        # Losing high-frequency texture is cheaper than moving the boundary
        # of a whole object. Cap the RGB error of a coarser rendering as well.
        filtered = cv2.GaussianBlur(image, (0, 0), 1.6)[::3, ::3]
        return float(abs(filtered - coarse_target).mean())

    coarse_target = cv2.GaussianBlur(raw, (0, 0), 1.6)[::3, ::3]
    coarse_limit = (
        coarse_loss(baseline)
        + 0.22
        + mesh * (0.40 + 0.8 * texture_fraction) * detail_budget
    )
    best = None

    def snapshot():
        roots = parent.copy()
        while np.any(roots != roots[roots]):
            roots = roots[roots]
        out = paint[roots]
        down = cv2.resize(
            palette[out[faces]], source.shape[1::-1], interpolation=cv2.INTER_AREA
        ).astype("f")
        rendered = cv2.GaussianBlur(down, (3, 3), 0.40)
        ssim, mae = scores(rendered)
        return (
            out
            if ssim >= min_ssim
            and mae <= max_mae
            and coarse_loss(rendered) <= coarse_limit
            else None
        )

    def offer(i, j):
        if fixed[i] or fixed[j]:
            return
        l, strong = adjacent[i][j]
        evidence = strong / l
        sep = float(distance[paint[i], paint[j]])
        fine = mesh * min(local_texture[i], local_texture[j])
        if sep > 22.0 + 4.0 * fine or (
            sep > 6.0 + 8.0 * fine and evidence > 0.78 + 0.12 * fine
        ):
            return
        if min(len(adjacent[i]), len(adjacent[j])) == 1 and sep > 5.0:
            return
        # Weighted least-squares increase, including the nearest actual palette
        # entry to the joint optimum. The original raster remains the target
        # as regions merge, instead of accumulating nominal paint differences.
        total = mass[i] + mass[j]
        centre = (mass[i] * model[i] + mass[j] * model[j]) / total
        k = int(available[tree.query(centre)[1]])

        def change(idx):
            before = rgb[paint[idx]] - model[idx]
            after = rgb[k] - model[idx]
            return mass[idx] * (after @ after - before @ before)

        loss = max(0.0, change(i) + change(j))
        junctions = min(2, len(adjacent[i].keys() & adjacent[j].keys()))
        benefit = (
            (160.0 + l * (90.0 + 1450.0 * (1 - evidence) ** 2))
            * (1.0 + 0.35 * junctions)
            * (0.50 + 0.55 * mesh + 2.0 * fine)
        )
        ratio = loss / benefit
        if ratio <= 1.0:
            heapq.heappush(
                heap,
                (
                    ratio,
                    min(i, j),
                    max(i, j),
                    int(revision[min(i, j)]),
                    int(revision[max(i, j)]),
                    k,
                ),
            )

    for i, j in zip(a.tolist(), b.tolist()):
        offer(i, j)
    best = snapshot()
    changes = 0
    checkpoint = max(12, round(0.035 * count))
    while heap:
        _, i, j, ri, rj, k = heapq.heappop(heap)
        if ri != revision[i] or rj != revision[j]:
            continue
        if len(adjacent[i]) > len(adjacent[j]):
            i, j = j, i
        adjacent[j].pop(i)
        for nb, (l, h) in adjacent[i].items():
            if nb == j:
                continue
            adjacent[nb].pop(i)
            old_l, old_h = adjacent[j].get(nb, (0.0, 0.0))
            adjacent[j][nb] = adjacent[nb][j] = (l + old_l, h + old_h)
        adjacent[i].clear()
        parent[i] = j
        model[j] = (mass[i] * model[i] + mass[j] * model[j]) / (mass[i] + mass[j])
        local_texture[j] = (mass[i] * local_texture[i] + mass[j] * local_texture[j]) / (
            mass[i] + mass[j]
        )
        mass[j] += mass[i]
        paint[j] = k
        revision[i] += 1
        revision[j] += 1
        for nb in adjacent[j]:
            offer(j, nb)
        changes += 1
        if changes % checkpoint == 0:
            candidate = snapshot()
            if candidate is None:
                break
            best = candidate
    else:
        candidate = snapshot()
        if candidate is not None:
            best = candidate
    if best is None:
        return labels, original_palette
    return best[faces].astype(labels.dtype), palette


def sample_arc(start, end, parameters, t):
    """SVG endpoint arcs, vectorised over samples, including radii correction."""
    rx = np.maximum(parameters[:, 0], 1.0e-7)
    ry = np.maximum(parameters[:, 1], 1.0e-7)
    phi = np.deg2rad(parameters[:, 2])
    cs = np.cos(phi)
    sn = np.sin(phi)
    half = (start - end) * 0.5
    x = cs * half[:, 0] + sn * half[:, 1]
    y = -sn * half[:, 0] + cs * half[:, 1]
    scale = np.sqrt(np.maximum(1.0, (x / rx) ** 2 + (y / ry) ** 2))
    rx, ry = rx * scale, ry * scale
    den = (x / rx) ** 2 + (y / ry) ** 2
    k = np.where(parameters[:, 3] != parameters[:, 4], 1.0, -1.0) * np.sqrt(
        np.maximum(0.0, 1.0 / np.maximum(den, 1.0e-15) - 1.0)
    )
    cx = k * rx * y / ry
    cy = -k * ry * x / rx
    ux, uy = (x - cx) / rx, (y - cy) / ry
    vx, vy = (-x - cx) / rx, (-y - cy) / ry
    a = np.arctan2(uy, ux)
    span = np.arctan2(ux * vy - uy * vx, ux * vx + uy * vy)
    span = np.where((parameters[:, 4] > 0) & (span < 0), span + 2 * np.pi, span)
    span = np.where((parameters[:, 4] == 0) & (span > 0), span - 2 * np.pi, span)
    angle = a + span * t
    X = cx + rx * np.cos(angle)
    Y = cy + ry * np.sin(angle)
    pts = (start + end) * 0.5 + np.column_stack((cs * X - sn * Y, sn * X + cs * Y))
    X = -rx * np.sin(angle) * span
    Y = ry * np.cos(angle) * span
    diff = np.column_stack((cs * X - sn * Y, sn * X + cs * Y))
    return pts, diff


class BoundaryControls:
    """A shared control graph for a small displacement of existing SVG geometry."""

    def __init__(self, network, colors):
        nodes = []
        endpoint = {}
        fixed = set()
        segments = []
        kinds = []
        arc = []
        changes = []
        lengths = []
        runs = []
        self.network = network

        def knot(pt):
            key = tuple(pt)
            if key not in endpoint:
                endpoint[key] = len(nodes)
                nodes.append(key)
            return endpoint[key]

        for right, left, _, _, curve, locked in network:
            a = knot(curve.start)
            offset = len(segments)
            if locked:
                fixed.add(a)
            for kind, params in curve.commands:
                b = knot(params[-2:])
                j, k = a, b
                if kind in ("Q", "C"):
                    j = len(nodes)
                    nodes.append(params[:2])
                    if kind == "C":
                        k = len(nodes)
                        nodes.append(params[2:4])
                refs = (a, j, k, b)
                segments.append(refs)
                if locked:
                    fixed.update(refs)
                kinds.append(kind)
                arc.append(params[:5] if kind == "A" else (0, 0, 0, 0, 0))
                control = np.array([nodes[a], nodes[j], nodes[k], nodes[b]])
                chord = float(np.linalg.norm(np.diff(control, axis=0), axis=1).sum())
                lengths.append(max(0.04, chord * (1.5 if kind == "A" else 1.0)))
                changes.append(
                    colors[left] - colors[right] if right and not locked else [0, 0, 0]
                )
                a = b
            runs.append((offset, len(segments)))
        self.runs = runs
        self.nodes = np.asarray(nodes)
        self.segments = np.asarray(segments, int)
        self.kinds = np.asarray(kinds)
        self.arc = np.asarray(arc, float)
        self.free = np.ones(len(nodes), bool)
        self.free[list(fixed)] = False
        self.lengths = np.array(lengths)
        # Bound each knot's motion by the shortest incident segment.
        self.limit = np.full(len(nodes), 1.4)
        for col in self.segments.T:
            np.minimum.at(self.limit, col, 0.42 * self.lengths)
        active = np.linalg.norm(changes, axis=1) > 3
        ns = np.where(active, np.clip(np.ceil(self.lengths / 1.35), 2, 768), 0).astype(
            int
        )
        seg = np.repeat(np.arange(len(ns)), ns)
        self.active = bool(len(seg)) and self.free.any()
        if not self.active:
            return
        t = (np.arange(len(seg)) - np.repeat(np.cumsum(ns) - ns, ns) + 0.5) / ns[seg]
        u = 1.0 - t
        mode = self.kinds[seg]
        basis = np.column_stack((u, np.zeros(len(t)), np.zeros(len(t)), t))
        der = np.tile([-1.0, 0.0, 0.0, 1.0], (len(t), 1))
        q = mode == "Q"
        c = mode == "C"
        a = mode == "A"
        basis[q] = np.column_stack(
            (u[q] ** 2, 2 * u[q] * t[q], np.zeros(q.sum()), t[q] ** 2)
        )
        der[q] = np.column_stack(
            (-2 * u[q], 2 * (u[q] - t[q]), np.zeros(q.sum()), 2 * t[q])
        )
        basis[c] = np.column_stack(
            (u[c] ** 3, 3 * u[c] ** 2 * t[c], 3 * u[c] * t[c] ** 2, t[c] ** 3)
        )
        der[c] = np.column_stack(
            (
                -3 * u[c] ** 2,
                3 * u[c] * (1 - 3 * t[c]),
                3 * t[c] * (2 - 3 * t[c]),
                3 * t[c] ** 2,
            )
        )
        indices = self.segments[seg]
        pts = self.nodes[indices]
        self.samples = np.einsum("ij,ijk->ik", basis, pts)
        velocity = np.einsum("ij,ijk->ik", der, pts)
        self.samples[a], velocity[a] = sample_arc(
            pts[a, 0], pts[a, -1], self.arc[seg[a]], t[a]
        )
        speed = np.maximum(0.001, np.linalg.norm(velocity, axis=1))
        self.normals = (
            np.column_stack((-velocity[:, 1], velocity[:, 0])) / speed[:, None]
        )
        # Analytic Bernstein basis, first-order chord interpolation for arc motion.
        self.B = sparse.coo_matrix(
            (basis.ravel(), (np.repeat(np.arange(len(t)), 4), indices.ravel())),
            shape=(len(t), len(nodes)),
        ).tocsr()
        self.B.eliminate_zeros()
        self.color_step = np.asarray(changes, dtype=float)[seg]
        self.power = (self.color_step**2).sum(1)
        self.weight = np.minimum(4.0, speed / ns[seg]) * np.clip(
            self.power / 1000.0, 0.12, 1.0
        )
        Bf = self.B[:, self.free]
        self.Bt = Bf.T.multiply(self.weight).tocsr()
        S = self.Bt @ Bf
        # Springs couple the motion of neighbouring controls; anchoring exact
        # primitives and symbol ends does not change the shared junction graph.
        src = self.segments[:, :-1].ravel()
        dst = self.segments[:, 1:].ravel()
        valid = src != dst
        src = src[valid]
        dst = dst[valid]
        d = np.linalg.norm(self.nodes[src] - self.nodes[dst], axis=1)
        stiffness = 0.36 + 1.1 / np.maximum(0.65, d)
        lap = sparse.coo_matrix(
            (
                np.r_[stiffness, stiffness, -stiffness, -stiffness],
                (np.r_[src, dst, src, dst], np.r_[src, dst, dst, src]),
            ),
            shape=(len(nodes), len(nodes)),
        ).tocsr()
        self.system = (
            S
            + lap[self.free][:, self.free]
            + sparse.eye(S.shape[0], format="csr") * 0.24
        ).tocsr()

    def displacement(self, force, offset):
        from scipy.sparse.linalg import cg

        pts = self.samples + self.B @ offset
        # Integrate the signed residual across the antialias footprint.
        total = np.zeros(len(pts))
        for d, w in [
            (-1.1, 0.105),
            (-0.55, 0.235),
            (0, 0.32),
            (0.55, 0.235),
            (1.1, 0.105),
        ]:
            xy = np.clip(
                pts + d * self.normals - 0.5, 0, np.asarray(force.shape[1::-1]) - 1
            )
            x, y = xy.astype(int).T
            X = np.minimum(x + 1, force.shape[1] - 1)
            Y = np.minimum(y + 1, force.shape[0] - 1)
            fx = (xy[:, 0] - x)[:, None]
            fy = (xy[:, 1] - y)[:, None]
            r = (1 - fy) * ((1 - fx) * force[y, x] + fx * force[y, X]) + fy * (
                (1 - fx) * force[Y, x] + fx * force[Y, X]
            )
            total += w * (r * self.color_step).sum(1)
        normal_step = np.clip(2.35 * total / (self.power + 90.0), -1.15, 1.15)
        rhs = self.Bt @ (normal_step[:, None] * self.normals)
        step = np.zeros_like(offset)
        pre = sparse.diags(1.0 / self.system.diagonal())
        for k in range(2):
            step[self.free, k] = cg(
                self.system, rhs[:, k], M=pre, maxiter=24, rtol=1.0e-4
            )[0]
        new = offset + step
        return (
            new
            * np.minimum(
                1.0, self.limit / np.maximum(1.0e-9, np.linalg.norm(new, axis=1))
            )[:, None]
        )

    def shifted(self, offset):
        nodes = [tuple(p) for p in self.nodes + offset]
        result = []
        for record, (start, end) in zip(self.network, self.runs):
            r, l, head, tail, curve, locked = record
            if locked or start == end:
                result.append(record)
                continue
            commands = []
            for ix, (cmd, params) in enumerate(curve.commands, start):
                a, j, k, b = self.segments[ix]
                if cmd == "Q":
                    args = nodes[j] + nodes[b]
                elif cmd == "C":
                    args = nodes[j] + nodes[k] + nodes[b]
                elif cmd == "A":
                    args = params[:5] + nodes[b]
                else:
                    args = nodes[b]
                commands.append((cmd, args))
            result.append(
                (
                    r,
                    l,
                    head,
                    tail,
                    Curve(nodes[self.segments[start, 0]], commands),
                    locked,
                )
            )
        return result


def rendered_rgb(root, w, h):
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(root, encoding="unicode"), width=w, height=h
    )
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    paper = Image.new("RGBA", im.size, "white")
    paper.alpha_composite(im)
    return np.asarray(paper.convert("RGB")).astype("f")


def render_palette_ids(root, alpha, colors, width, height):
    """Estimate each shared paint's detector footprint from the actual SVG geometry."""
    r = ET.Element(
        "svg", xmlns="http://www.w3.org/2000/svg", viewBox=root.get("viewBox")
    )
    r.set("shape-rendering", "crispEdges")
    used = np.flatnonzero(alpha[1:] > 0) + 1
    unique, inverse = np.unique(colors[used], axis=0, return_inverse=True)
    mapping = np.zeros(len(colors), int)
    mapping[used] = inverse + 1
    shapes = [e for e in root if e.get("fill", "").startswith("#")]
    if len(shapes) != len(used):
        return None
    # Never change an exact foreground paint used by a transparent mark.
    fixed = np.zeros(len(unique) + 1, bool)
    fixed[mapping[used[alpha[used] < 0.98]]] = True
    for face, el in zip(used, shapes):
        attrib = dict(el.attrib)
        attrib["fill"] = f"#{mapping[face]:06x}"
        attrib.pop("fill-opacity", None)
        ET.SubElement(r, el.tag, attrib)
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(r, encoding="unicode"),
        width=width * 2,
        height=height * 2,
    )
    pix = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype("int32")
    ids = (pix[:, :, 0] << 16) | (pix[:, :, 1] << 8) | pix[:, :, 2]
    # Background and uncovered subpixels are excluded. A few renderers can AA
    # primitives despite crispEdges; bound their contribution.
    ids[ids > len(unique)] = 0
    return mapping, np.vstack((np.zeros((1, 3)), unique)), fixed, ids


def fit_rendered_paints(network, colors, alpha, rgb, build, root, reserved):
    """Optimise existing shared colours without creating new faces or stroke colours."""
    h, w = rgb.shape[:2]
    result = render_palette_ids(root, alpha, colors, w, h)
    if result is None:
        return colors, root
    mapping, pigments, locked, ids = result
    locked[0] = True
    for i, c in enumerate(pigments):
        if tuple(c) in reserved:
            locked[i] = True
    for r, l, _, _, _, keep in network:
        # A native primitive need not be geometrically altered to estimate its
        # paint. Frozen isolated materials can keep their source measurement.
        if keep and r and l and (alpha[r] < 0.98 or alpha[l] < 0.98):
            locked[mapping[[r, l]]] = True

    def push(im):
        return (
            sum(
                np.bincount(
                    ids[dy::2, dx::2].ravel(),
                    weights=im.ravel(),
                    minlength=len(pigments),
                )
                for dy in range(2)
                for dx in range(2)
            )
            / 4.0
        )

    def score(r):
        return reconstruction_terms(rgb, rendered_rgb(r, w, h))

    err, wt, gradient, sim, mae = score(root)
    cur = pigments.copy()
    for _ in range(3):
        total = push(wt)
        improved = False
        candidates = []
        # Compare robust colour and structural gradient directions. The test
        # always uses the real renderer, including subpixel AA and the underlay.
        for strength in (0.0, 650.0, 1800.0):
            force = err * wt[:, :, None] + strength * gradient[:, :, None] * np.array(
                [0.299, 0.587, 0.114], dtype="f"
            )
            update = np.column_stack(
                [push(ch) for ch in force.transpose(2, 0, 1)]
            ) / np.maximum(total[:, None], 0.5)
            update[locked] = 0
            candidate = np.rint(cur + update.clip(-9.0, 9.0) * 0.88).clip(0, 255)
            if np.array_equal(candidate, cur) or any(
                np.array_equal(candidate, c) for c in candidates
            ):
                continue
            candidates.append(candidate)
        bestscore = sim - 0.008 * mae
        for cand in candidates:
            trial = build(network, cand[mapping].astype(int))
            e, wgt, g, ss, mm = score(trial)
            if ss >= sim and mm <= mae and ss - 0.008 * mm > bestscore + 1.0e-6:
                bestscore = ss - 0.008 * mm
                best = (cand, trial, e, wgt, g, ss, mm)
                improved = True
        if not improved:
            break
        cur, root, err, wt, gradient, sim, mae = best
    return cur[mapping].astype(int), root


def merge_identical_faces(network, colors, alpha, *, return_map=False):
    """Drop seams inside one paint; keep every disconnected component separate."""
    parent = np.arange(len(colors))

    def owner(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for r, l, _, _, _, fixed in network:
        if (
            not r
            or fixed
            or alpha[r] != alpha[l]
            or not np.array_equal(colors[r], colors[l])
        ):
            continue
        a, b = owner(r), owner(l)
        if a != b:
            parent[max(a, b)] = min(a, b)
    ids = np.array([owner(i) for i in range(len(parent))])
    unique, new = np.unique(ids, return_inverse=True)
    graph = [
        (new[r], new[l], u, v, curve, locked)
        for r, l, u, v, curve, locked in network
        if new[r] != new[l]
    ]
    result = graph, colors[unique], alpha[unique]
    return (*result, new) if return_map else result


def refit_region_assignments(network, colors, alpha, rgb, root, builder, reserved):
    """Estimate each fitted face's preferred shared paint from actual raster residuals."""
    h, w = rgb.shape[:2]
    visible = np.flatnonzero(alpha[1:] > 0) + 1
    if len(visible) < 4:
        return network, colors, alpha, root
    own = face_ownership(root, alpha, w, h, 2)
    if own is None:
        return network, colors, alpha, root
    ns = len(colors)

    def project(x):
        return (
            sum(
                np.bincount(own[j::2, i::2].ravel(), weights=x.ravel(), minlength=ns)
                for j in (0, 1)
                for i in (0, 1)
            )
            * 0.25
        )

    frozen = alpha < 0.98
    frozen[0] = True
    if reserved:
        frozen |= np.array([tuple(c) in reserved for c in colors])
    # Protect the original ink, but allow its surrounding face to be repainted.
    # A primitive with a single existing paint remains an editable primitive.
    palette = np.unique(colors[visible], axis=0)
    metric = np.sqrt([0.28, 0.50, 0.22])
    cur = colors.copy()
    pred = rendered_rgb(root, w, h)
    err, weight, grad, sim, mae = reconstruction_terms(rgb, pred)
    bestgraph = network
    bestcolors = colors
    bestalpha = alpha
    bestroot = root
    for _ in range(3):
        mass = project(weight)
        # Mild regularisation keeps tiny faces from being recoloured on the
        # basis of a single edge pixel.
        mass_safe = mass + np.minimum(1.0, 0.12 * mass)
        score = sim - 0.008 * mae
        accepted = None
        for strength in (0.0, 950.0):
            correction = err * weight[:, :, None] + strength * grad[
                :, :, None
            ] * np.array([0.299, 0.587, 0.114], dtype="f")
            residual = np.column_stack(
                [project(ch) for ch in correction.transpose(2, 0, 1)]
            )
            target = np.clip(
                cur + np.clip(residual / np.maximum(mass_safe[:, None], 0.05), -35, 35),
                0,
                255,
            )
            centres = palette.astype(float)
            for k in range(4):
                ix = cKDTree(centres * metric).query(target * metric)[1]
                weights = np.bincount(ix, weights=mass, minlength=len(centres))
                sums = np.stack(
                    [
                        np.bincount(ix, weights=mass * z, minlength=len(centres))
                        for z in target.T
                    ],
                    axis=1,
                )
                ok = weights > 0.1
                centres[ok] = sums[ok] / weights[ok, None]
            proposal = np.rint(centres[ix]).clip(0, 255).astype(int)
            # Retain the original pigment cardinality when freezing transparent
            # colours. Very different opacity is handled in the matte route.
            if frozen[visible].any():
                preserved = np.unique(colors[visible[frozen[visible]]], axis=0)
                for col in preserved:
                    j = int(np.linalg.norm(centres - col, axis=1).argmin())
                    centres[j] = col
                proposal = np.rint(centres[ix]).clip(0, 255).astype(int)
            proposal[frozen] = colors[frozen]
            if len(np.unique(proposal[visible], axis=0)) > len(palette):
                continue
            graph, inks, opacity = merge_identical_faces(network, proposal, alpha)
            candidate = builder(graph, inks, opacity)
            im = rendered_rgb(candidate, w, h)
            e, wt, g, ss, mm = reconstruction_terms(rgb, im)
            if ss >= sim and mm <= mae and ss - 0.008 * mm > score + 1.0e-6:
                score = ss - 0.008 * mm
                accepted = (proposal, graph, inks, opacity, candidate, e, wt, g, ss, mm)
        if accepted is None:
            break
        cur, bestgraph, bestcolors, bestalpha, bestroot, err, weight, grad, sim, mae = (
            accepted
        )
    return bestgraph, bestcolors, bestalpha, bestroot


def supported_bends(network, on_paper, force):
    """Give a minority of long spans a bend only if the signed PNG residual supports it."""
    segments = []
    locations = []
    jumps = []
    for edge, record in enumerate(network):
        right, left, _, _, curve, locked = record
        if not right or locked:
            continue
        last = np.array(curve.start)
        for j, (kind, args) in enumerate(curve.commands):
            end = np.array(args[-2:])
            if kind == "L" and np.linalg.norm(end - last) >= 4.0:
                delta = on_paper[left] - on_paper[right]
                if delta @ delta > 18**2:
                    segments.append([last, end])
                    locations.append((edge, j))
                    jumps.append(delta)
            last = end
    if not segments:
        return None
    seg = np.asarray(segments)
    delta = np.asarray(jumps)
    direction = seg[:, 1] - seg[:, 0]
    length = np.linalg.norm(direction, axis=1)
    normals = np.column_stack((-direction[:, 1], direction[:, 0])) / length[:, None]
    t = np.linspace(0.09, 0.91, 7)
    tangent = seg[:, 0, None] + t[None, :, None] * direction[:, None]
    disp = np.zeros((len(seg), len(t)))
    for shift, weight in ((-0.65, 0.25), (0.0, 0.5), (0.65, 0.25)):
        xy = np.clip(
            tangent + shift * normals[:, None] - 0.5,
            0,
            np.array(force.shape[1::-1]) - 1,
        )
        x, y = xy.astype(int).transpose(2, 0, 1)
        X = np.minimum(x + 1, force.shape[1] - 1)
        Y = np.minimum(y + 1, force.shape[0] - 1)
        fx, fy = (xy - xy.astype(int)).transpose(2, 0, 1)[:, :, :, None]
        val = (1 - fy) * ((1 - fx) * force[y, x] + fx * force[y, X]) + fy * (
            (1 - fx) * force[Y, x] + fx * force[Y, X]
        )
        disp += weight * (val * delta[:, None]).sum(2)
    power = (delta**2).sum(1)
    disp = (1.9 * disp / (power + 100.0)[:, None]).clip(-1.8, 1.8)
    basis = 2 * t * (1 - t)
    bend = (disp @ basis / (basis @ basis)).clip(-1.9, 1.9)
    # Uniform translation is better expressed by the shared endpoints.
    shape = disp[:, 2:5].mean(1) - (disp[:, 0] + disp[:, -1]) / 2
    good = (abs(shape) > 0.17) & (abs(bend) > 0.43) & (bend * shape > 0)
    loss = np.mean(disp**2 - (disp - bend[:, None] * basis) ** 2, axis=1)
    quality = loss * length * np.sqrt(power)
    choice = np.flatnonzero(good & (loss > 0.05))
    cap = max(1, int(0.035 * sum(len(e[4].commands) for e in network)))
    if len(choice) > cap:
        choice = choice[np.argsort(-quality[choice], kind="stable")[:cap]]
    if not len(choice):
        return None
    result = list(network)
    changed = {}
    for ix in choice:
        e, j = locations[ix]
        if e not in changed:
            changed[e] = list(result[e][4].commands)
        middle = seg[ix].mean(0) + bend[ix] * normals[ix]
        changed[e][j] = ("Q", (*middle, *seg[ix, 1]))
    for e, cmds in changed.items():
        r, l, u, v, cv, hold = result[e]
        result[e] = (r, l, u, v, Curve(cv.start, cmds), hold)
    return result


def join_unbranched_edges(network):
    """After a face disappears, concatenate only true head-to-tail shared interfaces."""
    incidence = defaultdict(list)
    for i, (r, l, u, v, _, _) in enumerate(network):
        incidence[u].append(i)
        incidence[v].append(i)
    neighbor = {}
    for node, joins in incidence.items():
        if len(joins) != 2 or joins[0] == joins[1]:
            continue
        a, b = joins
        first, second = network[a], network[b]
        if (
            first[5]
            or second[5]
            or not first[0]
            or {first[0], first[1]} != {second[0], second[1]}
        ):
            continue
        neighbor[a, node] = b
        neighbor[b, node] = a
    used = set()
    result = []
    # Open chains before cycles, so starting halfway cannot leave a fragment.
    order = sorted(
        range(len(network)),
        key=lambda i: (i, network[i][2]) in neighbor and (i, network[i][3]) in neighbor,
    )
    for start in order:
        if start in used:
            continue
        r, l, u, v, curve, locked = network[start]
        if (start, u) not in neighbor and (start, v) not in neighbor:
            used.add(start)
            result.append(network[start])
            continue
        if (start, u) in neighbor and (start, v) not in neighbor:
            r, l, u, v, curve = l, r, v, u, curve.backwards()
        node0 = u
        pos = curve.start
        cmds = list(curve.commands)
        current = start
        used.add(current)
        while (current, v) in neighbor:
            nxt = neighbor[current, v]
            if nxt in used:
                break
            rr, ll, a, b, c, _ = network[nxt]
            if v == b:
                rr, ll, a, b, c = ll, rr, b, a, c.backwards()
            if (rr, ll) != (r, l) or not np.allclose(
                c.start, cmds[-1][1][-2:], atol=1.0e-6, rtol=0.0
            ):
                break
            used.add(nxt)
            cmds.extend(c.commands)
            v = b
            current = nxt
        result.append((r, l, node0, v, Curve(pos, cmds), locked))
    return result


def source_supported_strokes(owners, source, before, after, original, combined, groups=None):
    """Find thin faces whose measured hue or recurring dark accents a merge erased."""
    def chroma(values):
        return values - values.mean(axis=-1, keepdims=True)

    old, new = chroma(original), chroma(combined)
    old_sat = np.linalg.norm(old, axis=1)
    new_sat = np.linalg.norm(new, axis=1)
    # Lightness changes and desaturation along the same hue are common in shaded fills.
    hue = ((old_sat >= 12) & (new_sat >= 12) &
           (np.linalg.norm(old-new, axis=1) >= 18) &
           ((old * new).sum(axis=1) < .87 * old_sat * new_sat))
    tone = (original.mean(axis=1) + 25 < combined.mean(axis=1)) & (old_sat >= 12)
    if groups is None:
        tone[:] = False
    candidates = hue | tone
    candidates[0] = False
    if not candidates.any():
        return candidates
    count = len(original)
    area = np.bincount(owners.ravel(), minlength=count)
    ids = owners.astype("f")
    core = cv2.erode(ids, None) == cv2.dilate(ids, None)
    interior = np.bincount(owners[core], minlength=count)
    candidates &= (area >= 8) & (interior <= .50 * area)
    y, x = np.nonzero(candidates[owners])
    if not len(y):
        return np.zeros(count, bool)
    labels = owners[y, x]
    truth = source[y, x].astype("f")
    prior, trial = before[y, x] - truth, after[y, x] - truth
    hue_cost = np.linalg.norm(chroma(trial), axis=1) - np.linalg.norm(chroma(prior), axis=1)
    rgb_cost = np.mean(abs(trial)-abs(prior), axis=1)
    # Check disjoint native samples so one poorly placed antialiased pixel cannot
    # resurrect a face. Both the hue and its rendered RGB must favour the old paint.
    hue &= candidates
    tone &= candidates
    parity = (x + y) % 2
    for fold in (0, 1):
        take = parity == fold
        who = labels[take]
        mass = np.bincount(who, minlength=count)
        def total(data):
            return np.bincount(who, weights=data[take], minlength=count)
        rgb_sum = total(rgb_cost)
        hue &= ((mass >= 3) & (total(hue_cost) > 5 * mass) &
                (total(hue_cost > 4) >= .55 * mass) & (rgb_sum > mass))
        tone &= ((mass >= 3) & (rgb_sum > 8 * mass) & (total(rgb_cost > 6) >= .65 * mass))
    if tone.any():
        # A smooth shade or an isolated antialiased edge is not a repeated accent.
        groups = np.asarray(groups)
        repeats = np.bincount(groups[tone], minlength=int(groups.max()) + 1)
        tone &= repeats[groups] >= 3
    return hue | tone


def preserve_stroke_paints(network, colors, alpha, rgb, build, owners, before, best, groups, image):
    """Keep the selected topology outside any demonstrably miscoloured thin faces."""
    review = _PAINT_REVIEW.get()
    if review is False:
        return best
    keep = source_supported_strokes(owners, rgb, before, image, colors, best[1][groups], groups)
    if not keep.any():
        return best
    # Only reopen the affected faces. Preserve the selected clusters and their
    # order elsewhere, including interfaces already removed between equal inks.
    mapping = groups.copy()
    mapping[keep] = len(best[1]) + np.arange(keep.sum())
    active, mapping = np.unique(mapping, return_inverse=True)
    inks = np.vstack((best[1], colors[keep]))[active]
    opacity = np.r_[best[2], alpha[keep]][active]
    graph = [(mapping[r], mapping[l], u, v, c, locked)
             for r, l, u, v, c, locked in network if mapping[r] != mapping[l]]
    graph, inks, opacity = merge_identical_faces(graph, inks, opacity)
    graph = join_unbranched_edges(graph)
    repaired = build(graph, inks, opacity)
    actual = rendered_rgb(repaired, *rgb.shape[1::-1])
    near = cv2.dilate(keep[owners].astype("uint8"), None).astype(bool)
    gain = (np.abs(image-rgb) - np.abs(actual-rgb)).mean(2)
    if gain[near].mean() > 0 and gain.mean() >= 0:
        if review is not None:
            review["restored_faces"] = review.get("restored_faces", 0) + int(keep.sum())
        return graph, inks, opacity, repaired
    return best


def contract_paint_graph(network, colors, alpha, rgb, root, build, reserved):
    """Contract real neighbouring faces using the raster's local contrast response.

    The shared edge, its junctions and any duplicate boundary chains actually
    disappear. Candidates are re-rendered before accepting the editability cost.
    """
    if len(colors) < 26 or np.any(alpha[1:] < 1):
        return network, colors, alpha, root
    h, w = rgb.shape[:2]
    own = face_ownership(root, alpha, w, h, 1)
    if own is None:
        return network, colors, alpha, root
    shown = rendered_rgb(root, w, h)
    err, robust, grad, base_ss, base_mae = reconstruction_terms(rgb, shown)
    y = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("f")
    mu = cv2.blur(y, (7, 7))
    var = np.maximum(0, cv2.blur(y * y, (7, 7)) - mu * mu)
    # Normalise contrast loss at line scale while preserving absolute RGB on ramps.
    weight = robust * (0.55 + 1.55 / (1 + var / 340.0))
    count = len(colors)
    area = np.bincount(own.ravel(), minlength=count)
    mass = np.bincount(own.ravel(), weights=weight.ravel(), minlength=count)
    force = err * weight[:, :, None] + 1100 * grad[:, :, None] * np.array(
        [0.299, 0.587, 0.114], "f"
    )
    shift = np.stack(
        [
            np.bincount(own.ravel(), weights=c.ravel(), minlength=count)
            for c in force.transpose(2, 0, 1)
        ],
        axis=1,
    ) / np.maximum(1, mass[:, None])
    target = (colors + np.clip(shift, -32, 32)).clip(0, 255)
    center = target.copy()
    mass = np.maximum(mass, 1)
    adj = [{} for _ in range(count)]
    fixed = np.array([tuple(c) in reserved for c in colors])
    fixed[0] = True
    for r, l, _, _, curve, locked in network:
        if not r:
            continue
        pts = np.array([curve.start, *[a[-2:] for _, a in curve.commands]])
        length = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
        cost = 1.0 + 0.14 * len(curve.commands) + 0.025 * length
        adj[r][l] = adj[l][r] = adj[r].get(l, 0) + cost
        if curve.parent_primitive is not None:
            fixed[r if area[r] < area[l] else l] = True
    parent = np.arange(count)
    revision = np.zeros(count, int)
    heap = []
    metric = np.array([0.65, 0.95, 0.54])

    def enqueue(a, b):
        if fixed[a] or fixed[b]:
            return
        if b < a:
            a, b = b, a
        delta = (center[a] - center[b]) * metric
        # A distinct isolated object requires a genuine surround contrast.
        isolated = (len(adj[a]) == 1 and area[a] < area[b]) or (
            len(adj[b]) == 1 and area[b] < area[a]
        )
        if isolated and np.max(abs(center[a] - center[b])) > 25:
            return
        loss = (delta @ delta) * (mass[a] * mass[b] / (mass[a] + mass[b]))
        benefit = 2.5 + adj[a][b] + 0.7 * len(adj[a].keys() & adj[b].keys())
        heapq.heappush(heap, (loss / benefit, a, b, revision[a], revision[b]))

    for i, neighbors in enumerate(adj):
        for j in neighbors:
            if i < j:
                enqueue(i, j)

    def statistics(g):
        segments = sum(len(edge[4].commands) for edge in g if edge[0])
        joins = sum(bool(edge[0]) for edge in g)
        return joins, segments

    def objective(ss, mae, n, g):
        edges, segs = statistics(g)
        return (
            100 * (1.0 - ss)
            + 0.55 * mae
            + 1450.0 * (n + 0.32 * edges + 0.055 * segs) / (w * h)
        )

    score = objective(base_ss, base_mae, count - 1, network)
    best = (network, colors, alpha, root)
    best_groups = best_image = None
    palette = np.unique(colors[1:], axis=0)
    pigments = cKDTree(palette * metric)
    targets = iter(
        sorted(
            set(max(1, round((count - 1) * f)) for f in (0.08, 0.17, 0.27, 0.39, 0.52))
        )
    )
    checkpoint = next(targets)
    merges = 0
    while heap:
        _, a, b, va, vb = heapq.heappop(heap)
        if va != revision[a] or vb != revision[b]:
            continue
        if len(adj[a]) > len(adj[b]):
            a, b = b, a
        adj[b].pop(a)
        for nb, price in adj[a].items():
            if nb == b:
                continue
            adj[nb].pop(a)
            adj[b][nb] = adj[nb][b] = adj[b].get(nb, 0) + price
        adj[a].clear()
        center[b] = (mass[a] * center[a] + mass[b] * center[b]) / (mass[a] + mass[b])
        mass[b] += mass[a]
        area[b] += area[a]
        parent[a] = b
        revision[a] += 1
        revision[b] += 1
        for nb in adj[b]:
            enqueue(b, nb)
        merges += 1
        if merges < checkpoint:
            continue
        ids = parent.copy()
        while np.any(ids != ids[ids]):
            ids = ids[ids]
        # Retain native paint IDs for untouched faces and the shared palette.
        active = np.unique(ids[1:])
        ci = colors[active].copy()
        groups = np.bincount(ids, minlength=count)[active]
        mixed = groups > 1
        ci[mixed] = palette[pigments.query(center[active[mixed]] * metric)[1]]
        remap = np.zeros(count, dtype=int)
        remap[active] = np.arange(1, len(active) + 1)
        mapping = remap[ids]
        g = [
            (mapping[r], mapping[l], u, v, c, locked)
            for r, l, u, v, c, locked in network
            if mapping[r] != mapping[l]
        ]
        inks = np.vstack((colors[0], ci))
        op = np.ones(len(inks))
        g, inks, op, merged = merge_identical_faces(g, inks, op, return_map=True)
        g = join_unbranched_edges(g)
        proposal = build(g, inks, op)
        image = rendered_rgb(proposal, w, h)
        _, _, _, ss, mae = reconstruction_terms(rgb, image)
        price = objective(ss, mae, len(inks) - 1, g)
        if ss < base_ss - 0.017 or mae > base_mae + 0.80:
            break
        if price < score:
            score = price
            best = (g, inks, op, proposal)
            best_groups = merged[mapping]
            best_image = image
        checkpoint = next(targets, None)
        if checkpoint is None:
            break
    if best_groups is not None:
        return preserve_stroke_paints(network, colors, alpha, rgb, build, own, shown,
                                      best, best_groups, best_image)
    return best


def compact_after_render(network, colors, alpha, root, rgb, build, reserved, score):
    """Buy simpler objects with part of the improvement verified on the real SVG."""
    ref_sim, ref_mae, best_sim, best_mae = score
    if best_sim - ref_sim < 0.0015 or ref_mae - best_mae < 0.04:
        return root
    h, w = rgb.shape[:2]
    idx = face_ownership(root, alpha, w, h, 1)
    if idx is None:
        return root
    mass = np.bincount(idx.ravel(), minlength=len(colors)).astype(float)
    pred = rendered_rgb(root, w, h)
    resid = rgb.astype("f") - pred
    mean = np.column_stack(
        [
            np.bincount(idx.ravel(), weights=c.ravel(), minlength=len(colors))
            for c in resid.transpose(2, 0, 1)
        ]
    ) / np.maximum(1.0, mass[:, None])
    links = defaultdict(float)
    degree = defaultdict(set)
    for a, b, _, _, curve, locked in network:
        if not a or a == b:
            continue
        degree[a].add(b)
        degree[b].add(a)
        if locked:
            continue
        points = np.array([curve.start] + [p[-2:] for _, p in curve.commands])
        length = np.linalg.norm(np.diff(points, axis=0), axis=1).sum()
        pair = (min(a, b), max(a, b))
        links[pair] += length + 2.0 * len(curve.commands)
    lab = cv2.cvtColor(colors.astype("f").reshape(-1, 1, 3) / 255.0, cv2.COLOR_RGB2Lab)[
        :, 0
    ]
    options = []
    for (a, b), length in links.items():
        if mass[b] < mass[a]:
            a, b = b, a
        if (
            alpha[a] != alpha[b]
            or tuple(colors[a]) in reserved
            or tuple(colors[b]) in reserved
        ):
            continue
        delta = colors[b] - colors[a]
        distance = np.linalg.norm(lab[a] - lab[b])
        if distance > 30 or (len(degree[a]) == 1 and distance > 7):
            continue
        loss = mass[a] * max(0.0, np.mean(delta * (delta - 2 * mean[a])))
        options.append((loss / (8.0 + length), a, b))
    options.sort()
    shades = colors.copy()
    donors = set()
    receivers = set()
    targets = iter([max(1, int(len(colors) * f)) for f in (0.035, 0.075, 0.12, 0.18)])
    goal = next(targets)
    accepted = None
    for penalty, a, b in options:
        if penalty > 850:
            break
        if a in donors or a in receivers or b in donors:
            continue
        donors.add(a)
        receivers.add(b)
        shades[a] = colors[b]
        if len(donors) < goal:
            continue
        g, c, op, merged = merge_identical_faces(network, shades, alpha, return_map=True)
        g = join_unbranched_edges(g)
        cand = build(g, c, op)
        new = rendered_rgb(cand, w, h)
        _, _, _, ss, mm = reconstruction_terms(rgb, new)
        if ss < best_sim - min(
            0.006, 0.52 * (best_sim - ref_sim)
        ) or mm > best_mae + min(0.32, 0.55 * (ref_mae - best_mae)):
            break
        accepted = (g, c, op, cand), merged, new
        goal = next(targets, None)
        if goal is None:
            break
    if accepted is None:
        return root
    return preserve_stroke_paints(network, colors, alpha, rgb, build, idx, pred, *accepted)[-1]


def fit_vector_graph(network, colors, alpha, rgb, build, root, reserved=frozenset()):
    """Accept displacements only after rendering the true flat-fill vector."""
    _, _, _, entry_sim, entry_mae = reconstruction_terms(
        rgb, rendered_rgb(root, *rgb.shape[1::-1])
    )
    network, colors, alpha, root = refit_region_assignments(
        network, colors, alpha, rgb, root, build, reserved
    )

    def paint_draw(records, inks):
        return build(records, inks, alpha)

    colors, root = fit_rendered_paints(
        network, colors, alpha, rgb, paint_draw, root, reserved
    )
    network, colors, alpha, root = contract_paint_graph(
        network, colors, alpha, rgb, root, build, reserved
    )
    colors, root = fit_rendered_paints(
        network, colors, alpha, rgb, paint_draw, root, reserved
    )
    on_paper = 255 + (colors.astype(float) - 255) * alpha[:, None]
    controls = BoundaryControls(network, on_paper)
    if not controls.active:
        return root

    def observe(root):
        got = rendered_rgb(root, *rgb.shape[1::-1])
        err, w, g, sim, mae = reconstruction_terms(rgb, got)
        force = (
            err
            + 750.0
            * g[:, :, None]
            * np.array([0.299, 0.587, 0.114], dtype="f")
            / w[:, :, None]
        )
        return force, sim, mae

    stable = root
    force, sim, mae = observe(root)
    initial_ids = face_ownership(root, alpha, *rgb.shape[1::-1], 1)
    floor_area = np.bincount(initial_ids.ravel(), minlength=len(colors))
    del initial_ids
    offset = np.zeros_like(controls.nodes)
    for _ in range(7):
        proposed = controls.displacement(force, offset)
        if np.abs(proposed - offset).max() < 0.025:
            break
        for amount in (1.0, 0.45):
            trial = offset + amount * (proposed - offset)
            other = build(controls.shifted(trial), colors, alpha)
            obs, ss, mm = observe(other)
            if ss >= sim and mm <= mae and (ss - sim) + 0.008 * (mae - mm) > 1.0e-5:
                root, force, sim, mae, offset = other, obs, ss, mm, trial
                break
        else:
            break
    current = controls.shifted(offset)
    bent = supported_bends(current, on_paper, force)
    if bent is not None:
        alternative = build(bent, colors, alpha)
        _, ss, mm = observe(alternative)
        if ss >= sim and mm <= mae:
            root, current, sim, mae = alternative, bent, ss, mm
    final_ids = face_ownership(root, alpha, *rgb.shape[1::-1], 1)
    final_area = np.bincount(final_ids.ravel(), minlength=len(colors))
    if np.any((floor_area[1:] >= 4) & (final_area[1:] == 0)) or np.any(
        (floor_area[1:] >= 12) & (final_area[1:] < 0.28 * floor_area[1:])
    ):
        # A quality average must not reward folding a small visible face away.
        return stable
    return compact_after_render(
        current,
        colors,
        alpha,
        root,
        rgb,
        build,
        reserved,
        (entry_sim, entry_mae, sim, mae),
    )


def emit_svg(
    labs,
    palette,
    scale,
    protected=None,
    opacity=None,
    source=None,
    *,
    tonal=False,
    matte=False,
    render_fit=False,
    cover_insets=False,
):
    h, w = labs.shape
    faces = label(labs, background=-1, connectivity=1).astype("int32")
    nf = faces.max()
    ids, idx = np.unique(faces, return_index=True)
    colors = np.zeros((nf + 1, 3), int)
    face_paint = labs.ravel()[idx]
    colors[ids] = palette[face_paint]
    alpha = np.ones(nf + 1)
    if opacity is not None:
        alpha[ids] = opacity[face_paint]
    W, H = w // scale, h // scale
    network = []
    paths = (
        (right, left, seq)
        for (right, left), starts, ends in edge_groups(faces)
        for seq in chains(starts, ends)
    )
    positions = {}
    replacement = {}
    if protected:
        paint_ids = np.zeros(nf + 1, int)
        paint_ids[ids] = labs.ravel()[idx]
        paths = list(paths)
        replacement, positions = ink_interfaces(
            paths, paint_ids, protected, faces.shape, scale
        )
    shading = (
        cv2.GaussianBlur(source, (0, 0), 1.15)
        if tonal and source is not None and opacity is None
        else None
    )
    for idx, (right, left, seq) in enumerate(paths):
        closed = seq[0] == seq[-1]
        y, x = np.divmod(seq, w + 1)
        points = np.column_stack([x, y]) / scale
        color_step = colors[right] - colors[left]

        if seq[0] in positions:
            points[0] = positions[seq[0]]
        if seq[-1] in positions:
            points[-1] = positions[seq[-1]]
        if idx in replacement:
            curve = replacement[idx]
        elif right and render_fit:
            curve = fit_relaxed_edge(points, closed, np.linalg.norm(color_step))
        elif right:
            curve = fit_chain(
                points,
                closed,
                np.linalg.norm(color_step),
                source=source if opacity is None else None,
                paints=(colors[left], colors[right]),
                tone=(shading, faces, (left, right)) if shading is not None else None,
            )
        else:
            delta = np.diff(points, axis=0)
            turns = np.any(delta[1:] != delta[:-1], axis=1)
            poly = points[np.r_[True, turns, True]]
            curve = Curve(tuple(poly[0]), [("L", tuple(xy)) for xy in poly[1:]])
        locked = not right or idx in replacement or curve.primitive is not None
        network.append((right, left, seq[0], seq[-1], curve, locked))

    def build(records, inks, opacity):
        return draw_partition(
            W,
            H,
            len(inks) - 1,
            inks,
            opacity,
            records,
            matte,
            solid_insets=tonal and opacity.min() >= 1.0,
            cover_insets=cover_insets,
        )

    root = build(network, colors, alpha)
    if render_fit and source is not None:
        inks = set()
        for material, _ in protected or ():
            owners = (
                [int(material)] if isinstance(material, (int, np.integer)) else material
            )
            inks.update(tuple(palette[j]) for j in owners)
        try:
            return fit_vector_graph(network, colors, alpha, source, build, root, inks)
        except BaseException as error:
            # tiny-skia can fail on extreme self-touching antialias paths.
            # Preserve the independently fitted geometry; don't catch interrupts.
            if type(error).__name__ != "PanicException":
                raise
            return root
    return root


def draw_partition(W, H, nf, colors, alpha, network, matte, *, solid_insets=False, cover_insets=False):
    root = ET.Element(
        "svg",
        xmlns="http://www.w3.org/2000/svg",
        version="1.1",
        viewBox=f"0.00 0.00 {W:.2f} {H:.2f}",
    )
    clip = ET.SubElement(root, "clipPath", id="clipping-path-0")
    ET.SubElement(
        clip,
        "path",
        d=f"\n  M 0.00 0.00\n  L {W:.2f} 0.00\n  L {W:.2f} {H:.2f}\n  L 0.00 {H:.2f}\n  Z",
    )
    seam = ET.SubElement(
        root,
        "g",
        fill="none",
        attrib={
            "stroke-width": "2.00" if solid_insets else "1.00",
            "stroke-linecap": "butt",
            "clip-path": "url(#clipping-path-0)",
        },
    )
    edges = defaultdict(list)
    degree = Counter(face for a, b, *_ in network for face in (a, b)) if solid_insets and cover_insets else {}
    for right, left, node0, node1, curve, _ in network:
        # The conservative candidate paints a closed opaque island over its parent.
        covered = bool(degree) and node0 == node1 and 0 < right < left and degree[left] == 1
        if right:
            # A seam underpaints the same boundary that the two faces share.
            # Use premultiplied mean colour when opacity differs across it.
            blend = (alpha[left] + alpha[right]) * 0.5
            if not covered and min(alpha[left], alpha[right]) > (
                0.98 if matte else 0.0
            ):
                if solid_insets:
                    # Under the top paint the mathematically correct AA backdrop
                    # is the lower paint. A fully covered seam also preserves opacity.
                    ink = colors[min(left, right)]
                elif alpha[left] == alpha[right]:
                    ink = (colors[left] + colors[right] + 1) // 2
                else:
                    ink = np.floor(
                        (colors[left] * alpha[left] + colors[right] * alpha[right])
                        / (2 * blend)
                        + 0.5
                    )
                attrs = {"vector-effect": "non-scaling-stroke"}
                if blend < 1:
                    attrs["stroke-opacity"] = f"{blend:.3f}"
                ET.SubElement(
                    seam, "path", d=curve.data(), stroke=to_hex(ink), attrib=attrs
                )
            if not covered:
                edges[right].append((node0, node1, curve))
        edges[left].append((node1, node0, curve.backwards()))
        if node0 == node1 and curve.primitive:
            edges[left][-1][2].primitive = curve.primitive
    for face in range(1, nf + 1):
        if alpha[face] <= 0:
            continue
        paint_style = {"fill-opacity": f"{alpha[face]:.3f}"} if alpha[face] < 1 else {}
        boundary = edges[face]
        color = to_hex(colors[face])
        primitive = boundary[0][2].primitive if len(boundary) == 1 else None
        if boundary and primitive is None:
            ring = boundary[0][2].parent_primitive
            if ring is not None and all(
                edge[2].parent_primitive is ring for edge in boundary
            ):
                primitive = ring
        if primitive:
            tag, attrs = primitive
            ET.SubElement(
                root,
                tag,
                fill=color,
                **paint_style,
                attrib={
                    k: v if isinstance(v, str) else number(v) for k, v in attrs.items()
                },
            )
            continue
        outgoing = defaultdict(list)
        for i, (start, end, curve) in enumerate(boundary):
            outgoing[start].append(i)
        parts = []
        seen = set()
        for i, (start, _, _) in enumerate(boundary):
            if i in seen:
                continue
            first = True
            while i not in seen:
                seen.add(i)
                _, end, c = boundary[i]
                parts.append(c.data(first))
                first = False
                if end == start:
                    break
                options = [j for j in outgoing[end] if j not in seen]
                if not options:
                    raise RuntimeError(f"Open boundary on face {face}")
                i = options[0]
            parts.append("\n  Z")
        ET.SubElement(root, "path", fill=color, d="".join(parts), attrib=paint_style)
    if matte and not len(seam):
        # No opaque seam exists to underpaint; omit its unused clipping path.
        root.remove(seam)
        root.remove(clip)
    return root


def recover_opacity(labels, white_paint, source_alpha, scale):
    # Estimate independent opacity for each visible paint on the working grid.
    # Reverse the original white composite before emitting straight SVG RGB.
    native = labels[scale // 2 :: scale, scale // 2 :: scale]
    alpha = np.ones(len(white_paint))
    rgb = white_paint.copy()
    for i in np.unique(native):
        mask = native == i
        core = cv2.erode(mask.astype("uint8"), np.ones((3, 3), "uint8")) > 0
        a = np.median(source_alpha[core if core.sum() >= 8 else mask]) / 255
        alpha[i] = a
        if a > 0:
            rgb[i] = np.rint((white_paint[i].astype(float) - 255 * (1 - a)) / a).clip(
                0, 255
            )
    return rgb, alpha


"""Local straight connectors, including narrow shapes on coloured backgrounds."""


@dataclass
class ArrowRegion:
    box: tuple
    curve: object
    values: np.ndarray
    axis: np.ndarray
    alpha: np.ndarray
    has_bent_bar: bool = False


def arrow_candidates(rgb):
    """Find small isolated contrasts at several widths, without a global ink colour."""
    seen = set()
    for width in (13, 31):
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width, width))
        dark = cv2.morphologyEx(rgb, cv2.MORPH_BLACKHAT, kernel).max(2)
        light = cv2.morphologyEx(rgb, cv2.MORPH_TOPHAT, kernel).max(2)
        for response in (dark, light):
            for threshold in (24, 65, 115):
                _, _, stats, _ = cv2.connectedComponentsWithStats(
                    np.uint8(response > threshold)
                )
                for x, y, w, h, area in stats[1:]:
                    if (
                        not 10 <= max(w, h) <= min(540, max(rgb.shape[:2]))
                        or min(w, h) < 3
                        or not 12 <= area <= 10000
                    ):
                        continue
                    if area / (w * h) > 0.84 or area / (w + h) > 12:
                        continue
                    key = (int(x), int(y), int(w), int(h))
                    if key not in seen:
                        seen.add(key)
                        yield key


def local_coverage(rgb, box, expanded=False, chromatic=False):
    x, y, w, h = box
    # Crop selection is deliberately bounded; no assumptions about panel position.
    pad = min(120, max(16, round(max(w, h) * 1.15))) if expanded else 5
    X, Y = max(0, x - pad), max(0, y - pad)
    patch = rgb[Y : y + h + pad, X : x + w + pad].astype("f")
    border = np.vstack((patch[0], patch[-1], patch[:, 0], patch[:, -1]))
    paper = np.median(border, axis=0)
    noise = np.percentile(np.linalg.norm(border - paper, axis=1), 55)
    if noise > 22 and not chromatic:
        return None
    residual = np.linalg.norm(patch - paper, axis=2)
    strength = np.percentile(
        residual[y - Y : y - Y + h, x - X : x - X + w],
        87 if w > 3.5 * h or h > 3.5 * w else 94,
    )
    if strength < (26 if expanded else 34):
        return None
    fg = residual > max(12.0, noise * 2.1, min(34.0, strength * 0.17))
    if chromatic:
        # White outlines, neighbouring panel borders or contacting objects can
        # defeat distance from one background colour. Isolate the locally dominant
        # *direction* of ink contrast in the proposal, without a fixed hue.
        candidate = (patch - paper)[y - Y : y - Y + h, x - X : x - X + w].reshape(-1, 3)
        lengths = np.linalg.norm(candidate, axis=1)
        core = candidate[lengths >= np.percentile(lengths, 90)]
        ink = np.median(core, axis=0)
        norm = np.linalg.norm(ink)
        if norm < 38:
            return None
        direction = ink / norm
        proj = (patch - paper) @ direction
        error = np.linalg.norm((patch - paper) - proj[:, :, None] * direction, axis=2)
        fg = (proj > max(9.0, min(17.0, 0.085 * norm))) & (
            error < np.maximum(12, 0.24 * proj)
        )
    _, labels, stats, _ = cv2.connectedComponentsWithStats(np.uint8(fg))
    counts = np.bincount(labels[y - Y : y - Y + h, x - X : x - X + w].ravel())
    if len(counts) < 2:
        return None
    k = int(np.argmax(counts[1:]) + 1)
    xx, yy, ww, hh, area = stats[k]
    if area < 12:
        return None
    if min(xx, yy) < 1 or xx + ww >= patch.shape[1] or yy + hh >= patch.shape[0]:
        if (
            not expanded
            and max(w, h) > 32
            and max(w, h) > 1.15 * min(w, h)
            and (noise < 7 or (chromatic and max(w, h) >= 36))
        ):
            return local_coverage(rgb, box, True, chromatic)
        return None
    mask = labels == k
    py, px = np.where(mask)
    cloud = np.column_stack((px + 0.5, py + 0.5))
    cov = np.cov(cloud.T)
    eigen, basis = np.linalg.eigh(cov)
    if eigen[1] < 1.11 * max(0.1, eigen[0]):
        return None
    axis = basis[:, -1]
    normal = np.array([-axis[1], axis[0]])
    u = cloud @ axis
    v = cloud @ normal
    # A sequence of transverse slices screens out ellipses, dashed rules and
    # generic texture. Include a separate two-tip profile with a narrow waist.
    extent = np.ptp(u)
    t = (u - u.min()) / max(1, extent)
    win = [
        (t >= lo) & (t < hi)
        for lo, hi in zip(np.linspace(0, 1, 10)[:-1], np.linspace(0, 1, 10)[1:] + 1e-6)
    ]
    if any(not m.any() for m in win):
        return None
    widths = np.array([np.ptp(v[m]) + 1 for m in win])
    if widths.max() < 1.40 * np.percentile(widths, 30) or extent < 0.92 * widths.max():
        return None
    # Local paper varies over a pale panel and sometimes on either side of a shaft.
    support = ndi.binary_dilation(mask, iterations=2)
    bg = cv2.inpaint(
        patch.astype("uint8"), support.astype("uint8"), 3, cv2.INPAINT_NS
    ).astype("f")
    diff = bg - patch
    contrast = np.linalg.norm(diff, axis=2)
    # Dilated core signal follows a gradual longitudinal pigment change without
    # quantizing it into several disconnected arrow candidates.
    ridge = cv2.dilate(
        np.where(mask, contrast, 0).astype("f"), np.ones((3, 3), "uint8")
    )
    # Fill AA shoulders from nearby ink even at the ends.
    dense = cv2.dilate(ridge, np.ones((3, 3), "uint8"))
    alpha = (contrast / np.maximum(18, np.maximum(ridge, 0.85 * dense))).clip(0, 1)
    if chromatic:
        # Use a single foreground colour only when the core really is solid.
        # Otherwise a light shaft is incorrectly interpreted as a short cutoff.
        interior = cv2.erode(mask.astype("uint8"), np.ones((3, 3), "uint8")) > 0
        uniform = (
            not interior.any()
            or np.linalg.norm(
                np.percentile(patch[interior], 90, axis=0)
                - np.percentile(patch[interior], 10, axis=0)
            )
            < 45
        )
        if uniform:
            ink_vector = bg - (paper + ink)
            alpha = np.clip(
                np.sum(diff * ink_vector, axis=2)
                / np.maximum(25, np.sum(ink_vector**2, axis=2)),
                0,
                1,
            )
            alpha[
                (~mask)
                & (
                    np.linalg.norm(
                        patch - (bg - alpha[:, :, None] * ink_vector), axis=2
                    )
                    > 22
                )
            ] = 0
        else:
            alpha[~ndi.binary_dilation(mask)] = 0
    alpha[~support] = 0
    if chromatic:
        # Do not fit neighbouring glyphs touching the same narrow collar.
        # Keep the measured component and its optical shoulder only.
        _, parts = cv2.connectedComponents((alpha > 0.34).astype("uint8"))
        votes = np.bincount(parts[mask])
        votes[0] = 0
        if votes.max() > 0:
            alpha[~ndi.binary_dilation(parts == votes.argmax(), iterations=1)] = 0
    high = cv2.resize(alpha, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    contours = find_contours(high, 0.48)
    if not contours:
        return None
    rc = max(contours, key=len)
    points = (rc[:-1, ::-1] + 0.5) / 3
    if len(points) < 8 or not np.array_equal(rc[0], rc[-1]):
        return None
    return (X, Y), alpha, points, patch, axis


def fit_profile_arrow(alpha, points, offset, axis):
    """Fit a tapering shaft or two opposed arrowheads using local pixel coverage."""
    sec = connector_sections(points, axis)
    if sec is None:
        return None
    u, centers, widths, stations = sec
    if np.argmax(widths) < len(widths) // 2:
        axis = -axis
        sec = connector_sections(points, axis)
        if sec is None:
            return None
        u, centers, widths, stations = sec
    width = widths.max()
    length = np.ptp(u)
    if length < 1.5 * width:
        return None
    half = len(widths) // 2
    a = int(np.argmax(widths[:half]))
    b = half + int(np.argmax(widths[half:]))
    middle = int(a + np.argmin(widths[a : b + 1]))
    double = (
        a > 5
        and b < len(widths) - 5
        and a + 2 <= middle <= b - 2
        and widths[middle] < 0.60 * min(widths[a], widths[b])
        and max(widths[0], widths[-1]) < 0.5 * width
    )
    if not double and (
        b < half + 2 or b > len(widths) - 5 or np.ptp(widths[5:half]) > 0.48 * width
    ):
        return None
    slope, intercept = np.polyfit(stations[4:-4], centers[4:-4], 1)
    if np.percentile(abs(centers - (slope * stations + intercept)), 90) > max(
        0.65, 0.065 * width
    ):
        return None
    normal = np.array([-axis[1], axis[0]])
    origin = axis * u.min() + normal * (intercept + slope * u.min())
    px, py = np.nonzero(ndi.binary_dilation(alpha > 0.15, iterations=2))[::-1]
    coord = np.column_stack([px + 0.5, py + 0.5]) - origin
    xy = np.column_stack([coord @ axis, coord @ normal])
    obs = alpha[py, px]
    front = u.max() - stations[b]
    back = stations[a] - u.min() if double else 0
    stem = widths[middle] if double else np.median(widths[4:half])

    # l,r are tip or tail coordinates, the profile is centered along v=c+m*u.
    def vertices(p):
        l, r, c, m, S, T, F, H = p[:8]
        if double:
            B, K = p[8:10]
            v = [
                [l, 0],
                [l + B, -K / 2],
                [l + B, -S / 2],
                [r - F, -T / 2],
                [r - F, -H / 2],
                [r, 0],
                [r - F, H / 2],
                [r - F, T / 2],
                [l + B, S / 2],
                [l + B, K / 2],
            ]
        else:
            v = [
                [l, -S / 2],
                [r - F, -T / 2],
                [r - F, -H / 2],
                [r, 0],
                [r - F, H / 2],
                [r - F, T / 2],
                [l, S / 2],
            ]
        v = np.array(v)
        v[:, 1] += c + m * v[:, 0]
        return v

    init = [0, length, 0, slope, stem, stem, front, widths[b]]
    lo = [
        -2,
        length - 2,
        -1.6,
        slope - 0.05,
        max(0.7, stem * 0.5),
        max(0.7, stem * 0.5),
        max(1.0, front * 0.65),
        widths[b] * 0.72,
    ]
    hi = [
        2,
        length + 2,
        1.6,
        slope + 0.05,
        stem * 1.6,
        stem * 1.6,
        front * 1.5 + 1,
        widths[b] * 1.35,
    ]
    if double:
        init += [back, widths[a]]
        lo += [max(1.0, back * 0.65), widths[a] * 0.72]
        hi += [back * 1.5 + 1, widths[a] * 1.35]

    def residual(p):
        v = vertices(p)
        inside = np.zeros(len(xy), bool)
        dist = np.full(len(xy), np.inf)
        for p0, p1 in zip(v, np.roll(v, -1, axis=0)):
            edge = p1 - p0
            rel = xy - p0
            t = np.clip(rel @ edge / max(1e-8, edge @ edge), 0, 1)
            dist = np.minimum(dist, np.sum((rel - t[:, None] * edge) ** 2, axis=1))
            if abs(edge[1]) > 1e-8:
                inside ^= ((p0[1] > xy[:, 1]) != (p1[1] > xy[:, 1])) & (
                    rel[:, 0] < rel[:, 1] * edge[0] / edge[1]
                )
        return ndtr(np.where(inside, 1.0, -1.0) * np.sqrt(dist) / 0.48) - obs

    if np.any(np.asarray(hi, float) <= np.asarray(lo, float)):
        return None
    sol = least_squares(residual, np.clip(init, lo, hi), bounds=(lo, hi), max_nfev=45)
    sol = least_squares(residual, np.clip(init, lo, hi), bounds=(lo, hi), max_nfev=45)
    if not sol.success:
        return None
    p = sol.x
    if p[7] < 1.7 * p[5] or p[6] > 0.53 * (p[1] - p[0]):
        return None
    if double and (p[8] + p[6] > p[1] - p[0] - 1 or p[9] < 1.7 * p[4]):
        return None
    for zone, limit in [
        (xy[:, 0] < max(2.0, back), 0.20),
        (xy[:, 0] > length - front - 1, 0.145),
        (np.ones(len(xy), bool), 0.112),
    ]:
        if not zone.any() or np.sqrt(np.mean(sol.fun[zone] ** 2)) > limit:
            return None
    # Acute tips may remain almost sharp. Fillets below a source pixel are a style parameter.
    v = vertices(p) @ np.stack([axis, normal]) + origin + offset
    rounded = filleted_polygon(v, 0.075 * min(p[4], p[5]))
    return choose_corner_model(
        v, rounded, alpha, offset, tail_pair=None if double else (0, 6)
    )


def fit_curved_arrow(alpha, contour, offset, axis):
    """Straighten a measured curved shaft, fit its head, then transport both sides back."""
    sections = connector_sections(contour, axis)
    if sections is None:
        return None
    u, ct, widths, stations = sections
    if widths[:24].max() > widths[-24:].max():
        axis = -axis
        sections = connector_sections(contour, axis)
        if sections is None:
            return None
        u, ct, widths, stations = sections
    length = np.ptp(u)
    stem = np.median(widths[5:32])
    head = int(widths.argmax())
    if (
        length < 32
        or head < 35
        or head > 60
        or widths[head] < 1.65 * stem
        or stem < 1.1
    ):
        return None
    shaft = slice(4, head - 3)
    start = u.min()
    width_line = np.polynomial.Polynomial.fit(
        stations[shaft] - start, widths[shaft], 1
    ).convert()
    tapered = np.ptp(widths[shaft]) > max(1.35, 0.32 * stem)
    if tapered and np.percentile(
        abs(widths[shaft] - width_line(stations[shaft] - start)), 90
    ) > max(0.90, 0.18 * stem):
        return None
    neck = stations[head] - start
    polynomial = np.polynomial.Polynomial.fit(
        stations[shaft] - start, ct[shaft], 2
    ).convert()
    residual = ct[shaft] - polynomial(stations[shaft] - start)
    if np.percentile(abs(residual), 92) > max(0.55, 0.12 * stem) or np.max(
        abs(residual)
    ) > max(1.9, 0.35 * stem):
        return None
    sag = abs(polynomial(neck / 2) - (polynomial(0) + polynomial(neck)) / 2)
    if not 0.65 < sag < length * 0.19:
        return None
    tangent = polynomial.deriv()(neck)

    def center(x):
        return polynomial(np.minimum(x, neck)) + np.maximum(0, x - neck) * tangent

    normal = np.array([-axis[1], axis[0]])
    margin = 4.0
    half = np.ceil(widths.max() * 0.95) + 4
    sy, sx = (
        np.indices((int(2 * half + 1), int(np.ceil(length + 2 * margin))), dtype="f")
        + 0.5
    )

    def to_patch(p):
        uu = p[..., 0] - margin
        return (uu + start)[..., None] * axis + (p[..., 1] - half + center(uu))[
            ..., None
        ] * normal

    original = to_patch(np.stack([sx, sy], axis=2)) - 0.5
    rectified = cv2.remap(
        alpha.astype("f"),
        original[:, :, 0].astype("f"),
        original[:, :, 1].astype("f"),
        cv2.INTER_CUBIC,
    ).clip(0, 1)
    contours = find_contours(
        cv2.resize(rectified, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC), 0.48
    )
    if not contours:
        return None
    largest = max(contours, key=len)
    if not tapered and len(contours) != 1:
        return None
    pts = (largest[:-1, ::-1] + 0.5) / 3
    model = (
        None
        if tapered
        else fit_connector(rectified, pts, np.zeros(2), error_limit=0.22)
    )
    if model is None and tapered:
        # Estimate a straight-sided taper and terminal triangle in the rectified
        # frame; a constant-width model omits the fine end of a drawn arrow.
        fine = max(0.28, float(width_line(0)))
        broad = max(0.8, float(width_line(neck)))
        if not (0.62 < broad / np.median(widths[head - 6 : head - 2]) < 1.6):
            return None
        elbow = stations[head - 1] - start
        head_span = widths[head]
        tilt = tangent / np.sqrt(1 + tangent * tangent)
        dx = np.clip(-tilt * head_span / 2, -0.23 * head_span, 0.23 * head_span)
        verts = np.array(
            [
                [0, -fine / 2],
                [elbow, -broad / 2],
                [elbow - dx, -head_span / 2],
                [length + 0.5, 0],
                [elbow + dx, head_span / 2],
                [elbow, broad / 2],
                [0, fine / 2],
            ]
        ) + [margin, half]
        model = plain_polygon(verts)
    if model is None or sum(k == "L" for k, _ in model.commands) != 7:
        return None
    # A line transported through a quadratic centreline is exactly quadratic
    # on the shaft and stays straight on the tangent continuation at the head.
    commands = []
    last = np.asarray(model.start)
    transition = neck + margin
    for cmd, params in model.commands:
        end = np.array(params[-2:])
        splits = [0.0, 1.0]
        if cmd == "L" and (last[0] - transition) * (end[0] - transition) < 0:
            splits.insert(1, (transition - last[0]) / (end[0] - last[0]))
        for lo, hi in itertools.pairwise(splits):
            aa, part = curve_part(last, (cmd, params), lo, hi)
            mid, _ = curve_part(last, (cmd, params), (lo + hi) / 2, (lo + hi) / 2)
            a, m, b = to_patch(np.array([aa, mid, part[1][-2:]])) + offset
            control = 2 * m - (a + b) * 0.5
            if cmd == "L" and np.linalg.norm(m - (a + b) * 0.5) < 0.045:
                commands.append(("L", tuple(b)))
            else:
                commands.append(("Q", (*control, *b)))
        last = end
    curve = Curve(tuple(to_patch(np.array(model.start)) + offset), commands)
    # Rectification introduces interpolation error. Validate the transported
    # contour on the original pixels, independently of the straightened fit.
    ring = InkRing(curve)
    outline = (ring.samples - offset) * 3 - 0.5
    fitted = np.zeros((alpha.shape[0] * 3, alpha.shape[1] * 3), np.uint8)
    cv2.fillPoly(fitted, [np.rint(outline * 16).astype("int32")], 255, shift=4)
    prediction = (
        cv2.resize(fitted, alpha.shape[::-1], interpolation=cv2.INTER_AREA) / 255.0
    )
    if np.minimum(prediction, alpha).sum() / np.maximum(prediction, alpha).sum() < 0.80:
        return None
    return curve


def plain_polygon(vertices):
    return Curve(
        tuple(vertices[0]), [("L", tuple(p)) for p in np.roll(vertices, -1, axis=0)]
    )


def varied_fillets(vertices, radii):
    prev = np.roll(vertices, 1, axis=0) - vertices
    nxt = np.roll(vertices, -1, axis=0) - vertices
    lengths = np.linalg.norm(nxt, axis=1)
    prev /= np.roll(lengths, 1)[:, None]
    nxt /= lengths[:, None]
    trims = radii / np.tan(np.arccos(np.sum(prev * nxt, axis=1).clip(-1, 1)) * 0.5)
    k = min(1.0, np.min(lengths / np.maximum(1e-8, trims + np.roll(trims, -1))) * 0.98)
    entrance = vertices + prev * (k * trims[:, None])
    exit = vertices + nxt * (k * trims[:, None])
    commands = []
    for j, r in enumerate(k * radii):
        if r > 0.005:
            sweep = int(prev[j, 1] * nxt[j, 0] > prev[j, 0] * nxt[j, 1])
            commands.append(("A", (r, r, 0, 0, sweep, *exit[j])))
        commands.append(("L", tuple(entrance[(j + 1) % len(vertices)])))
    return Curve(tuple(entrance[0]), commands)


def corner_errors(curve, vertices, coverage, offset):
    """Gaussian-weighted coverage errors in matching five-pixel corner windows."""
    yy, xx = np.indices((5, 5), dtype=float)
    points = InkRing(curve).samples - offset
    out = []
    for vertex in vertices - offset:
        x, y = np.floor(vertex).astype(int) - 2
        if x < 0 or y < 0 or x + 5 > coverage.shape[1] or y + 5 > coverage.shape[0]:
            return None
        # Use identical anti-aliasing, independent of the output renderer.
        pad = 1
        pts = np.rint(((points - [x - pad, y - pad]) * 12 - 0.5) * 16).astype("int32")
        mask = np.zeros((84, 84), np.uint8)
        cv2.fillPoly(mask, [pts], 255, shift=4)
        model = cv2.resize(mask, (7, 7), interpolation=cv2.INTER_AREA).astype("f") / 255
        model = cv2.GaussianBlur(model, (3, 3), 0.39)[1:-1, 1:-1]
        observed = coverage[y : y + 5, x : x + 5]
        weight = np.exp(
            -((xx + x + 0.5 - vertex[0]) ** 2 + (yy + y + 0.5 - vertex[1]) ** 2) / 1.75
        )
        out.append(np.sum(weight * (model - observed) ** 2) / weight.sum())
    return np.array(out)


def choose_corner_model(
    vertices,
    rounded,
    coverage,
    offset,
    *,
    tail_pair=None,
    sharp_prior=False,
    keep_unresolved=False,
):
    """Compare sharp and tangent-rounded models ONLY near the actual vertices.

    A pixel contains integrated coverage. Both models are rendered with the same
    sampling and optical blur; favour straight intersections on unresolved large,
    acute heads, retaining the compact rounded prior for tiny low-information glyphs.
    """
    if coverage is None:
        return rounded
    vertices = np.asarray(vertices)
    radius = next(p[0] for k, p in rounded.commands if k == "A")
    sharp = plain_polygon(vertices)
    # Use extended rounded-corner candidates only if strongly supported by the
    # raster. Small residual differences cannot resolve very small corner radii.
    candidates = [sharp, rounded, filleted_polygon(vertices, radius * 1.8)]
    err = [corner_errors(c, vertices, coverage, offset) for c in candidates]
    if any(e is None for e in err):
        return rounded
    loss = np.array([np.mean(e) for e in err])
    if keep_unresolved and radius < 0.65 and loss[1] - min(loss) < 0.0015:
        return rounded
    cutoff = 0.00016
    # For small symbols, endpoint evidence is stronger than a global average.
    # If the two head shoulders and tip favour a polygon while the cap is
    # unresolved, keep the head sharp (possibly rounding only the cap).
    if tail_pair is not None and len(vertices) == 7:
        gain = err[0] - err[1]
        if gain[3] < -0.00045 and np.median(gain[1:6]) < 0.0002:
            if min(gain[0], gain[-1]) > 0.00015:
                return varied_fillets(
                    vertices, np.array([radius, 0, 0, 0, 0, 0, radius])
                )
            return sharp
    # When sharp corners are clearly supported, preserve exact L intersections.
    if tail_pair is not None and len(vertices) == 7:
        tail = np.zeros(7, bool)
        tail[list(tail_pair)] = True
        improvement = err[0] - err[1]
        # A flat triangular head and a rounded end-cap can coexist. Require
        # evidence from the two cap corners together; do not round the tip by default.
        if improvement[tail].mean() > 0.00036 and improvement[~tail].mean() < cutoff:
            return varied_fillets(vertices, np.where(tail, radius, 0.0))
    if sharp_prior and loss[0] <= loss[1] + cutoff:
        return sharp
    if loss[0] + cutoff < loss[1] or (radius > 0.52 and loss[0] <= loss[1] + cutoff):
        return sharp
    return candidates[2] if loss[2] + 0.0008 < min(loss[0], loss[1]) else rounded


def measured_sides(points, poly, along, lengths):
    """Fit the supporting lines using contour samples away from rounded endpoints."""
    lines = []
    for base, axis, length in zip(poly, along, lengths):
        nrm = np.array([-axis[1], axis[0]])
        rel = points - base
        proj = rel @ axis
        good = (proj > 0.18 * length) & (proj < 0.82 * length) & (abs(rel @ nrm) < 0.75)
        if good.sum() < 3 or length < 2.5:
            lines.append((base, axis))
            continue
        subset = points[good]
        center = subset.mean(0)
        direction = np.linalg.svd(subset - center, full_matrices=False)[2][0]
        if abs(direction @ axis) < 0.965:
            direction = axis
        lines.append((center, direction))
    return lines


def fit_straight_sides(points, alpha, offset):
    """Intersect measured edge lines. Require concavities and arrow-like geometry."""
    for tolerance in (0.48, 0.68, 0.90, 1.20):
        poly = cv2.approxPolyDP(points.astype("f"), tolerance, True)[:, 0, :].astype(
            float
        )
        n = len(poly)
        if n != 8:
            continue
        steps = np.roll(poly, -1, axis=0) - poly
        lengths = np.linalg.norm(steps, axis=1)
        if lengths.min() < 0.8:
            continue
        along = steps / lengths[:, None]
        turns = (
            along[:, 0] * np.roll(along, -1, axis=0)[:, 1]
            - along[:, 1] * np.roll(along, -1, axis=0)[:, 0]
        )
        if sum(turns > 0.20) != 2 and sum(turns < -0.20) != 2:
            continue
        # The stem sides must run in opposite directions at a stable separation,
        # with substantial overlap along the shaft.
        candidates = []
        for j in range(n):
            for k in range(j + 2, n):
                if along[j] @ along[k] > -0.988:
                    continue
                normal = np.array([-along[j, 1], along[j, 0]])
                width = abs((poly[k] - poly[j]) @ normal)
                a, b = sorted(
                    (
                        np.dot(poly[k] - poly[j], along[j]),
                        np.dot(poly[(k + 1) % n] - poly[j], along[j]),
                    )
                )
                overlap = min(b, lengths[j]) - max(0.0, a)
                if width > 0.7 and overlap > max(5.0, 2 * width):
                    candidates.append((overlap, j, width))
        if not candidates:
            continue
        _, j, width = max(candidates)
        t = points @ np.array([-along[j, 1], along[j, 0]])
        if np.ptp(t) < 1.55 * width:
            continue
        # The head or crossbar must be concentrated at one end.
        sec = connector_sections(points, along[j])
        if sec is None:
            continue
        widths = sec[2]
        if (
            np.median(widths[20:-20]) > 1.5 * width
            or min(widths[:18].max(), widths[-18:].max()) > 1.5 * width
        ):
            continue
        # Fit to interior samples on each side, excluding the rounded vertices.
        lines = measured_sides(points, poly, along, lengths)
        vertices = []
        for i in range(n):
            a, b = lines[i - 1]
            c, d = lines[i]
            mat = np.column_stack((b, -d))
            if abs(np.linalg.det(mat)) < 0.13:
                break
            corner = a + np.linalg.solve(mat, c - a)[0] * b
            if np.linalg.norm(corner - poly[i]) > 1.45:
                break
            vertices.append(corner)
        if len(vertices) != n:
            continue
        vertices = np.asarray(vertices)
        # Verify this simple polygon explains the observed foreground over the full component.
        ink = np.zeros((alpha.shape[0] * 4, alpha.shape[1] * 4), np.uint8)
        cv2.fillPoly(
            ink, [np.rint((vertices * 4 - 0.5) * 16).astype("int32")], 255, shift=4
        )
        coverage = (
            cv2.resize(ink, alpha.shape[::-1], interpolation=cv2.INTER_AREA) / 255.0
        )
        pred = coverage > 0.48
        observed = alpha > 0.48
        if (pred & observed).sum() / max(1, (pred | observed).sum()) < 0.81:
            continue
        vertices += offset
        return choose_corner_model(
            vertices,
            filleted_polygon(vertices, 0.13 * width),
            alpha,
            offset,
            sharp_prior=True,
        )
    return None


def fit_outline_arrow(alpha, points, offset, axis):
    """Resolve a polygonal single arrow or T with a short/wide or tapered stem."""
    sec = connector_sections(points, axis)
    if sec is None:
        return None
    u, centers, widths, t = sec
    if widths[:23].max() > widths[-23:].max():
        axis = -axis
        sec = connector_sections(points, axis)
        if sec is None:
            return None
        u, centers, widths, t = sec
    normal = np.array([-axis[1], axis[0]])
    length = np.ptp(u)
    span = widths.max()
    peak = widths.argmax()
    bar = widths[-2] > 0.70 * span
    if length < 0.93 * span or span < 3:
        return None
    if not bar and (peak < 17 or peak > 60 or widths[-1] > 0.64 * span):
        return None
    take = (t > u.min() + length * 0.09) & (
        t < u.min() + min(length * 0.40, 0.82 * (t[peak] - u.min()))
    )
    if take.sum() < 8:
        return None
    m, c = np.polyfit(t[take], centers[take], 1)
    if np.percentile(abs(centers - (m * t + c)), 85) > max(0.8, span * 0.085):
        return None
    startwidth = np.median(widths[take])
    if span < 1.48 * startwidth:
        return None
    start = np.flatnonzero(widths > startwidth + 0.45 * (span - startwidth))
    if not len(start):
        return None
    location = t[start[0]] if bar else t[peak]
    head = u.max() - location
    origin = axis * u.min() + normal * (m * u.min() + c)
    pos = points - origin
    cloud = np.column_stack([pos @ axis, pos @ normal])

    # Use the full measured perimeter, not the number of foreground region pixels.
    def polygon(p):
        l, r, v, slope, base, w0, w1, headwidth, notch = p
        if bar:
            a = [
                [l, -w0 / 2],
                [base, -w1 / 2],
                [base, -headwidth / 2],
                [r, -headwidth / 2],
                [r, headwidth / 2],
                [base, headwidth / 2],
                [base, w1 / 2],
                [l, w0 / 2],
            ]
        else:
            a = [
                [l, -w0 / 2],
                [base + notch, -w1 / 2],
                [base, -headwidth / 2],
                [r, 0],
                [base, headwidth / 2],
                [base + notch, w1 / 2],
                [l, w0 / 2],
            ]
        a = np.array(a)
        a[:, 1] += v + slope * a[:, 0]
        return a

    def residual(p):
        a = polygon(p)
        d = []
        for p0, p1 in zip(a, np.roll(a, -1, axis=0)):
            edge = p1 - p0
            dist = cloud - p0
            f = np.clip(dist @ edge / max(1e-8, edge @ edge), 0, 1)
            d.append(np.sum((dist - f[:, None] * edge) ** 2, axis=1))
        return np.sqrt(np.min(d, axis=0) + 1e-10)

    p = np.array(
        [0.0, length, 0.0, m, length - head, startwidth, startwidth, span, 0.0]
    )
    lo = np.array(
        [
            -2,
            length - 2,
            -1.6,
            m - 0.06,
            max(1.0, length - 1.55 * head - 1),
            0.55 * startwidth,
            0.60 * startwidth,
            0.80 * span,
            -1.5,
        ]
    )
    hi = np.array(
        [
            2,
            length + 3,
            1.6,
            m + 0.06,
            length - 0.50 * head + 0.1,
            1.45 * startwidth,
            1.5 * startwidth,
            1.34 * span,
            min(3, head * 0.45),
        ]
    )
    if np.any(hi <= lo):
        return None
    fit = least_squares(
        residual,
        np.clip(p, lo, hi),
        bounds=(lo, hi),
        loss="soft_l1",
        f_scale=0.33,
        max_nfev=60,
    )
    if (
        not fit.success
        or np.percentile(fit.fun, 85) > 0.62
        or np.mean(fit.fun**2) ** 0.5 > 0.53
    ):
        return None
    v = polygon(fit.x) @ np.stack([axis, normal]) + origin + offset
    if fit.x[7] < 1.45 * max(fit.x[5:7]) or fit.x[7] > 1.20 * span:
        return None
    rounded = filleted_polygon(v, 0.13 * min(fit.x[5:7]))
    return choose_corner_model(v, rounded, alpha, offset)


def fit_bent_bar(points, offset):
    """Anchor an observed T crossbar and straight distal shaft; fit the two curved flanks."""
    if np.linalg.norm(np.ptp(points, axis=0)) < 32:
        return None
    poly = cv2.approxPolyDP(points.astype("f"), 0.85, True)[:, 0, :]
    if not 10 <= len(poly) <= 40:
        return None
    for i in range(len(poly)):
        window = np.roll(poly, -i, axis=0)[:8].astype(float)
        edges = np.diff(window, axis=0)
        lengths = np.linalg.norm(edges, axis=1)
        if lengths.min() < 0.70:
            continue
        along = edges / lengths[:, None]
        face = lengths[3]
        # The five crossbar edges form a flat cap and two opposed shoulders.
        if (
            face < 5
            or max(lengths[2], lengths[4]) > 0.35 * face
            or min(lengths[1], lengths[5]) < 0.19 * face
            or abs(lengths[1] - lengths[5]) > 0.22 * face
            or not 0.13 * face < face - lengths[1] - lengths[5] < 0.50 * face
            or min(lengths[0], lengths[6]) < max(6, 0.55 * face)
        ):
            continue
        if (
            along[0] @ along[6] > -0.975
            or min(along[1] @ -along[3], along[5] @ -along[3]) < 0.93
            or along[2] @ along[4] > -0.81
            or abs(along[3] @ along[0]) > 0.28
            or max(abs(along[2] @ along[3]), abs(along[4] @ along[3])) > 0.43
        ):
            continue
        # Fit the remaining flank from its original samples. Preserve the real
        # tail as a breakpoint at its furthest distance along the bent shaft.
        sides = measured_sides(points, window, along, lengths)
        for j in range(1, 7):
            base, left = sides[j - 1]
            other, right = sides[j]
            matrix = np.column_stack((left, -right))
            if abs(np.linalg.det(matrix)) < 0.16:
                continue
            corner = base + left * np.linalg.solve(matrix, other - base)[0]
            if np.linalg.norm(corner - window[j]) < 1.5:
                window[j] = corner
        pts = points + offset
        a, b = [
            int(np.argmin(np.sum((points - x) ** 2, axis=1)))
            for x in (window[7], window[0])
        ]
        outer = pts[a : b + 1] if a < b else np.vstack((pts[a:], pts[: b + 1]))
        if len(outer) < 14:
            continue
        pivot = np.linalg.norm(
            outer - (offset + window[[1, 6]].mean(0)), axis=1
        ).argmax()
        if pivot < 4 or pivot > len(outer) - 5:
            continue
        tip = outer[pivot] - offset
        if abs((tip - window[0]) @ along[3]) < 0.55 * face:
            continue
        commands = [("L", tuple(row + offset)) for row in window[1:]]
        for span in (outer[: pivot + 1], outer[pivot:]):
            fitted = fit_chain(span, False, 120, measured=True)
            commands.extend(fitted.commands)
        return Curve(tuple(window[0] + offset), commands)
    return None


def detect_local_arrows(rgb):
    found = []
    for x, y, w, h in arrow_candidates(rgb):
        if any(
            c.box[0] < x + w / 2 < c.box[2] and c.box[1] < y + h / 2 < c.box[3]
            for c in found
        ):
            continue
        model = None
        has_bent_bar = False
        for chromatic in (False, True):
            result = local_coverage(rgb, (x, y, w, h), chromatic=chromatic)
            if result is None:
                continue
            offset, alpha, points, patch, axis = result
            if np.count_nonzero(alpha > 0.84) < 4:
                continue
            core_color = np.median(patch[alpha > 0.8], axis=0)
            border = np.vstack((patch[0], patch[-1], patch[:, 0], patch[:, -1]))
            background_color = np.median(border, axis=0)
            if (
                np.percentile(np.linalg.norm(border - background_color, axis=1), 55)
                > max(8.0, 0.16 * np.linalg.norm(core_color - background_color))
                and not chromatic
            ):
                continue
            noise_ratio = np.percentile(
                np.linalg.norm(border - background_color, axis=1), 55
            ) / max(1, np.linalg.norm(core_color - background_color))
            model = fit_connector(alpha, points, np.array(offset), local=True)
            if model is None:
                model = fit_profile_arrow(alpha, points, np.array(offset), axis)
            if model is None:
                model = fit_outline_arrow(alpha, points, np.array(offset), axis)
            if model is None:
                model = fit_straight_sides(points, alpha, np.array(offset))
            if model is None:
                model = fit_curved_arrow(alpha, points, np.array(offset), axis)
            if model is None:
                model = fit_bent_bar(points, np.asarray(offset))
                has_bent_bar = model is not None
            if model is not None:
                # Validate even the chromatic fallback on shape errors and local
                # background variation to reject texture posing as an arrow.
                if chromatic and noise_ratio > 0.22:
                    model = None
                else:
                    break
        if model is None:
            continue
        # Crop the working patch to the accepted glyph, even when a second
        # pass needed a wider search window on a fading tail.
        iy, ix = np.where(alpha > 0.06)
        x0 = max(0, ix.min() - 3)
        x1 = min(alpha.shape[1], ix.max() + 4)
        y0 = max(0, iy.min() - 3)
        y1 = min(alpha.shape[0], iy.max() + 4)
        rect = (offset[0] + x0, offset[1] + y0, offset[0] + x1, offset[1] + y1)
        found.append(
            ArrowRegion(
                rect,
                model,
                patch[y0:y1, x0:x1],
                axis,
                alpha[y0:y1, x0:x1],
                has_bent_bar,
            )
        )
    found = [extend_fading_shaft(rgb, region) for region in found]
    align_repeated_arrow_styles(found)
    return found


def arrow_vertices(curve):
    """Intersect adjacent straight tangents of a seven-sided arrow."""
    if any(k not in ("L", "A") for k, _ in curve.commands):
        return None
    # Pure-line and filleted arrows both contain the seven straight tangents.
    lines = []
    last = np.array(curve.start)
    for kind, params in curve.commands:
        end = np.array(params[-2:])
        if kind == "L":
            lines.append((last, end - last))
        last = end
    if len(lines) != 7:
        return None
    vertices = []
    for j in range(7):
        a, b = lines[j - 1]
        c, d = lines[j]
        matrix = np.column_stack((b, -d))
        if abs(np.linalg.det(matrix)) < 1e-6:
            return None
        vertices.append(a + b * np.linalg.solve(matrix, c - a)[0])
    return np.array(vertices)


def extend_fading_shaft(rgb, region):
    """Locate a weak tail against its two local paper samples, independently of the darkest tip."""
    vertices = arrow_vertices(region.curve)
    if vertices is None:
        return region
    segments = np.roll(vertices, -1, axis=0) - vertices
    lengths = np.linalg.norm(segments, axis=1)
    i, j = np.argsort(lengths)[-2:]
    if min(lengths[i], lengths[j]) < 35:
        return region
    axis = segments[i] / lengths[i]
    normal = np.array([-axis[1], axis[0]])
    if axis @ (segments[j] / lengths[j]) > -0.985:
        return region
    along = vertices @ axis
    across = vertices @ normal
    if np.sum(along < along.min() + 2) != 2:
        axis = -axis
        along = -along
    tail = np.flatnonzero(along < along.min() + 2)
    if len(tail) != 2:
        return region
    half = np.ptp(across[tail]) * 0.5
    if half < 2.5:
        return region
    origin = vertices[tail].mean(0)
    length = np.ptp(along)
    t = np.arange(-min(64, 0.6 * length), 0.80 * length, 0.5)
    # Align with the shaft centre rather than either individual side of a taper.
    transverse = np.array([-0.70, -0.35, 0, 0.35, 0.70, -1.45, -1.8, 1.45, 1.8]) * half
    xy = origin + t[:, None, None] * axis + transverse[None, :, None] * normal
    if (xy.min((0, 1)) < 0).any() or (
        xy.max((0, 1)) > np.array(rgb.shape[1::-1]) - 1
    ).any():
        return region
    sample = cv2.remap(
        rgb,
        (xy[:, :, 0] - 0.5).astype("f"),
        (xy[:, :, 1] - 0.5).astype("f"),
        cv2.INTER_LINEAR,
    ).astype(float)
    front = np.median(sample[:, :5], axis=1)
    paper = np.median(sample[:, 5:], axis=1)
    diff = paper - front
    strong = (t > 0.46 * length) & (t < 0.70 * length)
    direction = np.median(diff[strong], axis=0)
    amp = np.linalg.norm(direction)
    if amp < 40:
        return region
    d = ndi.gaussian_filter1d(diff @ (direction / amp), 2.0)
    ramp = (t >= 0) & (t < 0.65 * length)
    if np.ptp(d[ramp]) < 28 or np.corrcoef(t[ramp], d[ramp])[0, 1] < 0.90:
        return region
    # Faint ends disappear into the background. Stop at the first sustained
    # evidence above the local chromatic noise; never extrapolate an invisible tail.
    noise = np.median(np.linalg.norm(sample[:, 5] - sample[:, 6], axis=1))
    detected = d > max(8.0, noise * 3.0, amp * 0.055)
    runs = ndi.find_objects(ndi.label(detected)[0])
    run = next(
        (sl[0] for sl in runs if t[sl[0].start] < 0.2 * length < t[sl[0].stop - 1]),
        None,
    )
    if run is None:
        return region
    start = t[run.start]
    if start > 1.0 or start < -0.5 * length or t[run.stop - 1] < 0.60 * length:
        return region
    # The two long arrow sides describe the weak tail to subpixel precision.
    vertices[tail] += start * axis
    model = plain_polygon(vertices)
    bounds = vertices.min(0), vertices.max(0)
    x, y = np.floor(bounds[0] - 4).astype(int).clip(0, None)
    X, Y = np.minimum(np.ceil(bounds[1] + 4).astype(int), rgb.shape[1::-1])
    py, px = np.indices((Y - y, X - x), dtype="f")
    uv = np.stack([px + x + 0.5 - origin[0], py + y + 0.5 - origin[1]], axis=-1) @ axis
    background = np.stack([np.interp(uv, t, ch) for ch in paper.T], axis=2)
    local = rgb[y:Y, x:X].astype(float)
    # Use the local shaft contrast near the weak end; retain the old head coverage.
    strength = np.maximum(8.0, np.interp(uv, t, d))
    alpha = np.clip(((background - local) @ (direction / amp)) / strength, 0, 1)
    support = np.zeros(alpha.shape, "uint8")
    cv2.fillPoly(
        support, [np.rint((vertices - [x, y] - 0.5) * 16).astype("int32")], 1, shift=4
    )
    alpha *= ndi.binary_dilation(support, iterations=2)
    a, b, A, B = region.box
    sy, ey = max(y, b), min(Y, B)
    sx, ex = max(x, a), min(X, A)
    if ey > sy and ex > sx:
        sl = np.s_[sy - y : ey - y, sx - x : ex - x]
        alpha[sl] = np.where(
            uv[sl] > 0.38 * length,
            region.alpha[sy - b : ey - b, sx - a : ex - a],
            alpha[sl],
        )
    return ArrowRegion((x, y, X, Y), model, local, axis, alpha)


def align_repeated_arrow_styles(found):
    """Pool corner evidence for three or more nearly congruent single-colour glyphs."""
    groups = []
    for region in found:
        vertices = arrow_vertices(region.curve)
        if vertices is None:
            continue
        color = np.median(region.values[region.alpha > 0.84], axis=0)
        lens = np.linalg.norm(np.roll(vertices, -1, axis=0) - vertices, axis=1)
        profile = np.sort(lens)
        # Butt ends have a short face, whereas ambiguous tiny specks do not
        # supply reliable corner evidence for another glyph.
        for common, signature, items in groups:
            if (
                np.linalg.norm(color - common) < 35
                and np.max(abs(profile - signature) / np.maximum(1, signature)) < 0.16
            ):
                items.append((region, vertices))
                break
        else:
            groups.append((color, profile, [(region, vertices)]))
    for _, _, items in groups:
        if len(items) < 3:
            continue
        types = [sum(k == "A" for k, p in r.curve.commands) for r, _ in items]
        for count in (7, 0):
            support = types.count(count)
            if count == 7 and 7 in types:
                support += types.count(2)
            if support < max(1.85, len(items) * 0.60):
                continue
            radii = [
                p[0]
                for r, _ in items
                if sum(k == "A" for k, p in r.curve.commands) == 7
                for k, p in r.curve.commands
                if k == "A"
            ]
            for (r, poly), typ in zip(items, types):
                if typ != count:
                    proposal = (
                        filleted_polygon(poly, np.median(radii))
                        if count
                        else plain_polygon(poly)
                    )
                    offset = np.asarray(r.box[:2])
                    before = corner_errors(r.curve, poly, r.alpha, offset)
                    after = corner_errors(proposal, poly, r.alpha, offset)
                    if (
                        before is not None
                        and after is not None
                        and (after - before).mean() < 0.0015
                        and (after - before).max() < 0.005
                    ):
                        r.curve = proposal
            break


def longitudinal_paints(region, palette, allow_new):
    """Partition source ink along the shaft only when different colours are well supported."""
    x, y, _, _ = region.box
    py, px = np.nonzero(region.alpha > 0.84)
    t = np.column_stack((px + x + 0.5, py + y + 0.5)) @ region.axis
    vals = region.values[py, px].astype(float)
    lo, hi = t.min(), t.max()
    bins = np.clip(((t - lo) / max(1, hi - lo) * 23).astype(int), 0, 23)
    index = np.unique(bins)
    centers = np.array([np.median(t[bins == b]) for b in index])
    colors = np.array([np.median(vals[bins == b], axis=0) for b in index])
    spans = [(0, len(index))]
    # Monotone longitudinal colour change distinguishes a fade from isolated dark pixels.
    if len(index) >= 8:
        delta = np.median(colors[-3:], axis=0) - np.median(colors[:3], axis=0)
        if (
            np.linalg.norm(delta) > 45
            and abs(np.corrcoef(colors @ delta, centers)[0, 1]) > 0.86
        ):

            def loss(a, b):
                return np.sum((colors[a:b] - colors[a:b].mean(0)) ** 2)

            wide_fade = (
                np.count_nonzero(region.alpha > 0.72) / max(1, hi - lo) > 10
                and np.linalg.norm(delta) > 100
            )
            for _ in range(5 if wide_fade else (2 if hi - lo < 60 else 3)):
                options = [
                    (loss(a, b) - loss(a, i) - loss(i, b), j, i)
                    for j, (a, b) in enumerate(spans)
                    for i in range(
                        a + (2 if wide_fade else 3), b - (1 if wide_fade else 2)
                    )
                    if np.linalg.norm(colors[a:i].mean(0) - colors[i:b].mean(0)) > 30
                ]
                if not options:
                    break
                gain, j, i = max(options)
                if gain < len(index) * (5 if wide_fade else 8) ** 2:
                    break
                a, b = spans[j]
                spans[j : j + 1] = [(a, i), (i, b)]
    cuts = np.array([0.5 * (centers[b - 1] + centers[b]) for a, b in spans[:-1]])
    materials = []
    for j in range(len(spans)):
        local = vals[np.searchsorted(cuts, t) == j]
        paint = np.median(local, axis=0).round().astype("uint8")
        dist = np.linalg.norm(palette.astype(float) - paint, axis=1)
        materials.append(
            paint if allow_new and dist.min() > 27 else palette[dist.argmin()]
        )
    # Adjacent longitudinal bands can quantize to the same palette colour.
    keep = np.r_[
        True, np.any(np.diff(np.asarray(materials).astype(int), axis=0) != 0, axis=1)
    ]
    return cuts[keep[1:]], np.asarray(materials)[keep]


def silhouette_agreement(mask, coverage):
    down = cv2.resize(
        mask.astype("f"), coverage.shape[::-1], interpolation=cv2.INTER_AREA
    )
    down = cv2.GaussianBlur(down, (3, 3), 0.42)
    return np.minimum(down, coverage).sum() / max(1.0, np.maximum(down, coverage).sum())


def retained_arrow_outline(mask, offset, scale):
    """Trace the existing well-supported silhouette with fixed, measured turn points."""
    # The mask already holds the union of the prior colour bands. Pad to
    # distinguish a real closed loop from a crop-edge truncation.
    rings = find_contours(np.pad(mask.astype("f"), 1), 0.5)
    if not rings:
        return None
    points = (max(rings, key=len)[:-1, ::-1] - 0.5) / scale
    if (
        len(points) < 12
        or (points.min(0) < 0.5).any()
        or (points.max(0) > np.asarray(mask.shape[::-1]) / scale - 0.5).any()
    ):
        return None
    points += offset
    # Locate corners on a coarser polygon, then refit each intervening span to
    # the full samples. Endpoints are shared by the two adjacent spans.
    coarse = cv2.approxPolyDP(points.astype("f"), 0.70, True)[:, 0, :]
    if len(coarse) < 4:
        return None
    edges = np.roll(coarse, -1, axis=0) - coarse
    lens = np.linalg.norm(edges, axis=1)
    if lens.min() < 0.01:
        return None
    dirs = edges / lens[:, None]
    turns = (dirs * np.roll(dirs, 1, axis=0)).sum(1)
    corners = coarse[(turns < 0.68) & (np.maximum(lens, np.roll(lens, 1)) > 2.0)]
    if len(corners) < 3:
        return None
    cuts = np.sort(cKDTree(points).query(corners)[1])
    commands = []
    for i, j in zip(cuts, np.roll(cuts, -1)):
        span = points[i : j + 1] if i < j else np.vstack((points[i:], points[: j + 1]))
        commands.extend(fit_chain(span, False, 110, measured=True).commands)
    return Curve(tuple(points[cuts[0]]), commands)


def glyph_footprint(curve, x, y, w, h, scale):
    root = ET.Element(
        "svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"{x} {y} {w} {h}"
    )
    ET.SubElement(root, "path", d=curve.data() + " Z")
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(root, encoding="unicode"),
        width=w * scale,
        height=h * scale,
    )
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"))[:, :, 3] >= 128


def restore_arrows(rgb, labels, palette, scale, protected, allow_new):
    """Repair only accepted local glyphs. A private label identifies each coloured band.

    A single protected outline owns all of an arrow's bands. Internal interfaces
    keep their measured colour change and meet the common outer silhouette.
    """
    if len(palette) < 2:
        return labels, palette
    found = detect_local_arrows(rgb)
    if not found:
        return labels, palette
    existing = []
    for _, curve in protected:
        p = np.array([curve.start, *[v[-2:] for _, v in curve.commands]])
        existing.append((p.min(0), p.max(0)))
    labels = labels.astype("int32")
    original_palette = palette
    for region in found:
        ring = InkRing(region.curve)
        lo = ring.samples.min(0)
        hi = ring.samples.max(0)
        if any(
            np.max(abs(a - lo)) < 2 and np.max(abs(b - hi)) < 2 for a, b in existing
        ):
            continue
        x, y, X, Y = region.box
        w, h = X - x, Y - y
        high = glyph_footprint(region.curve, x, y, w, h, scale)
        patch = labels[y * scale : Y * scale, x * scale : X * scale]
        if high.shape != patch.shape or not high.any():
            continue
        # The existing partition can already follow a curved/fading arrow well.
        # Compare its local silhouette against the PNG before replacing it.
        _, components = np.unique(patch, return_inverse=True)
        components = label(
            components.reshape(patch.shape), background=-1, connectivity=1
        )
        sampled = cv2.resize(
            region.alpha.astype("f"),
            (w * scale, h * scale),
            interpolation=cv2.INTER_LINEAR,
        )
        mass = np.bincount(components.ravel(), weights=sampled.ravel())
        area = np.bincount(components.ravel())
        before = (mass / np.maximum(1, area) > 0.49)[components]
        prior = silhouette_agreement(before, region.alpha)
        proposed = silhouette_agreement(high, region.alpha)
        is_curved = any(cmd == "Q" for cmd, _ in region.curve.commands)
        # The measured parallel edges of a T provide independent geometric
        # support, even when AA leaves a small coverage ambiguity at the ends.
        bar = region.has_bent_bar or (
            not is_curved and sum(k == "L" for k, _ in region.curve.commands) == 8
        )
        if (is_curved and not bar and proposed < prior + 0.014) or proposed < prior - (
            0.012 if bar else 0.006
        ):
            # The global partition can follow a tapered tail or a skew junction
            # better than a whole-symbol model. Refit its boundary in place.
            retained = retained_arrow_outline(before, (x, y), scale)
            if retained is None:
                continue
            footprint = glyph_footprint(retained, x, y, w, h, scale)
            if silhouette_agreement(footprint, region.alpha) < prior - 0.006:
                continue
            high, region.curve = footprint, retained
        # Remove old ink and mixed edge colours only in a narrow collar. Extend
        # the neighbouring background, then insert the vector's footprint.
        distance = ndi.distance_transform_edt(~high) / scale
        repair = (distance <= 1) | ((sampled > 0.08) & (distance <= 2))
        # Protect a pre-existing outline colour concentrated in the first
        # pixel outside the model. Background and AA specks do not form a rim.
        inner = (distance > 0) & (distance <= 1.5)
        outer = (distance > 2.5) & (distance <= 4.5)
        if inner.any() and outer.any():
            near_paints = (
                np.bincount(patch[inner], minlength=len(palette)) / inner.sum()
            )
            far_paints = np.bincount(patch[outer], minlength=len(palette)) / outer.sum()
            rim = (near_paints > 0.24) & (near_paints > far_paints + 0.18)
            repair &= high | before | ~rim[patch]
        if repair.all():
            continue
        near = ndi.distance_transform_edt(
            repair, return_distances=False, return_indices=True
        )
        patch[repair] = patch[tuple(near)][repair]
        cuts, colors = longitudinal_paints(region, original_palette, allow_new)
        iy, ix = np.nonzero(high)
        t = (x + (ix + 0.5) / scale) * region.axis[0] + (
            y + (iy + 0.5) / scale
        ) * region.axis[1]
        start = len(palette)
        patch[iy, ix] = start + np.searchsorted(cuts, t)
        palette = np.vstack((palette, colors))
        protected.append((frozenset(range(start, len(palette))), region.curve))
    return labels, palette


def refine_native_interfaces(labels, palette, scale, native, protected):
    """Place existing interfaces using the PNG samples before downsampling.

    Only a narrow original boundary collar is mutable. The four sublattices
    and the connectivity test prevent two simultaneous edits from severing a
    narrow strand or joining distinct neighbouring components.
    """
    image = cv2.resize(
        native,
        labels.shape[1::-1],
        interpolation=(
            cv2.INTER_AREA if native.shape[1] >= labels.shape[1] else cv2.INTER_CUBIC
        ),
    )
    table = palette.astype("f")
    lab = labels.copy()
    padded = np.pad(lab, 1, mode="edge")
    locks = np.zeros(len(palette), bool)
    for owner, _ in protected or ():
        locks[list(owner) if isinstance(owner, (set, frozenset)) else int(owner)] = True
    u = lab.astype("f")
    collar = cv2.dilate(u, None) != cv2.erode(u, None)
    collar = cv2.dilate(
        collar.astype("uint8"), np.ones((2 * scale + 1, 2 * scale + 1), "uint8")
    ).astype(bool)
    yy, xx = np.nonzero(collar)
    yy += 1
    xx += 1
    cardinal = [(-1, 0), (0, 1), (1, 0), (0, -1)]
    diagonal = [(-1, 1), (1, 1), (1, -1), (-1, -1)]
    for _ in range(max(2, scale)):
        changed = 0
        for yp, xp in ((0, 0), (1, 1), (0, 1), (1, 0)):
            sub = ((yy & 1) == yp) & ((xx & 1) == xp)
            y, x = yy[sub], xx[sub]
            here = padded[y, x]
            adj = np.array([padded[y + dy, x + dx] for dy, dx in cardinal])
            take = np.any(adj != here, axis=0) & (~locks[here])
            if not take.any():
                continue
            y, x, here, adj = y[take], x[take], here[take], adj[:, take]
            corners = np.array([padded[y + dy, x + dx] for dy, dx in diagonal])

            def simple(k):
                same = adj == k
                n = same.sum(0)
                links = (same & np.roll(same, -1, axis=0) & (corners == k)).sum(0)
                return (n > 0) & (n - links <= 1)

            ok = simple(here)
            pix = image[y - 1, x - 1].astype("f")

            def cost(k):
                return np.sum((table[k] - pix) ** 2, axis=1) + 115 * (adj != k).sum(0)

            best = cost(here) - 36.0
            pick = here.copy()
            for k in adj:
                val = cost(k)
                improve = ok & (k != here) & (~locks[k]) & (val < best) & simple(k)
                pick[improve] = k[improve]
                best[improve] = val[improve]
            changed += np.count_nonzero(pick != here)
            padded[y, x] = pick
        if not changed:
            break
    return padded[1:-1, 1:-1].copy()


def compact_refined_partition(labels, palette, scale, source, protected):
    """Spend the extra native samples on significant boundaries; remove weak tiles.

    Estimate how much luminance structure is lost by native pixel integration.
    Test nested simplifications against the starting subpixel partition. Their
    permitted loss is small when the source has little fine detail.
    """
    owners = set()
    for paint, _ in protected:
        owners.update([int(paint)] if isinstance(paint, (int, np.integer)) else paint)
    gray = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY).astype("f")
    mean = cv2.blur(gray, (7, 7))
    var = np.maximum(0.0, cv2.blur(gray * gray, (7, 7)) - mean * mean)

    def quality(image):
        y = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY).astype("f")
        m = cv2.blur(y, (7, 7))
        vy = np.maximum(0.0, cv2.blur(y * y, (7, 7)) - m * m)
        cov = cv2.blur(y * gray, (7, 7)) - mean * m
        sim = ((2 * m * mean + 6.5025) * (2 * cov + 58.5225)) / (
            (mean**2 + m**2 + 6.5025) * (var + vy + 58.5225)
        )
        return float(sim.mean()), float(abs(image.astype("f") - source).mean())

    def predict(g):
        im = cv2.resize(palette[g], source.shape[1::-1], interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(im, (3, 3), 0.4)

    count = int(label(labels, background=-1, connectivity=1).max())
    baseline, error = quality(predict(labels))
    blur_score, blur_error = quality(cv2.GaussianBlur(source, (0, 0), 0.9))
    allowance = min(0.008, 0.0006 + 0.14 * (1 - blur_score))
    extra = min(0.7, 0.12 + 0.11 * blur_error)
    best = labels
    for ratio in (0.86, 0.72, 0.60, 0.50):
        candidate = prune_faces(
            best, palette, scale, max(2, round(ratio * count)), locked=owners
        )
        score, mae = quality(predict(candidate))
        if score < baseline - allowance or mae > error + extra:
            break
        best = candidate
    return best


def structure_guide(rgb):
    """Estimate the scale of visible texture and preserve oriented edges."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("f")
    dx = cv2.Sobel(gray, -1, 1, 0, ksize=3, scale=0.125)
    dy = cv2.Sobel(gray, -1, 0, 1, ksize=3, scale=0.125)
    a, b, c = (cv2.GaussianBlur(z, (0, 0), 1.6) for z in (dx * dx, dy * dy, dx * dy))
    minor = np.sqrt(np.maximum(0.0, 0.5 * (a + b - np.hypot(a - b, 2 * c))))
    fine = np.clip((minor - 2.0) / 8.0, 0.0, 1.0)
    density = float(fine.mean())
    amount = np.clip(0.08 + 1.35 * density, 0.0, 0.82) * cv2.GaussianBlur(
        fine, (0, 0), 1.1
    )
    smooth = cv2.bilateralFilter(rgb, 9, 28.0 + 65.0 * density, 2.3)
    guide = (
        np.rint(rgb + amount[:, :, None] * (smooth.astype("f") - rgb))
        .clip(0, 255)
        .astype("uint8")
    )
    return guide, density


def sampled_detail(rgb):
    """Fraction of local signal contrast lost inside one native-pixel blur."""
    y = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("f")
    low = cv2.GaussianBlur(y, (0, 0), 2.2)
    variance = np.maximum(0, cv2.GaussianBlur(y * y, (0, 0), 2.2) - low * low)
    detail = abs(y - cv2.GaussianBlur(y, (0, 0), 0.85)) / (4.0 + np.sqrt(variance))
    active = variance > 16.0
    fraction = float(detail[active].mean()) if active.any() else 0.20
    return cv2.GaussianBlur(np.minimum(detail, 1.0), (0, 0), 1.15), fraction


def measured_budgets(guide, density, requested, faces):
    """Price colour error and discarded regions in the input's own units."""
    if requested is None:
        pal, history = split_palette(guide, "compact", distortion=3.3 + 3.5 * density)
        count = int(np.clip(round(len(pal) * BUDGET_COLORS), 2, 400))
    else:
        count = requested
        history = []
    if faces is None:
        pilot = watershed_basins(guide, 1)
        n = int(pilot.max())
        if n >= 2:
            lab = cv2.cvtColor(guide.astype("f") / 255, cv2.COLOR_RGB2Lab)
            _, n, _ = merge_rd(pilot, lab, n, obj_cost=650.0 + 1200.0 * density)
        budget = int(np.clip(round(n * BUDGET_FACES), 4, 200000))
    else:
        budget = faces
    return count, budget, history


@dataclass
class Dash:
    center: np.ndarray
    axis: np.ndarray
    length: float
    width: float
    ink: np.ndarray
    rect: tuple
    observed: np.ndarray
    radius: float = 0.0
    fit_error: float = 1.0


def fit_bar_coverage(mark, patch, support):
    """Fit a rounded box through a pixel aperture on a locally planar background."""
    h, w = support.shape
    yy, xx = np.indices((h, w), dtype=float)
    plane = np.stack(
        (np.ones_like(xx), (xx - 0.5 * w) / w, (yy - 0.5 * h) / h), axis=-1
    )
    paper = ~support
    if paper.sum() < 8:
        return
    bg = plane @ np.linalg.lstsq(plane[paper], patch[paper], rcond=None)[0]
    direction = mark.ink - bg
    strength = np.maximum(1.0, (direction * direction).sum(2))
    alpha = np.clip(((patch - bg) * direction).sum(2) / strength, 0, 1)
    use = cv2.dilate((alpha > 0.13).astype("uint8"), None).astype(bool) & support
    if use.sum() < 5:
        return
    observed = alpha[use]
    x0, y0, *_ = mark.rect
    x = (xx[use] + x0 + 0.5 - mark.center[0])[:, None]
    y = (yy[use] + y0 + 0.5 - mark.center[1])[:, None]
    offsets = (np.arange(3) + 0.5) / 3.0 - 0.5
    oy, ox = np.meshgrid(offsets, offsets, indexing="ij")
    x = x + ox.ravel()
    y = y + oy.ravel()
    angle = np.arctan2(mark.axis[1], mark.axis[0])
    half_l, half_w = 0.5 * mark.length, 0.5 * mark.width

    def residual(p):
        dx, dy, dl, dw, theta, fraction = p
        c, s = np.cos(angle + theta), np.sin(angle + theta)
        u = np.abs((x - dx) * c + (y - dy) * s)
        v = np.abs((y - dy) * c - (x - dx) * s)
        radius = fraction * (half_w + dw)
        u = u - half_l - dl + radius
        v = v - half_w - dw + radius
        distance = (
            np.hypot(np.maximum(u, 0), np.maximum(v, 0))
            + np.minimum(np.maximum(u, v), 0)
            - radius
        )
        coverage = np.clip(0.5 - distance * (3.0 / (abs(c) + abs(s))), 0, 1).mean(1)
        return np.r_[
            coverage - observed,
            0.05 * dx,
            0.05 * dy,
            0.08 * dl,
            0.08 * dw,
            0.025 * (fraction - 0.45),
        ]

    init = [0.0, 0.0, 0.0, 0.0, 0.0, 0.5]
    lower = [
        -0.8,
        -0.8,
        -min(1.1, half_l * 0.35),
        -min(0.85, half_w * 0.45),
        -0.18,
        0.0,
    ]
    upper = [0.8, 0.8, 1.4, 1.05, 0.18, 1.0]
    fit = least_squares(
        residual, init, bounds=(lower, upper), max_nfev=21, ftol=2e-4, xtol=2e-4
    )
    dx, dy, dl, dw, theta, fraction = fit.x
    err = float(np.sqrt(np.mean(residual(fit.x)[:-5] ** 2)))
    if err > 0.14:
        return
    mark.center = mark.center + [dx, dy]
    mark.axis = np.array([np.cos(angle + theta), np.sin(angle + theta)])
    mark.length += 2 * dl
    mark.width += 2 * dw
    mark.radius = float(fraction * mark.width / 2)
    mark.fit_error = err


def repeated_dashes(rgb, *, standalone=False):
    """Extract repeated bars and optionally independent, coverage-supported boxes."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
    proposals = []
    for op in (cv2.MORPH_BLACKHAT, cv2.MORPH_TOPHAT):
        signal = cv2.morphologyEx(rgb, op, kernel).max(2)
        _, cc, stats, _ = cv2.connectedComponentsWithStats(
            (signal > 28).astype("uint8")
        )
        marks = []
        for i, (x, y, w, h, a) in enumerate(stats[1:], 1):
            if not 5 <= a <= 260 or not 4 <= max(w, h) <= 42 or min(w, h) > 16:
                continue
            if x < 4 or y < 4 or x + w + 4 > rgb.shape[1] or y + h + 4 > rgb.shape[0]:
                continue
            sl = np.s_[y - 3 : y + h + 3, x - 3 : x + w + 3]
            core = cc[sl] == i
            near = cv2.dilate(core.astype("uint8"), np.ones((5, 5), "uint8")).astype(
                bool
            )
            paper_pixels = rgb[sl][~near]
            if not len(paper_pixels):
                continue
            paper = np.median(paper_pixels, 0)
            if np.percentile(np.linalg.norm(paper_pixels - paper, axis=1), 85) > 18:
                continue
            diff = rgb[sl].astype("f") - paper
            dist = np.linalg.norm(diff[core], axis=1)
            color = np.median(diff[core][dist >= np.percentile(dist, 80)], 0)
            power = color @ color
            if power < 42**2:
                continue
            alpha = np.clip((diff @ color) / power, 0, 1)
            if np.percentile(
                np.linalg.norm(diff[core] - alpha[core, None] * color, axis=1), 85
            ) > max(12, 0.15 * np.sqrt(power)):
                continue
            alpha = np.where(near & (alpha > 0.035), alpha, 0)
            yy, xx = np.indices(core.shape)
            pos = np.stack([xx + x - 2.5, yy + y - 2.5], axis=2)
            mass = alpha.sum()
            if mass < 3:
                continue
            center = np.einsum("hw,hwi->i", alpha, pos) / mass
            rel = pos - center
            values, axes = np.linalg.eigh(
                np.einsum("hw,hwi,hwj->ij", alpha, rel, rel) / mass
            )
            axis = axes[:, -1]
            length = np.sqrt(12 * max(0.05, values[1] - 0.24))
            width = mass / length
            if not (
                3.6 < length < 40
                and 0.85 < width < 7.5
                and 1.75 < length / width < 13.0
            ):
                continue
            normal = np.array([-axis[1], axis[0]])
            along = rel @ axis
            across = rel @ normal
            pred = (
                ndtr((length / 2 - along) / 0.48) - ndtr((-length / 2 - along) / 0.48)
            ) * (ndtr((width / 2 - across) / 0.48) - ndtr((-width / 2 - across) / 0.48))
            overlap = np.minimum(pred, alpha).sum() / np.maximum(pred, alpha).sum()
            if overlap < 0.70:
                continue
            mark = Dash(
                center,
                axis,
                length,
                width,
                np.clip(color + paper, 0, 255),
                (x - 3, y - 3, x + w + 3, y + h + 3),
                alpha > 0.06,
            )
            fit_bar_coverage(mark, rgb[sl].astype(float), near)
            if overlap < 0.79 and mark.fit_error >= 0.066:
                continue
            marks.append(mark)
        if len(marks) < 3:
            if standalone:
                proposals.extend([m] for m in marks if m.fit_error < 0.066)
            continue
        tree = cKDTree([m.center for m in marks])
        adjacency = [[] for _ in marks]
        for i, m in enumerate(marks):
            for j in tree.query_ball_point(m.center, 3.8 * m.length):
                if j <= i:
                    continue
                t = marks[j]
                d = t.center - m.center
                along = abs(d @ m.axis)
                side = np.sqrt(max(0.0, d @ d - along * along))
                if not 0.95 * m.length < along < 3.8 * m.length or side > max(
                    1.0, 0.18 * along
                ):
                    continue
                if (
                    abs(t.axis @ m.axis) < 0.94
                    or abs(t.length - m.length) > 0.24 * m.length
                    or abs(t.width - m.width) > max(0.48, 0.25 * m.width)
                    or np.linalg.norm(t.ink - m.ink) > 32
                ):
                    continue
                adjacency[i].append(j)
                adjacency[j].append(i)
        seen = set()
        for i in range(len(marks)):
            if i in seen or not adjacency[i]:
                continue
            group = []
            stack = [i]
            seen.add(i)
            while stack:
                k = stack.pop()
                group.append(marks[k])
                for j in adjacency[k]:
                    if j not in seen:
                        seen.add(j)
                        stack.append(j)
            if len(group) >= 3:
                # Keep the spatial order. A real dashed rule has comparable
                # spacing and at least three centres on a common line.
                direction = group[0].axis
                coords = np.sort([m.center @ direction for m in group])
                spacing = np.diff(coords)
                if np.quantile(spacing, 0.85) > 1.6 * np.quantile(spacing, 0.15):
                    continue
                # A gently turning dash at a rounded corner has a different
                # tangent. Admit a single close continuation at each end.
                ends = [
                    m
                    for m in group
                    if len(tree.query_ball_point(m.center, 2.7 * m.length)) <= 4
                ]
                for m in ends:
                    for j in tree.query_ball_point(m.center, 2.7 * m.length):
                        if j in seen:
                            continue
                        q = marks[j]
                        vec = q.center - m.center
                        d = np.linalg.norm(vec)
                        if (
                            0.95 * m.length < d < 2.7 * m.length
                            and abs(vec @ m.axis) > 0.78 * d
                            and abs(vec @ q.axis) > 0.73 * d
                            and abs(q.length - m.length) < 0.28 * m.length
                            and abs(q.width - m.width) < max(0.45, 0.27 * m.width)
                            and np.linalg.norm(q.ink - m.ink) < 24
                        ):
                            seen.add(j)
                            group.append(q)
                proposals.append(group)
        if standalone:
            grouped = {id(m) for group in proposals for m in group}
            proposals.extend(
                [m] for m in marks if id(m) not in grouped and m.fit_error < 0.066
            )
    return proposals


def prepare_dash_layer(rgb, groups):
    mask = np.zeros(rgb.shape[:2], "uint8")
    for group in groups:
        for m in group:
            x, y, X, Y = m.rect
            mask[y:Y, x:X] |= cv2.dilate(
                m.observed.astype("uint8"), np.ones((3, 3), "uint8")
            )
    return cv2.inpaint(rgb, mask, 3, cv2.INPAINT_NS) if groups else rgb


def restore_dash_layer(labels, palette, scale, groups, protected):
    if not groups:
        return labels, palette
    labels = labels.astype("int32")
    inks = []
    for group in groups:
        color = np.median([m.ink for m in group], 0).round().astype("uint8")
        distances = (
            np.linalg.norm(np.asarray(inks) - color.astype(float), axis=1)
            if inks
            else []
        )
        if len(distances) and min(distances) < 16:
            idx = int(np.argmin(distances))
        else:
            idx = len(inks)
            inks.append(color)
        length, width = np.median([(m.length, m.width) for m in group], axis=0)
        for m in group:
            # Common size is pooled only within a chain of comparable bars.
            normal = np.array([-m.axis[1], m.axis[0]])
            local = 0.94 if m.fit_error < 0.075 else 0.55
            half_l = ((1 - local) * length + local * m.length) / 2
            half_w = ((1 - local) * width + local * m.width) / 2
            radius = min(m.radius, half_w - 0.001)
            x, y, X, Y = m.rect
            yy, xx = np.indices(((Y - y) * scale, (X - x) * scale))
            rel = np.stack(
                [
                    x + (xx + 0.5) / scale - m.center[0],
                    y + (yy + 0.5) / scale - m.center[1],
                ],
                axis=2,
            )
            du = abs(rel @ m.axis) - half_l + radius
            dv = abs(rel @ normal) - half_w + radius
            footprint = (
                np.hypot(np.maximum(du, 0), np.maximum(dv, 0))
                + np.minimum(np.maximum(du, dv), 0)
                <= radius
            )
            pi = len(palette) + idx
            labels[y * scale : Y * scale, x * scale : X * scale][footprint] = pi
            protected.append(
                (
                    pi,
                    rounded_box_curve(m.center, m.axis, 2 * half_l, 2 * half_w, radius),
                )
            )
    palette = np.vstack((palette, np.asarray(inks, dtype="uint8")))
    return labels.astype(label_dtype(len(palette))), palette


def reconstruction_terms(rgb, rendered):
    """Image-space colour residual and the derivative of mean local luminance SSIM.

    The derivative is scaled per source pixel. All means use the same 7x7
    box filter, including the filter adjoint in the interior.
    """
    src = rgb.astype("f")
    target = cv2.cvtColor(src, cv2.COLOR_RGB2GRAY)
    y = cv2.cvtColor(rendered, cv2.COLOR_RGB2GRAY)
    avg = lambda z: cv2.blur(z, (7, 7), borderType=cv2.BORDER_REFLECT)
    m = avg(target)
    n = avg(y)
    va = np.maximum(0.0, avg(target * target) - m * m)
    vb = np.maximum(0.0, avg(y * y) - n * n)
    cov = avg(target * y) - m * n
    dl = m * m + n * n + 6.5025
    ds = va + vb + 58.5225
    lum = (2 * m * n + 6.5025) / dl
    structure = (2 * cov + 58.5225) / ds
    dmean = 2 * (m - n * lum) / dl * structure
    dcov = 2 * lum / ds
    dvar = -lum * structure / ds
    grad = avg(dmean - dcov * m - 2 * dvar * n) + target * avg(dcov) + 2 * y * avg(dvar)
    err = src - rendered
    weight = 0.30 + 0.70 / np.sqrt(1.0 + np.mean(err * err, axis=2) / 12.0**2)
    return err, weight, grad, float((lum * structure).mean()), float(abs(err).mean())


def premultiply_rgba(rgba):
    out = rgba.astype("f")
    out[:, :, :3] *= out[:, :, 3:4] / 255.0
    return out


def flat_matte_partition(rgba, scale):
    """Infer a discrete palette in associated RGBA when solid interiors support it."""
    alpha = rgba[:, :, 3]
    visible = alpha > 8
    if not visible.any() or np.mean(alpha < 245) < 0.01 or min(alpha.shape) < 5:
        return None
    data = rgba.copy()
    data[alpha == 0] = 0
    flat = (cv2.erode(data, None) == cv2.dilate(data, None)).all(2)
    # A large empty margin must not let a photograph pass as a flat drawing.
    if np.mean(flat[visible]) < 0.50:
        return None
    keys = data.view("<u4").reshape(alpha.shape)
    modes, freq = np.unique(keys[flat & visible], return_counts=True)
    modes = modes[freq >= 2]
    if not 1 <= len(modes) <= 64:
        return None
    palette = modes.astype("<u4").view("uint8").reshape(-1, 4).copy()
    if np.any(alpha == 0):
        palette = np.vstack([[0, 0, 0, 0], palette]).astype("uint8")
    assoc = lambda c: np.r_[c[:3].astype(float) * float(c[3]) / 255.0, float(c[3])]
    interior_palette = palette.copy()
    centres = [assoc(c) for c in palette]
    extra = []
    # A thin stroke may have no 3x3 interior. Accept its recurring pure pigment
    # only if the current palette cannot explain it as antialias coverage.
    modes, freq = np.unique(keys[visible & ~flat], return_counts=True)
    for i in np.argsort(-freq, kind="stable")[:128]:
        if freq[i] < max(5, 0.00005 * visible.sum()):
            break
        c = np.array([modes[i]], dtype="<u4").view("uint8")
        # A lanczos rim can overshoot the interior opacity of exactly the
        # same straight RGB. Treat a nearby halo as filter ringing. An
        # isolated line with that RGB elsewhere is still a valid paint.
        close = (
            np.linalg.norm(interior_palette[:, :3].astype(float) - c[:3], axis=1) < 6
        ) & (abs(interior_palette[:, 3].astype(float) - c[3]) < max(3.0, 0.13 * c[3]))
        if close.any():
            near_keys = interior_palette[close].copy().view("<u4").ravel()
            halo = cv2.dilate(
                (flat & np.isin(keys, near_keys)).astype("uint8"),
                np.ones((11, 11), "uint8"),
            )
            if np.mean(halo[keys == modes[i]]) > 0.90:
                continue
        colour = assoc(c)
        base = np.asarray(centres)
        if np.min(np.linalg.norm(base - colour, axis=1)) < 5:
            continue
        mix = base[:, None] - base[None, :]
        rel = colour - base[None, :]
        t = np.clip(
            np.sum(rel * mix, axis=2) / np.maximum(1.0, np.sum(mix * mix, axis=2)), 0, 1
        )
        if np.min(np.linalg.norm(rel - t[:, :, None] * mix, axis=2)) < 7:
            continue
        extra.append(c.copy())
        centres.append(colour)
    if extra:
        palette = np.vstack([palette, *extra]).astype("uint8")
    centres = np.asarray(centres)
    low = premultiply_rgba(data)
    h, w = alpha.shape
    # A pigment can compete only near native pixels supporting it. An
    # intermediate alpha on an edge is usually a mixture, not another face.
    output = np.zeros((scale * h, scale * w), label_dtype(len(palette)))
    best = np.full(output.shape, np.inf, "f")
    high = cv2.resize(low, (scale * w, scale * h), interpolation=cv2.INTER_CUBIC)
    for k, c in enumerate(centres):
        diff = low - c.astype("f")
        supported = np.sum(diff**2, axis=2) < max(2.0, 0.014 * c[3]) ** 2
        if not supported.any():
            continue
        x, y, bw, bh = cv2.boundingRect(supported.astype("uint8"))
        x0, y0 = max(0, x - 5), max(0, y - 5)
        x1, y1 = min(w, x + bw + 5), min(h, y + bh + 5)
        distance = cv2.distanceTransform(
            (~supported[y0:y1, x0:x1]).astype("uint8"), cv2.DIST_L2, 5
        )
        distance = cv2.resize(
            distance, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR
        )
        sl = np.s_[y0 * scale : y1 * scale, x0 * scale : x1 * scale]
        score = (
            np.sum((high[sl] - c.astype("f")) ** 2, axis=2)
            + 120 * np.maximum(0.0, distance - 0.7) ** 2
        )
        win = (distance < 4.0) & (score < best[sl])
        output[sl][win] = k
        best[sl][win] = score[win]
    if not np.isfinite(best).all():
        return None
    # Discard a subpixel island at a mixed junction only when it lacks a
    # matching native sample and has two other materials along its boundary.
    pieces = label(output, background=-1, connectivity=1)
    area = np.bincount(pieces.ravel())
    boxes = ndi.find_objects(pieces)
    for i in np.flatnonzero((area > 0) & (area < scale**2)):
        ys, xs = boxes[i - 1]
        sl = np.s_[
            max(0, ys.start - 1) : min(h * scale, ys.stop + 1),
            max(0, xs.start - 1) : min(w * scale, xs.stop + 1),
        ]
        mask = pieces[sl] == i
        piece = output[sl]
        k = int(piece[mask][0])
        yy, xx = np.where(mask)
        native = low[(yy + sl[0].start) // scale, (xx + sl[1].start) // scale]
        if np.linalg.norm(native - centres[k], axis=1).min() < 2:
            continue
        rim = ndi.binary_dilation(mask) & ~mask
        options, counts = np.unique(piece[rim], return_counts=True)
        if len(options) < 2:
            continue
        mean = high[sl][mask].mean(0)
        distance = ((centres[options] - mean) ** 2).sum(1) / (
            0.5 + 0.5 * counts / counts.max()
        )
        piece[mask] = options[np.argmin(distance)]
    # Reject a nominally flat palette if it erases an unrepresented pigment.
    # Check both associated colour and opacity against actual covered pixels.
    predicted = cv2.resize(
        centres[output].astype("f"), (w, h), interpolation=cv2.INTER_AREA
    )
    score = np.max(np.abs(predicted - low), axis=2)
    if np.mean(score[visible]) > 4.5 or np.mean(score[visible] > 24.0) > 0.035:
        return None
    return output, palette[:, :3].copy(), palette[:, 3].astype(float) / 255.0


def scalar_field(rgb):
    """Find a one-dimensional colour coordinate only when it explains the image."""
    samples = rgb[::3, ::3].reshape(-1, 3).astype(float)
    if len(samples) < 64:
        return None
    center = samples.mean(0)
    values, axes = np.linalg.eigh(np.cov(samples.T))
    if values[-1] < 85 or values[:-1].sum() > 0.052 * values.sum():
        return None
    axis = axes[:, -1]
    if sum(axis) < 0:
        axis = -axis
    return ((rgb.astype("f") - center.astype("f")) @ axis.astype("f")).astype("f")


def scalar_levels(samples, count):
    values = samples.ravel()[::3]
    c = np.linspace(*np.percentile(values, [0.25, 99.75]), count)
    for _ in range(20):
        index = np.searchsorted((c[1:] + c[:-1]) * 0.5, values)
        w = np.bincount(index, minlength=len(c))
        if not w.all():
            return None
        z = np.bincount(index, weights=values, minlength=len(c)) / w
        if max(abs(z - c)) < 0.05:
            break
        c = z
    if min(np.diff(c)) < 3.0:
        return None
    return (c[1:] + c[:-1]) * 0.5


def split_frame_ring(points, w, h):
    """Separate canvas sides from true interfaces; retain winding through the corners."""
    points = np.round(points, 7)
    v = points[:-1]
    q = np.roll(v, -1, axis=0)
    tag = np.zeros(len(v), "u1")
    for i, (k, lim) in enumerate(((0, 0), (0, w), (1, 0), (1, h)), 1):
        tag[(v[:, k] == lim) & (q[:, k] == lim)] = i
    cuts = np.flatnonzero(tag != np.roll(tag, 1))
    if not len(cuts):
        return [(int(tag[0]), points)]
    groups = []
    for start, end in zip(cuts, np.roll(cuts, -1)):
        part = (
            v[start : end + 1] if start < end else np.vstack((v[start:], v[: end + 1]))
        )
        groups.append((int(tag[start]), part))
    return groups


def canonical_isoline(points):
    """Make the two opposite outlines of an isoband share one fitted curve."""
    import hashlib

    points = points[np.r_[True, np.any(np.diff(points, axis=0) != 0, axis=1)]]
    closed = len(points) > 1 and np.array_equal(points[0], points[-1])
    if closed:
        v = points[:-1]
        origin = np.lexsort((v[:, 1], v[:, 0]))[0]
        v = np.roll(v, -origin, axis=0)
        reverse = tuple(v[-1]) < tuple(v[1])
        if reverse:
            v = np.vstack([v[:1], v[:0:-1]])
        points = np.vstack([v, v[0]])
    else:
        reverse = tuple(points[-1]) < tuple(points[0])
        if reverse:
            points = points[::-1]
    h = hashlib.blake2b(
        np.rint(points * 1.0e6).astype("int64").tobytes(), digest_size=16
    ).digest()
    return h, points, reverse, closed


def isoband_partition(scalar, levels, smoothness):
    import contourpy

    h, w = scalar.shape
    field = cv2.GaussianBlur(scalar, (0, 0), smoothness)
    contour = contourpy.contour_generator(
        x=np.r_[0.0, np.arange(w) + 0.5, w],
        y=np.r_[0.0, np.arange(h) + 0.5, h],
        z=np.pad(field, 1, mode="edge"),
        fill_type="OuterOffset",
        name="serial",
    )
    polygons = []
    deleted = set()
    bounds = np.r_[-np.inf, levels, np.inf]
    for k, (lo, hi) in enumerate(zip(bounds, bounds[1:])):
        pts, offsets = contour.filled(lo, hi)
        for shape, cut in zip(pts, offsets):
            loops = []
            for a, b in zip(cut[:-1], cut[1:]):
                p = shape[a:b]
                parts = []
                for frame, arc in split_frame_ring(p, w, h):
                    if frame:
                        parts.append((None, np.array([arc[0], arc[-1]]), False, False))
                    else:
                        parts.append(canonical_isoline(arc))
                loops.append(parts)
            # Only a terminal extremum (no hole) can be removed safely.
            if len(loops) == 1 and len(loops[0]) == 1:
                key, ring, _, closed = loops[0][0]
                if closed and cv2.contourArea(ring.astype("f")) < 1.5:
                    deleted.add(key)
                    continue
            polygons.append((k, loops))
    return polygons, deleted


def band_paints(root, colors, alpha, source):
    """Give disconnected isobands a compact palette of measured local pigments."""
    h, w = source.shape[:2]
    r = ET.Element(
        "svg", xmlns="http://www.w3.org/2000/svg", viewBox=root.get("viewBox")
    )
    r.set("shape-rendering", "crispEdges")
    shapes = [e for e in root if e.get("fill", "").startswith("#")]
    if len(shapes) != len(colors) - 1:
        return colors
    for face, e in enumerate(shapes, 1):
        attrs = dict(e.attrib)
        attrs["fill"] = f"#{face:06x}"
        attrs.pop("fill-opacity", None)
        ET.SubElement(r, e.tag, attrs)
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(r, encoding="unicode"), width=w * 2, height=h * 2
    )
    image = np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).astype("int32")
    ids = (image[:, :, 0] << 16) | (image[:, :, 1] << 8) | image[:, :, 2]
    ids[ids >= len(colors)] = 0

    def project(x):
        return (
            sum(
                np.bincount(
                    ids[j::2, i::2].ravel(), weights=x.ravel(), minlength=len(colors)
                )
                for j in range(2)
                for i in range(2)
            )
            * 0.25
        )

    pred = rendered_rgb(root, w, h)
    resid, weight, gradient, _, _ = reconstruction_terms(source, pred)
    mass = project(weight)
    force = resid * weight[:, :, None] + 600 * gradient[:, :, None] * np.array(
        [0.299, 0.587, 0.114], dtype="f"
    )
    delta = np.stack([project(c) for c in force.transpose(2, 0, 1)], axis=1)
    target = np.clip(
        colors + delta / (0.25 + mass[:, None] * np.maximum(0.01, alpha[:, None])),
        0,
        255,
    )
    out = colors.copy()
    _, group = np.unique(colors[1:], axis=0, return_inverse=True)
    for k in range(group.max() + 1):
        ix = np.flatnonzero(group == k) + 1
        parts = [ix]
        # A new pigment must cover several components and reduce a measurable
        # conditional colour error. The number of topological regions stays fixed.
        for _ in range(5):
            choices = []
            for j, member in enumerate(parts):
                if len(member) < 6:
                    continue
                weights = np.sqrt(0.1 + mass[member])
                d = target[member] - np.average(target[member], axis=0, weights=weights)
                cov = (d.T * weights) @ d / weights.sum()
                val, vec = np.linalg.eigh(cov)
                if val[-1] < 36:
                    continue
                coord = d @ vec[:, -1]
                order = np.argsort(coord)
                cum = np.cumsum(weights[order])
                mid = coord[order[np.searchsorted(cum, cum[-1] * 0.5)]]
                right = coord > mid
                if min(right.sum(), (~right).sum()) < 2:
                    continue
                choices.append(
                    (val[-1] * weights.sum(), j, member[right], member[~right])
                )
            if not choices:
                break
            _, j, right, left = max(choices, key=lambda a: a[0])
            parts[j] = left
            parts.append(right)
        for member in parts:
            out[member] = np.rint(
                np.average(
                    target[member], axis=0, weights=np.maximum(0.01, mass[member])
                )
            ).clip(0, 255)
    return out


def isoband_svg(rgb, scalar, levels, sigma, source_alpha=None, max_faces=None):
    h, w = scalar.shape
    polygons, deleted = isoband_partition(scalar, levels, sigma)
    if max_faces is not None and len(polygons) > max_faces:
        return None
    low = np.searchsorted(levels, cv2.GaussianBlur(scalar, (0, 0), sigma))
    nk = len(levels) + 1
    count = np.bincount(low.ravel(), minlength=nk)
    if not count.all():
        return None
    cols = np.stack(
        [
            np.bincount(low.ravel(), weights=c.ravel(), minlength=nk) / count
            for c in rgb.transpose(2, 0, 1)
        ],
        axis=1,
    )
    alphas = np.ones(nk)
    if source_alpha is not None:
        alphas = (
            np.bincount(low.ravel(), weights=source_alpha.ravel(), minlength=nk)
            / count
            / 255.0
        )
        cols = 255.0 + (cols - 255.0) / np.maximum(1.0e-3, alphas[:, None])
    cols = np.rint(cols).clip(0, 255).astype(int)
    pool = {}
    network = []
    colors = [np.zeros(3, int)]
    opacity = [1.0]
    nodes = {}
    serial = 0
    for face, (k, loops) in enumerate(polygons, 1):
        colors.append(cols[k])
        opacity.append(alphas[k])
        for parts in loops:
            for key, arc, rev, closed in parts:
                if key is not None and key in deleted:
                    continue
                if len(arc) < 2:
                    continue
                if key is not None and key in pool:
                    idx, first_reverse = pool[key]
                    if rev == first_reverse or network[idx][0] != 0:
                        return None
                    # Each record is stored with the first fill on its left.
                    network[idx][0] = face
                    continue
                if key is None:
                    curve = Curve(tuple(arc[0]), [("L", tuple(arc[-1]))])
                elif closed and len(arc) <= 4:
                    curve = plain_polygon(arc[:-1].astype(float))
                else:
                    curve = fit_relaxed_edge(arc, closed, 80.0, level_line=True)
                if not rev:
                    curve = curve.backwards()
                # draw_partition emits the reversed path to the left owner.
                if closed:
                    start = end = -(serial + 1)
                    serial += 1
                else:
                    start = nodes.setdefault(tuple(curve.start), len(nodes))
                    end = nodes.setdefault(
                        tuple(curve.commands[-1][1][-2:]), len(nodes)
                    )
                if key is not None:
                    pool[key] = (len(network), rev)
                network.append(
                    [
                        0,
                        face,
                        start,
                        end,
                        curve,
                        key is None or curve.primitive is not None,
                    ]
                )
    if any(network[i][0] == 0 for i, _ in pool.values()):
        return None
    colors, opacity = np.asarray(colors), np.asarray(opacity)

    def build(graph, inks, alpha):
        return draw_partition(w, h, len(inks) - 1, inks, alpha, graph, False)

    root = build(network, colors, opacity)
    inks = band_paints(root, colors, opacity, rgb)
    trial = build(network, inks, opacity)
    observe = lambda r: reconstruction_terms(rgb, rendered_rgb(r, w, h))[3:]
    before, err = observe(root)
    after, new_err = observe(trial)
    if after >= before and new_err <= err:
        colors, root = inks, trial
    return fit_vector_graph(network, colors, opacity, rgb, build, root)


def fit_relaxed_edge(points, closed, contrast, *, level_line=False):
    """Fair an already coverage-fitted interface without contracting both sides.

    The difference of two Gaussian smooths cancels the leading curvature drift.
    Open ends are fixed by odd reflection. Back off around very short chains.
    """
    if len(points) < 4:
        return Curve(tuple(points[0]), [("L", tuple(v)) for v in points[1:]])
    ds = np.r_[0, np.linalg.norm(np.diff(points, axis=0), axis=1).cumsum()]
    length = ds[-1]
    if length < 1.0e-5:
        return Curve(tuple(points[0]), [])
    num = max(4, round(length / 0.40))
    t = np.linspace(0.0, length, num, endpoint=not closed)
    raw = np.stack([np.interp(t, ds, ch) for ch in points.T], axis=1)
    shade = np.clip((75.0 - contrast) / 65.0, 0.0, 1.0)
    radius = min(0.58 + shade * 1.45, 0.115 * length)
    ratio = num / length
    fine = smooth_interface(raw, radius * ratio, closed)
    broad = smooth_interface(raw, 2 * radius * ratio, closed)
    sm = fine + (fine - broad) / 3
    if closed:
        prim = primitive_curve(sm)
        if prim:
            return prim
        sm = np.vstack((sm, sm[0]))
    else:
        sm[[0, -1]] = points[[0, -1]]
    # Level lines come from a continuous scalar field. At this scale an
    # isolated sharp sample is weaker evidence for a corner than in line art.
    eps = (0.74 if level_line else 0.45) + 0.4 * shade
    # Significant corner peaks, using a direction measured over physical length.
    hit = _corner_idx(
        list(sm), 70.0 if level_line else 50.0, min(4, max(2, (len(sm) - 1) // 4))
    )
    sample = sm[::2]
    if not np.array_equal(sample[-1], sm[-1]):
        sample = np.vstack((sample, sm[-1]))
    end = len(sample) - 1
    cuts = np.unique(
        np.r_[
            0,
            end,
            np.asarray(hit, dtype=int) // 2,
            np.linspace(
                0,
                end,
                max(
                    2 if closed else 1,
                    int(np.ceil(length / (58.0 if level_line else 44.0))),
                )
                + 1,
                dtype=int,
            ),
        ]
    )
    fitted = []
    for a, b in itertools.pairwise(cuts):
        fitted.extend(fit_span(sample[a : b + 1], eps))
    return Curve(tuple(sample[0]), simplify_fitted_runs(sample, fitted))


def select_isobands(rgb, scalar, baseline_faces):
    """Select levels and blur using native-scale tiles, coverage and a component budget."""
    h, w = scalar.shape
    if min(h, w) < 32:
        return []
    side = min(80, h, w)
    positions = [
        (y, x)
        for y in np.unique(np.linspace(0, h - side, 4).astype(int))
        for x in np.unique(np.linspace(0, w - side, 4).astype(int))
    ]
    tiles = np.stack([rgb[y : y + side, x : x + side] for y, x in positions])
    src = tiles.reshape(-1, 3).astype("f")
    # Estimate component density at native pixel scale, even on a large canvas.
    # Core area of each tile is counted once to limit border bias.
    samples = scalar[::2, ::2]
    options = []
    for sigma in (0.43, 0.62, 0.87, 1.12):
        smooth = cv2.GaussianBlur(scalar, (0, 0), sigma)
        patches = np.stack([smooth[y : y + side, x : x + side] for y, x in positions])
        for k in (2, 3, 4, 6, 9, 14):
            levels = scalar_levels(samples, k)
            if levels is None:
                continue
            count = 0.0
            perimeter = 0.0
            cover = []
            for tile in patches:
                soft = cv2.resize(
                    tile, None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR
                )
                idx = np.searchsorted(levels, soft)
                bands = []
                for j in range(k):
                    aa = (idx == j).astype("f")
                    bands.append(
                        cv2.resize(aa, (side, side), interpolation=cv2.INTER_AREA)
                    )
                cover.append(np.stack(bands, axis=-1))
                for level in levels:
                    mask = tile > level
                    perimeter += np.count_nonzero(
                        mask[1:] != mask[:-1]
                    ) + np.count_nonzero(mask[:, 1:] != mask[:, :-1])
                    for binary in (mask, ~mask):
                        _, _, stat, _ = cv2.connectedComponentsWithStats(
                            binary.astype("uint8"), connectivity=8
                        )
                        x, y, bw, bh, area = stat[1:].T
                        inner = (x > 0) & (y > 0) & (x + bw < side) & (y + bh < side)
                        count += np.sum((area >= 2) & inner) + 0.15 * np.sum(
                            (area >= 2) & ~inner
                        )
            coverage = np.stack(cover).reshape(-1, k)
            rawcount = count / (len(patches) * side**2) * (h * w)
            if rawcount > max(20, 1.9 * baseline_faces):
                continue
            gram = coverage.T @ coverage
            palette = np.linalg.solve(gram + np.eye(k) * 0.01, coverage.T @ src).clip(
                0, 255
            )
            im = (coverage @ palette).reshape(tiles.shape).astype("f")
            sims = []
            errors = []
            for obs, candidate in zip(tiles, im):
                _, _, _, ss, err = reconstruction_terms(obs, candidate)
                sims.append(ss)
                errors.append(err)
            score = (
                np.mean(sims)
                - 0.007 * np.mean(errors)
                - 0.036 * np.log2(max(0.6, rawcount / max(1, baseline_faces)))
                - 0.015 * perimeter / (len(patches) * side**2)
            )
            options.append((score, levels, sigma, rawcount))
    return sorted(options, key=lambda opt: -opt[0])[:4]


def choose_scalar_partition(root, rgb, a, diagnostics):
    scalar = scalar_field(rgb)
    if scalar is None:
        return root
    budget = sum(e.get("fill", "").startswith("#") for e in root)
    choices = select_isobands(rgb, scalar, budget)
    for _, levels, sigma, _ in choices:
        alternate = isoband_svg(
            rgb,
            scalar,
            levels,
            sigma,
            a,
            max_faces=max(24, int(1.7 * budget)),
        )
        if alternate is None:
            continue

        def assess(tree):
            data = resvg_py.svg_to_bytes(
                svg_string=ET.tostring(tree, encoding="unicode"),
                width=rgb.shape[1],
                height=rgb.shape[0],
            )
            pixels = np.asarray(Image.open(io.BytesIO(data)).convert("RGBA")).astype(
                "f"
            )
            opacity = pixels[:, :, 3:] / 255.0
            black = pixels[:, :, :3] * opacity
            white = black + 255 - pixels[:, :, 3:]
            _, _, _, ssim, error = reconstruction_terms(rgb, np.rint(white))
            dark_error = (
                np.abs(black - (rgb.astype("f") - (255.0 - a[:, :, None]))).mean()
                if a is not None
                else error
            )
            alpha_error = np.abs(pixels[:, :, 3] - a).mean() if a is not None else 0.0
            fills = sum(e.get("fill", "").startswith("#") for e in tree)
            seams = sum(e.get("stroke", "").startswith("#") for e in tree.iter())
            return ssim, error, dark_error, alpha_error, fills, seams

        sq, se, sd, sa, sf, ss = assess(alternate)
        bq, be, bd, ba, bf, bs = assess(root)
        # One device pixel is usually sufficient, but near-opaque narrow
        # bands can leave antialias pinholes. Increase seam coverage only
        # when black AND white composites remain supported by the input.
        if sa > ba + 0.3 and a is not None:
            seam = next(
                (el for el in alternate if el.get("fill") == "none" and el.tag == "g"),
                None,
            )
            if seam is not None:
                for width in ("1.40", "1.75", "2.00"):
                    seam.set("stroke-width", width)
                    sq, se, sd, sa, sf, ss = assess(alternate)
                    if sa <= ba + 0.3:
                        break
        expansion = max(0.0, np.log2(max(sf / max(1, bf), ss / max(1, bs))))
        if (
            sq >= bq + 0.012 * expansion
            and se <= be
            and sd <= bd + 0.02
            and sa <= ba + 0.3
            and ss <= max(8, 1.65 * bs)
        ):
            root = alternate
            if diagnostics is not None:
                diagnostics.update(
                    mode="isobands",
                    levels=len(levels) + 1,
                    isoband_sigma=float(sigma),
                )
        # Only the highest-ranked feasible partition is compared at full resolution.
        break
    return root


@dataclass
class FieldPatch:
    # Native coordinates of a connected mark or a continuously shaded panel.
    box: tuple
    mask: np.ndarray | None
    kind: str
    field: np.ndarray
    ink: np.ndarray | None = None
    stops: np.ndarray | None = None
    geometry: tuple | None = None


def paper_objects(rgb, isolated_only=False):
    """Locate connected deviations from a genuinely flat, dominant paper colour."""
    h, w = rgb.shape[:2]
    if min(h, w) < 20:
        return None
    sample = rgb[
        :: max(1, int(np.sqrt(h * w / 32000))), :: max(1, int(np.sqrt(h * w / 32000)))
    ]
    keys, ct = np.unique(packed_rgb(sample), return_counts=True)
    paper = unpack_rgb(keys[ct.argmax() : ct.argmax() + 1])[0]
    if ct.max() < 0.14 * ct.sum():
        return None
    different = (rgb != paper).any(2)
    nr, ids, stats, _ = cv2.connectedComponentsWithStats(different.astype("uint8"), 8)
    limit = max(2500, h * w // 25) if isolated_only else max(128, h * w // 900)
    if not 2 <= nr <= limit:
        return None
    return paper, ids, stats


def mark_coverage(patch, mask, paper):
    """Explain one object as a single pigment with fractional edge coverage."""
    diff = patch.astype("f") - paper.astype("f")
    # On a large area, many distinct colours can all lie on a ray. A real
    # flat ink must have stable interiors; collinearity by itself is insufficient.
    flat = (cv2.dilate(patch, None) == cv2.erode(patch, None)).all(2) & mask
    v = diff[mask]
    mag = np.linalg.norm(v, axis=1)

    peak = np.percentile(mag, 95) if len(v) > 12 else mag.max()
    body = v[mag >= max(0.5, peak * 0.82)]
    if not len(body):
        return None
    vector = np.median(body, axis=0)
    if flat.any():
        fv = diff[flat]
        core = fv[np.linalg.norm(fv, axis=1) >= max(0.65, peak * 0.50)]
        if len(core):
            vector = np.median(core, axis=0)
    norm = vector @ vector
    if norm < 1:
        return None
    alpha = (diff @ vector) / norm
    resid = np.linalg.norm(diff - alpha.clip(-0.16, 1.16)[:, :, None] * vector, axis=2)
    if np.percentile(resid[mask], 93) > max(1.8, np.sqrt(norm) * 0.065):
        return None
    core = (
        cv2.erode(
            mask.astype("uint8"),
            np.ones((7, 7), "uint8"),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        > 0
    )
    if np.count_nonzero(core) >= 6 and np.percentile(abs(alpha[core] - 1), 85) > max(
        0.07, 1.2 / np.sqrt(norm)
    ):
        return None
    return np.where(mask, alpha.clip(0, 1), 0).astype("f"), np.rint(
        paper + vector
    ).clip(0, 255).astype("uint8")


def coordinate_ramp(patch, mask):
    """Fit a colour profile along an axis or radius using held-out interior pixels."""
    h, w = mask.shape
    if min(h, w) < 12 or mask.sum() < 220:
        return None
    inside = (
        cv2.erode(
            mask.astype("uint8"),
            np.ones((13, 13), "uint8"),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        > 0
    )
    yy, xx = np.nonzero(inside)
    if len(xx) < 80:
        return None
    stride = max(1, len(xx) // 30000)
    yy = yy[::stride]
    xx = xx[::stride]
    px = patch[yy, xx].astype(float)
    # Direction from the multichannel structure tensor; also test the radial
    # coordinate of the observed silhouette. Neither assumes a particular colour.
    smooth = cv2.GaussianBlur(patch, (0, 0), 1.5).astype("f")
    dx = cv2.Sobel(smooth, -1, 1, 0, ksize=3)[yy, xx].reshape(-1)
    dy = cv2.Sobel(smooth, -1, 0, 1, ksize=3)[yy, xx].reshape(-1)
    T = np.array([[dx @ dx, dx @ dy], [dx @ dy, dy @ dy]])
    val, axes = np.linalg.eigh(T)
    iy, ix = np.nonzero(mask)
    cx = 0.5 * (ix.min() + ix.max() + 1)
    cy = 0.5 * (iy.min() + iy.max() + 1)
    ys, xs = np.indices(mask.shape, dtype="f")
    xs += 0.5
    ys += 0.5
    candidates = []
    if val[1] > 0:
        axis = axes[:, -1]
        for vec in (axis, np.array([1.0, 0]), np.array([0.0, 1.0])):
            candidates.append(("linear", xs * vec[0] + ys * vec[1], tuple(vec)))
    # A circularly symmetric colour profile must predict an independent subset
    # as accurately as a flat colour, even away from the principal axes.
    candidates.append(("radial", np.hypot(xs - cx, ys - cy), (cx, cy)))
    spread = np.sqrt(np.var(px, axis=0).mean())
    if spread < 5:
        return None
    best = None
    train = ((xx // 5 + 3 * (yy // 5)) % 7) != 0
    if train.all() or not train.any():
        return None
    for kind, f, params in candidates:
        lo, hi = float(f[mask].min()), float(f[mask].max())
        if hi - lo < 8:
            continue
        t = (f - lo) / (hi - lo)
        z = t[yy, xx]
        slots = np.clip((z * 48).astype(int), 0, 47)
        support = []
        colors = []
        for j in np.unique(slots[train]):
            sel = train & (slots == j)
            support.append(np.median(z[sel]))
            colors.append(np.median(px[sel], axis=0))
        if len(support) < 12:
            continue
        support = np.array(support)
        colors = np.array(colors)
        # A few abrupt plateau changes are discrete geometry, not a smooth paint.
        if np.count_nonzero(
            np.max(abs(np.diff(colors, axis=0)), axis=1) > 1.0
        ) < 0.48 * len(colors):
            continue
        # Extrapolate by at most one observed bin to the fitted object's edge.
        for endpoint, j, k in ((0.0, 0, 1), (1.0, -1, -2)):
            step = np.clip(
                (endpoint - support[j]) / (support[j] - support[k]), -1.5, 1.5
            )
            c = np.clip(colors[j] + step * (colors[j] - colors[k]), 0, 255)
            if endpoint == 0.0:
                support = np.r_[endpoint, support]
                colors = np.vstack((c, colors))
            else:
                support = np.r_[support, endpoint]
                colors = np.vstack((colors, c))
        est = np.stack([np.interp(z[~train], support, c) for c in colors.T], axis=1)
        rmse = float(np.mean((est - px[~train]) ** 2) ** 0.5)
        if rmse > min(7.5, 0.16 * spread):
            continue
        if best is None or best[0] > rmse:
            # Prune redundant stops by the error in the fitted multichannel profile.
            keep = [0, len(support) - 1]
            while len(keep) < 16:
                estimate = np.stack(
                    [np.interp(support, support[keep], c[keep]) for c in colors.T],
                    axis=1,
                )
                err = np.max(abs(estimate - colors), axis=1)
                j = int(np.argmax(err))
                if err[j] <= 1.8:
                    break
                keep = sorted([*keep, j])
            stops = np.column_stack((support[keep], colors[keep]))
            best = (rmse, kind, t.astype("f"), stops, (lo, hi, *params))
    return None if best is None else best[1:]


def one_color_field(patch, mask):
    """Detect a narrow colour locus from local pixels, ignoring unrelated paper."""
    x = patch[mask].astype("f")
    if len(x) < 128:
        return None
    z = x[:: max(1, len(x) // 32000)]
    center = np.mean(z, axis=0)
    values, ax = np.linalg.eigh(np.cov(z.T))
    if values[-1] < 90 or values[0] + values[1] > 0.0009 * values[-1]:
        return None
    axis = ax[:, -1]
    if axis[np.argmax(abs(axis))] < 0:
        axis = -axis
    field = (patch - center) @ axis
    fit = center + field[mask, None] * axis
    if np.quantile(np.linalg.norm(fit - x, axis=1), 0.985) > 2.5:
        return None
    if np.quantile(field[mask], 0.98) - np.quantile(field[mask], 0.02) < 22:
        return None
    return field.astype("f")


def lattice_breaks(field, axis):
    """Locate a recurring phase in strong spatial jumps; infer pitch from the PNG."""
    z = field if axis == 1 else field.T
    dx = abs(np.diff(z, axis=1))
    if dx.shape[1] < 18:
        return None
    thresh = max(7.0, 0.067 * np.ptp(field), 5 * np.median(dx) + 1.0)
    weight = np.maximum(dx - thresh, 0.0).sum(0)
    if np.sum(dx > thresh) < 0.004 * dx.size:
        return None
    n = z.shape[1]
    x = np.arange(1, n)
    for period in range(min(64, n // 5), 2, -1):
        score = np.bincount(x % period, weights=weight, minlength=period)
        phase = int(np.argmax(score))
        if score[phase] < 0.88 * score.sum():
            continue
        positions = x[x % period == phase]
        active = weight[positions - 1]
        if np.count_nonzero(active > 0.012 * active.max()) < max(
            4, 0.28 * len(positions)
        ):
            continue
        return np.r_[0, positions, n]
    return None


def paper_components(rgb):
    """Find disjoint paper marks, simple gradient shapes and scalar-colour panels."""
    candidate = paper_objects(rgb)
    if candidate is None:
        return None
    paper, ids, stats = candidate
    h, w = ids.shape
    regions = []
    for i, (x, y, bw, bh, area) in enumerate(stats[1:], 1):
        x0 = max(0, x - 2)
        y0 = max(0, y - 2)
        X = min(w, x + bw + 2)
        Y = min(h, y + bh + 2)
        box = (x0, y0, X, Y)
        mask = ids[y0:Y, x0:X] == i
        im = rgb[y0:Y, x0:X]
        solid = mark_coverage(im, mask, paper)
        if solid is not None:
            alpha, color = solid
            regions.append(FieldPatch(box, mask, "ink", alpha, color))
            continue
        if area < 150:
            return None
        model = coordinate_ramp(im, mask)
        if model is not None:
            kind, f, stops, params = model
            regions.append(FieldPatch(box, mask, kind, f, stops=stops, geometry=params))
            continue
        if area != bw * bh:
            return None
        im = rgb[y : y + bh, x : x + bw]
        field = one_color_field(im, np.ones((bh, bw), bool))
        if field is None:
            return None
        cuts_x = lattice_breaks(field, 1)
        cuts_y = lattice_breaks(field, 0)
        if cuts_x is None or cuts_y is None:
            sm = cv2.GaussianBlur(field, (0, 0), 0.95)
            # Use continuous contours only on a supported smooth field.
            if np.mean(abs(sm - field)) > max(1.0, 0.012 * field.std()):
                return None
            kind = "field"
            params = None
        else:
            kind = "lattice"
            params = (cuts_x, cuts_y)
        regions.append(
            FieldPatch((x, y, x + bw, y + bh), None, kind, field, geometry=params)
        )
    if not regions:
        return None
    # Handle exact small-colour originals with the existing flat palette route.
    if all(r.kind == "ink" for r in regions):
        return None
    return paper, regions


def isolated_paper_inks(rgb):
    """Recover faint single-pigment marks even next to an unsupported illustration.

    The two-pixel collar must contain the locally observed paper on all sides.
    This excludes marks touching textured areas or another connected component.
    """
    candidate = paper_objects(rgb, isolated_only=True)
    if candidate is None:
        return
    paper, ids, stats = candidate
    h, w = ids.shape
    for i, (x, y, bw, bh, area) in enumerate(stats[1:], 1):
        if (
            area < 5
            or area > max(1500, h * w * 0.02)
            or bw * bh > max(4000, h * w * 0.035)
        ):
            continue
        if x < 2 or y < 2 or x + bw + 2 > w or y + bh + 2 > h:
            continue
        box = (x - 2, y - 2, x + bw + 2, y + bh + 2)
        x0, y0, X, Y = box
        roi = ids[y0:Y, x0:X]
        if np.any((roi != 0) & (roi != i)):
            continue
        patch = rgb[y0:Y, x0:X]
        mask = roi == i
        excursion = np.max(np.abs(patch.astype("i2") - paper))
        # Treat a component as faint up to 16% of the native channel range.
        if not 3 <= excursion <= 0.16 * 255.0:
            continue
        solid = mark_coverage(patch, mask, paper)
        if solid is None:
            continue
        alpha, ink = solid
        if (alpha >= 0.78).sum() < 3 or np.max(np.abs(ink.astype("i2") - paper)) < 3:
            continue
        yield paper, FieldPatch(box, mask, "ink", alpha, ink)


def restore_missing_paper_inks(rgb, labels, palette, scale, protected):
    """Insert a measured interface only where the partition erased an isolated mark."""
    paints = list(palette)
    keys = {tuple(p): i for i, p in enumerate(paints)}
    count = 0
    for paper, mark in isolated_paper_inks(rgb):
        x, y, X, Y = mark.box
        sub = labels[y * scale : Y * scale, x * scale : X * scale]
        owner = sub[0, 0]
        if np.any(sub != owner):
            continue
        step = np.max(np.abs(mark.ink.astype("i2") - paper))
        if np.max(np.abs(paints[int(owner)].astype("i2") - paper)) > max(
            1, 0.24 * step
        ):
            continue
        inside = (
            cv2.resize(
                mark.field, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
            )
            > 0.50
        )
        if not inside.any():
            continue
        k = keys.get(tuple(mark.ink))
        if k is None:
            k = len(paints)
            keys[tuple(mark.ink)] = k
            paints.append(mark.ink)
        if k > np.iinfo(labels.dtype).max:
            labels = labels.astype(label_dtype(k + 1))
            sub = labels[y * scale : Y * scale, x * scale : X * scale]
        sub[inside] = k
        for contour in find_contours(np.pad(mark.field, 1), 0.5):
            if len(contour) >= 5:
                points = contour[:, ::-1] + [x - 0.5, y - 0.5]
                curve = fit_chain(
                    points, True, step, measured=True, verify_corners=True
                )
                if curve.commands:
                    protected.append((k, curve))
        count += 1
    return labels, np.asarray(paints), count


def field_palette(rgb, labels, max_colors):
    """Pool connected components into measured solid paints, weighted by visible area."""
    n = int(labels.max()) + 1
    counts = np.bincount(labels.ravel(), minlength=n)
    means = np.column_stack(
        [
            np.bincount(labels.ravel(), weights=c.ravel(), minlength=n)
            / np.maximum(1, counts)
            for c in rgb.transpose(2, 0, 1)
        ]
    )
    # The principal colour axis determines the ordering, but each cluster uses
    # the actual mean RGB. In particular no extrapolated saturation is required.
    active = np.flatnonzero(counts)
    m = means[active]
    ww = counts[active].astype(float)
    mid = np.average(m, axis=0, weights=ww)
    _, vec = np.linalg.eigh(((m - mid).T * ww) @ (m - mid))
    t = (m - mid) @ vec[:, -1]
    K = min(max_colors, len(m))
    centers = np.linspace(t.min(), t.max(), K)
    for _ in range(12):
        ix = np.searchsorted((centers[1:] + centers[:-1]) * 0.5, t)
        total = np.bincount(ix, weights=ww, minlength=len(centers))
        centers = (
            np.bincount(ix, weights=ww * t, minlength=len(centers))[total > 0]
            / total[total > 0]
        )
    ix = np.searchsorted((centers[1:] + centers[:-1]) * 0.5, t)
    total = np.bincount(ix, weights=ww, minlength=len(centers))
    pal = np.column_stack(
        [
            np.bincount(ix, weights=ww * c, minlength=len(centers))
            / np.maximum(1, total)
            for c in m.T
        ]
    )
    remap = np.zeros(n, "int32")
    remap[active] = ix
    return remap, np.rint(pal).clip(0, 255).astype("uint8")


def saddle_components(z, values):
    """Resolve ambiguous four-tile corners using the local scalar interpolant.

    Cells meeting only at a point must not silently share a face. A supported
    connection is represented explicitly, within half a source pixel of the
    corner. The model used for scoring and the exported footprint agree.
    """
    ny, nx = z.shape
    high = np.repeat(np.repeat(z, 3, axis=0), 3, axis=1)
    # Treat the corner point as the midpoint of the four nearest measurements.
    order = [(0, 0), (0, 1), (1, 1), (1, 0)]
    labels = np.stack([z[dy : dy + ny - 1, dx : dx + nx - 1] for dy, dx in order])
    t = np.stack([values[dy : dy + ny - 1, dx : dx + nx - 1] for dy, dx in order])
    mean = t.mean(0)
    winner = np.full(mean.shape, -1, "int32")
    loss = np.full(mean.shape, np.inf)
    for j in (0, 1):
        same = (
            (labels[j] == labels[j + 2])
            & (labels[j] != labels[(j + 1) % 4])
            & (labels[j] != labels[(j + 3) % 4])
        )
        err = abs(mean - 0.5 * (t[j] + t[j + 2]))
        yes = same & (err < loss)
        winner[yes] = j
        loss[yes] = err[yes]
    # Paint the smallest corner of an adjacent cell; choose the less confident one.
    patches = []
    for j in (0, 1):
        ys, xs = np.where(winner == j)
        donor = (j + 1) % 4
        other = (j + 3) % 4
        for index, take in [
            (
                donor,
                abs(t[donor, ys, xs] - mean[ys, xs])
                <= abs(t[other, ys, xs] - mean[ys, xs]),
            ),
            (
                other,
                abs(t[donor, ys, xs] - mean[ys, xs])
                > abs(t[other, ys, xs] - mean[ys, xs]),
            ),
        ]:
            y = ys[take]
            x = xs[take]
            dy, dx = order[index]
            Y = 3 * (y + 1) - 1 + dy
            X = 3 * (x + 1) - 1 + dx
            high[Y, X] = labels[j, y, x]
            patches.append((y, x, dy, dx, order[j][0], order[j][1]))
    partition = label(high, background=-1, connectivity=1)[1::3, 1::3]
    return partition, patches


def topology_labels(values, levels, region_cost):
    """Penalize splitting one pigment into disconnected pieces on the patch graph."""
    z = np.searchsorted(levels, values).astype("int32")
    k = len(levels) + 1
    med = np.array(
        [np.mean(values[z == j]) if np.any(z == j) else 0.0 for j in range(k)]
    )
    directions = np.array(
        [[-1, 0], [-1, 1], [0, 1], [1, 1], [1, 0], [1, -1], [0, -1], [-1, -1]]
    )
    for loop in range(5):
        edits = 0
        for dy, dx in ((0, 0), (1, 1), (0, 1), (1, 0)):
            py, px = np.indices(z[dy::2, dx::2].shape)
            y = (2 * py + dy).ravel()
            x = (2 * px + dx).ravel()
            here = z[y, x]
            padded = np.pad(z, 1, constant_values=-1)
            nb = padded[1 + y + directions[:, 0, None], 1 + x + directions[:, 1, None]]
            adj = nb[::2]
            corners = nb[1::2]
            src = values[y, x]
            old = adj == here
            # A ring of four neighbours can form a single 4-connected local run.
            # Removing a cell cannot split its component more than this upper bound.
            links = old & np.roll(old, -1, axis=0) & (corners == here)
            before = np.maximum(1 * (old.any(0)), old.sum(0) - links.sum(0)) - 1
            cc = label(z, background=-1, connectivity=1).astype("int32")
            paths = np.pad(cc, 1)[
                1 + y + directions[::2, 0, None], 1 + x + directions[::2, 1, None]
            ]
            best = np.full(len(y), -0.01)
            put = here.copy()
            for goal in range(k):
                same = adj == goal
                # Count distinct pre-existing components of this colour that would meet at the cell.
                distinct = np.zeros(len(y), "int32")
                for i in range(4):
                    distinct += same[i] & (
                        ~np.any((paths[:i] == paths[i]) & same[:i], axis=0)
                    )
                after = 1 - distinct
                loss = (src - med[goal]) ** 2 - (src - med[here]) ** 2
                change = (
                    loss
                    + region_cost * (before + after)
                    + (0.035 * region_cost) * (old.sum(0) - same.sum(0))
                )
                yes = (goal != here) & same.any(0) & (change < best)
                best[yes] = change[yes]
                put[yes] = goal
            edits += np.count_nonzero(put != here)
            z[y, x] = put
        if edits == 0:
            break
    return z


def lattice_edit_cost(grid):
    """Price the face count and the number of turns within each connected face."""
    regions = label(grid, background=-1, connectivity=1)
    n = int(regions.max())
    # Count convex and concave turns, including interior holes. A winding face
    # may have thousands of corners even if it counts as one object in the SVG.
    frame = np.pad(regions, 1)
    quadrants = (frame[:-1, :-1], frame[:-1, 1:], frame[1:, 1:], frame[1:, :-1])
    bends = np.zeros(n + 1)
    for j, a in enumerate(quadrants):
        prev, following, opposite = (
            quadrants[j - 1],
            quadrants[(j + 1) % 4],
            quadrants[(j + 2) % 4],
        )
        turn = ((a != prev) & (a != following)) | (
            (a == prev) & (a == following) & (a != opposite)
        )
        bends += np.bincount(a[turn], minlength=n + 1)
    # Above 32 turns, a further 32 costs one object's allowance; grow the cost
    # quadratically so that a single complex contour cannot dominate the drawing.
    excess = np.maximum(0.0, bends[1:] / 32.0 - 1.0)
    return n + excess @ excess


def lattice_partition(rgb, patch, scale):
    """Rate-distortion choice on the measured patch lattice, at native coordinates."""
    cx, cy = patch.geometry
    w = np.diff(cx)
    h = np.diff(cy)
    area = h[:, None] * w
    if area.size > 70000:
        return None

    def up(grid):
        return np.repeat(np.repeat(grid, h, axis=0), w, axis=1)

    # A literal grid of solid swatches can carry categorical information.
    # Keep its exact paints when there is a compact indexed representation.
    sampled = rgb[cy[:-1, None], cx[None, :-1]]
    if np.array_equal(up(sampled), rgb):
        paints, ids = np.unique(sampled.reshape(-1, 3), axis=0, return_inverse=True)
        if len(paints) <= 256:
            cells = ids.reshape(area.shape)
            return (
                np.repeat(np.repeat(cells, h * scale, axis=0), w * scale, axis=1),
                paints,
            )
    means = (
        np.add.reduceat(
            np.add.reduceat(rgb.astype("f"), cy[:-1], axis=0), cx[:-1], axis=1
        )
        / area[:, :, None]
    )
    values = (
        np.add.reduceat(np.add.reduceat(patch.field, cy[:-1], axis=0), cx[:-1], axis=1)
        / area
    )
    order = np.arange(area.size, dtype="int32").reshape(area.shape) + 1
    # Test both threshold topology and agglomeration. Join cost is the colour
    # error introduced by a merge relative to the length of boundary released.
    options = []
    for blur in (0.0, 0.44, 0.65):
        sm = values if not blur else cv2.GaussianBlur(values, (0, 0), blur)
        for k in (2, 3, 5, 8):
            levels = scalar_levels(sm, k)
            if levels is not None:
                g = label(np.searchsorted(levels, sm), background=-1, connectivity=1)
                options.append((g, []))
                if k <= 5:
                    options.append(
                        saddle_components(np.searchsorted(levels, sm), values)
                    )
    for frac in (0.022, 0.036, 0.055, 0.080, 0.11, 0.16, 0.23, 0.33, 0.5):
        target = max(3, round(area.size * frac))
        reg, _, _ = merge_rd(
            order, means, int(order.max()), target=target, shape_alpha=0.72
        )
        options.append((reg, []))
    for k in (3, 4, 6):
        lv = scalar_levels(values, k)
        if lv is not None:
            for price in (0.34, 1.1, 3.1):
                tiers = topology_labels(values, lv, price * np.var(values))
                options.append((label(tiers, background=-1, connectivity=1), []))
                options.append(saddle_components(tiers, values))

    def local_stats(array):
        array = array.astype("f")
        m = cv2.blur(array, (7, 7))
        return array, m, np.maximum(0, cv2.blur(array**2, (7, 7)) - m * m)

    src, mu, variance = local_stats(rgb)
    jump_strength = np.mean(np.abs(np.diff(values, axis=1))) + np.mean(
        np.abs(np.diff(values, axis=0))
    )
    density = float(np.clip(jump_strength / (1.65 * max(1.0, values.std())), 0, 1))
    best = None
    for reg, bridges in options:
        native = up(reg)
        remap, pal = field_palette(rgb, native, 24)
        g = remap[reg]
        pred = pal[g].astype(float)
        # Evaluated on cell means; within-cell loss is constant for every
        # constant-paint reconstruction of the same lattice.
        error = np.sqrt(
            np.sum(area[:, :, None] * (means - pred) ** 2) / (3 * area.sum())
        )
        counted = g
        if bridges:
            counted = np.repeat(np.repeat(g, 3, axis=0), 3, axis=1)
            for by, bx, dy, dx, sy, sx in bridges:
                counted[3 * (by + 1) - 1 + dy, 3 * (bx + 1) - 1 + dx] = g[
                    by + sy, bx + sx
                ]
        edit_cost = lattice_edit_cost(counted)
        perim = ((g[:, 1:] != g[:, :-1]) * h[:, None]).sum() + (
            (g[1:] != g[:-1]) * w
        ).sum()
        image, n_avg, n_var = local_stats(pal[remap[native]])
        cov = cv2.blur(src * image, (7, 7)) - mu * n_avg
        sim = np.mean(
            ((2 * mu * n_avg + 6.5025) / (mu * mu + n_avg * n_avg + 6.5025))
            * ((2 * cov + 58.5225) / (variance + n_var + 58.5225))
        )
        # Increase the object cost gradually where two-directional discontinuities
        # are dense. Colour-structure loss still constrains each tile decision.
        score = (
            0.65 * error
            + 27.0 * (1.0 - sim)
            + ((76.0 + 33.0 * density) * edit_cost + 0.42 * perim) / area.size
        )
        if best is None or score < best[0]:
            best = score, g, pal, bridges
    _, g, pal, bridges = best
    fine = np.repeat(np.repeat(g, h * scale, axis=0), w * scale, axis=1)
    for y, x, dy, dx, sy, sx in bridges:
        iy = cy[y + 1] * scale - 1 + dy
        ix = cx[x + 1] * scale - 1 + dx
        fine[iy, ix] = g[y + sy, x + sx]
    return fine, pal


def paint_field_regions(rgb, scale, spec):
    paper, regions = spec
    h, w = rgb.shape[:2]
    labels = np.zeros((scale * h, scale * w), "int32")
    colors = [paper]
    rigid = np.zeros(labels.shape, bool)
    for m in regions:
        x, y, X, Y = m.box
        image = rgb[y:Y, x:X]
        roi = labels[y * scale : Y * scale, x * scale : X * scale]
        if m.kind == "ink":
            high = cv2.resize(
                m.field, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
            )
            inside = high > 0.50
            if not inside.any() and m.field.max() >= 0.40:
                inside = high > 0.65 * m.field.max()
            if not inside.any():
                continue
            color = m.ink
            k = next(
                (i for i, c in enumerate(colors) if np.array_equal(c, color)), None
            )
            if k is None:
                k = len(colors)
                colors.append(color)
            roi[inside] = k
            continue
        if m.kind == "lattice":
            ans = lattice_partition(image, m, scale)
            if ans is None:
                return None
            g, pal = ans
            # The observed lattice owns sharp edges. Geometry is emitted only
            # at changes in direction, without rounding the measured cell corners.
            rigid[y * scale : Y * scale, x * scale : X * scale] = True
            roi[:] = len(colors) + g
            colors.extend(pal)
            continue
        mask = np.ones(image.shape[:2], bool) if m.mask is None else m.mask
        if m.kind == "field":
            field = cv2.GaussianBlur(m.field, (0, 0), 0.72)
        else:
            # Spacing in colour arc length preserves stops on a nonlinear RGB curve.
            stops = m.stops
            distances = np.r_[
                0.0, np.linalg.norm(np.diff(stops[:, 1:], axis=0), axis=1).cumsum()
            ]
            field = np.interp(m.field, stops[:, 0], distances).astype("f")
        options = []
        for k in (4, 6, 8, 12, 16, 24):
            levels = scalar_levels(field[mask], k)
            if levels is None:
                continue
            raw = np.searchsorted(levels, field).astype("int32")
            counted = label(np.where(mask, raw, -1), background=-1, connectivity=1)
            n = int(counted.max())
            cs = np.bincount(raw[mask], minlength=len(levels) + 1)
            pal = np.column_stack(
                [
                    np.bincount(raw[mask], weights=c[mask], minlength=len(cs))
                    / np.maximum(cs, 1)
                    for c in image.transpose(2, 0, 1)
                ]
            )
            error = np.mean(np.abs(pal[raw[mask]] - image[mask]))
            length = np.count_nonzero(raw[1:] != raw[:-1]) + np.count_nonzero(
                raw[:, 1:] != raw[:, :-1]
            )
            # Smooth two-dimensional bands are costly to edit. Stop adding
            # levels when the gain in measured channel error per new face is small.
            price = 12500.0 if m.kind == "field" else 1350.0
            score = error + (price * n + 7.0 * length) / max(1, mask.sum()) + 0.06 * k
            options.append((score, levels, pal))
        if not options:
            return None
        _, levels, pal = min(options, key=lambda q: q[0])
        fh = cv2.resize(field, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        coverage = (
            ramp_coverage(image, m, paper)
            if m.kind in ("linear", "radial")
            else mask.astype("f")
        )
        support = (
            cv2.resize(
                coverage, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC
            )
            > 0.5
        )
        roi[support] = len(colors) + np.searchsorted(levels, fh[support])
        colors.extend(np.rint(pal).clip(0, 255).astype("uint8"))
    palette, inverse = np.unique(np.array(colors, "uint8"), axis=0, return_inverse=True)
    return inverse[labels].astype(label_dtype(len(palette))), palette, rigid


def piecewise_svg(rgb, scale, spec, *, cover_insets=False):
    result = paint_field_regions(rgb, scale, spec)
    if result is None:
        return None
    labs, pal, rigid = result
    faces = label(labs, background=-1, connectivity=1).astype("int32")
    ids, first = np.unique(faces, return_index=True)
    n = int(faces.max())
    col = np.zeros((n + 1, 3), int)
    col[ids] = pal[labs.ravel()[first]]
    h, w = labs.shape
    network = []
    has_rigid = bool(rigid.any())
    for (r, l), u, v in edge_groups(faces):
        for seq in chains(u, v):
            yy, xx = np.divmod(seq, w + 1)
            P = np.column_stack((xx, yy)) / scale
            closed = seq[0] == seq[-1]
            hard = not r or (
                has_rigid
                and np.all(rigid[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)])
            )
            if hard:
                d = np.diff(P, axis=0)
                bend = np.any(d[1:] != d[:-1], axis=1)
                vertices = P[np.r_[True, bend, True]]
                curve = Curve(
                    tuple(vertices[0]), [("L", tuple(pt)) for pt in vertices[1:]]
                )
                if (
                    closed
                    and len(vertices) == 5
                    and np.all(np.ptp(vertices, axis=0) > 0)
                    and set(map(tuple, vertices[:-1]))
                    == {
                        (a, b)
                        for a in np.unique(vertices[:, 0])
                        for b in np.unique(vertices[:, 1])
                    }
                ):
                    lo = vertices.min(0)
                    dim = np.ptp(vertices, axis=0)
                    curve.primitive = (
                        "rect",
                        dict(x=lo[0], y=lo[1], width=dim[0], height=dim[1]),
                    )
            else:
                curve = fit_chain(P, closed, float(np.linalg.norm(col[r] - col[l])))
            network.append(
                (r, l, seq[0], seq[-1], curve, hard or curve.primitive is not None)
            )
    return draw_partition(
        w // scale,
        h // scale,
        n,
        col,
        np.ones(len(col)),
        network,
        False,
        solid_insets=True,
        cover_insets=cover_insets,
    )


def ramp_coverage(patch, mark, paper):
    """Recover coverage at a gradient shape's boundary from its fitted local paint."""
    colors = np.stack(
        [np.interp(mark.field, mark.stops[:, 0], ch) for ch in mark.stops[:, 1:].T],
        axis=-1,
    )
    delta = colors - paper.astype("f")
    alpha = ((patch.astype("f") - paper) * delta).sum(2) / np.maximum(
        1.0, (delta * delta).sum(2)
    )
    core = cv2.erode(
        mark.mask.astype("uint8"),
        np.ones((3, 3), "uint8"),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    ).astype(bool)
    return np.where(mark.mask, np.where(core, 1.0, alpha.clip(0, 1)), 0.0).astype("f")


def gradient_stops(t, colors, tolerance):
    """Simplify a piecewise-linear RGB profile while bounding the maximum stop error."""
    keep = [0, len(t) - 1]
    while len(keep) < len(t):
        fitted = np.stack(
            [np.interp(t, t[keep], col[keep]) for col in colors.T], axis=1
        )
        error = np.abs(fitted - colors).max(1)
        i = int(error.argmax())
        if error[i] <= tolerance:
            break
        keep = sorted([*keep, i])
    return np.column_stack([t[keep], colors[keep]])


def directional_paints(patch, field):
    """Fit at most three 1D colour profiles and validate on held-out spatial blocks.

    An additive scalar field can be expressed exactly by ordinary source-over
    linear gradients with constant layer opacity when their colour axes agree.
    """
    h, w = field.shape
    if min(h, w) < 24 or np.max(
        abs(cv2.GaussianBlur(field, (0, 0), 1.0) - field)
    ) > max(5.0, 0.10 * field.std()):
        return None
    yy, xx = np.indices(field.shape)
    stride = max(1, int(np.sqrt(field.size / 18000)))
    iy = yy[::stride, ::stride].ravel()
    ix = xx[::stride, ::stride].ravel()
    x = ix + 0.5
    y = iy + 0.5
    train = ((ix // 17 + 3 * (iy // 17)) % 7) != 0
    if min(train.sum(), (~train).sum()) < 32:
        return None
    target = field[iy, ix].astype(float)
    colors = patch[iy, ix].astype(float)
    A = np.column_stack([np.ones(train.sum()), target[train]])
    intercept, direction = np.linalg.lstsq(A, colors[train], rcond=None)[0]
    profiles = []

    # Refine the orientation which best explains the remaining source signal.
    def basis(angle):
        axis = np.array([np.cos(angle), np.sin(angle)])
        domain = np.array([0.0, w * axis[0], h * axis[1], w * axis[0] + h * axis[1]])
        lo, hi = float(domain.min()), float(domain.max())
        K = int(np.clip(np.ceil((hi - lo) / 9.0) + 1, 9, 65))
        coord = (x * axis[0] + y * axis[1] - lo) * (K - 1) / (hi - lo)
        slot = np.clip(coord.astype(int), 0, K - 2)
        frac = np.clip(coord - slot, 0, 1)
        return axis, lo, hi, K, slot, frac

    def score(angle, residual):
        axis, lo, hi, k, i, f = basis(angle)
        ix = i[train]
        fr = f[train]
        q = residual[train]
        hist = np.bincount(ix, weights=1 - fr, minlength=k) + np.bincount(
            ix + 1, weights=fr, minlength=k
        )
        weight = np.bincount(ix, weights=q * (1 - fr), minlength=k) + np.bincount(
            ix + 1, weights=q * fr, minlength=k
        )
        vals = weight / np.maximum(0.0001, hist)
        z = vals[i] * (1 - f) + vals[i + 1] * f
        return np.mean((q - z[train]) ** 2)

    def joint(selected):
        matrices = []
        profiles = []
        variables = []
        for a in selected:
            axis, lo, hi, k, i, f = basis(a)
            # Drop the redundant offset per added profile. All global offsets
            # reside in the independent intercept.
            row = np.arange(len(i))
            mat = sparse.coo_matrix(
                (np.r_[1 - f, f], (np.r_[row, row], np.r_[i, i + 1])), shape=(len(i), k)
            ).tocsr()
            matrices.append(mat[:, 1:])
            variables.append(k - 1)
            profiles.append((axis, lo, hi, k))
        design = sparse.hstack([np.ones((len(x), 1)), *matrices], format="csr")
        d = design[train]
        gram = (d.T @ d).toarray()
        # Neighbouring knot values should remain predictable in sparsely sampled corners.
        off = 1
        for count in variables:
            L = np.diff(np.eye(count + 1), n=2, axis=0)[:, 1:]
            gram[off : off + count, off : off + count] += 0.35 * (L.T @ L)
            off += count
        coeff = np.linalg.solve(gram + np.eye(len(gram)) * 0.0001, d.T @ target[train])
        values = np.split(coeff[1:], np.cumsum(variables)[:-1])
        return (
            design @ coeff,
            coeff[0],
            [(a, l, u, np.r_[0.0, vec]) for (a, l, u, _), vec in zip(profiles, values)],
        )

    angles = []
    fitted = np.full(len(x), target[train].mean())
    old = np.var(target[train])
    for _ in range(3):

        def separated(a):
            return all(abs(np.sin(a - b)) > 0.13 for b in angles)

        residual = target - fitted
        a = min(
            (a for a in np.arange(24) * np.pi / 24 if separated(a)),
            key=lambda a: score(a, residual),
        )
        a = min(
            (b for b in a + np.arange(-3, 4) * np.pi / 180 if separated(b)),
            key=lambda a: score(a, residual),
        )
        angles.append(a)
        fitted, base, profiles = joint(angles)
        err = np.mean((fitted[train] - target[train]) ** 2)
        validate = (intercept + fitted[~train, None] * direction) - colors[~train]
        if (
            np.mean(validate**2) ** 0.5 < max(1.5, 0.045 * colors[~train].std(0).mean())
            and np.quantile(np.max(abs(validate), axis=1), 0.98) < 6.0
        ):
            total = sum(float(np.ptp(z)) for _, _, _, z in profiles)
            if total < 12:
                return None
            bottom = base + sum(z.min() for _, _, _, z in profiles)
            cmin = intercept + bottom * direction
            cmax = cmin + total * direction
            if min(cmin.min(), cmax.min()) < -3 or max(cmin.max(), cmax.max()) > 258:
                return None
            result = []
            cumulative = 0.0
            for axis, lo, hi, z in profiles:
                span = np.ptp(z)
                cumulative += span
                mapped = cmin + ((z - z.min()) / max(1.0e-7, span))[:, None] * (
                    cmax - cmin
                )
                stops = gradient_stops(
                    np.linspace(0, 1, len(z)), mapped.clip(0, 255), 1.4
                )
                result.append(
                    ("linear", (lo, hi, *axis), stops, float(span / cumulative))
                )
            return result
        if err > 0.94 * old:
            break
        old = err
    return None


def native_field_svg(rgb, spec):
    """Return genuine editable SVG gradients only for source-validated spatial profiles."""
    paper, regions = spec
    h, w = rgb.shape[:2]
    coatings = []
    for mark in regions:
        x, y, X, Y = mark.box
        patch = rgb[y:Y, x:X]
        if mark.kind == "lattice":
            return None
        if mark.kind == "field":
            layers = directional_paints(patch, mark.field)
            if layers is None:
                return None
        elif mark.kind in ("linear", "radial"):
            layers = [(mark.kind, mark.geometry, mark.stops, 1.0)]
        else:
            layers = []
        coatings.append(layers)
    if not any(coatings):
        return None
    root = ET.Element(
        "svg", xmlns="http://www.w3.org/2000/svg", version="1.1", viewBox=f"0 0 {w} {h}"
    )
    defs = ET.SubElement(root, "defs")
    ET.SubElement(root, "rect", width=str(w), height=str(h), fill=to_hex(paper))
    serial = 0
    for mark, layers in zip(regions, coatings):
        x, y, X, Y = mark.box
        if mark.mask is None:
            tag = "rect"
            shape = dict(x=str(x), y=str(y), width=str(X - x), height=str(Y - y))
        else:
            coverage = (
                mark.field
                if mark.kind == "ink"
                else ramp_coverage(rgb[y:Y, x:X], mark, paper)
            )
            contours = find_contours(np.pad(coverage, 1), 0.5)
            if not contours:
                return None
            curves = []
            for contour in contours:
                points = contour[:, ::-1] + [x - 0.5, y - 0.5]
                if len(points) < 4:
                    continue
                curve = fit_chain(points, True, 110, measured=True, verify_corners=True)
                curves.append(curve)
            if not curves:
                return None
            tag = "path"
            shape = {
                "d": " ".join(c.data() + " Z" for c in curves),
                "fill-rule": "evenodd",
            }
            if (
                len(curves) == 1
                and curves[0].primitive
                and "transform" not in curves[0].primitive[1]
            ):
                tag, params = curves[0].primitive
                shape = {k: number(v) for k, v in params.items()}
        if not layers:
            ET.SubElement(root, tag, shape, fill=to_hex(mark.ink))
            continue
        for kind, params, stops, op in layers:
            serial += 1
            ident = f"paint-{serial}"
            lo, hi, a, b = params
            if kind == "linear":
                grad = ET.SubElement(
                    defs,
                    "linearGradient",
                    id=ident,
                    gradientUnits="userSpaceOnUse",
                    x1=number(x + lo * a),
                    y1=number(y + lo * b),
                    x2=number(x + hi * a),
                    y2=number(y + hi * b),
                )
            else:
                grad = ET.SubElement(
                    defs,
                    "radialGradient",
                    id=ident,
                    gradientUnits="userSpaceOnUse",
                    cx=number(x + a),
                    cy=number(y + b),
                    r=number(hi),
                )
            for t, *col in stops:
                at = t if kind == "linear" else (lo + (hi - lo) * t) / hi
                ET.SubElement(
                    grad,
                    "stop",
                    offset=f"{at:.6f}",
                    attrib={"stop-color": to_hex(np.rint(col).clip(0, 255))},
                )
            el = ET.SubElement(root, tag, shape, fill=f"url(#{ident})")
            if op < 0.99999:
                el.set("fill-opacity", f"{op:.6f}")
    return root


def intrinsic_pitch(image):
    """Infer an integer pixel aperture; verify every source sample before decimation."""
    pixels = np.asarray(image)
    h, w = pixels.shape[:2]
    if min(h, w) < 24:
        return 1
    rows = pixels[:: max(1, h // 64)]
    cols = pixels[:, :: max(1, w // 64)]
    xx = np.flatnonzero(np.any(rows[:, 1:] != rows[:, :-1], axis=(0, 2))) + 1
    yy = np.flatnonzero(np.any(cols[1:] != cols[:-1], axis=(1, 2))) + 1
    if min(len(xx), len(yy)) < 4:
        return 1
    pitch = int(np.gcd.reduce(np.r_[w, h, xx, yy]))
    if pitch < 2 or min(w, h) // pitch < 12:
        return 1
    blocks = pixels.reshape(h // pitch, pitch, w // pitch, pitch, -1)
    if np.all(blocks == blocks[:, :1, :, :1, :]):
        return pitch
    return 1


# Nominal area before integer rounding; an explicit sampling budget is a strict limit.
AUTO_CANVAS_PIXELS = 2_949_120
DEFAULT_WORK_PIXELS = AUTO_CANVAS_PIXELS


def budget_canvas(size, pixels):
    """Fit a nominal pixel area, rounding the long axis before restoring the aspect."""
    width, height = size
    if pixels < 1:
        raise ValueError("Expected a positive canvas pixel target")
    if width * height <= pixels:
        return size
    long_side, short_side = max(size), min(size)
    # A one-pixel short side can limit the long side before the area scale does.
    scaled_long = min(pixels, int((pixels * long_side / short_side) ** 0.5 + 0.5))
    scaled_short = max(1, (scaled_long * short_side + long_side // 2) // long_side)
    return (scaled_long, scaled_short) if width >= height else (scaled_short, scaled_long)


def automatic_canvas(image, pixels=AUTO_CANVAS_PIXELS, diagnostics=None):
    """Use the encoded dimensions of the submitted image for the exported artboard."""
    if diagnostics is not None:
        diagnostics["canvas_reason"] = (
            "source" if image.width * image.height <= pixels else "area-budget"
        )
    return budget_canvas(image.size, pixels)


def parse_canvas(value):
    if value in ("auto", "work"):
        return value
    if isinstance(value, tuple) and len(value) == 2:
        if all(isinstance(n, int) and n > 0 for n in value):
            return value
    if isinstance(value, str):
        match = re.fullmatch(r"([1-9][0-9]*)[xX×]([1-9][0-9]*)", value)
        if match:
            return tuple(map(int, match.groups()))
    raise ValueError("Expected auto, work, or two positive integers such as 1536x1024")


def set_output_canvas(root, size, *, fit_aspect=None):
    """Transform visible shapes together; user-space clip paths and paints follow their owners."""
    if size is None:
        return root
    W, H = size
    w, h = map(float, root.get("viewBox").split()[-2:])
    if (w, h) == (W, H) and (fit_aspect is None or W * fit_aspect[1] == H * fit_aspect[0]):
        return root
    if fit_aspect is not None:
        sw, sh = fit_aspect
        scale = min(W / sw, H / sh)
        width, height = sw * scale, sh * scale
        transform = (
            f"translate({(W-width)/2:.10g} {(H-height)/2:.10g}) "
            f"scale({width/w:.10g} {height/h:.10g})"
        )
    else:
        transform = f"scale({W/w:.10g} {H/h:.10g})"
    if root.get("mask") == "url(#texture-opacity)":
        for mask in root.iter("mask"):
            if mask.get("id") == "texture-opacity":
                mask.set("width", str(W))
                mask.set("height", str(H))
                for child in mask:
                    child.set(
                        "transform",
                        (transform + " " + child.get("transform", "")).rstrip(),
                    )
    for child in root:
        if child.tag.rsplit("}", 1)[-1] not in ("defs", "clipPath"):
            child.set(
                "transform", (transform + " " + child.get("transform", "")).rstrip()
            )
    root.set("viewBox", f"0.00 0.00 {W:.2f} {H:.2f}")
    return root


def restore_visible_detail(root, rgb, protected, diagnostics=None):
    """Restore coherent contrast that a compact flat partition failed to explain.

    Each accepted patch is one connected, selectable ink object. The actual
    composite must improve both luminance structure and RGB error.
    """
    h, w = rgb.shape[:2]
    render = rendered_rgb(root, w, h)
    err, wt, grad, ss, mae = reconstruction_terms(rgb, render)
    gr = lambda f: cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
    src = rgb.astype("f")
    y = gr(src)
    dy = gr(err)
    mu = cv2.blur(y, (7, 7))
    var = np.maximum(0, cv2.blur(y * y, (7, 7)) - mu * mu)
    low = cv2.GaussianBlur(dy, (0, 0), 3.3)
    high = y - cv2.GaussianBlur(y, (0, 0), 2.3)
    sigma = np.sqrt(65 + var)
    face_num = sum(e.get("fill", "").startswith("#") for e in root)
    if face_num < 12:
        return root
    rate = float(np.clip(0.38 * (1 - ss) / 0.15 - 0.045, 0.035, 0.36))
    ban = np.zeros((h, w), bool)
    if protected:
        pins = ET.Element(
            "svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {w} {h}"
        )
        for _, c in protected:
            if c.commands:
                ET.SubElement(pins, "path", d=c.data() + " Z", fill="#000000")
        ban = cv2.dilate(
            (rendered_rgb(pins, w, h)[:, :, 0] < 250).astype("uint8"), None
        ).astype(bool)
    colors = np.unique(
        np.asarray(
            [
                [int(e.get("fill")[i : i + 2], 16) for i in (1, 3, 5)]
                for e in root
                if e.get("fill", "").startswith("#")
            ]
        ),
        axis=0,
    )
    palette_tree = cKDTree(colors)
    extra = []
    extra_limit = min(24, round(len(colors) * 0.14))

    merit = []
    for sign in (1, -1):
        signal = sign * (dy - 0.42 * low) / (5.5 + 0.32 * sigma)
        for thresh in (0.80, 1.40, 2.15):
            mask = (signal > thresh) & (sign * high > 1.1) & ~ban
            n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"), 8)
            for j in 1 + np.flatnonzero((stats[1:, 4] >= 3) & (stats[1:, 4] <= 1100)):
                x, y0, bw, bh, area = stats[j]
                x = int(x)
                y0 = int(y0)
                if bw * bh > 8000 or max(bw, bh) > 220:
                    continue
                x0 = max(0, x - 2)
                Y = max(0, y0 - 2)
                x1 = min(w, x + bw + 2)
                Y1 = min(h, y0 + bh + 2)
                sl = np.s_[Y:Y1, x0:x1]
                m = lab[sl] == j
                val = signal[sl][m]
                top = m & (signal[sl] >= np.quantile(val, 0.60))
                ink = np.median(src[sl][top], axis=0)
                direction = ink - render[sl]
                power = (direction**2).sum(2)
                mixed = np.clip(
                    (err[sl] * direction).sum(2) / np.maximum(1.0, power), 0, 1
                )
                # Extend to the observed half-coverage boundary, outside the threshold-selected core.
                near = cv2.dilate(m.astype("uint8"), None) > 0
                mixed = np.where(near & ~ban[sl], mixed, 0)
                hard = mixed > 0.48
                if np.sum(hard & m) < area * 0.65:
                    continue
                alpha = np.clip((mixed - 0.30) / 0.40, 0, 1)
                step = direction * alpha[:, :, None]
                stepy = gr(step)
                # Fractional improvement in luminance structure plus actual RGB error.
                quality = (2 * dy[sl] * stepy - stepy**2) / (
                    128 + var[sl]
                ) + 0.006 * (abs(err[sl]) - abs(err[sl] - step)).mean(2)
                gain = quality.sum()
                if gain <= max(1.6, 0.09 * area):
                    continue
                boundary = hard & ~cv2.erode(hard.astype("uint8"), None).astype(bool)
                cost = 1.0 + 0.034 * boundary.sum()
                merit.append((gain / cost, sl, mixed, ink, hard))
    original_length = len(root)
    merit.sort(key=lambda z: z[0], reverse=True)
    taken = np.zeros((h, w), bool)
    added = 0
    for rank, sl, a, ink, hard in merit:
        if (taken[sl] & hard).sum() > hard.sum() * 0.08:
            continue
        if cv2.connectedComponents(hard.astype("uint8"), connectivity=4)[0] != 2:
            continue
        loops = find_contours(np.pad(a, 1), 0.5)
        if not loops or len(loops) > 2:
            continue
        curves = []
        for c in loops:
            if len(c) < 4:
                continue
            p = c[:, ::-1] + np.array([sl[1].start - 0.5, sl[0].start - 0.5])
            geom = fit_chain(p, True, 95, measured=True, verify_corners=True)
            curves.append(geom)
        if not curves:
            continue
        dist, idx = palette_tree.query(ink)
        pigment = colors[idx]
        if dist > 12 and extra:
            ds = np.linalg.norm(np.asarray(extra) - ink, axis=1)
            j = int(ds.argmin())
            if ds[j] < dist:
                dist = ds[j]
                pigment = extra[j]
        if dist > 18 and len(extra) < extra_limit:
            pigment = np.rint(ink).clip(0, 255).astype("uint8")
            extra.append(pigment)
        step = (pigment - render[sl]) * hard[:, :, None]
        if abs(err[sl] - step).sum() >= abs(err[sl]).sum():
            continue
        color = to_hex(pigment)
        if len(curves) == 1 and curves[0].primitive is not None:
            tag, attrs = curves[0].primitive
            ET.SubElement(
                root,
                tag,
                fill=color,
                attrib={
                    k: z if isinstance(z, str) else number(z) for k, z in attrs.items()
                },
            )
        else:
            ET.SubElement(
                root,
                "path",
                fill=color,
                d=" ".join(c.data() + " Z" for c in curves),
                attrib={"fill-rule": "evenodd"},
            )
        taken[sl] |= hard
        added += 1
        if added >= max(2, round(rate * face_num)):
            break
    if added:
        _, _, _, newss, newmae = reconstruction_terms(rgb, rendered_rgb(root, w, h))
        if newss < ss or newmae >= mae:
            del root[original_length:]
            added = 0
    if diagnostics is not None:
        diagnostics["residual_fills"] = added
    return root


def narrow_image_model(rgb, alpha=None):
    """Select a sparse ink or a distributed narrow-colour texture from PNG samples."""
    h, w = rgb.shape[:2]
    if min(h, w) < 34:
        return None
    step = max(1, int(np.sqrt(h * w / 48000)))
    pixels = rgb[::step, ::step].reshape(-1, 3).astype(float)
    if alpha is not None:
        a = alpha[::step, ::step].ravel()
        transparent = np.mean(a < 3) > 0.63 and np.count_nonzero(a >= 20) >= 5
        if transparent:
            inside = a >= np.quantile(a[a >= 20], 0.55)
            paint = np.median(pixels[inside], axis=0)
            if np.quantile(np.linalg.norm(pixels[inside] - paint, axis=1), 0.9) > 9:
                return None
            field = alpha.astype("f") / max(1.0, float(np.quantile(a[a > 0], 0.99)))
            broad = cv2.erode(field, np.ones((5, 5), "uint8"))
            if (broad > 0.4).sum() > 0.045 * max(1, (field > 0.26).sum()):
                return None
            return dict(
                kind="ink",
                transparent=True,
                paper=None,
                ink=paint,
                coverage=field,
                peak=min(1.0, float(np.quantile(a[a > 0], 0.99)) / 255),
            )
        if np.mean(a < 175) > 0.012 or np.mean(a < 12) > 0.001:
            return None
    eigen, axes = np.linalg.eigh(np.cov(pixels.T))
    total = float(eigen.sum())
    axis = axes[:, -1]
    if total < 85:
        return None
    fraction = eigen[-1] / total
    orth = np.sqrt(max(0.0, eigen[0] + eigen[1]))
    if fraction < 0.80 or orth > 25:
        return None
    if axis.sum() < 0:
        axis = -axis
    z = pixels @ axis
    if fraction > 0.993:
        hist, bins = np.histogram(z, bins=48)
        i = int(hist.argmax())
        paper = np.median(pixels[(z >= bins[i]) & (z <= bins[i + 1])], axis=0)
        t = (pixels - paper) @ axis
        if -np.quantile(t, 0.005) > np.quantile(t, 0.995):
            axis_ink = -axis
            t = -t
        else:
            axis_ink = axis
        peak = np.quantile(t, 0.995)
        if peak > 34 and np.mean(np.abs(t) < max(5.0, 0.055 * peak)) > 0.57:
            coverage = np.clip(((rgb - paper) @ axis_ink / peak).astype("f"), 0, 1.7)
            broad = cv2.erode(coverage, np.ones((5, 5), "uint8"))
            if (broad > 0.32).sum() <= 0.065 * max(1, (coverage > 0.25).sum()):
                return dict(
                    kind="ink",
                    transparent=False,
                    paper=paper,
                    ink=paper + axis_ink * peak,
                    coverage=coverage,
                    peak=1.0,
                )
    # A coloured background plus a few isolated marks must not be treated like
    # a field of texture merely because its global PCA is nearly rank one.
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype("f")

    def local_std(channel):
        mean = cv2.blur(channel, (7, 7))
        return np.sqrt(
            np.maximum(0.0, cv2.blur(channel * channel, (7, 7)) - mean * mean)
        )

    # A narrow colour line can carry a detailed texture even at constant luma.
    tone = (rgb @ axis.astype("f") / np.sqrt(3.0)).astype("f")
    contrast = np.maximum(local_std(gray), local_std(tone))
    active = contrast[::step, ::step] > 5.0
    if (
        active.mean() < 0.65
        or np.mean(
            cv2.resize(active.astype("f"), (8, 8), interpolation=cv2.INTER_AREA) > 0.25
        )
        < 0.75
    ):
        return None
    return dict(
        kind="texture",
        axis=axis.astype("f"),
        variance_fraction=float(fraction),
        orthogonal_rms=float(orth),
        local_contrast=float(contrast.mean()),
    )


def tone_coordinate(rgb, model):
    # A slowly varying illumination can coexist with faint high-frequency
    # pigment. Use local contrast for geometry; all paint estimates stay in RGB.
    field = (rgb @ model["axis"] / np.sqrt(3.0)).astype("f")
    mean = cv2.GaussianBlur(field, (0, 0), 10.0)
    std = np.sqrt(
        np.maximum(0.0, cv2.GaussianBlur(field * field, (0, 0), 10.0) - mean * mean)
    )
    strength = float(np.clip(model["orthogonal_rms"] / 58.0, 0.08, 0.34))
    centered = (field - mean) * np.clip(np.std(field) / (std + 7.0), 0.45, 2.4)
    return (
        (1 - strength) * field + strength * (np.median(field[::3, ::3]) + centered)
    ).astype("f")


def tone_cuts(field, k):
    data = field[
        :: max(1, int(np.sqrt(field.size / 150000))),
        :: max(1, int(np.sqrt(field.size / 150000))),
    ].ravel()
    centers = np.quantile(data, np.linspace(0.02, 0.98, k))
    for _ in range(12):
        ix = np.searchsorted((centers[1:] + centers[:-1]) * 0.5, data)
        count = np.bincount(ix, minlength=k)
        new = np.divide(
            np.bincount(ix, weights=data, minlength=k),
            count,
            out=centers.copy(),
            where=count > 0,
        )
        if np.max(abs(new - centers)) < 0.02:
            break
        centers = new
    return np.unique((centers[1:] + centers[:-1]) * 0.5)


def tone_passes(cuts, base):
    for j in range(base - 1, -1, -1):
        yield j, False, cuts[j]
    for j in range(base + 1, len(cuts) + 1):
        yield j, True, cuts[j - 1]


def texture_trial(tile, field, cuts, base, min_area):
    """Estimate colour error on held-out pixels and price actual connected components."""
    h, w = field.shape
    fine = cv2.resize(field, None, fx=2, fy=2, interpolation=cv2.INTER_LINEAR)
    own = np.zeros(fine.shape, "int32")
    next_id = 1
    count = 1.0
    length = 0.0
    for _, above, cut in tone_passes(cuts, base):
        mask = fine > cut if above else fine < cut
        _, cc, stats, _ = cv2.connectedComponentsWithStats(
            mask.astype("uint8"), connectivity=8
        )
        active = np.flatnonzero(stats[1:, cv2.CC_STAT_AREA] >= 4 * min_area) + 1
        if not len(active):
            continue
        x, y, bw, bh, _ = stats[active].T
        interior = (x > 0) & (x + bw < 2 * w) & (y > 0) & (y + bh < 2 * h)
        count += interior.sum() + 0.20 * (~interior).sum()
        mapping = np.zeros(len(stats), "int32")
        mapping[active] = np.arange(next_id, next_id + len(active))
        next_id += len(active)
        paint = mapping[cc]
        risk = paint > 0
        length += 0.4 * (
            np.count_nonzero(risk[1:] != risk[:-1])
            + np.count_nonzero(risk[:, 1:] != risk[:, :-1])
        )
        own[risk] = paint[risk]
    yy, xx = np.indices((h, w))
    train = ((xx // 3 + 2 * (yy // 3)) % 5) != 0
    ids = [own[j::2, i::2] for j, i in ((0, 0), (0, 1), (1, 0), (1, 1))]

    def accumulate(x):
        return sum(
            np.bincount(q.ravel(), weights=x.ravel(), minlength=next_id) for q in ids
        )

    area = accumulate(train.astype("f"))
    rgb = np.column_stack(
        [accumulate(c * train) for c in tile.transpose(2, 0, 1)]
    ) / np.maximum(1, area[:, None])
    # Small faces sometimes lie entirely in a held-out block. The known
    # training-set mean of the nearest scalar band is a conservative estimate.
    if np.any(area < 1):
        bins = np.searchsorted(cuts, field)
        centers = np.array(
            [
                (
                    tile[train & (bins == k)].mean(0)
                    if np.any(train & (bins == k))
                    else tile[train].mean(0)
                )
                for k in range(len(cuts) + 1)
            ]
        )
        tone = accumulate(field) / np.maximum(1, accumulate(np.ones_like(field)))
        rgb[area < 1] = centers[np.searchsorted(cuts, tone[area < 1])]
    pred = sum(rgb[q] for q in ids) * 0.25
    gray = cv2.cvtColor(tile, cv2.COLOR_RGB2GRAY).astype("f")
    out = cv2.cvtColor(pred.astype("f"), cv2.COLOR_RGB2GRAY)
    a = cv2.blur(gray, (7, 7))
    b = cv2.blur(out, (7, 7))
    av = cv2.blur(gray**2, (7, 7)) - a * a
    bv = cv2.blur(out**2, (7, 7)) - b * b
    cov = cv2.blur(gray * out, (7, 7)) - a * b
    sim = (
        (2 * a * b + 6.5025)
        / (a * a + b * b + 6.5025)
        * (2 * cov + 58.5225)
        / (np.maximum(0, av) + np.maximum(0, bv) + 58.5225)
    )
    test = ~train[3:-3, 3:-3]
    err = np.abs(pred[3:-3, 3:-3] - tile[3:-3, 3:-3])[test].mean()
    return (
        float(err),
        float(sim[3:-3, 3:-3][test].mean()),
        count / (w * h),
        length / (w * h),
    )


def choose_tone_geometry(rgb, field, model):
    h, w = field.shape
    side = min(78, h, w)
    # Every proposal sees the same set of spatially separated patches.
    ys = np.unique(np.linspace(0, h - side, 3, dtype=int))
    xs = np.unique(np.linspace(0, w - side, 4, dtype=int))
    locations = [np.s_[y : y + side, x : x + side] for y in ys for x in xs]
    center = np.median(field[::3, ::3])
    trials = []
    for sigma in (0.46, 0.78):
        sm = cv2.GaussianBlur(field, (0, 0), sigma)
        for k in (3, 4, 5, 6, 8):
            cuts = tone_cuts(sm, k)
            base = np.searchsorted(cuts, center)
            if not len(cuts):
                continue
            for minimum in (5.0, 11.0, 24.0, 46.0):
                q = np.mean(
                    [
                        texture_trial(rgb[sl], sm[sl], cuts, base, minimum)
                        for sl in locations
                    ],
                    axis=0,
                )
                err, ss, rate, length = q
                complexity = (
                    530.0
                    + 350.0 * np.clip((16.0 - model["local_contrast"]) / 10.0, 0.0, 1.0)
                ) * rate + 2.4 * length
                loss = (
                    err
                    + (16.0 + 0.45 * model["local_contrast"]) * (1 - ss)
                    + complexity
                )
                trials.append((loss, k, sigma, minimum, rate, err, ss))
    if not trials:
        return []
    first = min(trials)
    lower = [trial for trial in trials if trial[4] <= 0.65 * first[4]]
    return [first, min(lower)] if lower else [first]


def tone_curve(path, tolerance):
    """Interpolate simplified level-line knots with bounded tangents and sharp corners."""
    p = cv2.approxPolyDP(path.astype("f"), tolerance, True).reshape(-1, 2)
    if len(p) < 3:
        return ""
    prev = p - np.roll(p, 1, axis=0)
    nxt = np.roll(p, -1, axis=0) - p
    lp = np.linalg.norm(prev, axis=1)
    ln = np.linalg.norm(nxt, axis=1)
    a = prev / np.maximum(1.0e-6, lp[:, None])
    b = nxt / np.maximum(1.0e-6, ln[:, None])
    tangent = a + b
    tangent /= np.maximum(1.0e-6, np.linalg.norm(tangent, axis=1)[:, None])
    sharp = (a * b).sum(1) < -0.12
    first = np.where(sharp, 0, np.minimum(ln, 1.5 * lp) / 3)
    last = np.where(sharp, 0, np.minimum(lp, 1.5 * ln) / 3)
    u = p + tangent * first[:, None]
    v = np.roll(p - tangent * last[:, None], -1, axis=0)
    end = np.roll(p, -1, axis=0)
    h0 = (u[:, 0] - p[:, 0]) * b[:, 1] - (u[:, 1] - p[:, 1]) * b[:, 0]
    h1 = (end[:, 0] - v[:, 0]) * b[:, 1] - (end[:, 1] - v[:, 1]) * b[:, 0]
    commands = [f"M{p[0,0]:.2f} {p[0,1]:.2f}"]
    for j, (x, y) in enumerate(end):
        if max(abs(h0[j]), abs(h1[j])) < 0.13:
            commands.append(f"L{x:.2f} {y:.2f}")
        else:
            commands.append(
                f"C{u[j,0]:.2f} {u[j,1]:.2f} {v[j,0]:.2f} {v[j,1]:.2f} {x:.2f} {y:.2f}"
            )
    commands.append("Z")
    return " ".join(commands)


def bounded_tone_shapes(smooth, cut, above, minimum, tolerance=0.47):
    """Split unusually complex contours at quiet cross sections of the scalar field.

    Both pieces sample the same interpolant in a one-pixel collar. They retain
    a common paint key where they came from one connected source component.
    """
    import contourpy

    h, w = smooth.shape
    mask = np.uint8(smooth > cut if above else smooth < cut)
    _, components = cv2.connectedComponents(mask, connectivity=8)
    pending = [(0, 0, w, h)]
    while pending:
        x, y, X, Y = pending.pop()
        data = smooth[y:Y, x:X]
        # Set the value on a cut to the actual interpolation between the two
        # pixel centres; repeating the inner pixel would move the level line.
        ext = np.empty((Y - y + 2, X - x + 2), "f")
        ext[1:-1, 1:-1] = data
        ext[1:-1, 0] = (data[:, 0] + smooth[y:Y, max(0, x - 1)]) * 0.5
        ext[1:-1, -1] = (data[:, -1] + smooth[y:Y, min(w - 1, X)]) * 0.5
        ext[0, 1:-1] = (data[0] + smooth[max(0, y - 1), x:X]) * 0.5
        ext[-1, 1:-1] = (data[-1] + smooth[min(h - 1, Y), x:X]) * 0.5
        ext[0, 0] = (ext[0, 1] + ext[1, 0]) * 0.5
        ext[0, -1] = (ext[0, -2] + ext[1, -1]) * 0.5
        ext[-1, 0] = (ext[-2, 0] + ext[-1, 1]) * 0.5
        ext[-1, -1] = (ext[-2, -1] + ext[-1, -2]) * 0.5
        gen = contourpy.contour_generator(
            x=np.r_[float(x), np.arange(x, X) + 0.5, X],
            y=np.r_[float(y), np.arange(y, Y) + 0.5, Y],
            z=ext,
            fill_type="OuterOffset",
        )
        paths, groups = gen.filled(cut, np.inf) if above else gen.filled(-np.inf, cut)
        large = any(
            len(verts) > 1150 or len(rings) > 18 for verts, rings in zip(paths, groups)
        )
        if large and max(X - x, Y - y) > 30:
            vertical = X - x >= Y - y
            strip = mask[y:Y, x:X] if vertical else mask[y:Y, x:X].T
            length = strip.shape[1]
            lo = max(4, int(0.32 * length))
            hi = min(length - 4, int(0.68 * length))
            candidates = np.arange(lo, hi + 1)
            runs = (strip[1:, candidates] != strip[:-1, candidates]).sum(0)
            load = (
                0.10 * strip[:, candidates].sum(0)
                + runs
                + abs(candidates / length - 0.5) * 0.22 * strip.shape[0]
            )
            where = int(candidates[np.argmin(load)])
            if vertical:
                pending.extend(((x + where - 1, y, X, Y), (x, y, x + where + 1, Y)))
            else:
                pending.extend(((x, y + where - 1, X, Y), (x, y, X, y + where + 1)))
            continue
        for vertices, offsets in zip(paths, groups):
            rings = []
            for i, (u, v) in enumerate(itertools.pairwise(offsets)):
                curve = vertices[u : v - 1].astype("f")
                area = cv2.contourArea(curve)
                if i == 0 and area < minimum:
                    break
                if area >= minimum:
                    d = tone_curve(curve, tolerance)
                    if d:
                        rings.append(d)
                    elif i == 0:
                        break
            if not rings:
                continue
            key = None
            if (x, y, X, Y) != (0, 0, w, h):
                # Sample both sides of the first contour. Only the interior has
                # a nonzero label. Most isolated objects do not cross any split.
                p = vertices[: offsets[1] - 1]
                sample = p[:: max(1, len(p) // 32)]
                xx = np.clip(np.floor(sample[:, 0]).astype(int), 0, w - 1)
                yy = np.clip(np.floor(sample[:, 1]).astype(int), 0, h - 1)
                ids = components[yy, xx]
                ids = ids[ids > 0]
                if len(ids):
                    values, votes = np.unique(ids, return_counts=True)
                    key = int(values[votes.argmax()])
            yield " ".join(rings), key


def tone_geometry(rgb, field, k, sigma, minimum, *, tolerance=0.47):
    h, w = field.shape
    smooth = cv2.GaussianBlur(field, (0, 0), sigma)
    cuts = tone_cuts(smooth, k)
    bins = np.searchsorted(cuts, smooth)
    base = int(np.searchsorted(cuts, np.median(smooth[::3, ::3])))
    mass = np.bincount(bins.ravel(), minlength=len(cuts) + 1)
    means = np.column_stack(
        [
            np.bincount(bins.ravel(), weights=c.ravel(), minlength=len(mass))
            / np.maximum(1, mass)
            for c in rgb.transpose(2, 0, 1)
        ]
    )
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {w} {h}")
    ET.SubElement(root, "rect", width=str(w), height=str(h), fill=to_hex(means[base]))
    mapping = [0]
    serial = 1
    for index, above, cut in tone_passes(cuts, base):
        ink = to_hex(means[index])
        common = {}
        for data, key in bounded_tone_shapes(smooth, cut, above, minimum, tolerance):
            ET.SubElement(
                root, "path", d=data, fill=ink, attrib={"fill-rule": "evenodd"}
            )
            if key is None or key not in common:
                owner = serial
                serial += 1
                if key is not None:
                    common[key] = owner
            else:
                owner = common[key]
            mapping.append(owner)
    return root, np.asarray(mapping, dtype="int32")


def clustered_inks(target, weights, requested):
    """Weighted farthest-spread initialisation and Lloyd refinement in colour space."""
    if len(target) <= requested:
        return np.rint(target).clip(0, 255).astype("uint8")
    metric = np.sqrt([0.29, 0.53, 0.18])
    features = target * metric
    rng = np.random.default_rng(45267)
    centers = [features[weights.argmax()]]
    distance = np.sum((features - centers[0]) ** 2, axis=1)
    for _ in range(1, requested):
        probability = distance * weights
        if probability.max() < 1.0e-7:
            break
        center = features[rng.choice(len(features), p=probability / probability.sum())]
        centers.append(center)
        distance = np.minimum(distance, np.sum((features - center) ** 2, axis=1))
    centers = np.array(centers)
    for _ in range(12):
        groups = cKDTree(centers).query(features)[1]
        mass = np.bincount(groups, weights=weights, minlength=len(centers))
        used = mass > 0
        centers = np.column_stack(
            [
                np.bincount(groups, weights=weights * c, minlength=len(mass))[used]
                / mass[used]
                for c in features.T
            ]
        )
    assignment = cKDTree(centers).query(features)[1]
    return np.rint(centers[assignment] / metric).clip(0, 255).astype("uint8")


def fit_layer_paints(root, rgb, mapping, diagnostics, *, palette_cap=None):
    """Estimate separate RGBs on visible coverage, then pool them into shared inks."""
    h, w = rgb.shape[:2]
    faces = [e for e in root if e.get("fill", "").startswith("#")]
    n = int(mapping.max()) + 2
    _, first = np.unique(mapping, return_index=True)
    colors = np.array(
        [[0, 0, 0]]
        + [[int(faces[i].get("fill")[j : j + 2], 16) for j in (1, 3, 5)] for i in first]
    )
    ids = face_ownership(root, np.ones(len(faces) + 1), w, h, 2)
    if ids is None:
        return
    ids = np.r_[0, mapping + 1][ids]

    def push(x):
        return 0.25 * sum(
            np.bincount(ids[j::2, i::2].ravel(), weights=x.ravel(), minlength=n)
            for j, i in ((0, 0), (0, 1), (1, 0), (1, 1))
        )

    def set_inks(value):
        distinct, index = np.unique(value, axis=0, return_inverse=True)
        hexes = [to_hex(q) for q in distinct]
        for el, i in zip(faces, index[mapping]):
            el.set("fill", hexes[i])

    coarse = rendered_rgb(root, w, h)
    err, weights, grad, ss, mae = reconstruction_terms(rgb, coarse)
    if diagnostics is not None:
        diagnostics["band_initial_rgb_mae"] = mae
        diagnostics["band_initial_gray_ssim"] = ss
    mass = push(np.ones((h, w), "f"))
    sample = np.maximum(1.0, mass[1:]) ** 0.72
    for iteration in range(4):
        total = push(weights)
        residual = np.column_stack([push(c * weights) for c in err.transpose(2, 0, 1)])
        slope = push(grad)[:, None] * [0.299, 0.587, 0.114]
        den = np.maximum(0.5, total[:, None])

        def estimate(strength):
            return (
                colors + np.clip(1.05 * (residual + strength * slope) / den, -66, 66)
            ).clip(0, 255)

        target = estimate(320.0)
        if iteration == 0:
            # Choose the dictionary size on whole faces excluded from fitting.
            # Then refit that number of shared inks using every measured face.
            options = []
            values = target[1:]
            train = np.ones(len(values), bool)
            hold = np.random.default_rng(833).permutation(len(values))[
                : len(values) // 5
            ]
            train[hold] = False
            # Estimate the error left by independent region paints. An extra
            # palette colour should improve more than a fraction of that floor.
            correction = estimate(0.0) - colors
            projected = (
                sum(
                    correction[ids[dy::2, dx::2]]
                    for dy, dx in ((0, 0), (0, 1), (1, 0), (1, 1))
                )
                * 0.25
            )
            tolerance = float(
                np.clip(0.23 * np.sqrt(np.mean((err - projected) ** 2)), 2.0, 5.5)
            )
            del projected
            if len(hold) >= 5 and train.sum() > 4:
                sizes = (6, 10, 16, 24, 36, 52, 72, 100, 140)
                if palette_cap is not None:
                    sizes = sorted({min(k, palette_cap) for k in sizes})
                for k in sizes:
                    centroids = np.unique(
                        clustered_inks(values[train], sample[train], k), axis=0
                    )
                    dist = cKDTree(centroids).query(values[hold])[0]
                    loss = np.sqrt(np.average(dist**2, weights=sample[hold]) / 3.0)
                    options.append((float(loss), k))
                    if loss < tolerance or (
                        len(options) > 1 and options[-2][0] - loss < 0.3
                    ):
                        break
                limit = options[-1][1]
                if diagnostics is not None:
                    diagnostics.update(
                        palette_cv_curve=options, palette_error_floor=tolerance
                    )
            else:
                limit = min(8, len(values), palette_cap or 8)
        best = None
        best_score = ss - 0.013 * mae
        for strength in (0.0, 720.0):
            new = clustered_inks(estimate(strength)[1:], sample, limit)
            set_inks(new)
            probe = reconstruction_terms(rgb, rendered_rgb(root, w, h))
            utility = probe[3] - 0.013 * probe[4]
            if (
                utility > best_score + 1.0e-5
                and probe[4] <= mae + 0.10
                and probe[3] >= ss - 0.0006
            ):
                best = (new, probe)
                best_score = utility
        if best is None:
            set_inks(colors[1:])
            break
        new, (next_err, next_weights, next_grad, next_ss, next_mae) = best
        set_inks(new)
        colors = np.vstack(([0, 0, 0], new))
        err, weights, grad, ss, mae = (
            next_err,
            next_weights,
            next_grad,
            next_ss,
            next_mae,
        )
    if diagnostics is not None:
        diagnostics.update(
            band_colors=int(len(np.unique(colors[1:], axis=0))),
            band_fitted_rgb_mae=mae,
            band_fitted_gray_ssim=ss,
        )


def ink_trails(mask):
    """Trace the medial graph into real strokes, pairing tangent continuations at crossings."""
    from skimage.morphology import skeletonize

    sk = skeletonize(mask)
    ys, xs = np.where(sk)
    n = len(xs)
    if not n:
        return []
    idx = np.full(sk.shape, -1, "int32")
    idx[ys, xs] = np.arange(n)
    padded = np.pad(idx, 1, constant_values=-1)
    neighbors = np.full((n, 8), -1, "int32")
    for j, (dy, dx) in enumerate(((0, 1), (1, 0), (1, 1), (1, -1))):
        end = padded[ys + 1 + dy, xs + 1 + dx]
        valid = end >= 0
        # A diagonal link across an existing axial link would create a spurious triangle.
        if dx and dy:
            valid &= (padded[ys + 1 + dy, xs + 1] < 0) & (
                padded[ys + 1, xs + 1 + dx] < 0
            )
        a = np.flatnonzero(valid)
        b = end[valid]
        neighbors[a, j] = b
        neighbors[b, j + 4] = a
    degree = (neighbors >= 0).sum(1)
    direction_sum = np.where(neighbors >= 0, np.arange(8), 0).sum(1)
    points = np.column_stack((xs + 0.5, ys + 0.5))
    visited = np.zeros_like(neighbors, bool)
    chains = []

    def walk(start, direction):
        i = start
        sequence = [i]
        while not visited[i, direction]:
            nxt = neighbors[i, direction]
            reverse = (direction + 4) % 8
            visited[i, direction] = visited[nxt, reverse] = True
            sequence.append(nxt)
            if degree[nxt] != 2 or nxt == start:
                break
            i = nxt
            direction = direction_sum[nxt] - reverse
        return np.asarray(sequence, dtype="int32")

    for i in np.flatnonzero((degree > 0) & (degree != 2)):
        for j in np.flatnonzero((neighbors[i] >= 0) & ~visited[i]):
            if not visited[i, j]:
                chains.append(walk(i, j))
    for i, j in zip(*np.where((neighbors >= 0) & ~visited)):
        if not visited[i, j]:
            chains.append(walk(i, j))
    incident = defaultdict(list)
    continuation = {}
    for i, chain in enumerate(chains):
        for side, seq in enumerate((chain, chain[::-1])):
            a = seq[0]
            d = points[seq[min(len(seq) - 1, 7)]] - points[a]
            incident[int(a)].append((2 * i + side, d / max(0.001, np.linalg.norm(d))))
    for links in incident.values():
        options = sorted(
            (u @ v, a, b)
            for j, (a, u) in enumerate(links)
            for b, v in links[j + 1 :]
            if a // 2 != b // 2
        )
        for cosine, a, b in options:
            if cosine > -0.53:
                break
            if a not in continuation and b not in continuation:
                continuation[a] = b
                continuation[b] = a
    joined = []
    used = set()
    for start in itertools.chain(
        (i for i in range(2 * len(chains)) if i not in continuation),
        range(2 * len(chains)),
    ):
        if start // 2 in used:
            continue
        i = start
        pieces = []
        while i // 2 not in used:
            used.add(i // 2)
            p = chains[i // 2] if i % 2 == 0 else chains[i // 2][::-1]
            pieces.append(p if not pieces else p[1:])
            if (i ^ 1) not in continuation:
                break
            i = continuation[i ^ 1]
        trail = points[np.concatenate(pieces)]
        if len(trail) >= 3:
            joined.append(trail)
    return joined


def ink_profiles(points, coverage):
    """Recover subpixel centres and split only persistent changes of deposited ink."""
    offsets = np.arange(-2.8, 2.801, 0.35)
    smooth = ndi.gaussian_filter1d(points, 1.25, axis=0, mode="nearest")
    d = np.gradient(smooth, axis=0)
    norm = np.column_stack((-d[:, 1], d[:, 0]))
    norm /= np.maximum(0.001, np.linalg.norm(norm, axis=1))[:, None]

    def sample(p):
        pos = p[:, None, :] + norm[:, None, :] * offsets[None, :, None] - 0.5
        vals = cv2.remap(
            coverage,
            pos[:, :, 0].astype("f"),
            pos[:, :, 1].astype("f"),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        return np.maximum(
            0.0, vals - np.minimum(0.2, np.minimum(vals[:, 0], vals[:, -1]))[:, None]
        )

    profile = sample(points)
    shift = np.clip((profile @ offsets) / np.maximum(0.03, profile.sum(1)), -0.78, 0.78)
    points = points + norm * shift[:, None]
    profile = sample(points)
    mass = np.maximum(0.03, profile.sum(1)) * 0.35
    moment = (profile @ (offsets**2)) / np.maximum(0.03, profile.sum(1))
    spans = [(0, len(points))]
    while spans:
        lo, hi = spans.pop()
        if hi - lo < 3:
            continue
        p = points[lo:hi]
        m = mass[lo:hi]
        if len(m) >= 72:
            chunk = max(12, min(22, len(m) // 4))
            med = np.median(m[: len(m) // chunk * chunk].reshape(-1, chunk), axis=1)
            cut = int(np.argmax(abs(np.diff(med)))) + 1
            i = cut * chunk
            if (
                abs(med[cut] - med[cut - 1]) > max(0.38, 0.46 * np.median(m))
                and 4 < i < len(m) - 4
            ):
                spans.extend([(lo + i, hi), (lo, lo + i + 1)])
                continue
        yield p, float(np.median(m)), float(np.median(moment[lo:hi]))


def fit_stripe(points, coverage, mass, variance):
    """Fit width, normal displacement and pigment against the *native* pixel apertures."""
    if len(points) < 5:
        width = float(np.clip(np.sqrt(12 * max(0.03, variance - 0.31)), 0.45, 1.45))
        return points, width, mass / width
    q = np.unique(
        np.linspace(1, len(points) - 2, num=min(55, len(points) - 2)).astype(int)
    )
    smooth = ndi.gaussian_filter1d(points, 0.95, axis=0, mode="nearest")
    tangent = np.gradient(smooth, axis=0)
    tangent /= np.maximum(0.01, np.linalg.norm(tangent, axis=1))[:, None]
    normals = np.column_stack((-tangent[:, 1], tangent[:, 0]))
    yy, xx = np.mgrid[-2:3, -2:3]
    x = np.floor(points[q, 0, None]).astype(int) + xx.ravel()
    y = np.floor(points[q, 1, None]).astype(int) + yy.ravel()
    delta = np.stack(
        (x + 0.5 - points[q, 0, None], y + 0.5 - points[q, 1, None]), axis=-1
    )
    longitudinal = (delta * tangent[q, None, :]).sum(2)
    n = normals[q, None, :]
    d = (delta * n).sum(2)
    mask = (
        (abs(longitudinal) < 0.8)
        & (abs(d) < 2.25)
        & (x >= 0)
        & (x < coverage.shape[1])
        & (y >= 0)
        & (y < coverage.shape[0])
    )
    obs = coverage[y[mask], x[mask]]
    d = d[mask]
    direction = np.broadcast_to(n, delta.shape)[mask]
    if len(obs) < 6:
        return points, 1.0, mass
    a = np.max(abs(direction), axis=1)
    b = np.min(abs(direction), axis=1)
    half = (a + b) * 0.5
    inner = (a - b) * 0.5

    def cdf(u):
        z = abs(u)
        tail = np.maximum(0.0, half - z) ** 2 / np.maximum(0.0001, 2 * a * b)
        q = np.where(z < inner, 0.5 - z / np.maximum(0.01, a), tail)
        return np.where(u >= 0, 1 - q, q)

    def residual(par):
        width, offset, amp = par
        support = cdf(width * 0.5 - d + offset) - cdf(-width * 0.5 - d + offset)
        return np.r_[amp * support - obs, 0.045 * (width - 1), 0.045 * offset]

    initial = float(np.clip(np.sqrt(12 * max(0.03, variance - 0.30)), 0.55, 2.6))
    fit = least_squares(
        residual,
        [initial, 0.0, np.clip(mass / initial, 0.1, 1.8)],
        bounds=([0.33, -0.60, 0.08], [3.6, 0.60, 2.3]),
        loss="soft_l1",
        f_scale=0.13,
        max_nfev=10,
        ftol=0.001,
        xtol=0.001,
    )
    width, offset, amp = fit.x
    return points + offset * normals, float(width), float(amp)


def native_ink_svg(rgb, model):
    coverage = model["coverage"]
    h, w = coverage.shape
    factor = 2
    high = cv2.resize(
        coverage, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC
    )
    peak = cv2.dilate(high, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    paths = ink_trails((high > 0.155) & (high > 0.33 * peak))
    data = []
    for path in paths:
        p = path / factor
        dist = np.r_[0.0, np.linalg.norm(np.diff(p, axis=0), axis=1).cumsum()]
        if dist[-1] < 1.35:
            continue
        t = np.linspace(0, dist[-1], max(3, round(dist[-1]) + 1))
        p = np.column_stack([np.interp(t, dist, c) for c in p.T])
        # OpenCV remap uses 16-bit image sizes internally.
        for start in range(0, len(p) - 1, 8000):
            sub = p[start : start + 8001]
            if len(sub) < 3:
                continue
            for seg, mass, variance in ink_profiles(sub, coverage):
                seg, width, amp = fit_stripe(seg, coverage, mass, variance)
                closed = np.linalg.norm(seg[0] - seg[-1]) < 0.52
                if len(seg) > 7:
                    smooth = ndi.gaussian_filter1d(seg, 0.8, axis=0, mode="nearest")
                    smooth[[0, -1]] = seg[[0, -1]]
                    seg = smooth
                knots = cv2.approxPolyDP(seg.astype("f"), 0.245, closed).reshape(-1, 2)
                if len(knots) < 2:
                    continue
                path_data = (
                    "M"
                    + " L".join(f"{x:.2f} {y:.2f}" for x, y in knots)
                    + (" Z" if closed else "")
                )
                data.append((path_data, width, amp, max(1.0, len(seg) * width)))
    if not data:
        return None
    root = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {w} {h}")
    transparent = model["transparent"]
    amp = np.array([rec[2] for rec in data])
    weight = np.array([rec[3] for rec in data])
    if transparent:
        palette = np.tile(np.rint(model["ink"]).clip(0, 255), (len(data), 1))
    else:
        bg = model["paper"]
        ET.SubElement(root, "rect", width=str(w), height=str(h), fill=to_hex(bg))
        pigment = np.clip(bg + amp[:, None] * (model["ink"] - bg), 0, 255)
        k = int(np.clip(np.ptp(pigment, axis=0).max() / 6.0, 2, 40))
        palette = clustered_inks(pigment, np.sqrt(weight), k)
    for (d, width, a, _), ink in zip(data, palette):
        attrs = {
            "d": d,
            "fill": "none",
            "stroke": to_hex(ink),
            "stroke-width": f"{width:.2f}",
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
        }
        if transparent:
            opacity = np.clip(a * model["peak"], 0, 1)
            if opacity < 0.999:
                attrs["stroke-opacity"] = f"{opacity:.4f}"
        ET.SubElement(root, "path", attrs)
    return root


def chromatic_marks(root, rgb, axis):
    """Recover locally supported pigment changes perpendicular to the tone coordinate."""
    h, w = rgb.shape[:2]
    before = rendered_rgb(root, w, h)
    source = rgb.astype("f")
    residual = source - before
    perp = residual - (residual @ axis)[:, :, None] * axis
    sample = perp[::4, ::4].reshape(-1, 3)
    values, basis = np.linalg.eigh(np.cov(sample.T))
    if values[-1] < 14:
        return 0
    colors = np.unique(
        np.array(
            [
                [int(e.get("fill")[i : i + 2], 16) for i in (1, 3, 5)]
                for e in root
                if e.get("fill", "").startswith("#")
            ]
        ),
        axis=0,
    )
    tree = cKDTree(colors)
    proposals = []
    for direction in basis.T[-2:]:
        field = cv2.GaussianBlur((perp @ direction).astype("f"), (0, 0), 0.53)
        scale = float(np.std(field))
        if scale < 2.4:
            continue
        for sign in (-1.0, 1.0):
            cut = max(6.0, 1.30 * scale)
            score = sign * field
            _, cc, stats, _ = cv2.connectedComponentsWithStats(
                (score > cut).astype("uint8"), connectivity=8
            )
            for i in 1 + np.flatnonzero((stats[1:, 4] >= 5) & (stats[1:, 4] <= 2100)):
                x, y, bw, bh, area = stats[i]
                if bw * bh > 6500 or max(bw, bh) > 175:
                    continue
                x0 = max(0, x - 2)
                y0 = max(0, y - 2)
                sl = np.s_[y0 : min(h, y + bh + 2), x0 : min(w, x + bw + 2)]
                hit = cc[sl] == i
                ink = np.median(source[sl][hit], axis=0)
                delta = ink - before[sl]
                norm = (delta * delta).sum(2)
                cover = (delta * residual[sl]).sum(2) / np.maximum(1.0, norm)
                cover = np.where(
                    cv2.dilate(hit.astype("uint8"), None) > 0, cover.clip(0, 1), 0.0
                )
                mask = cover > 0.54
                if (mask & hit).sum() < 0.65 * area:
                    continue
                gain = (
                    abs(residual[sl]) - abs(residual[sl] - delta * cover[:, :, None])
                ).sum(2)
                benefit = gain[mask].sum() / 3.0
                if benefit < max(95, 1.5 * area):
                    continue
                proposals.append(
                    (benefit / (1.0 + 0.10 * (bw + bh)), sl, mask, cover, ink)
                )
    proposals.sort(key=lambda c: -c[0])
    initial = len(root)
    taken = np.zeros((h, w), bool)
    extra = []
    cap = max(3, min(24, len(colors) // 5))
    for gain, sl, mask, cover, ink in proposals:
        if (
            np.any(mask & taken[sl])
            or cv2.connectedComponents(mask.astype("uint8"), connectivity=4)[0] != 2
        ):
            continue
        dist, owner = tree.query(ink)
        paint = colors[owner]
        if extra:
            ds = np.linalg.norm(np.asarray(extra) - ink, axis=1)
            j = ds.argmin()
            if ds[j] < dist:
                dist = ds[j]
                paint = extra[j]
        if dist > 12 and len(extra) < cap:
            paint = np.rint(ink).clip(0, 255).astype("uint8")
            extra.append(paint)
        actual = abs(source[sl] - paint).mean(2)
        if np.sum((np.abs(residual[sl]).mean(2) - actual)[mask]) < 80:
            continue
        loops = find_contours(np.pad(cover, 1), 0.54)
        parts = []
        if not loops or len(loops) > 3:
            continue
        for c in loops:
            if len(c) >= 4:
                d = tone_curve(
                    c[:, ::-1] + [sl[1].start - 0.5, sl[0].start - 0.5], 0.34
                )
                if d:
                    parts.append(d)
        if not parts:
            continue
        ET.SubElement(
            root,
            "path",
            d=" ".join(parts),
            fill=to_hex(paint),
            attrib={"fill-rule": "evenodd"},
        )
        taken[sl] |= mask
        if len(root) - initial >= max(4, round(0.11 * initial)):
            break
    if len(root) > initial:
        after = rendered_rgb(root, w, h)
        _, _, _, s0, m0 = reconstruction_terms(rgb, before)
        _, _, _, s1, m1 = reconstruction_terms(rgb, after)
        if m1 >= m0 - 0.01 or s1 < s0 - 0.0004:
            del root[initial:]
    return len(root) - initial


def texture_opacity(root, alpha):
    """Preserve low-opacity islands without changing the colour mesh or baking a bitmap."""
    if alpha is None:
        return
    mean = float(alpha.mean())
    floor = int(alpha.min())
    if floor == 255:
        return
    if np.max(abs(alpha.astype("f") - mean)) <= 3.5:
        root.set("opacity", f"{mean/255:.6f}")
        return
    h, w = alpha.shape
    paper = int(np.median(alpha))
    defs = ET.Element("defs")
    root.insert(0, defs)
    mask = ET.SubElement(
        defs,
        "mask",
        id="texture-opacity",
        maskUnits="userSpaceOnUse",
        x="0",
        y="0",
        width=str(w),
        height=str(h),
    )
    ET.SubElement(mask, "rect", width=str(w), height=str(h), fill=to_hex([paper] * 3))
    field = alpha.astype("f")
    for sign in (-1, 1):
        excursion = sign * (field - paper)
        cuts = [
            x
            for x in (6.0, 14.0, 28.0, 52.0, 86.0, 132.0, 190.0, 236.0)
            if excursion.max() > x
        ]
        for j, cut in enumerate(cuts):
            sample = (excursion > cut) & (
                excursion <= (cuts[j + 1] if j + 1 < len(cuts) else 256)
            )
            if not np.any(sample):
                continue
            ink = int(np.median(alpha[sample]))
            for d, _ in bounded_tone_shapes(excursion, cut, True, 0.6, 0.32):
                ET.SubElement(
                    mask,
                    "path",
                    d=d,
                    fill=to_hex([ink] * 3),
                    attrib={"fill-rule": "evenodd"},
                )
    root.set("mask", "url(#texture-opacity)")


def texture_render_score(root, white, black, alpha, object_price):
    h, w = white.shape[:2]
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(root, encoding="unicode"), width=w, height=h
    )
    with Image.open(io.BytesIO(data)) as im:
        if im.size != (w, h):
            im = im.resize((w, h), Image.Resampling.LANCZOS)
        rgba = np.asarray(im.convert("RGBA")).astype("f")
    a = rgba[:, :, 3]
    rgb = rgba[:, :, :3] * (a[:, :, None] / 255.0)
    shown_white = np.rint(rgb + 255.0 - a[:, :, None]).clip(0, 255)
    _, _, _, ss, mae = reconstruction_terms(white, shown_white)
    rgb_sim = 0.0
    for target, actual in zip(white.transpose(2, 0, 1), shown_white.transpose(2, 0, 1)):
        x = target.astype("f")
        y = actual.astype("f")
        mx = cv2.blur(x, (7, 7))
        my = cv2.blur(y, (7, 7))
        vx = np.maximum(0.0, cv2.blur(x * x, (7, 7)) - mx * mx)
        vy = np.maximum(0.0, cv2.blur(y * y, (7, 7)) - my * my)
        cov = cv2.blur(x * y, (7, 7)) - mx * my
        rgb_sim += (
            float(
                np.mean(
                    (2 * mx * my + 6.5025)
                    / (mx * mx + my * my + 6.5025)
                    * (2 * cov + 58.5225)
                    / (vx + vy + 58.5225)
                )
            )
            / 3
        )
    black_mae = float(np.abs(np.rint(rgb) - black).mean())
    alpha_mae = float(np.abs(a - (255 if alpha is None else alpha)).mean())
    shape_count = 0
    seams = 0
    segments = 0
    rings = 0
    longest = 0
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag not in (
            "path",
            "rect",
            "circle",
            "ellipse",
            "polygon",
            "polyline",
            "line",
        ):
            continue
        d = el.get("d", "")
        n = sum(d.count(c) for c in "LQAC")
        longest = max(longest, n)
        segments += n
        rings += max(0, d.count("M") - 1)
        shape_count += int(el.get("fill", "").startswith(("#", "url(")))
        seams += int(el.get("stroke", "").startswith("#"))
    cost = (
        shape_count
        + 0.78 * seams
        + 0.32 * rings
        + 0.041 * segments
        + 0.07 * max(0, longest - 400)
    )
    price = (
        0.67 * mae
        + 0.33 * black_mae
        + 23 * (1 - ss)
        + 9 * (1 - rgb_sim)
        + 0.46 * alpha_mae
        + object_price * cost / (w * h)
    )
    return dict(
        gray_ssim=ss,
        rgb_ssim=rgb_sim,
        mae=mae,
        black_mae=black_mae,
        alpha_mae=alpha_mae,
        objects=shape_count + seams,
        commands=segments,
        longest=longest,
        price=float(price),
    )


def competing_texture(root, rgb, alpha, diagnostics):
    """Compare PNG-only models on both backgrounds; commit only a supported tradeoff."""
    h, w = rgb.shape[:2]
    model = narrow_image_model(rgb, alpha)
    if model is None:
        return root
    if model["kind"] == "ink" and min(w, h) < 48 and not model["transparent"]:
        return root
    if alpha is None:
        white = black = rgb
    else:
        black = np.rint(rgb.astype("f") * alpha[:, :, None] / 255.0).clip(0, 255)
        white = (black + 255 - alpha[:, :, None]).clip(0, 255).astype("uint8")
    # A second independently varying colour dimension needs its own objects
    # at equal luminance. Lower the simplification price as that measured
    # transverse spread exceeds a few visually distinguishable RGB levels.
    object_price = 630.0 / (1.0 + (model.get("orthogonal_rms", 0.0) / 20.0) ** 2)
    initial = texture_render_score(root, white, black, alpha, object_price)
    best, best_score, mode = root, initial, "baseline"
    trials = []
    winning = {}

    def consider(candidate, method, info, *, preserve_alpha=False):
        nonlocal best, best_score, mode, winning
        if candidate is None:
            return
        if not preserve_alpha and not model.get("transparent", False):
            texture_opacity(candidate, alpha)
        # tiny-skia can reject exceptional path geometry. The incumbent remains
        # usable when an alternate renderer cannot represent a proposed drawing.
        s = texture_render_score(candidate, white, black, alpha, object_price)
        trials.append(dict(method=method, **s, **info))
        if (
            s["price"] < best_score["price"]
            and s["gray_ssim"] >= initial["gray_ssim"] - 0.012
            and s["rgb_ssim"] >= initial["rgb_ssim"] - 0.014
            and s["mae"] <= initial["mae"] + 0.8
            and s["black_mae"] <= initial["black_mae"] + 0.9
            and s["alpha_mae"] <= initial["alpha_mae"] + 0.8
        ):
            best, best_score, mode, winning = candidate, s, method, info

    if model["kind"] == "ink":
        consider(native_ink_svg(rgb, model), "centerline-ink", {})
    else:
        field = tone_coordinate(rgb, model)
        for _, k, sigma, area, _, _, _ in choose_tone_geometry(rgb, field, model):
            candidate, mapping = tone_geometry(rgb, field, k, sigma, area)
            if len(candidate) < 2:
                continue
            info = dict(tone_levels=k, tone_sigma=sigma, minimum_area=area)
            fit_layer_paints(candidate, rgb, mapping, info)
            info["chromatic_marks"] = chromatic_marks(candidate, rgb, model["axis"])
            consider(candidate, "local-tone-paints", info)
        if mode == "baseline":
            # A single tone coordinate may miss intertwined pigments even when
            # it describes most of the variance. Reuse the existing boundaries
            # and fit only their paints before giving up on a narrow palette.
            from copy import deepcopy

            count = sum(e.get("fill", "").startswith("#") for e in root)
            if count >= 12:
                recolored = deepcopy(root)
                info = {}
                fit_layer_paints(
                    recolored, white, np.arange(count, dtype="int32"), info
                )
                consider(recolored, "texture-palette", info, preserve_alpha=True)
    if diagnostics is not None:
        diagnostics.update(
            texture_family=model["kind"],
            texture_incumbent=initial,
            texture_trials=trials,
        )
        if mode != "baseline":
            inks = {
                e.get(prop)
                for e in best
                for prop in ("fill", "stroke")
                if e.get(prop, "").startswith("#")
            }
            diagnostics.update(
                mode=mode, faces_budget=None, colors_budget=len(inks), **winning
            )
    return best


def compact_texture_candidate(rgb, alpha, model, diagnostics=None):
    """Find the least costly tonal drawing within a source-derived rendering envelope."""
    if model is None or model["kind"] != "texture" or min(rgb.shape[:2]) < 64:
        return None
    sample = rgb[:: max(1, rgb.shape[0] // 160), :: max(1, rgb.shape[1] // 200)]
    if len(np.unique(packed_rgb(sample))) <= 48:
        return None
    # Work in native PNG code values. A compact flat-colour image is useful
    # only while it can keep visible transitions and channel error under control.
    if alpha is None:
        white = black = rgb
    else:
        black = np.rint(rgb.astype("f") * alpha[:, :, None] / 255.0).clip(0, 255)
        white = (black + 255 - alpha[:, :, None]).clip(0, 255).astype("uint8")
    white_f = white.astype("f")
    aperture = cv2.GaussianBlur(white_f, (0, 0), 1.0)
    aperture_error = float(abs(white_f - aperture).mean())
    target = min(8.0, max(2.5, 1.8 * aperture_error))
    # On images with appreciable very fine detail this allowance cannot support
    # the compact model. Let the fine-scale and existing branches compete.
    if aperture_error > 0.85 * target:
        return None
    field = tone_coordinate(rgb, model)
    span = np.ptp(np.quantile(field[::4, ::4], [0.05, 0.95]))
    # A uniform quantizer with step 3*target spends 3/4 of the MAE allowance
    # on tone. The remaining quarter is available for geometry and hue variation.
    levels = int(np.clip(1 + np.rint(span / (3 * target)), 3, 9))
    smooth = cv2.GaussianBlur(white_f, (0, 0), 2.0)
    floor = reconstruction_terms(white, smooth)[3]
    channel_floor = 0.0
    for x, z in zip(white_f.transpose(2, 0, 1), smooth.transpose(2, 0, 1)):
        mx = cv2.blur(x, (7, 7))
        mz = cv2.blur(z, (7, 7))
        vx = np.maximum(0.0, cv2.blur(x * x, (7, 7)) - mx * mx)
        vz = np.maximum(0.0, cv2.blur(z * z, (7, 7)) - mz * mz)
        cov = cv2.blur(x * z, (7, 7)) - mx * mz
        channel_floor += (
            float(
                np.mean(
                    (2 * mx * mz + 6.5025)
                    / (mx * mx + mz * mz + 6.5025)
                    * (2 * cov + 58.5225)
                    / (vx + vz + 58.5225)
                )
            )
            / 3
        )
    trials = []
    options = []
    for sigma, minimum in ((0.48, 64), (0.46, 84), (0.82, 64), (1.0, 58), (1.2, 96)):
        for tolerance in (0.72, 0.47):
            root, mapping = tone_geometry(
                rgb, field, levels, sigma, minimum, tolerance=tolerance
            )
            if len(root) < 2:
                break
            fit_layer_paints(root, rgb, mapping, None)
            chromatic_marks(root, rgb, model["axis"])
            texture_opacity(root, alpha)
            measured = texture_render_score(root, white, black, alpha, 1.0)
            fills = sum(e.get("fill", "").startswith("#") for e in root)
            accepted = (
                max(measured["mae"], measured["black_mae"]) <= target
                and measured["gray_ssim"] >= floor + 0.008
                and measured["rgb_ssim"] >= channel_floor
                and measured["alpha_mae"] <= 1.25
            )
            trial = dict(
                levels=levels,
                sigma=sigma,
                minimum=minimum,
                tolerance=tolerance,
                fills=fills,
                accepted=bool(accepted),
                **measured,
            )
            trials.append(trial)
            if accepted:
                options.append((root, trial))
            if tolerance == 0.72 and measured["mae"] > target + 1.0:
                break
    if diagnostics is not None:
        diagnostics["compact_limits"] = dict(
            max_channel_mae=target,
            min_gray_ssim=floor + 0.008,
            min_rgb_ssim=channel_floor,
            aperture_error=aperture_error,
            tone_span=float(span),
        )
        diagnostics["compact_trials"] = trials
    if not options:
        return None
    smallest = min(record["fills"] for _, record in options)
    # Model complexity has two different editing costs. Prefer a similar
    # number of connected shapes, then buy control points only if the render
    # provides a measurable gain in the spatial structure.
    near = [item for item in options if item[1]["fills"] <= smallest * 1.10]
    cmin = min(record["commands"] for _, record in near)

    def geometry_cost(item):
        s = item[1]
        return (
            1
            - s["gray_ssim"]
            + 0.05 * np.log(max(s["commands"], 1) / max(cmin, 1))
            + 0.003 * s["mae"]
            + 0.012 * np.log(s["fills"] / smallest)
        )

    root, win = min(near, key=geometry_cost)
    if diagnostics is not None:
        diagnostics.update(
            mode="compact-tone",
            compact_choice=win,
            faces_budget=None,
            colors_budget=len(
                {e.get("fill") for e in root if e.get("fill", "").startswith("#")}
            ),
        )
    return root


def detail_proposals(src, rendered, luma, variance, limit):
    """Propose compact connected marks supported by both the source and its residual."""
    residual = src - rendered
    luma_residual = cv2.cvtColor(residual, cv2.COLOR_RGB2GRAY)
    absolute = np.abs(residual).mean(2)
    scale = np.sqrt(65.0 + variance)
    filtered = lambda a, s: cv2.GaussianBlur(a, (0, 0), s)
    signals = [
        (
            (luma_residual - 0.32 * filtered(luma_residual, 3.0))
            / (4.0 + 0.24 * scale),
            (0.72, 1.35, 2.3),
        ),
        ((luma - filtered(luma, 2.2)) / (4.0 + 0.25 * scale), (0.95, 1.75, 2.9)),
    ]
    chroma = residual - luma_residual[:, :, None]
    sample = chroma[::5, ::5].reshape(-1, 3)
    eigen, axes = np.linalg.eigh(np.cov(sample.T))
    for i in (-1, -2):
        if eigen[i] >= 12:
            signals.append(
                (
                    filtered(chroma @ axes[:, i].astype("f"), 0.46)
                    / max(5.0, 0.56 * np.sqrt(eigen[i])),
                    (0.75, 1.75),
                )
            )
    del chroma
    h, w = luma.shape
    upper = (luma_residual * luma_residual) / (80.0 + variance) + 0.014 * absolute
    heap = []
    serial = 0
    capacity = max(128, 7 * limit)
    for field, thresholds in signals:
        for sign in (-1.0, 1.0):
            signal = sign * field
            for cut in thresholds:
                _, labels, stats, _ = cv2.connectedComponentsWithStats(
                    np.uint8(signal > cut), connectivity=8
                )
                bw, bh, area = stats[:, 2:].T
                eligible = (
                    (area >= 3)
                    & (area <= 1600)
                    & (bw * bh <= 6500)
                    & (np.maximum(bw, bh) <= 150)
                )
                eligible[0] = False
                ids = np.flatnonzero(eligible)
                if len(ids) > limit * 2:
                    # In a large photograph most threshold components are tiny.
                    # Bound the expensive shape fits by their potential gain.
                    potential = np.bincount(
                        labels.ravel(), weights=upper.ravel(), minlength=len(stats)
                    )
                    benefit = potential[ids] / (1.5 + 0.065 * (bw[ids] + bh[ids]))
                    ids = ids[np.argpartition(benefit, -2 * limit)[-2 * limit :]]
                for i in ids:
                    x, y, sw, sh, sa = stats[i]
                    X0 = max(0, x - 2)
                    Y0 = max(0, y - 2)
                    X1 = min(w, x + sw + 2)
                    Y1 = min(h, y + sh + 2)
                    sl = np.s_[Y0:Y1, X0:X1]
                    mask = labels[sl] == i
                    if absolute[sl][mask].mean() < 4.0:
                        continue
                    core = mask & (signal[sl] >= np.median(signal[sl][mask]))
                    ink = src[sl][core].mean(0)
                    delta = ink - rendered[sl]
                    den = (delta * delta).sum(2)
                    af = np.clip(
                        (residual[sl] * delta).sum(2) / np.maximum(1.0, den), 0, 1
                    )
                    af *= cv2.dilate(mask.astype("uint8"), None)
                    hard = af >= 0.5
                    if hard.sum() < 3 or np.count_nonzero(hard & mask) < 0.39 * sa:
                        continue
                    step = delta * np.clip((af - 0.25) / 0.52, 0, 1)[:, :, None]
                    ystep = cv2.cvtColor(step, cv2.COLOR_RGB2GRAY)
                    gain = (2 * luma_residual[sl] * ystep - ystep * ystep) / (
                        variance[sl] + 80.0
                    )
                    gain += 0.014 * (absolute[sl] - abs(residual[sl] - step).mean(2))
                    rank = float(gain[hard].sum()) / (1.5 + 0.065 * (sw + sh))
                    if rank < 0.55 or (len(heap) >= capacity and rank <= heap[0][0]):
                        continue
                    serial += 1
                    entry = (rank, serial, sl, np.rint(af * 255).astype("uint8"), ink)
                    if len(heap) < capacity:
                        heapq.heappush(heap, entry)
                    else:
                        heapq.heapreplace(heap, entry)
    return sorted(heap, key=lambda t: (-t[0], t[1]))


def add_material_details(root, src, rendered, luma, variance, limit, palette):
    """Add non-overlapping single-object patches, snapping their pigment to the drawing's inks."""
    candidates = detail_proposals(src, rendered, luma, variance, limit)
    tree = cKDTree(palette)
    new_inks = []
    added = 0
    occupied = np.zeros(luma.shape, bool)
    for _, _, sl, cover, ink in candidates:
        hard = cover >= 128
        if np.count_nonzero(hard & occupied[sl]) > 0.06 * hard.sum():
            continue
        if cv2.connectedComponents(hard.astype("uint8"), connectivity=4)[0] != 2:
            continue
        distance, idx = tree.query(ink)
        paint = palette[idx]
        if distance > 10 and new_inks:
            d = np.linalg.norm(np.asarray(new_inks) - ink, axis=1)
            j = int(np.argmin(d))
            if d[j] < distance:
                paint = new_inks[j]
                distance = float(d[j])
        fresh = distance > 17 and len(new_inks) < 24
        if fresh:
            paint = np.rint(ink).astype("uint8")
        pixels = src[sl][hard]
        if np.abs(pixels - paint).sum() >= np.abs(pixels - rendered[sl][hard]).sum():
            continue
        contours = find_contours(np.pad(cover, 1), 127.5)
        if not contours or len(contours) > 3:
            continue
        paths = []
        for c in contours:
            if len(c) >= 4:
                path = tone_curve(
                    c[:, ::-1] + [sl[1].start - 0.5, sl[0].start - 0.5], 0.34
                )
                if path:
                    paths.append(path)
        if not paths:
            continue
        ET.SubElement(
            root,
            "path",
            d=" ".join(paths),
            fill=to_hex(paint),
            attrib={"fill-rule": "evenodd"},
        )
        if fresh:
            new_inks.append(paint)
        occupied[sl] |= hard
        added += 1
        if added >= limit:
            break
    return added


def refine_mixed_materials(root, rgb, alpha, model, diagnostics, edit_pressure=0.0):
    """Spend additional detail only on distributed, poorly reconstructed mixed materials."""
    if model is not None and model["kind"] == "ink":
        return root
    h, w = rgb.shape[:2]
    if min(h, w) < 96:
        return root
    if alpha is not None and (np.mean(alpha < 210) > 0.008 or np.any(alpha < 40)):
        return root
    src = rgb.astype("f")
    if alpha is None:
        white = black = rgb
    else:
        black = np.rint(src * alpha[:, :, None] / 255.0).clip(0, 255)
        white = (black + 255.0 - alpha[:, :, None]).clip(0, 255).astype("uint8")
    luma = cv2.cvtColor(white, cv2.COLOR_RGB2GRAY).astype("f")
    m = cv2.blur(luma, (7, 7))
    var = np.maximum(0.0, cv2.blur(luma * luma, (7, 7)) - m * m)
    active = var > 25
    if (
        np.mean(
            cv2.resize(active.astype("f"), (8, 8), interpolation=cv2.INTER_AREA) > 0.25
        )
        < 0.85
    ):
        return root
    pixels = rgb[:: max(1, h // 180), :: max(1, w // 220)].reshape(-1, 3).astype("f")
    paper = np.median(pixels, axis=0)
    dominant = np.mean(np.max(abs(pixels - paper), axis=1) < 8.0)
    if active.mean() < 0.75 and not (0.30 <= dominant <= 0.85 and active.mean() > 0.20):
        return root
    faces = [el for el in root if el.get("fill", "").startswith("#")]
    N = len(faces)
    if N < 64 or N > h * w * 0.016:
        return root
    initial = texture_render_score(root, white, black, alpha, 1.0)
    if initial["gray_ssim"] >= 0.97 or initial["mae"] < 2.0:
        return root
    if model is not None and initial["mae"] <= 12.0 and initial["gray_ssim"] >= 0.80:
        return root
    white_f = white.astype("f")
    from copy import deepcopy

    selected = root
    best = initial
    history = []
    new_count = 0
    if len({e.get("fill") for e in faces}) < 145:
        candidate = deepcopy(root)
        fit_layer_paints(
            candidate,
            white,
            np.arange(N, dtype="int32"),
            None,
            palette_cap=min(140, max(48, 2 * len({e.get("fill") for e in faces}))),
        )
        s = texture_render_score(candidate, white, black, alpha, 1.0)
        if (
            s["mae"] < best["mae"] - 0.035
            and s["gray_ssim"] >= best["gray_ssim"] - 0.00025
            and s["rgb_ssim"] >= best["rgb_ssim"] - 0.001
            and s["black_mae"] <= best["black_mae"] + 0.01
        ):
            selected, best = candidate, s
        history.append(dict(stage="pigments", accepted=selected is candidate, **s))
    recolored = selected is not root
    if not recolored:
        selected = deepcopy(root)

    # The colour residual has to pay for every new object and every segment.
    # Compare two prefixes of each ranked layer on its final antialiased render.
    def utility(s):
        geom = s["objects"] + 0.045 * s["commands"]
        return (
            s["mae"] * 0.7
            + s["black_mae"] * 0.3
            + 31 * (1 - s["gray_ssim"])
            + 9 * (1 - s["rgb_ssim"])
            + (265.0+260.0*edit_pressure) * geom / (w * h)
            + 0.5 * s["alpha_mae"]
        )

    paper_marks = dominant > 0.30
    fractions = (0.35, 0.16, 0.25) if paper_marks else (0.35,)
    for fraction in fractions:
        limit = max(8, min(int(np.ceil(0.0035 * w * h)),
                           round(fraction * N * (1-.36*edit_pressure))))
        start = len(selected)
        palette = np.unique(
            [
                [int(e.get("fill")[j : j + 2], 16) for j in (1, 3, 5)]
                for e in selected
                if e.get("fill", "").startswith("#")
            ],
            axis=0,
        )
        render = rendered_rgb(selected, w, h)
        new = add_material_details(selected, white_f, render, luma, var, limit, palette)
        if not new:
            break
        layers = list(selected)[start:]
        del selected[start:]
        chosen = 0
        choice = best
        loss = utility(best)
        part = 0.50 if paper_marks else 0.62
        for keep in sorted({max(1, round(new * part)), new}):
            selected.extend(layers[:keep])
            s = texture_render_score(selected, white, black, alpha, 1.0)
            del selected[start:]
            history.append(dict(stage="detail", count=keep, **s))
            candidate_loss = utility(s)
            if (
                candidate_loss < loss - 1.0e-4
                and s["mae"] <= best["mae"]
                and s["gray_ssim"] >= best["gray_ssim"]
                and s["rgb_ssim"] >= best["rgb_ssim"] - 0.0003
                and s["black_mae"] <= best["black_mae"] + 0.015
                and s["alpha_mae"] <= initial["alpha_mae"] + 0.20
            ):
                chosen, choice, loss = keep, s, candidate_loss
        if chosen == 0:
            break
        selected.extend(layers[:chosen])
        new_count += chosen
        best = choice
        if paper_marks:
            # After adding a boundary the visible coverage belonging to each
            # old paint changes. Refit colour on the *new* drawing, preserving
            # the complete geometry and bounding pigment proliferation.
            group = [e for e in selected if e.get("fill", "").startswith("#")]
            inks = [e.get("fill") for e in group]
            fit_layer_paints(
                selected,
                white,
                np.arange(len(group), dtype="int32"),
                None,
                palette_cap=min(140, max(48, len(set(inks)))),
            )
            paint_score = texture_render_score(selected, white, black, alpha, 1.0)
            if (
                paint_score["gray_ssim"] >= best["gray_ssim"]
                and paint_score["mae"] <= best["mae"]
                and paint_score["black_mae"] <= best["black_mae"] + 0.01
                and paint_score["rgb_ssim"] >= best["rgb_ssim"] - 0.0003
            ):
                best = paint_score
            else:
                for el, ink in zip(group, inks):
                    el.set("fill", ink)
        if chosen < new:
            break
    if diagnostics is not None:
        diagnostics.update(
            material_trials=history,
            material_detail_fills=new_count,
            material_initial=initial,
            material_final=best,
        )
        if recolored or new_count:
            diagnostics["base_mode"] = diagnostics.get("mode", "illustration")
            diagnostics["mode"] = "material-refined"
    return selected if recolored or new_count else root


def restore_paper_holes(root, source, diagnostics=None, *, cover_insets=False):
    """Turn repeated backing-colour insets into true holes of their foreground object."""
    import copy
    import pathops
    from fontTools.svgLib.path import parse_path

    h, w = source.shape[:2]
    if (
        root.get("mask")
        or root.get("opacity")
        or tuple(map(float, root.get("viewBox").split())) != (0, 0, w, h)
    ):
        return root
    faces = [e for e in root if e.get("fill", "").startswith("#")]
    if len(faces) < 5 or any(e.get("fill-opacity") or e.get("stroke") for e in faces):
        return root
    if not any(e.get("d", "").count("M") > 1 for e in faces):
        return root

    rings, contours, geometries, boxes = [], [], [], []
    backings = defaultdict(list)

    def key(path):
        return tuple(round(float(z), 2) for z in path.bounds)

    for i, el in enumerate(faces):
        raw = el.get("d", "")
        transform = el.get("transform", "")
        shape = None
        pieces, loops = [], []
        box = (0.0, 0.0, float(w), float(h))
        if raw and not transform and "m" not in raw and not el.get("id"):
            pieces = [s.strip() for s in re.findall("M[^M]*", raw)]
            shape = pathops.Path()
            for ring in pieces:
                loop = pathops.Path()
                parse_path(" ".join(ring.split()), loop.getPen())
                loops.append(loop)
                shape.addPath(loop)
            if len(shape):
                box = shape.bounds
            for j, loop in enumerate(loops[1:], 1):
                if loop.clockwise != loops[0].clockwise and loop.area >= 50:
                    backings[key(loop)].append((i, j))
        elif not raw:
            tag = el.tag.rsplit("}", 1)[-1]
            f = lambda name: float(el.get(name, 0))
            if tag == "rect":
                x, y = f("x"), f("y")
                box = (x, y, x + f("width"), y + f("height"))
            elif tag in ("circle", "ellipse"):
                rx, ry = (f("r"), f("r")) if tag == "circle" else (f("rx"), f("ry"))
                box = (f("cx") - rx, f("cy") - ry, f("cx") + rx, f("cy") + ry)
            if transform:
                move = re.fullmatch(
                    r"translate\(([-+\d.]+)[, ]+([-+\d.]+)\)(?:\s*rotate\(([-+\d.]+)\))?",
                    transform,
                )
                if move:
                    x, y = map(float, move.groups()[:2])
                    radius = np.hypot(
                        max(abs(box[0]), abs(box[2])), max(abs(box[1]), abs(box[3]))
                    )
                    box = (x - radius, y - radius, x + radius, y + radius)
                else:
                    box = (0.0, 0.0, float(w), float(h))
        rings.append(pieces)
        contours.append(loops)
        geometries.append(shape)
        boxes.append(box)
    if not backings:
        return root
    bounds = np.asarray(boxes)
    inks = np.array([e.get("fill") for e in faces])
    order = np.arange(len(faces))
    single = np.array([len(parts) == 1 for parts in rings])
    cut, cover, paper, removed = (
        defaultdict(list),
        defaultdict(set),
        defaultdict(list),
        set(),
    )
    for i, loops in enumerate(contours):
        if not loops or i in cover or i in cut or i in removed:
            continue
        for b, j in reversed(backings.get(key(loops[0]), ())):
            if (
                b >= i
                or b in cut
                or b in removed
                or j in cover.get(b, ())
                or inks[i] == inks[b]
            ):
                continue
            x, y, X, Y = boxes[i]
            possible = np.flatnonzero(
                single
                & (inks == inks[b])
                & (order > i)
                & (bounds[:, 0] >= x)
                & (bounds[:, 1] >= y)
                & (bounds[:, 2] <= X)
                & (bounds[:, 3] <= Y)
            )
            if len(possible) < 3:
                continue
            if len(pathops.op(loops[0], contours[b][j], pathops.PathOp.XOR)):
                continue
            pockets = []
            for k in possible:
                if k in removed or k in cut or k in cover:
                    continue
                inset = geometries[k]
                if not inset.area or len(
                    pathops.op(inset, geometries[i], pathops.PathOp.DIFFERENCE)
                ):
                    continue
                u, v, U, V = boxes[k]
                between = (order > b) & (order < k) & (order != i)
                overlaps = (
                    (bounds[:, 0] < U)
                    & (bounds[:, 1] < V)
                    & (bounds[:, 2] > u)
                    & (bounds[:, 3] > v)
                )
                # Moving the backing down must not reveal an intervening shape.
                if any(
                    geometries[t] is None
                    or len(
                        pathops.op(inset, geometries[t], pathops.PathOp.INTERSECTION)
                    )
                    for t in np.flatnonzero(between & overlaps)
                ):
                    continue
                pockets.append(int(k))
            if len(pockets) < 3:
                continue
            cover[b].add(j)
            if cover_insets:
                paper[b].extend(rings[i][1:])
            for k in pockets:
                data = rings[k][0]
                if not cover_insets:
                    paper[b].append(data if contours[k][0].clockwise == contours[b][0].clockwise
                                    else _reversed_ring(data))
                if contours[k][0].clockwise == loops[0].clockwise:
                    data = _reversed_ring(data)
                cut[i].append(data)
                removed.add(k)
            break
    if not removed:
        return root
    changes = {}
    for i in set(cover) | set(cut):
        el = copy.copy(faces[i])
        sections = rings[i]
        if cover_insets:
            sections = [d for n, d in enumerate(sections) if n not in cover.get(i, ())]
        el.set("d", " ".join(sections + paper.get(i, []) + cut.get(i, [])))
        changes[faces[i]] = el
    gone = {faces[i] for i in removed}
    trial = copy.copy(root)
    trial[:] = [changes.get(e, e) for e in root if e not in gone]
    a, b = rendered_rgb(root, w, h).astype("uint8"), rendered_rgb(trial, w, h).astype(
        "uint8"
    )
    if not np.array_equal(a, b):
        err, ss = _paint_score(source, a)
        new, sim = _paint_score(source, b)
        if new > err + 0.0008 or sim < ss - 0.000006:
            return root
    if diagnostics is not None:
        diagnostics["paper_holes"] = len(removed)
    return trial


def _chroma_residual(residual):
    """Opponent channels cancel most of the brightness error at an antialiased edge."""
    return residual[..., (0, 2)] - residual[..., 1:2]


def _two_local_paints(samples, before):
    """Fit two discrete chromatic modes and check the split on interleaved samples."""
    rgb = np.asarray(samples, dtype="f")
    chroma = _chroma_residual(rgb)
    center = chroma.mean(axis=0)
    clipped = np.clip(chroma - center, -100, 100)
    _, vectors = np.linalg.eigh(clipped.T @ clipped)
    axis = vectors[:, -1]
    values = chroma @ axis
    train, hold = values[::2], values[1::2]
    lo, hi = np.quantile(train, [0.04, 0.96])
    if hi - lo < 23:
        return None
    for _ in range(12):
        upper = train > (lo + hi) / 2
        if upper.all() or not upper.any():
            return None
        a, b = train[~upper].mean(), train[upper].mean()
        if abs(lo - a) + abs(hi - b) < 0.04:
            break
        lo, hi = a, b
    mid, gap = (lo + hi) / 2, hi - lo
    side = hold > mid
    fraction = min(side.mean(), 1 - side.mean())
    if fraction < 0.018 or min(side.sum(), (~side).sum()) < 4 or gap < 24:
        return None
    scatter = float(np.minimum((hold - lo) ** 2, (hold - hi) ** 2).mean())
    if scatter > 0.39 * hold.var() or np.mean(abs(hold - mid) < 0.12 * gap) > 0.16:
        return None
    positive = values > mid
    # Leave the prevailing material in place, including its antialiased outer boundary.
    if positive.mean() > 0.5:
        positive = ~positive
        axis, mid = -axis, -mid
    correction = np.median(rgb[positive], axis=0)
    ink = np.rint(np.clip(before + correction, 0, 255)).astype("uint8")
    return axis, mid, gap, ink


def _axial_ink_cut(selected, visible, x, y):
    """Keep a straight colour break when every visible scanline agrees on its side."""
    height, width = visible.shape
    for horizontal in (True, False):
        foreground = selected if horizontal else selected.T
        support = visible if horizontal else visible.T
        positive = foreground.any(axis=1)
        negative = (support & ~foreground).any(axis=1)
        if np.any(positive == negative):
            continue
        cuts = np.flatnonzero(positive[1:] != positive[:-1]) + 1
        if not 1 <= len(cuts) <= 8 or any(
            np.count_nonzero(support[t - 1] & support[t]) < 3 for t in cuts
        ):
            continue
        edges = np.r_[0, cuts, len(positive)]
        bands = []
        for start, end in zip(edges[:-1], edges[1:]):
            if not positive[start]:
                continue
            lo = int(start) - (2 if start == 0 else 0)
            hi = int(end) + (2 if end == len(positive) else 0)
            if horizontal:
                l, t, r, b = x - 2, y + lo, x + width + 2, y + hi
            else:
                l, t, r, b = x + lo, y - 2, x + hi, y + height + 2
            bands.append(f"M{l} {t}H{r}V{b}H{l}Z")
        return " ".join(bands)
    return None


def _local_ink_path(element, selection, x, y, old_color, new_color, bands=None):
    """Partition the existing vector exactly; all newly exposed colour faces are editable."""
    import pathops
    from fontTools.svgLib.path import parse_path

    original, cutter = pathops.Path(), pathops.Path()
    raw = element.get("d", "")
    if not raw or len(raw) > 700_000:
        return None
    parse_path(" ".join(raw.split()), original.getPen())
    if element.get("fill-rule") == "evenodd":
        original.fillType = pathops.FillType.EVEN_ODD
    # Extend edge ownership past the crop, so rounding a corner of the cutter
    # cannot leave isolated remnants at the ends of the original path.
    pen = cutter.getPen()
    if bands:
        parse_path(bands, pen)
    else:
        mask = np.pad(np.pad(selection.astype("uint8"), 1, mode="edge"), 1)
        boundary = find_contours(mask, 0.5, fully_connected="low")
        if not boundary or len(boundary) > 180:
            return None
        for contour in boundary:
            xy = contour[:, ::-1] + [x - 1.5, y - 1.5]
            points = cv2.approxPolyDP(xy.astype("f"), 0.70, True).reshape(-1, 2)
            if len(points) < 3:
                continue
            pen.moveTo(tuple(points[0]))
            for point in points[1:]:
                pen.lineTo(tuple(point))
            pen.closePath()
    cutter.fillType = pathops.FillType.EVEN_ODD
    add = pathops.op(original, cutter, pathops.PathOp.INTERSECTION)
    if not len(add):
        return None
    # Tiny isolated chips at a raster/vector intersection retain the surrounding
    # ink. Include just the supported shells and their own holes in the partition.
    add_clean = pathops.Path()
    for shell in filled_path_faces(_skia_path_data(add), "nonzero"):
        piece = pathops.Path()
        parse_path(" ".join(shell.split()), piece.getPen())
        if abs(piece.area) >= 3.0:
            add_clean.addPath(piece)
    if not len(add_clean):
        return None
    keep = pathops.op(original, add_clean, pathops.PathOp.DIFFERENCE)
    if not len(keep):
        return None
    result = []
    for path, ink in ((keep, old_color), (add_clean, new_color)):
        data = _skia_path_data(path)
        if not data or len(data) > max(1300, len(raw) * 6):
            return None
        for shell in filled_path_faces(data, "nonzero"):
            result.append(ET.Element(element.tag, {"fill": to_hex(ink), "d": shell}))
    if len(result) < 2 or len(result) > 32:
        return None
    return result


def _share_local_inks(elements, original_palette, weights):
    """Retain shared swatches while reserving a few slots for well-supported new pigments."""
    nodes = [el for el in elements if el.get("fill", "").startswith("#")]
    requested = np.array(
        [[int(el.get("fill")[k : k + 2], 16) for k in (1, 3, 5)] for el in nodes],
        dtype="f",
    )
    target, inverse = np.unique(requested, axis=0, return_inverse=True)
    mass = np.bincount(inverse, weights=[weights.get(el, 4.0) for el in nodes])
    centers = original_palette.astype("f").copy()
    # Exact inks still requested by the drawing are fixed points of the fit.
    required = {tuple(c) for c in target}
    fixed = np.array([tuple(c) in required for c in centers])
    limit = max(3, min(28, round(1.5 * len(centers) ** 0.5)))
    distance = cKDTree(centers).query(target)[0]
    for _ in range(limit):
        score = mass * distance**2
        j = int(score.argmax())
        if distance[j] < 2.8 or score[j] < 30:
            break
        centers = np.vstack([centers, target[j]])
        distance = np.minimum(distance, np.linalg.norm(target - target[j], axis=1))
    fixed = np.pad(fixed, (0, len(centers) - len(fixed)))
    for _ in range(5):
        index = cKDTree(centers).query(target)[1]
        counts = np.bincount(index, weights=mass, minlength=len(centers))
        used = (counts > 0) & ~fixed
        sums = np.column_stack(
            [
                np.bincount(index, weights=mass * c, minlength=len(centers))
                for c in target.T
            ]
        )
        centers[used] = sums[used] / counts[used, None]
    paints = np.rint(centers).clip(0, 255).astype("uint8")
    mapped = cKDTree(paints).query(target)[1]
    hexes = [to_hex(c) for c in paints]
    for el, j in zip(nodes, mapped[inverse]):
        el.set("fill", hexes[j])


def resolve_local_paints(root, source, diagnostics=None):
    """Refit independently painted objects, then separate coherent colours inside one face."""
    import copy
    import pathops

    h, w = source.shape[:2]
    if root.get("mask") or root.get("opacity") or min(w, h) < 8:
        return root
    if tuple(map(float, root.get("viewBox").split())) != (0, 0, w, h):
        return root
    faces = [el for el in root if el.get("fill", "").startswith("#")]
    if len(faces) < 2 or any(el.get("fill-opacity") for el in faces):
        return root
    if any(el.get("fill", "").startswith("url(") for el in root):
        return root
    before = rendered_rgb(root, w, h).astype("uint8")
    if np.array_equal(before, source):
        return root
    owners = face_ownership(root, np.ones(len(faces) + 1), w, h, 1)
    if owners is None or owners.shape != (h, w):
        return root
    residual = source.astype("f") - before
    own_f = owners.astype("f")
    inside = (cv2.erode(own_f, None) == own_f) & (cv2.dilate(own_f, None) == own_f)
    boxes = ndi.find_objects(owners, max_label=len(faces))
    trial = copy.deepcopy(root)
    copies = [el for el in trial if el.get("fill", "").startswith("#")]
    palette = np.array(
        sorted(
            {
                tuple(int(el.get("fill")[k : k + 2], 16) for k in (1, 3, 5))
                for el in faces
            }
        )
    )
    weights = {}
    recolored = 0
    split_options = []
    for i, (el, box) in enumerate(zip(copies, boxes), 1):
        if box is None or set(el.attrib) - {
            "fill",
            "d",
            "fill-rule",
            "cx",
            "cy",
            "rx",
            "ry",
            "r",
            "x",
            "y",
            "width",
            "height",
            "transform",
        }:
            continue
        visible = owners[box] == i
        core = visible & inside[box]
        count = int(core.sum())
        weights[el] = max(1.0, min(600, count**0.58))
        if count < 6:
            continue
        sample = residual[box][core]
        if len(sample) > 10000:
            sample = sample[:: (len(sample) + 9999) // 10000]
        old = np.array([int(el.get("fill")[j : j + 2], 16) for j in (1, 3, 5)])
        correction = np.median(sample[::2], axis=0)
        candidate = np.rint(np.clip(old + correction, 0, 255)).astype("uint8")
        step = candidate.astype(int) - old
        hold = sample[1::2]
        improvement = np.abs(hold).mean() - np.abs(hold - step).mean()
        if np.max(abs(step)) >= 3 and improvement > 1.20 and np.max(abs(step)) <= 62:
            el.set("fill", to_hex(candidate))
            recolored += 1
        if (
            count < 40
            or el.get("transform")
            or not el.tag.endswith("path")
            or len(el.get("d", "")) < 5
        ):
            continue
        result = _two_local_paints(sample, old)
        if result is None:
            continue
        axis, mid, gap, ink = result
        score = _chroma_residual(residual[box]) @ axis - mid
        hard = (score > 0.04 * gap) & visible
        n, cc, stats, _ = cv2.connectedComponentsWithStats(
            hard.astype("uint8"), connectivity=8
        )
        if n < 2:
            continue
        supported = np.bincount(
            cc.ravel(), weights=(core & (score > gap * 0.14)).ravel(), minlength=n
        )
        live = (stats[:, cv2.CC_STAT_AREA] >= 9) & (supported >= 3)
        live[0] = False
        selected = live[cc]
        if selected.sum() < 12:
            continue
        support = core & selected
        if support.sum() < 5:
            continue
        remaining = core & ~selected
        if remaining.sum() < 5:
            continue
        majority = np.rint(
            np.clip(old + np.median(residual[box][remaining], axis=0), 0, 255)
        ).astype("uint8")
        err = residual[box][selected]
        prior_step = (
            np.array([int(el.get("fill")[k : k + 2], 16) for k in (1, 3, 5)]) - old
        )
        gain = float(
            (abs(err - prior_step) - abs(err - (ink.astype(float) - old))).sum()
        )
        other = residual[box][remaining]
        gain += float(
            (
                abs(other - prior_step) - abs(other - (majority.astype(float) - old))
            ).sum()
        )
        if gain < 140:
            continue
        # Carry the classification through the subpixel outer edge and hidden
        # intersections of the original face. PathOps provides the exact outline.
        halo = cv2.dilate(selected.astype("uint8"), np.ones((5, 5), "uint8")).astype(
            bool
        )
        covered = selected | (halo & ~visible)
        distinctive = core & (
            np.linalg.norm(_chroma_residual(residual[box]), axis=2)
            > max(14.0, 0.45 * gap)
        )
        bands = _axial_ink_cut(selected, visible, box[1].start, box[0].start)
        split_options.append((gain, i - 1, box, covered, majority, ink, distinctive, bands))

    split_limit = max(3, min(48, round(len(faces) ** 0.5)))
    splits = extra = 0
    replacements = {}
    distinctive = np.zeros((h, w), bool)
    for gain, j, box, new_region, base, ink, sample_mask, bands in sorted(
        split_options, key=lambda opt: -opt[0]
    ):
        if splits >= split_limit:
            break
        el = copies[j]
        try:
            parts = _local_ink_path(
                el, new_region, box[1].start, box[0].start, base, ink, bands
            )
        except pathops.PathOpsError:
            continue
        if parts is None or gain < 310 * (len(parts) - 1):
            continue
        if extra + len(parts) - 1 > max(12, 0.09 * len(faces)):
            continue
        where = list(trial).index(el)
        trial[where : where + 1] = parts
        replacements[faces[j]] = parts
        distinctive[box] |= sample_mask
        for piece in parts:
            weights[piece] = max(3.0, weights[el] / len(parts))
        splits += 1
        extra += len(parts) - 1
    if not (splits or recolored):
        return root
    # Each object was tested on local withheld source pixels. Test their actual
    # composite as well, including the unchanged seam underpaint and overlaps.
    old_errors, old_structure = _paint_errors(source, before)
    old_mae, old_ssim = float(old_errors.mean()), float(old_structure.mean())
    _share_local_inks(trial, palette, weights)
    changes = {}
    for i, (original, el) in enumerate(zip(faces, copies), 1):
        if original in replacements:
            pieces = replacements[original]
            inks = {piece.get("fill") for piece in pieces}
            if len(inks) > 1:
                changes[i] = pieces
            elif original.get("fill") not in inks:
                single = copy.copy(original)
                single.set("fill", next(iter(inks)))
                changes[i] = [single]
        elif original.get("fill") != el.get("fill"):
            changes[i] = [el]
    if not changes:
        return root

    def subset(allowed):
        edit = {faces[i - 1]: changes[i] for i in allowed}
        result = copy.copy(root)
        result[:] = [piece for child in root for piece in edit.get(child, [child])]
        return result

    candidates = [(subset(set(changes)), set(changes))]
    old_chroma = abs(_chroma_residual(residual[distinctive])).mean(axis=1)
    best, best_gain = root, 0.0
    record = dict(
        accepted=False,
        recolored=0,
        split=0,
        extra=0,
        before_mae=old_mae,
        before_ssim=old_ssim,
    )
    for index, (candidate, chosen) in enumerate(candidates):
        after = rendered_rgb(candidate, w, h).astype("uint8")
        error, structure = _paint_errors(source, after)
        mae, sim = float(error.mean()), float(structure.mean())
        chroma_gain = old_chroma - abs(
            _chroma_residual(source[distinctive].astype("f") - after[distinctive])
        ).mean(axis=1)
        if index == 0:
            # Nearby changes share antialias samples. Attribute the measured
            # gain to visible objects, then verify the shortlisted composite.
            local_gain = np.bincount(
                owners.ravel(),
                weights=(old_errors - error).ravel(),
                minlength=len(faces) + 1,
            )
            structural_gain = np.bincount(
                owners.ravel(),
                weights=(structure - old_structure).ravel(),
                minlength=len(faces) + 1,
            )
            pigment_gain = np.bincount(
                owners[distinctive], weights=chroma_gain, minlength=len(faces) + 1
            )
            useful = {
                i
                for i in chosen
                if local_gain[i] > 2.0 * (len(changes[i]) - 1)
                and (
                    structural_gain[i] >= -0.002
                    or pigment_gain[i] > 100 * (len(changes[i]) + 1)
                )
            }
            if useful and useful != chosen:
                candidates.append((subset(useful), useful))
            split_ids = {i for i in chosen if len(changes[i]) > 1}
            if split_ids and split_ids not in (useful, chosen):
                candidates.append((subset(split_ids), split_ids))
        utility = old_mae - mae + 24 * (sim - old_ssim)
        if len(chroma_gain):
            utility += 0.025 * float(chroma_gain.mean())
        if mae < old_mae and sim >= old_ssim - 0.000004 and utility > best_gain:
            best, best_gain = candidate, utility
            count = sum(len(changes[i]) > 1 for i in chosen)
            additions = sum(len(changes[i]) - 1 for i in chosen)
            record.update(
                accepted=True,
                recolored=len(chosen) - count,
                split=count,
                extra=additions,
                after_mae=mae,
                after_ssim=sim,
            )
    if diagnostics is not None:
        diagnostics["local_paints"] = record
    return best


def retint_pale_faces(root, source, diagnostics=None):
    """Disambiguate a shared near-neutral swatch using the visible interior of each face."""
    import copy

    review = _PAINT_REVIEW.get()
    if review is False:
        return root
    h, w = source.shape[:2]
    if (root.get("mask") or root.get("opacity") or
            tuple(map(float, root.get("viewBox").split())) != (0, 0, w, h)):
        return root
    faces = [e for e in root if e.get("fill", "").startswith("#")]
    if not faces or any(e.get("fill-opacity") for e in faces):
        return root
    pigments = np.array([[int(e.get("fill")[j:j+2], 16) for j in (1, 3, 5)]
                         for e in faces], dtype="f")
    pool, ids, uses = np.unique(pigments, axis=0, return_inverse=True, return_counts=True)
    possible = (uses[ids] >= 2) & (pigments.min(1) >= 190) & (np.ptp(pigments, axis=1) <= 19)
    if not possible.any():
        return root
    owners = face_ownership(root, np.ones(len(faces)+1), w, h, 1)
    if owners is None:
        return root
    ids_native = owners.astype("f")
    core = cv2.erode(ids_native, None) == cv2.dilate(ids_native, None)
    support = np.bincount(owners[core], minlength=len(faces)+1)[1:]
    possible &= (support >= 16) & (support <= .48 * h * w)
    boxes = ndi.find_objects(owners, max_label=len(faces))
    proposals = []
    for i in np.flatnonzero(possible):
        box = boxes[i]
        if box is None:
            continue
        yy, xx = np.nonzero(core[box] & (owners[box] == i+1))
        old = pigments[i]
        fold = (xx + yy) % 2 == 0
        if min(fold.sum(), (~fold).sum()) < 6:
            continue
        # Bound memory for broad paper regions; retain both interleaved folds.
        step = max(1, len(yy)//4096)
        train = source[box][yy[fold][::step], xx[fold][::step]].astype("f")
        hold = source[box][yy[~fold][::step], xx[~fold][::step]].astype("f")
        target = np.median(train, axis=0)
        delta = target - old
        direction = delta - delta.mean()
        gap = np.linalg.norm(direction)
        if gap < 7 or abs(delta.mean()) > 14 or target.min() < 180 or np.ptp(target) > 38:
            continue
        # Verify a consistent cast across the face; mixed ink on just one side
        # or a pure luminance ramp should retain its existing swatch.
        if np.mean((hold-old) @ (direction/gap) > .5*gap) < .80:
            continue
        proposals.append((len(yy), i, np.rint(target), hold))
    if not proposals:
        return root
    changed = {}
    inks = list(pool)
    for _, i, target, hold in sorted(proposals, key=lambda item: -item[0]):
        nearest = min(inks, key=lambda color: np.sum((target-color)**2))
        ink = nearest if np.linalg.norm(nearest-target) <= 4 else target
        if np.mean(abs(hold-pigments[i])-abs(hold-ink)) < 1.5:
            continue
        node = copy.copy(faces[i])
        node.attrib = dict(faces[i].attrib)
        node.set("fill", to_hex(ink))
        changed[faces[i]] = node
        if ink is target:
            inks.append(target)
    if not changed:
        return root
    trial = copy.copy(root)
    trial[:] = [changed.get(node, node) for node in root]
    if diagnostics is not None:
        diagnostics["retinted_pale_faces"] = len(changed)
    if review is not None:
        review["retinted_faces"] = review.get("retinted_faces", 0) + len(changed)
    return trial


def join_continuous_seams(root, source, diagnostics=None):
    """Join a shared edge only at an unambiguous, same-style continuation."""
    import copy

    group = next(
        (
            e
            for e in root
            if e.tag.rsplit("}", 1)[-1] == "g"
            and e.get("clip-path") == "url(#clipping-path-0)"
            and e.get("fill") == "none"
        ),
        None,
    )
    if group is None or len(group) < 2 or root.get("mask") or root.get("opacity"):
        return root
    paths = list(group)
    junctions = defaultdict(list)
    ends = {}
    for i, path in enumerate(paths):
        d = path.get("d", "")
        if (
            path.get("vector-effect") != "non-scaling-stroke"
            or path.get("stroke-opacity")
            or not d.lstrip().startswith("M")
            or d.count("M") != 1
            or not re.fullmatch(r"[MLQCA0-9+.,\s-]+", d)
        ):
            continue
        cmds = list(re.finditer(r"([MLQCA])([^MLQCA]+)", d))
        if len(cmds) < 2:
            continue

        def numbers(match):
            return tuple(map(float, match[2].replace(",", " ").split()))

        start, first, last = numbers(cmds[0]), numbers(cmds[1]), numbers(cmds[-1])
        if len(start) != 2 or any(len(a) < 2 for a in (first, last)):
            continue
        end = last[-2:]
        if start == end:
            continue
        lead = first[-2:] if cmds[1][1] == "A" else first[:2]
        tail = numbers(cmds[-2])[-2:] if cmds[-1][1] in ("L", "A") else last[-4:-2]
        if len(tail) != 2:
            continue
        style = tuple(
            sorted((k, value) for k, value in path.attrib.items() if k != "d")
        )
        junctions[(start, style)].append((i, False, np.subtract(lead, start)))
        junctions[(end, style)].append((i, True, np.subtract(tail, end)))
        ends[i] = cmds[1].start()
    links = {}
    previous = set()
    for pair in junctions.values():
        if len(pair) != 2:
            continue
        (i, end, a), (j, other, b) = pair
        if end == other:
            continue
        if float(np.dot(a, b)) >= -0.88 * np.linalg.norm(a) * np.linalg.norm(b):
            continue
        left, right = (i, j) if end else (j, i)
        links[left] = right
        previous.add(right)
    if not links:
        return root
    merged = {}
    chains = {}
    for start in sorted(links.keys() - previous):
        chain = [start]
        while chain[-1] in links:
            chain.append(links[chain[-1]])
        anchor = min(chain)
        item = copy.copy(paths[start])
        item.set(
            "d",
            " ".join(
                [paths[start].get("d")]
                + [paths[j].get("d")[ends[j] :] for j in chain[1:]]
            ),
        )
        merged[anchor] = item
        chains[anchor] = chain
    if not chains:
        return root
    h, w = source.shape[:2]

    def assemble(anchors):
        consumed = {j for anchor in anchors for j in chains[anchor]}
        layer = copy.copy(group)
        layer[:] = [
            merged[j] if j in anchors else path
            for j, path in enumerate(paths)
            if j not in consumed or j in anchors
        ]
        trial = copy.copy(root)
        trial[list(root).index(group)] = layer
        return trial, len(consumed) - len(anchors)

    def rgba(doc):
        raw = resvg_py.svg_to_bytes(
            svg_string=ET.tostring(doc, encoding="unicode"), width=w, height=h
        )
        return np.asarray(Image.open(io.BytesIO(raw)).convert("RGBA"))

    anchors = set(chains)
    a = rgba(root)
    if a.shape != (h, w, 4):
        return root
    white = lambda x: np.rint(
        255 + (x[:, :, :3].astype("f") - 255) * (x[:, :, 3:] / 255)
    ).astype("uint8")
    mae, sim = _paint_score(source, white(a))
    for attempt in range(2):
        trial, joined = assemble(anchors)
        b = rgba(trial)
        if b.shape != a.shape:
            return root
        delta = np.abs(a.astype("i2") - b).max(2)
        safe = not delta.any()
        if (
            not safe
            and (delta > 4).mean() <= 0.00024
            and delta.max() <= 45
            and b[:, :, 3].mean() >= a[:, :, 3].mean() - 0.002
        ):
            new_mae, new_sim = _paint_score(source, white(b))
            safe = new_mae <= mae + 0.0005 and new_sim >= sim - 0.000004
        if safe:
            if diagnostics is not None:
                diagnostics["joined_seams"] = joined
            return trial
        if attempt:
            break
        # Limit a retry to chains whose entire bounding box avoided the
        # changed junctions. This also catches changes in stroke paint order.
        from fontTools.pens.boundsPen import BoundsPen
        from fontTools.svgLib.path import parse_path

        unsafe = cv2.integral((delta > 1).astype("uint8"))
        keep = set()
        for j in anchors:
            pen = BoundsPen(None)
            parse_path(" ".join(merged[j].get("d").split()), pen)
            if pen.bounds is None:
                continue
            x, y, X, Y = pen.bounds
            x, y = max(0, int(x) - 3), max(0, int(y) - 3)
            X, Y = min(w, int(X) + 4), min(h, int(Y) + 4)
            if (
                X > x
                and Y > y
                and unsafe[Y, X] - unsafe[y, X] - unsafe[Y, x] + unsafe[y, x] == 0
            ):
                keep.add(j)
        if not keep or keep == anchors:
            break
        anchors = keep
    return root


def _editing_pressure(source, face_count):
    """Distributed fine activity and crowded geometry together justify simplifying a material."""
    h, w = source.shape[:2]
    raw = source.astype("f")
    activity = np.mean(abs(raw - cv2.GaussianBlur(raw, (0, 0), 1.3)), axis=2)
    coverage = np.mean(activity > 4.0)
    crowded = np.clip((1_000_000 * face_count / (w * h) - 1750) / 2450, 0, 1)
    return float(crowded * np.clip((coverage - 0.235) / 0.26, 0, 1))


def organize_editable_faces(root, source, diagnostics=None, *, pressure=None):
    """Share handles locally; fuse a bounded subset on crowded source-supported surfaces."""
    import copy
    import pathops
    from . import edit_groups as layout

    # Generated trees carry xmlns explicitly; parsed trees carry it in their tag.
    metadata = copy.copy(root)
    metadata.attrib = root.attrib.copy()
    metadata.attrib.pop("xmlns", None)
    if not layout.can_group(metadata) or root.get("opacity") or root.get("mask"):
        return root
    h, w = source.shape[:2]
    if min(w, h) < 8 or tuple(map(float, root.get("viewBox").split())) != (0, 0, w, h):
        return root
    ctx = (0, 0, w, h)
    faces = [layout.Face(root, "", ctx)] + [layout.measure_face(el, ctx) for el in root]
    count = sum(1 for el in root if el.get("fill", "").startswith("#"))
    if sum(f.eligible for f in faces) < 2:
        return root
    pressure = _editing_pressure(source, count) if pressure is None else pressure
    owners = layout.render_face_ids(root, faces, (w, h))
    unit = max(0.7, min(1.6, min(w, h) / 1024))
    gap = (18 + 11 * pressure) * unit
    pairs = layout.find_pairs(faces, owners, gap, unit, 1.0, "local")
    if not pairs:
        return root
    groups, order = layout.plan_groups(faces, pairs, 1.0, unit, gap)
    if not groups:
        return root
    groups_by_members = {g.members: g for g in groups}
    raw = {
        i: faces[i].node.get("d").strip().encode("ascii")
        for g in groups
        for i in g.members
    }

    # The PNG sets a ceiling on irreversible consolidation. Other valid
    # associations stay editable as groups of original contours.
    def priority(g):
        x, y, X, Y = g.box
        return (
            not g.union,
            (X - x) * (Y - y) / max(1, sum(faces[i].area for i in g.members)),
            len(g.members),
        )

    fused = {}
    remaining = round(0.30 * pressure * count)
    for g in sorted(groups, key=priority):
        if len(g.members) - 1 > remaining:
            continue
        try:
            geometry = layout.merge_outlines(g, faces, raw)
        except (pathops.PathOpsError, pathops.UnsupportedVerbError):
            continue
        if geometry:
            fused[g.members] = geometry.decode("ascii")
            remaining -= len(g.members) - 1

    def make(active):
        result = copy.copy(root)
        result[:] = []
        for members in order:
            if members not in groups_by_members:
                result.extend(faces[k].node for k in members)
                continue
            fill = faces[members[0]].fill
            attrs = {"fill": fill, EDIT_FACE_COUNT: str(len(members))}
            if members in active:
                ET.SubElement(result, "path", dict(attrs, d=active[members]))
            else:
                g = ET.SubElement(result, "g", attrs)
                for k in members:
                    child = copy.copy(faces[k].node)
                    child.attrib = child.attrib.copy()
                    child.attrib.pop("fill", None)
                    g.append(child)
        return result

    before = rendered_rgb(root, w, h)
    baseline, ss = _paint_score(source, before)
    for physical in (fused, {}):
        candidate = make(physical)
        after = rendered_rgb(candidate, w, h)
        mae, sim = _paint_score(source, after)
        local = cv2.blur(np.abs(after - before).mean(axis=2), (7, 7))
        if (
            mae <= baseline + 0.035
            and sim >= ss - 0.00035
            and float(local.max()) <= 3.6
        ):
            if diagnostics is not None:
                diagnostics["edit_layout"] = dict(
                    pressure=pressure,
                    physical_removed=sum(len(k) - 1 for k in physical),
                    groups=len(groups) - len(physical),
                    source_mae=mae,
                    source_ssim=sim,
                )
            return candidate
        if not physical:
            break
    return root


def _observed_partition(labels, paints, scale, size):
    sampled = cv2.resize(paints[labels], size, interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(sampled.astype("f"), (3, 3), 0.40)


def _merge_weak_faces(labels, palette, scale, source, reserved):
    """Absorb a small patch only when its neighbour explains its PNG samples at display scale."""
    h, w = source.shape[:2]
    faces = label(labels, background=-1, connectivity=1).astype("int32")
    count = int(faces.max())
    seen, first = np.unique(faces, return_index=True)
    paint = np.zeros(count + 1, dtype=int)
    paint[seen] = labels.ravel()[first]
    locked = np.isin(paint, list(reserved))
    area = np.bincount(faces.ravel(), minlength=count + 1) / scale**2
    centers = faces[scale // 2 :: scale, scale // 2 :: scale]
    totals = np.bincount(centers.ravel(), minlength=count + 1)

    def regional(values):
        return np.bincount(
            centers.ravel(), weights=values.ravel(), minlength=count + 1
        ) / np.maximum(1, totals)

    rgb = source.astype("f")
    predicted = _observed_partition(labels, palette, scale, (w, h))
    residual = rgb - predicted
    correction = np.column_stack([regional(c) for c in residual.transpose(2, 0, 1)])
    texture = np.mean(abs(rgb - cv2.GaussianBlur(rgb, (0, 0), 1.35)), axis=2)
    flicker = regional(texture)
    spread = np.sqrt(
        np.maximum(
            0,
            regional(np.mean(residual * residual, axis=2))
            - np.mean(correction * correction, axis=1),
        )
    )
    a, b, length, supported = tonal_interfaces(
        faces, palette[paint].astype(float), scale, source
    )
    if not len(a):
        return labels, 0, count
    degree = np.bincount(np.r_[a, b], minlength=count + 1)
    perimeter = np.bincount(
        np.r_[a, b], weights=np.r_[length, length], minlength=count + 1
    )
    lab = cv2.cvtColor(
        palette.astype("f").reshape(-1, 1, 3) / 255.0, cv2.COLOR_RGB2Lab
    )[:, 0]
    colors = palette[paint].astype(float)
    frame = np.unique(np.r_[faces[0, :], faces[-1, :], faces[:, 0], faces[:, -1]])
    border = np.zeros(count + 1, bool)
    border[frame] = True
    # Both candidates are real region colours. Merging to a larger neighbour
    # preserves ordering of the other faces and introduces no palette centroids.
    u = np.where(area[a] <= area[b], a, b)
    v = np.where(u == a, b, a)
    delta = colors[v] - colors[u]
    de = np.linalg.norm(lab[paint[u]] - lab[paint[v]], axis=1)
    support = supported / np.maximum(length, 0.01)
    shared = length / np.maximum(1, perimeter[u])
    # Approximate the change in mean squared source error on the donor. A patch
    # whose original ink fits better must pay for the difference out of a local,
    # area-dependent detail allowance, even if global metrics would hide it.
    cost = np.mean(delta * delta - 2 * delta * correction[u], axis=1)
    density = np.clip((np.quantile(texture[::4, ::4], 0.63) - 1.0) / 9.0, 0, 1)
    limit = (
        7.0 + 11.0 * density + np.minimum(19.0, 0.68 * spread[u] + 0.48 * flicker[u])
    ) ** 2
    weight = (0.28 + 1.25 * shared) / (1 + area[u] / (27.0 + 48.0 * density))
    limit *= weight * (1.20 - 0.68 * np.clip(support, 0, 1))
    small = area[u] <= 65 + 145 * density
    radius = 2 * area[u] / np.maximum(1, perimeter[u])
    visibility = radius / (radius + 1.5)
    cost = cost * visibility**2
    admissible = (
        (~locked[u])
        & (~locked[v])
        & small
        & (totals[u] >= 1)
        & (shared >= 0.13)
        & (de <= 12 + 15 * density)
        & (cost <= limit)
    )
    # A closed dot, a string of thin strokes and an edge on the canvas boundary
    # can be important at tiny areas. Require stronger evidence before absorbing.
    observed_delta = np.linalg.norm(delta - correction[u], axis=1) - np.linalg.norm(
        correction[u], axis=1
    )
    salient = (support > 0.70) & (observed_delta > 12 + 14 * density)
    thin = (perimeter[u] ** 2 / np.maximum(area[u], 0.1) > 76) & (radius < 1.6)
    admissible &= ~((degree[u] <= 1) & (salient | (de > 7)))
    admissible &= ~(thin & (support > 0.60) & (observed_delta > 15 + 8 * density))
    admissible &= ~(border[u] & (de > 4) & (observed_delta > 6))
    rank = np.maximum(cost, 0) / np.maximum(limit, 1) + 0.018 * de + 0.12 * (1 - shared)
    parent = np.arange(count + 1)
    anchors = np.zeros(count + 1, bool)
    taken = []
    for edge in np.flatnonzero(admissible)[np.argsort(rank[admissible], kind="stable")]:
        i, j = u[edge], v[edge]
        if parent[i] != i or parent[j] != j or anchors[i]:
            continue
        parent[i] = j
        anchors[j] = True
        taken.append(i)
    if np.array_equal(parent, np.arange(count + 1)):
        return labels, 0, count
    # A local regression should not veto safe merges in the rest of the image.
    base_mae, base_ss = _paint_score(source, predicted)
    base_coarse = cv2.blur(
        abs(cv2.GaussianBlur(residual, (0, 0), 1.25)).mean(axis=2), (32, 32)
    )
    for _ in range(4):
        output = paint[parent][faces].astype(labels.dtype)
        estimate = _observed_partition(output, palette, scale, (w, h))
        mae, sim = _paint_score(source, estimate)
        drift = (
            cv2.blur(
                abs(cv2.GaussianBlur(rgb - estimate, (0, 0), 1.25)).mean(axis=2),
                (32, 32),
            )
            - base_coarse
        )
        unsafe = np.unique(centers[drift > 1.1])
        unsafe = unsafe[parent[unsafe] != unsafe]
        if len(unsafe):
            parent[unsafe] = unsafe
        elif mae <= base_mae + 0.11 and sim >= base_ss - 0.0016:
            return output, int(np.count_nonzero(parent != np.arange(count + 1))), count
        else:
            keep = [i for i in taken if parent[i] != i]
            parent[keep[len(keep) // 2 :]] = keep[len(keep) // 2 :]
    return labels, 0, count


def _recover_coherent_insets(labels, palette, scale, source, reserved, face_count):
    """Recover closed patches missing from a broad face in luminance or opponent colour."""
    h, w = source.shape[:2]
    src = source.astype("f")
    target = _observed_partition(labels, palette, scale, (w, h))
    residual = src - target
    center = labels[scale // 2 :: scale, scale // 2 :: scale]
    idf = center.astype("f")
    pure = cv2.erode(idf, None) == cv2.dilate(idf, None)
    if reserved:
        pure &= ~np.isin(center, list(reserved))
    # On both sides of a candidate there must be original surface samples of the
    # same material. This prevents a small offset of a fitted edge becoming ink.
    y = cv2.cvtColor(src, cv2.COLOR_RGB2GRAY)
    lum = cv2.cvtColor(residual, cv2.COLOR_RGB2GRAY)
    high = np.mean(abs(src - cv2.GaussianBlur(src, (0, 0), 1.3)), axis=2)
    noise = cv2.blur(high, (9, 9))
    distributed = float(np.mean(high > 4.0))
    # Isolated gaps in clean illustrations carry more information than another
    # small patch in a surface already described by many high-frequency marks.
    allowance = max(
        2, round(face_count * (0.014 + 0.19 * max(0.0, 1 - (distributed / 0.39) ** 2)))
    )
    threshold = 7.5 + 0.38 * np.minimum(noise, 28.0)
    chroma = (
        residual[:, :, 0] - residual[:, :, 1],
        residual[:, :, 2] - residual[:, :, 1],
    )
    proposals = []
    for field in (lum, *chroma):
        smoothed = cv2.GaussianBlur(field, (3, 3), 0.65)
        for sign in (-1, 1):
            field_mask = (sign * smoothed > threshold) & pure
            n, cc, stats, _ = cv2.connectedComponentsWithStats(
                field_mask.astype("uint8"), connectivity=4
            )
            for i in np.flatnonzero((stats[1:, 4] >= 7) & (stats[1:, 4] <= 2300)) + 1:
                x, y0, bw, bh, area = map(int, stats[i])
                if bw * bh > 4500 or max(bw, bh) > 145 or area < 0.16 * bw * bh:
                    continue
                if x < 2 or y0 < 2 or x + bw + 2 > w or y0 + bh + 2 > h:
                    continue
                window = np.s_[y0 - 2 : y0 + bh + 2, x - 2 : x + bw + 2]
                mask = cc[window] == i
                owner = center[window][mask][0]
                if not np.all(center[window][mask] == owner):
                    continue
                surround = (
                    (cv2.dilate(mask.astype("uint8"), np.ones((5, 5), "uint8")) > 0)
                    & ~mask
                    & (center[window] == owner)
                )
                if surround.sum() < max(7, 0.14 * area):
                    continue
                original = src[window]
                interior = mask & (
                    sign * field[window] >= np.median(sign * field[window][mask])
                )
                pigment = np.median(original[interior], axis=0)
                ground = np.median(original[surround], axis=0)
                step = pigment - ground
                magnitude = np.linalg.norm(step)
                if magnitude < 15 or np.max(abs(pigment - palette[owner])) < 10:
                    continue
                unit = step / magnitude
                inside = (original[mask] - ground) @ unit
                outside = (original[surround] - ground) @ unit
                # A ramp produces large intermediate bands on both sides. A
                # true mark has a centre and a separate local surround.
                if (
                    np.quantile(inside, 0.28) - np.quantile(outside, 0.70)
                    < 0.48 * magnitude
                ):
                    continue
                contrast = (original - ground) @ unit
                fringe = cv2.dilate(mask.astype("uint8"), None).astype(bool)
                hard = (
                    (contrast >= 0.5 * magnitude) & fringe & (center[window] == owner)
                )
                if (
                    not hard.any()
                    or cv2.connectedComponents(hard.astype("uint8"), connectivity=4)[0]
                    != 2
                ):
                    continue
                old = np.abs(residual[window][hard]).mean(axis=1)
                new = np.abs(original[hard] - pigment).mean(axis=1)
                gain = float((old - new).sum())
                if gain < max(45.0, 4.2 * hard.sum(), 1.6 * (bw + bh)):
                    continue
                proposals.append(
                    (
                        gain / (4 + 0.42 * (bw + bh)),
                        gain,
                        window,
                        hard,
                        owner,
                        np.rint(pigment).astype("uint8"),
                    )
                )
    if not proposals:
        return labels, palette, 0
    proposals.sort(key=lambda q: -q[0])
    # A recovered mark uses the common paint dictionary. Only recurring or
    # strongly separated residual colours justify a new swatch in the drawing.
    samples = proposals[: max(16, 4 * allowance)]
    inks = np.array([q[-1] for q in samples], dtype="f")
    novel = cKDTree(palette).query(inks)[0] > 7.0
    colors = palette.copy()
    if novel.any():
        weights = np.array([q[1] ** 0.6 for q in samples])[novel]
        max_new = min(len(weights), max(3, round(0.17 * len(palette))))
        extras = np.unique(clustered_inks(inks[novel], weights, max_new), axis=0)
        extras = extras[cKDTree(palette).query(extras)[0] > 5.0]
        colors = np.vstack((palette, extras))
    tree = cKDTree(colors)
    output = labels.astype("int32", copy=True)
    occupied = np.zeros((h, w), bool)
    added = 0
    for _, gain, window, mask, owner, pigment in proposals:
        if np.any(occupied[window] & mask):
            continue
        y0, y1 = window[0].start, window[0].stop
        x0, x1 = window[1].start, window[1].stop
        patch = output[y0 * scale : y1 * scale, x0 * scale : x1 * scale]
        m = (
            cv2.resize(
                mask.astype("f"), patch.shape[1::-1], interpolation=cv2.INTER_LINEAR
            )
            >= 0.5
        )
        if np.any(cv2.dilate(m.astype("uint8"), None).astype(bool) & (patch != owner)):
            continue
        _, nearest = tree.query(pigment)
        if nearest == owner:
            continue
        explained = (
            abs(residual[window][mask]).sum()
            - abs(src[window][mask] - colors[nearest]).sum()
        )
        if explained < 1.8 * gain:
            continue
        occupied[window] |= cv2.dilate(mask.astype("uint8"), None).astype(bool)
        patch[m] = nearest
        added += 1
        if added >= allowance:
            break
    return (
        output.astype(label_dtype(len(colors) + 1)),
        np.asarray(colors, dtype="uint8"),
        added,
    )


def _recover_face_steps(labels, palette, scale, source, reserved, face_count):
    """Restore an internal step that reaches a face boundary; test both colours on held-out samples."""
    h, w = source.shape[:2]
    faces = label(labels, background=-1, connectivity=1).astype("int32")
    z = faces[scale // 2 :: scale, scale // 2 :: scale]
    f = z.astype("f")
    inner = (cv2.erode(f, None) == f) & (cv2.dilate(f, None) == f)
    boxes = ndi.find_objects(z)
    occupancy = np.bincount(z.ravel(), minlength=int(faces.max()) + 1)
    count = np.bincount(z[inner], minlength=len(occupancy))
    by_id = np.zeros(len(count), int)
    ids, first = np.unique(faces, return_index=True)
    by_id[ids] = labels.ravel()[first]
    sm = cv2.GaussianBlur(source, (3, 3), 0.6)
    proposals = []
    for i in np.flatnonzero(
        (count >= 40)
        & (count >= 0.34 * occupancy)
        & (occupancy < 0.82 * h * w)
        & ~np.isin(by_id, list(reserved))
    ):
        box = boxes[i - 1]
        if (box[0].stop - box[0].start) * (box[1].stop - box[1].start) > 75000:
            continue
        owner = z[box] == i
        core = owner & inner[box]
        pixels = sm[box][core].astype("f")
        pixels = pixels[:: max(1, len(pixels) // 1600)]
        direction = cv2.PCACompute(pixels, mean=None, maxComponents=1)[1][0]
        vals = pixels @ direction
        lo, hi = np.quantile(vals[::2], [0.09, 0.91])
        if hi - lo < 21:
            continue
        train = vals[::2]
        hold = vals[1::2]
        for _ in range(6):
            high = train > (lo + hi) * 0.5
            if high.all() or not high.any():
                break
            lo, hi = train[~high].mean(), train[high].mean()
        cut = (lo + hi) * 0.5
        gap = hi - lo
        upper = hold > cut
        if gap < 22 or min(upper.mean(), 1 - upper.mean()) < 0.075:
            continue
        scatter = np.mean(np.minimum((hold - lo) ** 2, (hold - hi) ** 2))
        if scatter > 0.14 * gap**2 or np.mean(abs(hold - cut) < 0.13 * gap) > 0.07:
            continue
        high = (sm[box].astype("f") @ direction) > cut
        old = palette[by_id[i]].astype("f")
        rgb = source[box]
        upper_core = high & core
        lower_core = ~high & core
        if min(upper_core.sum(), lower_core.sum()) < 5:
            continue
        hi_rgb = np.median(rgb[upper_core], axis=0)
        lo_rgb = np.median(rgb[lower_core], axis=0)
        if np.linalg.norm(lo_rgb - old) > np.linalg.norm(hi_rgb - old):
            high = ~high
            hi_rgb, lo_rgb = lo_rgb, hi_rgb
        # Refuse to repaint an entire fitted shape because of surface shading.
        if np.linalg.norm(hi_rgb - old) < 15 or np.linalg.norm(
            lo_rgb - old
        ) > 0.60 * np.linalg.norm(hi_rgb - old):
            continue
        high &= owner
        _, cc, stat, _ = cv2.connectedComponentsWithStats(
            high.astype("uint8"), connectivity=4
        )
        flags = stat[:, 4] >= max(6, 0.012 * occupancy[i])
        flags[0] = False
        if not flags.any() or flags.sum() > 6:
            continue
        selected = flags[cc]
        # Require an interface visible on the source, across two pixels of the
        # same existing face. A smooth ramp divided at its median fails this check.
        ring = (
            cv2.dilate(selected.astype("uint8"), np.ones((3, 3), "uint8")).astype(bool)
            & ~selected
            & core
        )
        near = selected & core & cv2.dilate(ring.astype("uint8"), None).astype(bool)
        if min(ring.sum(), near.sum()) < 3:
            continue
        contrast = np.linalg.norm(rgb[near].mean(axis=0) - rgb[ring].mean(axis=0))
        if contrast < 0.32 * gap:
            continue
        gain = float(
            (
                abs(rgb[selected].astype("f") - old)
                - abs(rgb[selected].astype("f") - hi_rgb)
            ).sum()
        )
        if gain < max(90, 10 * selected.sum()):
            continue
        proposals.append(
            (
                gain / (1 + np.sqrt(selected.sum())),
                i,
                box,
                selected,
                np.rint(hi_rgb).astype("uint8"),
            )
        )
    if not proposals:
        return labels, palette, 0
    limit = max(3, round(face_count * 0.12))
    chosen = sorted(proposals, key=lambda q: -q[0])[:limit]
    target = np.array([p[-1] for p in chosen], dtype="f")
    novelty = cKDTree(palette).query(target)[0] > 7.0
    colors = palette.copy()
    if novelty.any():
        extra = clustered_inks(
            target[novelty],
            np.array([p[0] ** 0.65 for p in chosen])[novelty],
            max(2, round(0.11 * len(colors))),
        )
        colors = np.vstack((colors, np.unique(extra, axis=0)))
    tree = cKDTree(colors)
    out = labels.astype("int32", copy=True)
    added = 0
    for _, i, box, mask, desired in chosen:
        dist, j = tree.query(desired)
        if (
            j == by_id[i]
            or dist
            > 0.36 * np.linalg.norm(desired.astype(float) - palette[by_id[i]]) + 2
        ):
            continue
        yy, xx = box
        sl = np.s_[
            yy.start * scale : yy.stop * scale, xx.start * scale : xx.stop * scale
        ]
        patch = out[sl]
        inside = (
            cv2.resize(
                mask.astype("f"), patch.shape[1::-1], interpolation=cv2.INTER_LINEAR
            )
            >= 0.5
        )
        region = faces[sl] == i
        foreground = inside & region
        remaining = region & ~foreground
        islands = cv2.connectedComponentsWithStats(
            foreground.astype("uint8"), connectivity=4
        )[2][1:, 4]
        rest = cv2.connectedComponentsWithStats(
            remaining.astype("uint8"), connectivity=4
        )[2][1:, 4]
        # Rings and branched outlines must not be shredded by an internal cut.
        if (
            min(len(islands), len(rest)) < 1
            or len(islands) + len(rest) > 5
            or min(islands.min(), rest.min()) < 3 * scale**2
        ):
            continue
        patch[foreground] = j
        added += 1
    return out.astype(label_dtype(len(colors) + 1)), colors, added


def balance_partition(labels, palette, scale, source, protected):
    reserved = set()
    for key, _ in protected or ():
        reserved.update([int(key)] if np.isscalar(key) else key)
    merged, removed, count = _merge_weak_faces(labels, palette, scale, source, reserved)
    merged, colors, splits = _recover_face_steps(
        merged, palette, scale, source, reserved, count
    )
    out, colors, added = _recover_coherent_insets(
        merged, colors, scale, source, reserved, count
    )
    return (
        out,
        colors,
        dict(
            faces_before=count,
            faces_after=int(label(out, background=-1, connectivity=1).max()),
            merged=removed,
            added=added + splits,
            insets=added,
            steps=splits,
        ),
    )


def choose_edit_candidate(source, original, proposed):
    """Validate the finished render at normal and half size, including local error tails."""
    base, old_ss = _paint_score(source, original)
    new, new_ss = _paint_score(source, proposed)
    h, w = source.shape[:2]
    small = lambda p: cv2.resize(
        p, (max(1, (w + 1) // 2), max(1, (h + 1) // 2)), interpolation=cv2.INTER_AREA
    )
    coarse = small(source)
    old_half, old_hss = _paint_score(coarse, small(original))
    new_half, new_hss = _paint_score(coarse, small(proposed))

    def local(pic):
        err = np.abs(
            cv2.GaussianBlur(source.astype("f") - pic.astype("f"), (0, 0), 1.2)
        ).mean(2)
        return cv2.blur(err, (24, 24))[::8, ::8]

    drift = local(proposed) - local(original)
    tail = float(np.quantile(drift, 0.995))
    ok = (
        new <= base + 0.09
        and new_ss >= old_ss - 0.0009
        and new_half <= old_half + 0.11
        and new_hss >= old_hss - 0.0018
        and tail <= 1.7
        and drift.max() <= 5.5
    )
    return bool(ok), dict(
        base_mae=base,
        candidate_mae=new,
        base_ssim=old_ss,
        candidate_ssim=new_ss,
        base_half_mae=old_half,
        candidate_half_mae=new_half,
        base_half_ssim=old_hss,
        candidate_half_ssim=new_hss,
        local_p995=tail,
        local_max=float(drift.max()),
    )


def _budgeted_work_size(width, height, pixels, nominal):
    ratio = min(1.0, (pixels / (width * height)) ** 0.5)
    if ratio >= 1:
        return (width, height)
    if nominal:
        return budget_canvas((width, height), pixels)
    return (
        max(1, min(pixels, int(width * ratio))),
        max(1, min(pixels, int(height * ratio))),
    )


def _baseline_root(source, kwargs):
    """Refit the input with conservative face ownership for the render comparison."""
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "candidate.svg"
        _trace_candidate(source, tmp, diagnostics={}, edit_groups=False, edit_policy="conservative", **kwargs)
        if not LITERAL_NEWLINES:
            literal_newlines(tmp)
        root = ET.parse(tmp).getroot()
        for node in root.iter():
            node.tag = node.tag.rsplit("}", 1)[-1]
        root.set("xmlns", "http://www.w3.org/2000/svg")
        return root


def _trace_candidate(
    source,
    output,
    *,
    colors=None,
    faces=None,
    scale=None,
    work_pixels=None,
    quality="style",
    diagnostics=None,
    native_gradients=False,
    canvas="auto",
    svg11_doctype=False,
    edit_groups=True,
    edit_policy="balanced",
):
    """Trace locally from PNG samples, with probabilities of coverage estimated in RGB."""
    conservative = edit_policy == "conservative"
    canvas = parse_canvas(canvas)
    baseline_settings = dict(
        colors=colors,
        faces=faces,
        scale=scale,
        work_pixels=work_pixels,
        quality=quality,
        native_gradients=native_gradients,
        canvas=canvas,
    )
    auto_work_grid = work_pixels is None and canvas != "work"
    if work_pixels is None:
        work_pixels = DEFAULT_WORK_PIXELS
    if not isinstance(work_pixels, (int, np.integer)) or work_pixels < 1:
        raise ValueError("Expected a positive integer work pixel budget")
    native = None
    rgba_work = None
    alpha_input = None
    output_size = None
    nearly_uniform_opacity = None
    captured_alpha = None
    texture_data = None
    mixed_ok = False
    edit_pressure = None
    fit_aspect = None
    automatic = (
        quality == "style"
        and faces is None
        and colors is None
        and BUDGET_COLORS == 1.0
        and BUDGET_FACES == 1.0
        and not native_gradients
    )

    def source_materials():
        nonlocal texture_data
        if texture_data is None:
            a = None
            raw = rgb
            if captured_alpha is not None:
                a = np.asarray(
                    captured_alpha.resize(rgb.shape[1::-1], Image.Resampling.LANCZOS)
                )
                if nearly_uniform_opacity is None:
                    with Image.open(source) as source_image:
                        raw = np.asarray(
                            source_image.convert("RGBA").resize(
                                rgb.shape[1::-1], Image.Resampling.LANCZOS
                            )
                        )[:, :, :3]
            texture_data = raw, a, narrow_image_model(raw, a)
        return texture_data

    def export(root):
        prepared = automatic and mixed_ok and captured_alpha is None
        if prepared:
            write_fill_faces(root)
            try:
                import pathops

                try:
                    root = restore_paper_holes(root, rgb, diagnostics, cover_insets=conservative)
                except pathops.PathOpsError:
                    pass
                root = resolve_local_paints(root, rgb, diagnostics)
                if not conservative:
                    root = retint_pale_faces(root, rgb, diagnostics)
                root = join_continuous_seams(root, rgb, diagnostics)
                if edit_groups:
                    root = organize_editable_faces(
                        root, rgb, diagnostics, pressure=edit_pressure
                    )
                # Dense fields are sensitive to a small label change altering
                # a much later colour fit. Compare with a fresh conservative
                # candidate before accepting the final native artwork.
                if (
                    edit_pressure is not None
                    and edit_pressure >= 0.18
                    and not isinstance(canvas, tuple)
                ):
                    size = tuple(
                        int(float(n)) for n in root.get("viewBox").split()[-2:]
                    )
                    original = _baseline_root(source, baseline_settings)
                    if tuple(map(float, original.get("viewBox").split()[-2:])) != size:
                        original = set_output_canvas(original, size)
                    original_paints = {}
                    original = retint_pale_faces(original, rgb, original_paints)
                    before = rendered_rgb(original, *size).astype("uint8")
                    after = rendered_rgb(root, *size).astype("uint8")
                    accepted, report = choose_edit_candidate(rgb, before, after)
                    if not accepted and edit_policy == "balanced":
                        raise _RetryWithChromaticFit()
                    if not accepted:
                        if diagnostics is not None:
                            diagnostics.pop("retinted_pale_faces", None)
                            diagnostics.update(original_paints)
                        root = (
                            organize_editable_faces(
                                original, rgb, diagnostics, pressure=edit_pressure
                            )
                            if edit_groups
                            else original
                        )
                    if diagnostics is not None:
                        diagnostics["render_choice"] = dict(
                            selected=edit_policy if accepted else "conservative",
                            **report,
                        )
            except BaseException as error:
                if type(error).__name__ != "PanicException":
                    raise
                if diagnostics is not None:
                    diagnostics["local_renderer_rejected"] = True
        if captured_alpha is None and not conservative:
            root = finish_opaque_faces(root, rgb.shape[:2], diagnostics)
        root = set_output_canvas(root, output_size, fit_aspect=fit_aspect)
        if diagnostics is not None:
            diagnostics["canvas_size"] = [
                int(float(v)) for v in root.get("viewBox").split()[-2:]
            ]
        return write_trace(
            root, output, svg11_doctype=svg11_doctype, normalize_fills=not prepared
        )

    def save(root):
        if nearly_uniform_opacity is not None:
            root.set("opacity", f"{nearly_uniform_opacity:.6f}")
        if automatic:
            raw, a, model = source_materials()
            try:
                root = competing_texture(root, raw, a, diagnostics)
                if mixed_ok:
                    root = refine_mixed_materials(
                        root, raw, a, model, diagnostics, edit_pressure or 0.0
                    )
            except BaseException as error:
                if type(error).__name__ != "PanicException":
                    raise
                if diagnostics is not None:
                    diagnostics["texture_renderer_rejected"] = True
        return export(root)

    with Image.open(source) as image:
        if image.format != "PNG":
            raise ValueError(f"Expected a PNG: {source}")
        width, height = image.size
        if diagnostics is not None:
            diagnostics.update(source_size=list(image.size), canvas_reason="work")
        if canvas == "auto":
            output_size = automatic_canvas(image, diagnostics=diagnostics)
        elif isinstance(canvas, tuple):
            output_size = canvas
            fit_aspect = image.size
            if diagnostics is not None:
                diagnostics["canvas_reason"] = "explicit"
        if image.mode != "RGB":
            image = image.convert("RGBA")
            channel = image.getchannel("A")
            hist = channel.histogram()
            if hist[255] != width * height:
                alpha_input = channel
                captured_alpha = channel
                if quality == "style" and faces is None and colors is None:
                    rgba_work = image
                    levels = np.flatnonzero(hist)
                    mean = np.average(np.arange(256), weights=hist)
                    if levels[0] >= 242 and np.max(np.abs(levels - mean)) <= 3.5:
                        # Scanner/export noise of a few alpha levels must not
                        # turn an otherwise opaque illustration into flat matte art.
                        nearly_uniform_opacity = mean / 255
                        alpha_input = None
                        rgba_work = None
                        if diagnostics is not None:
                            diagnostics["factored_opacity"] = nearly_uniform_opacity
            if nearly_uniform_opacity is not None:
                image = image.convert("RGB")
            else:
                bg = Image.new("RGBA", image.size, "white")
                image = Image.alpha_composite(bg, image.convert("RGBA")).convert("RGB")
        if (
            quality == "style"
            and alpha_input is None
            and colors is None
            and faces is None
        ):
            pitch = intrinsic_pitch(image)
            if pitch > 1:
                if canvas == "work":
                    display_ratio = min(1.0, (work_pixels / (width * height)) ** 0.5)
                    output_size = (
                        max(1, int(width * display_ratio)),
                        max(1, int(height * display_ratio)),
                    )
                image = Image.fromarray(np.asarray(image)[::pitch, ::pitch].copy())
                width, height = image.size
                if diagnostics is not None:
                    diagnostics["sample_pitch"] = pitch
        ratio = min(1.0, (work_pixels / (width * height)) ** 0.5)
        if ratio < 1:
            if (
                quality == "style"
                and alpha_input is None
                and faces is None
                and colors is None
            ):
                # Retain at most two working pixels per axis for boundary fitting.
                limit = min(1.0, 2.0 * ratio)
                detail = (
                    image
                    if limit == 1.0
                    else image.resize(
                        (max(1, int(width * limit)), max(1, int(height * limit))),
                        Image.Resampling.LANCZOS,
                    )
                )
                native = np.asarray(detail)
            work_size = _budgeted_work_size(width, height, work_pixels, auto_work_grid)
            image = image.resize(work_size, Image.Resampling.LANCZOS)
        rgb = np.asarray(image)
    explicit_scale = scale is not None
    if scale is None:
        scale = int(
            np.clip(np.floor((7_000_000 / (rgb.shape[0] * rgb.shape[1])) ** 0.5), 2, 4)
        )
    auto_opaque = (
        quality == "style"
        and alpha_input is None
        and faces is None
        and colors is None
        and BUDGET_COLORS == 1.0
        and BUDGET_FACES == 1.0
    )
    if automatic:
        raw, source_alpha, model = source_materials()
        try:
            compact = compact_texture_candidate(raw, source_alpha, model, diagnostics)
        except BaseException as error:
            if type(error).__name__ != "PanicException":
                raise
            compact = None
            if diagnostics is not None:
                diagnostics["compact_renderer_rejected"] = True
        if compact is not None:
            if diagnostics is not None:
                diagnostics.update(
                    work_size=list(rgb.shape[1::-1]), scale=scale, palette_curve=[]
                )
            return export(compact)
    if auto_opaque:
        spec = paper_components(rgb)
        if spec is not None:
            root = native_field_svg(rgb, spec) if native_gradients else None
            route = "native-fields" if root is not None else "local-fields"
            if root is None:
                root = piecewise_svg(rgb, scale, spec, cover_insets=conservative)
            if root is not None:
                if diagnostics is not None:
                    diagnostics.update(
                        mode=route,
                        faces_budget=None,
                        colors_budget=None,
                        work_size=list(rgb.shape[1::-1]),
                        scale=scale,
                        palette_curve=[],
                    )
                return save(root)
    if rgba_work is not None:
        native_rgba = np.asarray(
            rgba_work.resize((rgb.shape[1], rgb.shape[0]), Image.Resampling.LANCZOS)
        )
        matte = flat_matte_partition(native_rgba, scale)
        if matte is not None:
            labels, paint, opacity = matte
            root = emit_svg(labels, paint, scale, opacity=opacity, matte=True)
            if diagnostics is not None:
                diagnostics.update(
                    mode="flat-rgba",
                    faces_budget=None,
                    colors_budget=len(paint),
                    work_size=list(rgb.shape[1::-1]),
                    scale=scale,
                    palette_curve=[],
                )
            return export(root)
        del native_rgba
    rgba_work = None
    protected = []
    solid = flat_palette(rgb)
    if (
        auto_work_grid
        and solid is not None
        and native is not None
        and native.shape[1::-1] == (width, height)
    ):
        # Lanczos ringing can repeat around many edges and look like a new flat ink.
        # Drop the extra inks only if every plateau ink from the source survived.
        source_inks = flat_palette(native)
        if (
            source_inks is not None
            and len(source_inks) < len(solid)
            and np.isin(packed_rgb(source_inks), packed_rgb(solid)).all()
        ):
            solid = source_inks
    ink = None
    ink_mode = "ink"
    if quality == "style" and solid is None and (colors is None or colors >= 2):
        if scale < 3 and rgb.shape[0] * rgb.shape[1] < 2_500_000 and not explicit_scale:
            # Thin strokes need a finer coverage grid. Apply it only when selected.
            ink = binary_ink(rgb, 3)
            if ink is not None:
                scale = 3
        else:
            ink = binary_ink(rgb, scale)
        if ink is None and (colors is None or colors >= 3):
            ink = coloured_ink(rgb, scale)
            if ink is not None:
                ink_mode = "layered-ink"
    curve = []
    density = None
    detail = None
    dash_groups = []
    guide = rgb
    budget = faces
    if solid is not None and (colors is None or len(solid) <= colors):
        paint = solid
        if len(paint) == 1:
            labels = np.zeros((rgb.shape[0] * scale, rgb.shape[1] * scale), np.uint8)
        else:
            labels = flat_labels(rgb, paint, scale)
            labels, paint = recover_flat_hairlines(
                rgb, labels, paint, scale, colors or 512
            )
        if faces is not None:
            labels = prune_faces(labels, paint, scale, faces)
        # Preserve the whole-arrow/T primitive even on an exact flat palette.
        # Both the fill and background hole reuse this source-fitted interface.
        if (
            len(paint) > 1
            and (rgb.min(2) > 246).mean() > 0.48
            and np.any(
                (paint[:, 0] < 80) & (paint[:, 2].astype(int) - paint[:, 0] > 32)
            )
        ):
            models = []
            extract_ink(rgb, modeled=models)
            tree = cKDTree(paint)
            for ink_color, curve_model in models:
                residual, paint_id = tree.query(ink_color)
                if residual < 35:
                    protected.append((int(paint_id), curve_model))
        mode = "flat"
        requested = len(paint)
    elif ink is not None:
        labels, paint = ink
        mode = ink_mode
        requested = len(paint)
        if faces is None:
            if mode == "ink":
                connected = label(labels, connectivity=1, background=-1)
                sizes = np.bincount(connected.ravel())[1:]
                budget = max(2, int((sizes >= 2 * scale**2).sum()))
            else:
                budget = max(2, source_face_budget(rgb, "balanced"))
        labels = prune_faces(labels, paint, scale, budget)
    else:
        region_inks = False
        if quality == "style":
            guide, density = structure_guide(rgb)
            dash_groups = (
                repeated_dashes(rgb, standalone=True)
                if colors is None and faces is None
                else []
            )
            guide = prepare_dash_layer(guide, dash_groups)
            requested, budget, curve = measured_budgets(guide, density, colors, faces)
            if auto_opaque and budget >= 160:
                detail, fraction = sampled_detail(rgb)
                # Share one fine-scale allowance across all images. Preserve
                # additional basins when approximately a quarter of the local
                # contrast is carried by native-scale detail.
                budget = max(
                    4, round(budget * float(np.clip(fraction / 0.245, 0.62, 1.22)))
                )
                if diagnostics is not None:
                    diagnostics["local_contrast_fraction"] = fraction
            # Train the physical ink palette on basin interiors, even if paper
            # covers most of the image and the remaining colours are rare.
            region_inks = requested >= 3
            paint = (
                np.zeros((requested, 3), dtype="uint8")
                if region_inks
                else split_palette(guide, "compact", requested)[0]
            )
        else:
            paint, curve = split_palette(rgb, quality, colors)
            requested = colors or curve[-1][0]
            budget = (
                faces
                if faces is not None
                else max(source_face_budget(rgb, quality), len(paint) * 3)
            )
        labels, paint = segmentation(
            guide,
            scale,
            paint,
            budget,
            protected,
            style=quality == "style",
            region_inks=region_inks,
            auto_faces=(faces is None and quality == "style"),
            diagnostics=diagnostics,
            density=density,
            detail=detail,
        )
        if dash_groups:
            labels, paint = restore_dash_layer(
                labels, paint, scale, dash_groups, protected
            )
        mode = "illustration" if region_inks else "tone"
    if diagnostics is not None:
        diagnostics.update(
            mode=mode,
            texture_density=density,
            recovered_dashes=sum(map(len, dash_groups)),
            work_size=list(rgb.shape[:2][::-1]),
            scale=scale,
            faces_budget=budget,
            colors_budget=requested,
            palette_curve=curve,
        )
    labels, paint = restore_arrows(rgb, labels, paint, scale, protected, colors is None)
    opacity = None
    if alpha_input is not None:
        a = np.asarray(
            alpha_input.resize((rgb.shape[1], rgb.shape[0]), Image.Resampling.LANCZOS)
        )
        # Separate invisible paper from white foreground even when their
        # white-composited RGB is identical.
        # Occupancy of exactly transparent pixels is independent of their RGB.
        # Interpolating alpha before deciding occupancy can leave a spurious
        # half-pixel strip of opaque white at a crisp transparent boundary.
        clear = cv2.resize(
            (a == 0).astype("uint8"),
            None,
            fx=scale,
            fy=scale,
            interpolation=cv2.INTER_NEAREST,
        ).astype(bool)
        if clear.any():
            labels = labels.astype(label_dtype(len(paint) + 1))
            labels[clear] = len(paint)
            paint = np.vstack([paint, [255, 255, 255]]).astype("uint8")
        paint, opacity = recover_opacity(labels, paint, a, scale)
        if clear.any():
            opacity[-1] = 0
    tonal = (
        quality == "style"
        and colors is None
        and faces is None
        and opacity is None
        and mode in ("illustration", "tone")
    )
    if tonal:
        labels, paint = coalesce_tonal_faces(labels, paint, scale, rgb, protected)
    if tonal:
        # The measured contour can be adjusted even when tracing at native
        # working size. A larger original provides additional samples.
        samples = native if native is not None else rgb
        labels = refine_native_interfaces(labels, paint, scale, samples, protected)
        if native is not None:
            labels = compact_refined_partition(labels, paint, scale, rgb, protected)
        if automatic and captured_alpha is None and not conservative:
            if edit_policy == "balanced":
                labels, paint, balance = balance_partition(
                    labels, paint, scale, rgb, protected
                )
            else:
                reserved = set()
                for key, _ in protected or ():
                    reserved.update([int(key)] if np.isscalar(key) else key)
                labels, removed, before = _merge_weak_faces(
                    labels, paint, scale, rgb, reserved
                )
                labels, paint, added = _recover_coherent_insets(
                    labels, paint, scale, rgb, reserved, before
                )
                balance = dict(
                    faces_before=before,
                    merged=removed,
                    insets=added,
                    steps=0,
                    added=added,
                    faces_after=int(label(labels, background=-1, connectivity=1).max()),
                )
            edit_pressure = _editing_pressure(rgb, balance["faces_before"])
            if diagnostics is not None:
                diagnostics["source_balance"] = balance
    regular = (
        quality == "style"
        and colors is None
        and faces is None
        and mode in ("illustration", "tone")
    )
    quasi = alpha_input is None or (
        np.mean(a < 245.0) < 0.015 and np.mean(a < 160.0) < 0.0001
    )
    optimize = regular and quasi
    recovered = 0
    if auto_opaque:
        labels, paint, recovered = restore_missing_paper_inks(
            rgb, labels, paint, scale, protected
        )
        if diagnostics is not None:
            diagnostics["recovered_paper_marks"] = recovered
    root = emit_svg(
        labels, paint, scale, protected, opacity, rgb, tonal=tonal, render_fit=optimize,
        cover_insets=conservative,
    )
    if optimize and not recovered:
        # The conservative scalar alternative compares tone bands without stroke-paint correction.
        token = _PAINT_REVIEW.set(False) if conservative else None
        try:
            root = choose_scalar_partition(
                root, rgb, None if alpha_input is None else a, diagnostics
            )
        except BaseException as error:
            if type(error).__name__ != "PanicException":
                raise
        finally:
            if token is not None:
                _PAINT_REVIEW.reset(token)
    if auto_opaque and regular:
        root = restore_visible_detail(root, rgb, protected, diagnostics)
    mixed_ok = regular and quasi
    return save(root)


class _RetryWithChromaticFit(Exception):
    """Unwind and release intermediate rasters before evaluating a second partition."""


def choose_paint_result(source, stable, revised, old_faces, new_faces):
    """Require actual composite improvement without spending it on damage in a distant tile."""
    def pictures(rgba):
        a = rgba[:, :, 3:]
        black = ((rgba[:, :, :3].astype("uint16") * a + 127) // 255).astype("uint8")
        return black + (255-a), black

    old, old_black = pictures(stable)
    new, new_black = pictures(revised)
    truth = source.astype("i2")
    gain = (abs(old-truth) - abs(new-truth)).mean(2).astype("f")
    h, w = gain.shape
    tiles = cv2.blur(gain, (min(32, w), min(32, h)))
    black_gain = float((abs(old_black-truth)-abs(new_black-truth)).mean())
    mean_gain = float(gain.mean())
    best_tile, worst_tile = float(tiles.max()), float(-tiles.min())
    _, ss_old = _paint_score(source, old)
    _, ss_new = _paint_score(source, new)
    half = (max(1,(w+1)//2), max(1,(h+1)//2))
    small = lambda a: cv2.resize(a, half, interpolation=cv2.INTER_AREA)
    small_source = small(source).astype("i2")
    half_gain = float((abs(small(old)-small_source) - abs(small(new)-small_source)).mean())
    useful = new_faces <= old_faces or mean_gain >= .005 or best_tile >= 2
    accept = (mean_gain >= 0 and black_gain >= -.02 and half_gain >= -.02 and
              ss_new >= ss_old-.00015 and worst_tile <= 2 and useful)
    return accept, dict(rgb_gain=mean_gain, black_gain=black_gain, half_gain=half_gain,
                        ssim_change=ss_new-ss_old, best_32px_gain=best_tile,
                        worst_32px_loss=worst_tile, stable_faces=old_faces, proposed_faces=new_faces)


def _review_paint_files(source, stable, revised, counts, canvas):

    trees = [ET.parse(p).getroot() for p in (stable, revised)]
    if trees[0].get("viewBox") != trees[1].get("viewBox"):
        return False, {"reason": "different canvases"}
    w, h = map(float, trees[0].get("viewBox").split()[-2:])
    scale = min(1., (DEFAULT_WORK_PIXELS / (w*h))**.5)
    size = max(1, round(w*scale)), max(1, round(h*scale))
    with Image.open(source) as image:
        rgb = image.convert("RGB")
        if isinstance(parse_canvas(canvas), tuple):
            fit = min(size[0]/rgb.width, size[1]/rgb.height)
            rgb = rgb.resize((max(1,round(rgb.width*fit)), max(1,round(rgb.height*fit))),
                             Image.Resampling.LANCZOS)
            paper = Image.new("RGB", size, "white")
            paper.paste(rgb, ((size[0]-rgb.width)//2, (size[1]-rgb.height)//2))
            rgb = paper
        else:
            rgb = rgb.resize(size, Image.Resampling.LANCZOS)
        truth = np.asarray(rgb)
    return choose_paint_result(truth, *(render_rgba(tree,size) for tree in trees), *counts)


@with_microtexture_review(lambda: BUDGET_COLORS == BUDGET_FACES == 1.0)
def trace_file(
    source,
    output,
    *,
    colors=None,
    faces=None,
    scale=None,
    work_pixels=None,
    quality="style",
    diagnostics=None,
    native_gradients=False,
    canvas="auto",
    svg11_doctype=False,
    edit_groups=True,
):
    """Trace from PNG data alone, choosing the better-supported local partition."""
    options = dict(
        colors=colors,
        faces=faces,
        scale=scale,
        work_pixels=work_pixels,
        quality=quality,
        native_gradients=native_gradients,
        canvas=canvas,
        svg11_doctype=svg11_doctype,
        edit_groups=edit_groups,
    )
    def fit(destination, protect):
        for policy in ("balanced", "chromatic-fit"):
            info = {} if diagnostics is not None else None
            changes = {} if protect else False
            token = _PAINT_REVIEW.set(changes)
            try:
                result = _trace_candidate(source, destination, diagnostics=info, edit_policy=policy, **options)
            except _RetryWithChromaticFit:
                continue
            finally:
                _PAINT_REVIEW.reset(token)
            return result, info, changes
        raise RuntimeError("No PNG-derived candidate could be evaluated")

    protect = (quality == "style" and colors is None and faces is None and not native_gradients
               and BUDGET_COLORS == BUDGET_FACES == 1.)
    if protect:
        with Image.open(source) as im:
            if "A" in im.getbands() or "transparency" in im.info:
                protect = im.convert("RGBA").getchannel("A").getextrema() == (255, 255)
    if not protect:
        result, info, _ = fit(output, False)
    else:
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as td:
            proposed, stable = Path(td)/"revised.svg", Path(td)/"stable.svg"
            result, info, changes = fit(proposed, True)
            selected = proposed
            if changes:
                old_result, old_info, _ = fit(stable, False)
                try:
                    accept, check = _review_paint_files(source, stable, proposed,
                                                        (old_result[0], result[0]), canvas)
                except BaseException as error:
                    if type(error).__name__ != "PanicException":
                        raise
                    accept, check = False, {"reason": "renderer rejected comparison"}
                if not accept:
                    selected, result, info = stable, old_result, old_info
                if info is not None:
                    info["paint_review"] = dict(selected=selected.stem, **changes, **check)
            os.replace(selected, output)
    if diagnostics is not None:
        diagnostics.update(info)
    return result


def _svg_decimal(value):
    return format(float(value), ".6f").rstrip("0").rstrip(".") or "0"


def _reversed_ring(data):
    """Reverse the source segments exactly, including the sweep of elliptical arcs."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.svgLib.path import parse_path

    class ArcRecordingPen(RecordingPen):
        def arcTo(self, rx, ry, rotation, large, sweep, end):
            self.value.append(("arc", (rx, ry, rotation, large, sweep, end)))

    pen = ArcRecordingPen()
    parse_path(" ".join(data.split()), pen)
    current = pen.value[0][1][0]
    segments = []
    for verb, points in pen.value[1:]:
        if verb in ("closePath", "endPath"):
            continue
        end = points[-1]
        if verb == "arc":
            rx, ry, rotation, large, sweep, _ = points
            args = (rx, ry, rotation, int(large), int(not sweep), *current)
            command = "A"
        else:
            command = {"lineTo": "L", "qCurveTo": "Q", "curveTo": "C"}[verb]
            args = tuple(itertools.chain.from_iterable((*reversed(points[:-1]), current)))
        segments.append(command + " ".join(map(_svg_decimal, args)))
        current = end
    return "M" + " ".join(map(_svg_decimal, current)) + " " + " ".join(reversed(segments)) + " Z"


def filled_path_faces(data, rule):
    """Return nonzero exterior/hole objects for one SVG fill, in source coordinates.

    PathOps resolves the specified paint before assigning holes. Match resolved rings
    to the originals so straight sides, arcs and shared Beziers survive serialization.
    """
    import pathops
    from fontTools.svgLib.path import parse_path

    if not data.strip():
        return []
    # The tracer emits absolute movetos. A relative moveto can depend on the
    # preceding contour; parse the entire path before separating such input.
    absolute = "m" not in data
    raw = [part.strip() for part in re.findall(r"M[^M]*", data)] if absolute else []
    source = pathops.Path()
    parse_path(" ".join(data.split()), source.getPen())
    even = rule == "evenodd"
    if even:
        source.fillType = pathops.FillType.EVEN_ODD
    if len(raw) == 1:
        if not even or source.isConvex:
            return raw
        winding = pathops.Path(source)
        winding.fillType = pathops.FillType.WINDING
        try:
            if not len(pathops.op(source, winding, pathops.PathOp.XOR)):
                return raw
        except pathops.PathOpsError:
            pass  # The parity path itself can still be simplified.

    originals = list(source.contours) if raw else []
    if len(originals) != len(raw):
        originals, raw = [], []
    if originals:
        # Backtracking one-edge loops can have exactly zero ink. A figure eight
        # can also have zero signed area, so confirm emptiness geometrically.
        kept = [piece for piece, ring in zip(raw, originals)
                if ring.area > 1e-7 or len(pathops.simplify(ring))]
        if len(kept) != len(raw):
            return filled_path_faces(" ".join(kept), rule)
    if len(originals) > 64 and not even:
        # A stippled face may already have thousands of correctly wound holes.
        # Reordering subpaths (or reversing them all) preserves the original
        # nonzero winding sum everywhere, including at imperfect fitted edges.
        index = max(range(len(originals)), key=lambda i: originals[i].area)
        outer = originals[index]
        l, t, r, b = outer.bounds
        def belongs_to_outer(hole):
            x, y, u, v = hole.bounds
            return (outer.clockwise != hole.clockwise and l-.01 <= x and t-.01 <= y
                    and u <= r+.01 and v <= b+.01 and outer.contains(hole.firstPoints[0]))
        if all(i == index or belongs_to_outer(hole) for i, hole in enumerate(originals)):
            ordered = [raw[index], *raw[:index], *raw[index+1:]]
            return [" ".join(map(_reversed_ring, ordered) if outer.clockwise else ordered)]
    # For one shell with separate holes, test the original curves directly.
    # A Boolean simplifier may otherwise split nearly tangent curves or replace arcs.
    if 1 < len(originals) <= 64:  # Bound repeated pair tests; larger faces use the single Boolean solve below.
        try:
            face = _original_shell(originals, raw, source, even)
        except pathops.PathOpsError:
            face = None
        if face is not None:
            return [face]
    try:
        resolved = pathops.simplify(source, fix_winding=True, clockwise=False)
    except pathops.PathOpsError:
        x, y = source.bounds[:2]
        local = source.transform(1, 0, 0, 1, -x, -y)
        resolved = pathops.simplify(local, fix_winding=True).transform(1, 0, 0, 1, x, y)
    by_left = sorted((p.bounds[0], i) for i, p in enumerate(originals))
    lefts = [entry[0] for entry in by_left]
    used = set()

    def source_data(contour):
        box = contour.bounds
        tolerance = 0.00001 + max(map(abs, box)) * 0.000001
        start = bisect.bisect_left(lefts, box[0] - tolerance)
        stop = bisect.bisect_right(lefts, box[0] + tolerance)
        for _, i in by_left[start:stop]:
            if i in used:
                continue
            original = originals[i]
            if any(abs(a - b) > tolerance for a, b in zip(box, original.bounds)):
                continue
            if abs(original.area - contour.area) > max(1e-6, contour.area * 2e-6):
                continue
            try:
                equivalent = not len(pathops.op(contour, original, pathops.PathOp.XOR))
            except pathops.PathOpsError:
                equivalent = False
            if not equivalent:
                continue
            used.add(i)
            return raw[i] if original.clockwise == contour.clockwise else _reversed_ring(raw[i])
        return _skia_path_data(contour)

    shells, holes = [], []
    for contour in resolved.contours:
        if contour.area == 0:
            continue
        if contour.clockwise:
            holes.append(contour)
        else:
            shells.append((contour, [source_data(contour)]))
    # Islands nested inside a hole are separate objects. Attach each negative
    # contour to the smallest enclosing positive contour, never to the island.
    owners = sorted(shells, key=lambda entry: entry[0].area)
    for hole in holes:
        x, y = hole.firstPoints[0]
        for outer, pieces in owners:
            l, t, r, b = outer.bounds
            if l <= x <= r and t <= y <= b and outer.area >= hole.area and outer.contains((x, y)):
                pieces.append(source_data(hole))
                break
        else:
            # A tangency or numerically degenerate boundary can make the first
            # point ambiguous. Keep the resolved winding in one object in that case.
            return [_skia_path_data(resolved)]
    return [" ".join(parts) for _, parts in shells]


def _original_shell(contours, raw, source, even):
    import pathops

    indices = sorted(range(len(contours)), key=lambda i: contours[i].area, reverse=True)
    outer = contours[indices[0]]
    l, t, r, b = outer.bounds
    holes = []
    for i in indices[1:]:
        hole = contours[i]
        x, y, u, v = hole.bounds
        if not (l <= x and t <= y and r >= u and b >= v and outer.contains(hole.firstPoints[0])):
            return None
        if len(pathops.op(hole, outer, pathops.PathOp.DIFFERENCE)):
            return None
        holes.append((x, y, u, v, i))
    active = []
    for x, y, u, v, i in sorted(holes):
        active = [h for h in active if h[2] >= x]
        for _, top, _, bottom, j in active:
            if bottom >= y and top <= v and len(pathops.op(contours[i], contours[j], pathops.PathOp.INTERSECTION)):
                return None
        active.append((x, y, u, v, i))
    reverse = [contours[i].clockwise != (j > 0) for j, i in enumerate(indices)]
    if even or (any(reverse) and not all(reverse)):
        candidate = pathops.Path()
        for i, flip in zip(indices, reverse):
            path = pathops.Path(contours[i])
            if flip:
                path.reverse()
            candidate.addPath(path)
        if len(pathops.op(source, candidate, pathops.PathOp.XOR)):
            return None
    return " ".join(_reversed_ring(raw[i]) if flip else raw[i] for i, flip in zip(indices, reverse))


def write_fill_faces(root):
    """Normalize only painted faces. Preserve seam strokes, native shapes and paint order."""
    from pathops import PathOpsError

    def visit(parent, inherited_fill, inherited_rule, inherited_stroke):
        children = []
        for node in parent:
            tag = node.tag.rsplit("}", 1)[-1]
            fill = node.get("fill", inherited_fill)
            rule = node.get("fill-rule", inherited_rule)
            stroke = node.get("stroke", inherited_stroke)
            if tag in ("svg", "g", "defs", "mask"):
                visit(node, fill, rule, stroke)
            data = node.get("d", "")
            # Linked paints use the source object's bounding box. A jointly painted
            # stroke can also depend on the original open ends or traversal direction.
            if (tag != "path" or fill == "none" or fill.startswith("url(") or stroke != "none"
                    or (rule != "evenodd" and data.upper().count("M") <= 1)):
                children.append(node)
                continue
            try:
                pieces = filled_path_faces(data, rule)
            except PathOpsError:
                # Preserve the fitted paint and its original fill rule when Skia
                # cannot resolve an exceptionally ill-conditioned intersection.
                children.append(node)
                continue
            if node.get("id"):
                pieces = [" ".join(pieces)] if pieces else []
            for index, piece in enumerate(pieces):
                face = node if index == 0 else ET.Element(node.tag, node.attrib)
                face.set("d", piece)
                face.attrib.pop("fill-rule", None)
                if inherited_rule == "evenodd":
                    face.set("fill-rule", "nonzero")
                children.append(face)
        parent[:] = children

    visit(root, root.get("fill", "black"), root.get("fill-rule", "nonzero"), root.get("stroke", "none"))


SVG11_DOCTYPE = (
    b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" '
    b'"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">'
)


def write_trace(root, output, *, svg11_doctype=False, normalize_fills=True):
    if normalize_fills:
        write_fill_faces(root)
    ET.indent(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=output.parent, suffix=".tmp", delete=False
    ) as tmp:
        temporary = Path(tmp.name)
    try:
        with temporary.open("wb") as stream:
            if svg11_doctype:
                stream.write(b"<?xml version='1.0' encoding='utf-8'?>\n" + SVG11_DOCTYPE + b"\n")
            ET.ElementTree(root).write(stream, encoding="utf-8", xml_declaration=not svg11_doctype)
        if LITERAL_NEWLINES:
            literal_newlines(temporary)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    def painted_items(parent,inherited=""):
        for e in parent:
            fill=e.get("fill",inherited)
            if e.tag.rsplit("}",1)[-1]=="g" and e.get(EDIT_FACE_COUNT):
                yield from painted_items(e,fill)
            elif e.tag.rsplit("}",1)[-1] in ("path","circle","ellipse","rect","polygon","polyline") and fill.startswith(("#","url(")):
                yield fill
    paints=list(painted_items(root))
    line_inks = {
        el.get("stroke") for el in root if el.get("stroke", "").startswith("#")
    }
    return len(paints), len(set(paints) | line_inks)


# ElementTree writes a newline inside an attribute as &#10;, five bytes where the
# path grammar accepts one. Measured over the 24 drawings that overhead is 12 967
# of 127 128 KB, 10.2% of every file, and it buys nothing.
LITERAL_NEWLINES = True


def literal_newlines(path, attribute="d"):
    """Rewrite &#10; entities inside path data as literal newlines.

    ElementTree escapes newlines in attribute values because XML attribute-value
    normalisation would otherwise fold them into spaces (XML 1.0 section 3.3.3).
    That is harmless here: SVG path grammar lists #xA as whitespace in its own
    right (SVG 1.1 section 8.3.9), so whether a parser folds it to a space or
    leaves it alone the token stream is unchanged.

    Only matches in the named attribute are rewritten.
    """
    text = path.read_text(encoding="utf-8")
    pattern = r'(\b%s=")([^"]*)(")' % re.escape(attribute)

    def fix(match):
        return match.group(1) + match.group(2).replace("&#10;", "\n") + match.group(3)

    new = re.sub(pattern, fix, text, flags=re.S)
    if new != text:
        path.write_text(new, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="PNG file or directory of PNGs")
    parser.add_argument("output", type=Path, help="SVG file, or batch output directory")
    parser.add_argument("--canvas", type=parse_canvas, default="auto", metavar="auto|work|WxH",
                        help="export canvas: infer from the PNG (default), use the tracing grid, or set its size")
    parser.add_argument(
        "--work-pixels", type=int,
        help="override automatic grid rounding with a strict tracing pixel limit "
             f"(automatic target: {DEFAULT_WORK_PIXELS}); the export canvas is independent",
    )
    parser.add_argument("--svg11-doctype", action="store_true",
                        help="include the public SVG 1.1 DTD identifier in the XML prolog")
    parser.add_argument("--separate-fills", action="store_true",
                        help="keep the balanced fitted faces as individually selectable objects")
    parser.add_argument(
        "--quality",
        help="style: compact editable regions (default); other presets trade file size against source RGB fidelity",
        choices=("style", "balanced", "compact", "fidelity"),
        default="style",
    )
    parser.add_argument(
        "--native-gradients",
        action="store_true",
        help="allow source-validated editable linear and radial gradients in clean paper panels",
    )
    parser.add_argument("--budget-faces", type=float, help="multiply the face budget")
    parser.add_argument(
        "--budget-colors", type=float, help="multiply the colour budget"
    )
    parser.add_argument(
        "--keep-entities",
        action="store_true",
        help="write &#10; instead of literal newlines in path data",
    )
    parser.add_argument("--colors", type=int, help="override the global palette budget")
    parser.add_argument(
        "--faces",
        type=int,
        help="set the pruning target (small-mark recovery can add visible faces)",
    )
    parser.add_argument(
        "--scale", type=int, choices=(2, 3, 4), help="supersampling factor"
    )
    args = parser.parse_args()
    if args.work_pixels is not None and args.work_pixels < 1:
        parser.error("--work-pixels must be positive")
    for multiplier in (args.budget_colors, args.budget_faces):
        if multiplier is not None and (not np.isfinite(multiplier) or multiplier <= 0):
            parser.error("Budget multipliers must be positive and finite")
    if args.colors is not None and not 1 <= args.colors <= 512:
        parser.error("Expected 1..512 colours")
    if args.faces is not None and args.faces < 2:
        parser.error("Expected a face budget of at least two")
    # Set before any tracing starts: measured_budgets reads these names.
    global BUDGET_FACES, BUDGET_COLORS, LITERAL_NEWLINES

    if args.budget_faces is not None:
        BUDGET_FACES = args.budget_faces
    if args.budget_colors is not None:
        BUDGET_COLORS = args.budget_colors
    if args.keep_entities:
        LITERAL_NEWLINES = False
    if args.source.is_dir():
        files = sorted(
            p
            for p in args.source.iterdir()
            if p.is_file() and p.suffix.lower() == ".png"
        )
        if not files:
            parser.error("No PNG files in source directory")
        if args.output.suffix.lower() == ".svg" or (
            args.output.exists() and not args.output.is_dir()
        ):
            parser.error("A directory input requires an output directory")
        jobs = [(p, args.output / (p.stem + ".svg")) for p in files]
    else:
        if (
            args.output.suffix.lower() != ".svg"
            or args.source.resolve() == args.output.resolve()
        ):
            parser.error("Choose a distinct SVG output file")
        jobs = [(args.source, args.output)]
    for index, (source, dest) in enumerate(jobs, 1):
        t = time.perf_counter()
        info = {}
        count, palette = trace_file(
            source,
            dest,
            colors=args.colors,
            faces=args.faces,
            scale=args.scale,
            quality=args.quality,
            diagnostics=info,
            native_gradients=args.native_gradients,
            canvas=args.canvas,
            work_pixels=args.work_pixels,
            svg11_doctype=args.svg11_doctype,
            edit_groups=not args.separate_fills,
        )
        selected = info.get("face_curve", [])
        detail = (
            (" trials=" + ",".join(f"{n}:{sim:.4f}" for n, sim in selected))
            if selected
            else ""
        )
        face_prior = (
            info["faces_budget"] if info["faces_budget"] is not None else "natural"
        )
        work_w, work_h = info["work_size"]
        canvas_w, canvas_h = info["canvas_size"]
        print(
            f"[{index}/{len(jobs)}] {dest.name} {info['mode']} prior_faces={face_prior} "
            f"palette_limit={info['colors_budget']} actual_faces={count} actual_colors={palette}{detail} "
            f"work={work_w}x{work_h} canvas={canvas_w}x{canvas_h} ({info['canvas_reason']}) "
            f"time={time.perf_counter() - t:.1f}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
