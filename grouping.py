"""
The greedy loop of mapping.group_lines in numba (imported inside it: `import mapping` stays free
of numba).

The same arithmetic and order as the numpy loop it replaced (and as viewer/src/grouping.ts): the
lines sorted best first, each line still free becomes a representative and takes every free line
whose anchors both lie within `distance` of its own (or of its own the other way round), the
squares of the differences in x and y added in that order and compared with `d2` in float64; the
candidates are the lines of the 3 x 3 cells around each of its anchors (mapping._cell_index), its
members in ascending order.

Also Ward's linkage of mapping._ward_sectors (ward_linkage, imported inside it as well): SciPy's
nearest-neighbour chain copied into numba so that it works in place on the condensed distances,
without SciPy's copy of them, bit for bit SciPy's linkage (the routine and SciPy's licence below).
"""

import math

import numpy as np
from numba import njit


@njit(cache=True)
def _close(px, py, qx, qy, d2):
    dx = px - qx
    dy = py - qy
    return dx * dx + dy * dy <= d2


@njit(cache=True)
def greedy(a1, a2, rows, order, keys, low, high, width, distance, d2, free, begin, end,
           reps, members, sizes, n_reps, n_members):
    """Groups of the lines at positions begin..end-1 of rows (best first) that are still free.

    a1, a2: the anchors (x, y) of all lines, rows: the lines of this part in their order; order,
    keys, low, high, width: mapping._cell_index of a1[rows]. A representative's position goes to
    reps[n_reps], its members' positions (ascending) to members from n_members on and their count
    to sizes[n_reps]; free is cleared for every member. Returns the new n_reps and n_members.
    """
    for i in range(begin, end):
        if not free[i]:
            continue
        r = rows[i]
        first = n_members
        for p in range(2):
            px = a1[r, 0] if p == 0 else a2[r, 0]
            py = a1[r, 1] if p == 0 else a2[r, 1]
            cx = np.int64(math.floor(px / distance))
            cy = np.int64(math.floor(py / distance))
            y0 = max(cy - 1, low[1])
            y1 = min(cy + 1, high[1])
            if y0 > y1:
                continue
            for x in range(max(cx - 1, low[0]), min(cx + 1, high[0]) + 1):
                row = (x - low[0]) * width - low[1]  # the key of cell (x, y) is row + y
                lo = np.searchsorted(keys, row + y0, side="left")
                hi = np.searchsorted(keys, row + y1, side="right")
                for s in range(lo, hi):
                    k = order[s]
                    if not free[k]:
                        continue  # taken already, or met before through the other anchor's cells
                    q = rows[k]
                    same = (_close(a1[q, 0], a1[q, 1], a1[r, 0], a1[r, 1], d2)
                            and _close(a2[q, 0], a2[q, 1], a2[r, 0], a2[r, 1], d2))
                    flipped = (_close(a1[q, 0], a1[q, 1], a2[r, 0], a2[r, 1], d2)
                               and _close(a2[q, 0], a2[q, 1], a1[r, 0], a1[r, 1], d2))
                    if same or flipped:
                        free[k] = False
                        members[n_members] = k
                        n_members += 1
        members[first:n_members] = np.sort(members[first:n_members])
        reps[n_reps] = i
        sizes[n_reps] = n_members - first
        n_reps += 1
    return n_reps, n_members


@njit(cache=True)
def gather(members, start, order, out):
    """The members of the groups in `order` one after another: group g's are members[start[g]:start[g + 1]]."""
    n = 0
    for g in order:
        for s in range(start[g], start[g + 1]):
            out[n] = members[s]
            n += 1


# ---------------------------------------------------------------------------------------------
# Ward's linkage of mapping._ward_sectors, in place on the condensed distances
#
# The routine below (_condensed, _ward_chain, _ward_labels) is adapted from SciPy 1.18.1
# (scipy/cluster/hierarchy/_hierarchy.pyx: condensed_index, nn_chain with method "ward", LinkageUnionFind and
# label; scipy/cluster/hierarchy/_hierarchy_distance_update.pxi: _ward). SciPy's copyright notice and licence
# text, copied word for word from the LICENSE.txt of the installed SciPy 1.18.1
# (scipy-1.18.1.dist-info/LICENSE.txt, its first part: SciPy's own licence, before the licences of the software
# its binary distribution bundles):
#
# Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
# 1. Redistributions of source code must retain the above copyright
#    notice, this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above
#    copyright notice, this list of conditions and the following
#    disclaimer in the documentation and/or other materials provided
#    with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its
#    contributors may be used to endorse or promote products derived
#    from this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
# A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
# OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
# LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
# THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.


