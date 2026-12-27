#!/usr/bin/env python3
"""Heights from the model – a profile along each edge at a fixed step, bilinear from the mosaic."""

import heapq
import json
import math
import os
import re
import subprocess
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import format as fmt  # noqa: E402

E7 = 1e7
# `gdalwarp` sentinel; never 0 – zero is a valid height
NODATA = -9999.0
# margin so bilinear sampling has a neighbour at the edge too
MARGIN_PX = 2
# sampling window side in pixels; a whole degree of a 5 m model would be 1.3 GB
WINDOW_PX = 4096
DEGREE_M = 111320.0
# distance between profile samples
STEP_M = 5.0
# how far past the model's edge its last height may be taken; a z12 tile is 6.4 km wide
REACH_M = 5000.0
NO_LIMIT = math.inf
# along how much road a neighbour's model leaves ours: they lie decimetres apart
JOIN_M = 100.0
# GLO-30 is averaged over this much road: its treetops were a third more climb in woods
COARSE_MEAN_M = 200.0
# bridges and tunnels don't stand on the terrain, so their profile is a straight line
ABOVE_TERRAIN = ("bridge", "tunnel")


def resolution(dem):
    info = json.loads(subprocess.run(["gdalinfo", "-json", dem], check=True, capture_output=True, text=True).stdout)
    gt = info["geoTransform"]
    return abs(gt[1]), abs(gt[5])


def _size(hdr):
    text = open(hdr, encoding="utf-8").read()
    w = int(re.search(r"^samples\s*=\s*(\d+)", text, re.M).group(1))
    h = int(re.search(r"^lines\s*=\s*(\d+)", text, re.M).group(1))
    return w, h


def _grid(dem, path, w, s, e, n, dx, dy):
    """A mosaic cutout at native resolution as raw Float32."""
    subprocess.run(
        [
            "gdalwarp",
            "-q",
            "-overwrite",
            "-te",
            # numpy 2 writes its own numbers as `np.float64(…)`
            *(repr(float(side)) for side in (w, s, e, n)),
            "-tr",
            repr(float(dx)),
            repr(float(dy)),
            "-r",
            "near",
            "-ot",
            "Float32",
            "-dstnodata",
            str(NODATA),
            "-of",
            "ENVI",
            dem,
            path,
        ],
        check=True,
    )
    width, height = _size(os.path.splitext(path)[0] + ".hdr")
    return np.fromfile(path, dtype="<f4").reshape(height, width)


