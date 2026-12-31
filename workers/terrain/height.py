#!/usr/bin/env python3
"""What is written where we have no height or don't want one."""

import os

import numpy as np

# `gdalwarp` sentinel; must not be 0 – zero is a valid height
NODATA = -9999.0


def fill_nodata(grid, missing, pool=None):
    """Fill missing heights with the nearest valid one, not a constant."""
    if not missing.any() or missing.all():
        return grid
    g = grid.copy()
    valid = ~missing
    # rows first, then columns: a corner pixel may have no valid neighbour in either
    for axis in (1, 0):
        # 611 a line without a gap or without a height stays as it is
        lines = np.flatnonzero((~valid).any(axis=axis) & valid.any(axis=axis))
        if not lines.size:
            continue
        # 611 each line fills on its own, so the lines split across threads
        parts = np.array_split(lines, 2 * (os.cpu_count() or 1) if pool else 1)
        parts = [p for p in parts if p.size]

        def fill(part, axis=axis):
            pick = (part, slice(None)) if axis == 1 else (slice(None), part)
            return pick, _fill_lines(g[pick], valid[pick], axis)

        for pick, (sub_g, sub_v) in pool.map(fill, parts) if pool else map(fill, parts):
            g[pick], valid[pick] = sub_g, sub_v
    return g


def _fill_lines(g, valid, axis):
    """One pass of `fill_nodata` along `axis`; returns the lines and where they now have heights."""
    n = g.shape[axis]
    shape = [1, 1]
    shape[axis] = n
    idx = np.broadcast_to(np.arange(n).reshape(shape), g.shape)
    fwd = np.maximum.accumulate(np.where(valid, idx, -1), axis=axis)
    back = np.flip(np.minimum.accumulate(np.flip(np.where(valid, idx, n), axis=axis), axis=axis), axis=axis)
    d_fwd = np.where(fwd < 0, n + 1, idx - fwd)
    d_back = np.where(back >= n, n + 1, back - idx)
    v_fwd = np.take_along_axis(g, fwd.clip(0, n - 1), axis)
    v_back = np.take_along_axis(g, back.clip(0, n - 1), axis)
    has_fwd, has_back = d_fwd <= n, d_back <= n
    # linear between two valid sides: jumping to the nearer one leaves a seam
    total = np.where(has_fwd, d_fwd, 0) + np.where(has_back, d_back, 0)
    share = np.divide(np.where(has_back, d_back, 0), np.maximum(total, 1), dtype=np.float64)
    both = has_fwd & has_back
    value = np.where(both, v_fwd * share + v_back * (1.0 - share), np.where(has_fwd, v_fwd, v_back))
    found = has_fwd | has_back
    g = np.where(valid, g, np.where(found, value.astype(g.dtype), g))
    valid = valid | found
    return g, valid


def edge_height(grid, known):
    """Median height on the region's edge – the plane outside, keeping the wall low."""
    inner = known.copy()
    inner[1:, :] &= known[:-1, :]
    inner[:-1, :] &= known[1:, :]
    inner[:, 1:] &= known[:, :-1]
    inner[:, :-1] &= known[:, 1:]
    edge = grid[known & ~inner]
    if not edge.size:
        edge = grid[known]
    return float(np.median(edge)) if edge.size else 0.0


def off_the_plane(heights, ground, plane, bits):
    """Ground that would encode as the plane, a step above it: the app reads the plane as no ground."""
    if plane is None:
        return heights
    step = (1 << (8 - bits)) / 256.0
    clash = ground & (np.abs(heights - plane) < step / 2)
    return np.where(clash, np.asarray(plane + step, dtype=heights.dtype), heights)


def flatten_outside(grid, known, height):
    """One height for the whole run outside the region – a plane has no slope to shade."""
    return np.where(known, grid, np.asarray(height, dtype=grid.dtype))


def fill_abroad(grid, keep, home, fill, fill_missing):
    """Ground beyond the state (`home`) from `fill` where it has a height, and where ground is."""
    take = ~keep & ~home & ~fill_missing
    return close_slivers(np.where(take, fill.astype(grid.dtype), grid), keep | take)


def close_slivers(grid, ground):
    """Gaps a pixel or two wide between ground and ground, filled across, and where ground is."""
    # the region's and the state's outlines differ by a hair, and a pixel between is in neither
    # past the grid's edge nothing is known, so a gap running off it stays
    closed = ~_grown(~_grown(ground, False), True)
    sliver = closed & ~ground
    if not sliver.any():
        return grid, ground
    return np.where(sliver, fill_nodata(grid, ~ground), grid), ground | sliver


def _grown(mask, outside):
    """The mask and the eight pixels round each of its own, `outside` standing past the edge."""
    wide = np.pad(mask, 1, constant_values=outside)
    rows = wide[:-2] | wide[1:-1] | wide[2:]
    return rows[:, :-2] | rows[:, 1:-1] | rows[:, 2:]
