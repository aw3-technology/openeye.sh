"""IoU cost matrices and linear assignment (pure numpy, no scipy/lap)."""

from __future__ import annotations

import numpy as np


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise IoU between ``a`` (N,4) and ``b`` (M,4) boxes in xyxy."""
    a = np.asarray(a, dtype=float).reshape(-1, 4)
    b = np.asarray(b, dtype=float).reshape(-1, 4)
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0])
    iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2])
    iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-12), 0.0)


def _hungarian(cost: np.ndarray) -> np.ndarray:
    """Minimum-cost assignment for a rectangular cost matrix (rows <= cols).

    Classic O(n^2 m) shortest augmenting path (Kuhn-Munkres with potentials).
    Returns ``col_for_row`` of length n.
    """
    n, m = cost.shape
    inf = float("inf")
    u = np.zeros(n + 1)
    v = np.zeros(m + 1)
    p = np.zeros(m + 1, dtype=int)  # p[j] = row (1-based) assigned to column j
    way = np.zeros(m + 1, dtype=int)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = np.full(m + 1, inf)
        used = np.zeros(m + 1, dtype=bool)
        while True:
            used[j0] = True
            i0 = p[j0]
            free = ~used
            free[0] = False
            cur = cost[i0 - 1] - u[i0] - v[1:]
            cols = np.nonzero(free[1:])[0] + 1
            better = cur[cols - 1] < minv[cols]
            minv[cols[better]] = cur[cols - 1][better]
            way[cols[better]] = j0
            j1 = cols[np.argmin(minv[cols])]
            delta = minv[j1]
            u[p[used]] += delta
            v[used] -= delta
            minv[free] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    col_for_row = np.full(n, -1, dtype=int)
    for j in range(1, m + 1):
        if p[j]:
            col_for_row[p[j] - 1] = j - 1
    return col_for_row


def linear_assignment(
    cost: np.ndarray, thresh: float
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Solve the assignment and drop pairs whose cost exceeds ``thresh``.

    Returns ``(matches, unmatched_rows, unmatched_cols)``.
    """
    cost = np.asarray(cost, dtype=float)
    n, m = cost.shape if cost.ndim == 2 else (0, 0)
    if n == 0 or m == 0:
        return [], list(range(n)), list(range(m))
    transposed = n > m
    c = cost.T if transposed else cost
    # Costs above the threshold can never be accepted: cap them so they do
    # not distort the optimum among acceptable pairs.
    c = np.minimum(c, thresh + 1.0)
    col_for_row = _hungarian(c)
    matches = []
    for r, col in enumerate(col_for_row):
        if col < 0:
            continue
        row_i, col_i = (col, r) if transposed else (r, col)
        if cost[row_i, col_i] <= thresh:
            matches.append((int(row_i), int(col_i)))
    mr = {r for r, _ in matches}
    mc = {c_ for _, c_ in matches}
    return (
        sorted(matches),
        [i for i in range(n) if i not in mr],
        [j for j in range(m) if j not in mc],
    )