@njit(cache=True)
def _condensed(n, i, j):
    """The position of the pair (i, j), i != j, in SciPy's condensed distances of n points (condensed_index)."""
    if i < j:
        return n * i - (i * (i + 1)) // 2 + (j - i - 1)
    return n * j - (j * (j + 1)) // 2 + (i - j - 1)


@njit(cache=True)
def _ward_chain(D, n):
    """SciPy's nn_chain for Ward on the condensed distances D of n points, in place: D is overwritten (SciPy's
    works on a copy). The merges in the order found (unsorted, unlabelled; SciPy's Z before its sort). The same
    float operations in the same order as SciPy's _ward, and its tie rule: the chain's previous cluster is the
    nearest unless another is strictly nearer, then the first such index. D must hold only finite values
    (ValueError otherwise, as SciPy's linkage)."""
    for k in range(len(D)):
        if not np.isfinite(D[k]):
            raise ValueError("The condensed distance matrix must contain only finite values.")
    Z = np.empty((n - 1, 4))
    size = np.ones(n, dtype=np.int32)
    chain = np.empty(n, dtype=np.int32)
    chain_length = 0
    y = 0
    current_min = np.inf
    for k in range(n - 1):
        if chain_length == 0:
            chain_length = 1
            for i in range(n):
                if size[i] > 0:
                    chain[0] = i
                    break
        while True:  # along the chain of nearest neighbours until two are each other's
            x = chain[chain_length - 1]
            if chain_length > 1:
                y = chain[chain_length - 2]
                current_min = D[_condensed(n, x, y)]
            else:
                current_min = np.inf
            for i in range(n):
                if size[i] == 0 or x == i:
                    continue
                dist = D[_condensed(n, x, i)]
                if dist < current_min:
                    current_min = dist
                    y = i
            if chain_length > 1 and y == chain[chain_length - 2]:
                break
            chain[chain_length] = y
            chain_length += 1
        chain_length -= 2
        if x > y:
            x, y = y, x
        nx = size[x]
        ny = size[y]
        Z[k, 0] = x
        Z[k, 1] = y
        Z[k, 2] = current_min
        Z[k, 3] = nx + ny
        size[x] = 0
        size[y] = nx + ny
        for i in range(n):
            ni = size[i]
            if ni == 0 or i == y:
                continue
            d_xi = D[_condensed(n, i, x)]
            d_yi = D[_condensed(n, i, y)]
            t = 1.0 / (nx + ny + ni)
            D[_condensed(n, i, y)] = np.sqrt((ni + nx) * t * d_xi * d_xi +
                                               (ni + ny) * t * d_yi * d_yi -
                                               ni * t * current_min * current_min)
    return Z


@njit(cache=True)
def _ward_root(parent, x):
    """The root of x in the union-find of the labelling, halving the path behind it (LinkageUnionFind.find)."""
    p = x
    while parent[x] != x:
        x = parent[x]
    while parent[p] != x:
        p, parent[p] = parent[p], x
    return x


@njit(cache=True)
def _ward_labels(Z, n):
    """SciPy's label() on the merges sorted by height, in place: each merge's two clusters by their final numbers
    (the lower first), its size."""
    parent = np.arange(2 * n - 1).astype(np.int32)
    sizes = np.ones(2 * n - 1, dtype=np.int32)
    next_label = n
    for i in range(n - 1):
        x_root = _ward_root(parent, np.int32(Z[i, 0]))
        y_root = _ward_root(parent, np.int32(Z[i, 1]))
        if x_root < y_root:
            Z[i, 0], Z[i, 1] = x_root, y_root
        else:
            Z[i, 0], Z[i, 1] = y_root, x_root
        parent[x_root] = next_label
        parent[y_root] = next_label
        s = sizes[x_root] + sizes[y_root]
        sizes[next_label] = s
        next_label += 1
        Z[i, 3] = s


def ward_linkage(points: np.ndarray) -> np.ndarray:
    """scipy.cluster.hierarchy.linkage(points, method="ward"), bit for bit, without its copy of the distances:
    SciPy's pdist, then SciPy 1.18.1's nearest-neighbour chain run in place on them (_ward_chain), the stable
    sort of the merges by height and the labelling (_ward_labels). The points are not changed. Memory: the
    condensed distances (8 B a pair) and the linkage; SciPy's linkage holds a copy of the distances besides.
    tests/test_view_columns.py::test_the_linkage_is_scipys_bit_for_bit compares it with the installed SciPy's: that
    test failing after a SciPy upgrade means SciPy's routine changed, and this copy follows it."""
    from scipy.spatial.distance import pdist

    n = len(points)
    distances = pdist(np.ascontiguousarray(points, dtype=np.float64))
    Z = _ward_chain(distances, n)
    del distances
    Z = Z[np.argsort(Z[:, 2], kind="mergesort")]
    _ward_labels(Z, n)
    return Z