def bilinear(grid, col, row):
    """Height at a grid point; a missing neighbour gets no weight, none at all is NaN."""
    h, w = grid.shape
    c = np.clip(col, 0, w - 1)
    r = np.clip(row, 0, h - 1)
    c0 = np.floor(c).astype(np.int64)
    r0 = np.floor(r).astype(np.int64)
    c1 = np.minimum(c0 + 1, w - 1)
    r1 = np.minimum(r0 + 1, h - 1)
    fc, fr = c - c0, r - r0
    total = np.zeros(len(c), dtype=np.float64)
    weights = np.zeros(len(c), dtype=np.float64)
    for rr, cc, weight in (
        (r0, c0, (1 - fr) * (1 - fc)),
        (r0, c1, (1 - fr) * fc),
        (r1, c0, fr * (1 - fc)),
        (r1, c1, fr * fc),
    ):
        v = grid[rr, cc].astype(np.float64)
        valid = v > NODATA + 1.0
        total += np.where(valid, v * weight, 0.0)
        weights += np.where(valid, weight, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(weights > 0, total / weights, np.nan)


def _by_windows(lat, lon, window):
    """Points by squares of side `window` – one grid in memory at a time."""
    key = np.stack([np.floor(lon / window), np.floor(lat / window)], axis=1).astype(np.int64)
    cells, where = np.unique(key, axis=0, return_inverse=True)
    for i, (west, south) in enumerate(cells):
        yield west * window, south * window, np.flatnonzero(where.ravel() == i)


def sample(dem, lat, lon, tmp="/tmp/routing-heights"):
    """Height (m) for every point, NaN where the model has nothing."""
    dx, dy = resolution(dem)
    window = min(1.0, max(dx, dy) * WINDOW_PX)
    out = np.full(len(lat), np.nan)
    os.makedirs(tmp, exist_ok=True)
    path = os.path.join(tmp, "grid.raw")
    for west, south, idx in _by_windows(lat, lon, window):
        la, lo = lat[idx], lon[idx]
        # aligned to source pixels, so pixel centres don't shift
        w = west + math.floor((lo.min() - west) / dx - MARGIN_PX) * dx
        e = west + math.ceil((lo.max() - west) / dx + MARGIN_PX) * dx
        s = south + math.floor((la.min() - south) / dy - MARGIN_PX) * dy
        n = south + math.ceil((la.max() - south) / dy + MARGIN_PX) * dy
        grid = _grid(dem, path, w, s, e, n, dx, dy)
        out[idx] = bilinear(grid, (lo - w) / dx - 0.5, (n - la) / dy - 0.5)
        del grid
    return out


def sample_over_border(dem, abroad, lat, lon):
    """The region's own model; a point where it has nothing asks the neighbours' in turn."""
    out = sample(dem, lat, lon)
    for other in abroad:
        empty = np.isnan(out)
        if not empty.any():
            break
        out[empty] = sample(other, lat[empty], lon[empty])
    return out


def past_border(path):
    """`(lat, lon)` → which points lie outside the state whose outline `path` holds."""
    import shapely  # noqa: PLC0415

    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    parts = [shapely.from_geojson(json.dumps(p["geometry"])) for p in data.get("features") or [{"geometry": data}]]
    state = shapely.union_all(shapely.make_valid(parts))
    shapely.prepare(state)
    return lambda lat, lon: ~shapely.contains_xy(state, lon, lat)


def _beside(mask):
    """The mask with the point before and after each of its own."""
    out = mask.copy()
    out[1:] |= mask[:-1]
    out[:-1] |= mask[1:]
    return out


class Ground:
    """Heights along edges: at home the state's own model first, past the border the neighbours'.

    Past it our own comes last, after GLO-30: it is bent there, tens of metres off.
    """

    def __init__(self, dem, abroad, past, coarse, lat, lon, ends, step_m):
        self.own = sample(dem, lat, lon)
        self.past = past(lat, lon)
        self.next_door = np.full(len(lat), np.nan)
        # the last points at home too: there both models tell how far apart they lie
        wanted = _beside(self.past) | np.isnan(self.own)
        for other in abroad:
            ask = wanted & np.isnan(self.next_door)
            if ask.any():
                self.next_door[ask] = sample(other, lat[ask], lon[ask])
        known = ~np.isnan(self.next_door)
        self.theirs = np.where(self.past, known, np.isnan(self.own) & known)
        self.height = np.where(self.theirs, self.next_door, self.own)
        self.coarse = np.full(len(lat), np.nan)
        self.apart = np.full(len(lat), np.nan)
        empty = self.past & ~known
        if coarse and empty.any():
            # whole edges: the mean at the border needs the road at home too
            edges = [slice(a, b) for a, b in zip([0, *ends[:-1]], ends) if empty[a:b].any()]
            ask = np.zeros(len(lat), dtype=bool)
            for edge in edges:
                ask[edge] = True
            try:
                self.coarse[ask] = sample(coarse, lat[ask], lon[ask])
                for edge in edges:
                    known_here = np.where(empty[edge], np.nan, self.height[edge])
                    self.apart[edge] = _mean_apart(known_here - self.coarse[edge], step_m)
                    self.coarse[edge] = _mean_along(self.coarse[edge], step_m)
                self.coarse[~_beside(empty)] = np.nan
            except Exception as e:  # noqa: BLE001
                print(f"::warning::{coarse} couldn't be read ({e}) – roads no other model covers stay level.")
        rough = empty & ~np.isnan(self.coarse)
        self.height[rough] = np.nan
        self.used = int(rough.sum())

    def _apart(self, i, j):
        """Ours minus theirs at the seam from `i` to `j`; 0 where no point has both."""
        for at in (i, j):
            gap = self.own[at] - self.next_door[at]
            if not np.isnan(gap):
                return gap
        return 0.0

    def piece(self, start, end, step_m):
        """One edge's heights joined at the border, GLO-30's, how far it lies off, and our own."""
        v = self.height[start:end].copy()
        theirs, past = self.theirs[start:end], self.past[start:end]
        fix = np.zeros(len(v))
        for i in np.flatnonzero(theirs[1:] != theirs[:-1]):
            forward = past[i + 1] and (not past[i] or not theirs[i + 1])
            near, far, way = (i, i + 1, 1) if forward else (i + 1, i, -1)
            if not past[far]:
                continue
            gap = self._apart(start + near, start + far) * (1 if theirs[far] else -1)
            k = far
            while 0 <= k < len(v) and theirs[k] == theirs[far] and past[k]:
                left = 1 - abs(k - far) * step_m / JOIN_M
                if left <= 0:
                    break
                fix[k] += gap * left
                k += way
        return v + fix, self.coarse[start:end], self.apart[start:end], self.own[start:end]


def _mean_along(v, step_m):
    """A moving mean over COARSE_MEAN_M of road, narrower towards the ends so they stay."""
    n = len(v)
    if np.isnan(v).any():
        return v
    i = np.arange(n)
    side = np.minimum(int(COARSE_MEAN_M / step_m / 2), np.minimum(i, n - 1 - i))
    total = np.concatenate([[0.0], np.cumsum(v)])
    return (total[i + side + 1] - total[i - side]) / (2 * side + 1)


def _mean_apart(gap, step_m):
    """Beside a hole, the mean gap of two models over JOIN_M: one treetop says little."""
    out = np.full(len(gap), np.nan)
    side = int(JOIN_M / step_m)
    for i in np.flatnonzero(_beside(np.isnan(gap)) & ~np.isnan(gap)):
        out[i] = np.nanmean(gap[max(0, i - side) : i + side + 1])
    return out


def _fill_coarse(v, coarse, apart, may, step_m):
    """Holes of a profile from the coarse model, moved to meet the ground at their ends.

    The mean cuts a ridge off, so what it lacks right at the end fades out over JOIN_M.
    """
    out = v.copy()
    holes = np.isnan(v) & ~np.isnan(coarse) & may
    edges = np.flatnonzero(np.diff(np.concatenate([[0], holes.view(np.int8), [0]])))
    for a, b in zip(edges[::2], edges[1::2]):
        at = [i for i in (a - 1, b) if 0 <= i < len(v) and not np.isnan(v[i] - coarse[i])]
        if not at:
            continue
        here = np.arange(a, b)
        gaps = [v[i] - coarse[i] for i in at]
        steady = [gap if np.isnan(apart[i]) else apart[i] for i, gap in zip(at, gaps)]
        out[a:b] = coarse[a:b] + np.interp(here, at, steady)
        fade = min(JOIN_M / step_m, b - a + 1)
        for i, gap, lasting in zip(at, gaps, steady):
            out[a:b] += (gap - lasting) * np.clip(1 - np.abs(here - i) / fade, 0, None)
    return out


def fill_from_neighbours(heights, edges, nodes, taken=None, reach_m=NO_LIMIT, coarse=None):
    """A node without a height takes the nearest one along the roads, `reach_m` at most.

    `taken` says how far a node's own height already came from, and learns it for the
    filled ones; `coarse` has heights in the same unit whose differences are added on the way.
    """
    coarse = coarse or {}
    taken = {} if taken is None else taken
    missing = set(nodes) - set(heights)
    if not missing:
        return 0
    roads = {}
    for h in edges:
        a, b, metres = h["from"], h["to"], h["length_cm"] / 100
        if a in missing or b in missing:
            roads.setdefault(a, []).append((b, metres))
            roads.setdefault(b, []).append((a, metres))
    queue = [(taken.get(u, 0.0), u, heights[u]) for u in roads if u in heights]
    heapq.heapify(queue)
    while queue:
        far, u, height = heapq.heappop(queue)
        if u in missing:
            missing.discard(u)
            heights[u], taken[u] = height, far
        elif far > taken.get(u, 0.0):
            continue
        for v, metres in roads.get(u, []):
            if v in missing and far + metres <= reach_m:
                rise = coarse[v] - coarse[u] if far + metres <= REACH_M and u in coarse and v in coarse else 0
                heapq.heappush(queue, (far + metres, v, height + rise))
    return len(missing)


def drop_beyond(network, heights):
    """Edges past the model's reach go: at 0 m or a far height they would climb falsely."""
    kept = [h for h in network.edges if not h.pop("beyond", False) and h["from"] in heights and h["to"] in heights]
    network.beyond = len(network.edges) - len(kept)
    if not network.beyond:
        return
    network.edges = kept
    pairs = {(h["from"], h["to"]) for h in kept}
    pairs |= {(b, a) for a, b in pairs}
    network.restrictions = [r for r in network.restrictions if all(tuple(e) in pairs for e in r["edges"])]
    used = {u for pair in pairs for u in pair}
    network.nodes = {u: at for u, at in network.nodes.items() if u in used}


def fill(network, dem, reach_m=NO_LIMIT, abroad=()):
    """`network.heights` from the model; returns (from model, from neighbours, none)."""
    ids = list(network.nodes)
    lat = np.array([network.nodes[u][0] for u in ids], dtype=np.float64) / E7
    lon = np.array([network.nodes[u][1] for u in ids], dtype=np.float64) / E7
    v = sample_over_border(dem, abroad, lat, lon)
    has = ~np.isnan(v)
    heights = {u: int(round(float(x))) for u, x, ok in zip(ids, v, has) if ok}
    from_model = len(heights)
    if not heights:
        return 0, 0, len(ids)
    none = fill_from_neighbours(heights, network.edges, ids, reach_m=reach_m)
    if reach_m < NO_LIMIT:
        drop_beyond(network, heights)
    network.heights = heights
    return from_model, len(heights) - from_model, none


def _samples(points, step_m, length_m):
    """Points along the polyline every `step_m`; the last is always the edge's end."""
    lat = np.array([b[0] for b in points], dtype=np.float64) / E7
    lon = np.array([b[1] for b in points], dtype=np.float64) / E7
    # planar approximation places samples, it doesn't measure length
    dy = np.diff(lat) * DEGREE_M
    dx = np.diff(lon) * DEGREE_M * math.cos(math.radians(float(lat.mean())))
    at = np.concatenate([[0.0], np.cumsum(np.hypot(dx, dy))])
    if at[-1] <= 0 or length_m <= 0:
        return lat[:1], lon[:1]
    # the phone counts samples from `length_cm`, so they're placed by it
    at *= length_m / at[-1]
    n = fmt.sample_count(length_m, step_m)
    pos = np.arange(n - 1) * step_m
    pos = np.append(pos, length_m)
    return np.interp(pos, at, lat), np.interp(pos, at, lon)


def _no_holes(v):
    """Holes in a profile bridged from valid neighbours; an empty one stays empty."""
    valid = ~np.isnan(v)
    if not valid.any():
        return None
    if valid.all():
        return v
    at = np.flatnonzero(valid)
    return np.interp(np.arange(len(v)), at, v[at])


def _far(v, step_m):
    """How far each sample is from the nearest one the model has, in metres."""
    at = np.flatnonzero(~np.isnan(v))
    i = np.arange(len(v))
    after = np.searchsorted(at, i)
    before = at[np.clip(after - 1, 0, None)]
    return np.minimum(np.abs(i - before), np.abs(at[np.clip(after, None, len(at) - 1)] - i)) * step_m


def _smoothed(v):
    """[1 2 1] twice – at a 5 m step the model's noise exceeds the road's slope."""
    if len(v) < 3:
        return v
    for _ in range(2):
        v = np.concatenate([v[:1], (v[:-2] + 2 * v[1:-1] + v[2:]) / 4, v[-1:]])
    return v


def _straight(v):
    return np.linspace(v[0], v[-1], len(v))


def profiles(network, dem, step_m=STEP_M, reach_m=NO_LIMIT, abroad=(), past=None, coarse=None):
    """`edge["profile"]` – heights in dm every `step_m`; returns (with profile, without)."""
    lat, lon, pieces = [], [], []
    for h in network.edges:
        la, lo = _samples([network.nodes[h["from"]], *h["geom"], network.nodes[h["to"]]], step_m, h["length_cm"] / 100)
        pieces.append(len(la))
        lat.append(la)
        lon.append(lo)
    if not pieces:
        return 0, 0
    lat, lon = np.concatenate(lat), np.concatenate(lon)
    ends = np.cumsum(pieces)
    ground = Ground(dem, abroad, past, coarse, lat, lon, ends, step_m) if past else None
    v = ground.height if ground else sample_over_border(dem, abroad, lat, lon)
    network.coarse = ground.used if ground else 0
    del lat, lon

    with_profile = 0
    for h, end, count in zip(network.edges, ends, pieces):
        piece, rough, apart, own = v[end - count : end], None, None, None
        if ground:
            piece, rough, apart, own = ground.piece(end - count, end, step_m)
        whole = _no_holes(piece)
        if whole is None or len(whole) < 2:
            h["profile"] = []
            if ground and count > 1 and ground.past[end - count : end].all() and not np.isnan(rough).any():
                h["rough"], h["own"] = rough, own
            continue
        far = _far(piece, step_m)
        if far.max() > reach_m:
            h["profile"], h["beyond"] = [], True
            continue
        h["taken"] = (float(far[0]), float(far[-1]))
        if rough is not None:
            whole = _no_holes(_fill_coarse(piece, rough, apart, far <= REACH_M, step_m))
        h["profile"] = _profile(h, whole)
        with_profile += 1
    return with_profile, len(network.edges) - with_profile


def _profile(h, v):
    """An edge's heights as the archive keeps them, in dm."""
    above = any(h["tags"].get(k, "no") not in ("no", "") for k in ABOVE_TERRAIN)
    return [int(round(x * 10)) for x in (_straight(v) if above else _smoothed(v))]


def _to_nodes(h, from_dm, to_dm):
    """Profile ends onto node heights; the difference spreads along the edge, no jump."""
    p = h["profile"]
    d0, d1 = from_dm - p[0], to_dm - p[-1]
    if d0 or d1:
        fix = np.linspace(d0, d1, len(p))
        h["profile"] = [int(round(v + o)) for v, o in zip(p, fix)]


def _own_ends(edges, node_dm):
    """Roads past the border that touch no road from home keep our own model's heights."""
    lone = {}
    for h in edges:
        if "own" in h and h["from"] not in node_dm and h["to"] not in node_dm:
            for node, x in ((h["from"], h["own"][0]), (h["to"], h["own"][-1])):
                if not np.isnan(x):
                    lone[node] = int(round(x * 10))
    node_dm.update(lone)
    return bool(lone)


def fill_with_profiles(network, dem, step_m=STEP_M, reach_m=NO_LIMIT, abroad=(), past=None, coarse=None):
    """Edge profiles, and node heights from their ends – one sampling for both."""
    with_profile, without_profile = profiles(network, dem, step_m, reach_m, abroad, past, coarse)
    ends, taken = {}, {}
    for h in network.edges:
        p = h.get("profile")
        for node, metres in zip((h["from"], h["to"]), h.pop("taken", ())):
            taken[node] = min(metres, taken.get(node, metres))
        if p:
            ends.setdefault(h["from"], []).append(p[0])
            ends.setdefault(h["to"], []).append(p[-1])
    node_dm = {u: int(round(sum(v) / len(v))) for u, v in ends.items()}
    for h in network.edges:
        if h.get("profile"):
            _to_nodes(h, node_dm[h["from"]], node_dm[h["to"]])
    from_model = len(node_dm)
    if not node_dm:
        return 0, 0, len(network.nodes), with_profile, without_profile
    rough = {}
    for h in network.edges:
        if "rough" in h:
            rough[h["from"]], rough[h["to"]] = (int(round(x * 10)) for x in (h["rough"][0], h["rough"][-1]))
    nodes = list(network.nodes)
    none = fill_from_neighbours(node_dm, network.edges, nodes, taken, reach_m, rough)
    if none and _own_ends(network.edges, node_dm):
        none = fill_from_neighbours(node_dm, network.edges, nodes, taken, reach_m, rough)
    for h in network.edges:
        v, _ = h.pop("rough", None), h.pop("own", None)
        if v is not None and all(u in node_dm and taken.get(u, 0) <= REACH_M for u in (h["from"], h["to"])):
            h["profile"] = _profile(h, v)
            _to_nodes(h, node_dm[h["from"]], node_dm[h["to"]])
            with_profile, without_profile = with_profile + 1, without_profile - 1
    heights = {u: int(round(dm / 10)) for u, dm in node_dm.items()}
    if reach_m < NO_LIMIT:
        drop_beyond(network, heights)
    network.heights = heights
    return (from_model, len(heights) - from_model, none, with_profile, without_profile)
