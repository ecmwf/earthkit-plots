# Copyright 2024-, European Centre for Medium Range Weather Forecasts.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Curved quivers.

A curved quiver draws a vector field as short curved arrows.  Each arrow starts
at a seed point and follows the local flow direction.  Its arc length on screen
is proportional to the speed at the seed, using the same scale as
:meth:`matplotlib.axes.Axes.quiver` with ``scale_units="width"``, so that
:meth:`matplotlib.axes.Axes.quiverkey` works unchanged.

The public entry point is :func:`curved_quiver`, which returns a
:class:`CurvedQuiver` artist.

Design notes
------------
* All seeds are traced together with NumPy (one loop over steps, never over
  seeds).  Steps are taken in data coordinates with a midpoint (RK2) scheme and
  sized so that each step covers about ``step`` display pixels.  Arc length is
  accumulated in display pixels through the data-to-display transform, and the
  last step is clipped to land exactly on the target length.
* Paths depend on the display size, so they are traced again at draw time
  whenever the axes size, the view limits, the dpi or the transform change, and
  cached otherwise.
* The arrows are drawn in display coordinates by two child collections
  (:attr:`CurvedQuiver.lines` and :attr:`CurvedQuiver.heads`).  The artist
  itself is a :class:`matplotlib.quiver.Quiver` that never draws its own
  straight arrows; it exists so that ``quiverkey`` can use it.
* ``minshaft=1`` and ``minlength=0`` for the underlying ``Quiver``.  An arrow
  shorter than its head (``length < minshaft * headlength``) is then a smaller
  copy of the whole arrow, a triangle spanning exactly its length from tail to
  tip, and ``minlength=0`` stops Matplotlib replacing a very short key arrow by
  a hexagonal dot.  Curved arrows shorter than their head are drawn the same
  way (a head scaled to the arrow length, no shaft), so the visible length of
  every arrow and of the key stays proportional to speed.  The key arrow's head
  is a plain triangle (``headaxislength == headlength``) and its shaft width
  equals the line width of the curved arrows.
* Each tracing step must lie on valid cells throughout, so a step never jumps
  across missing data narrower than itself.
* ``set_transform`` replaces the data transform (the offset transform), not the
  arrow-units transform that ``Quiver`` sets itself at every draw.
"""

from __future__ import annotations

import math

import matplotlib as mpl
import numpy as np
from matplotlib import transforms as mtransforms
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.quiver import Quiver

__all__ = ["CurvedQuiver", "curved_quiver"]

#: Default tracing step, in display pixels.
_DEFAULT_STEP = 1.5

#: Default number of seeds per axis for the seed lattice.
_DEFAULT_DENSITY = 15

#: Upper limit of the default ``max_steps`` (memory guard).
_MAX_STEPS_CAP = 5000

#: Auto-scale: an arrow at the ``_AUTO_SCALE_PERCENTILE``-th percentile of the seed speeds spans this many
#: lattice cells, unless that would make the fastest seed arrow longer than ``_AUTO_SCALE_MAX_CELLS`` cells.
#: The percentile keeps a few fast outliers from shrinking every other arrow, and the cap stops the fastest
#: arrows from piling up on their neighbours.
_AUTO_SCALE_CELLS = 1.0
_AUTO_SCALE_MAX_CELLS = 1.5
_AUTO_SCALE_PERCENTILE = 90


# ---------------------------------------------------------------------------
# Input handling
# ---------------------------------------------------------------------------


def _to_float_nan(arr):
    """Convert an array-like, possibly masked, to float with NaN for masked."""
    return np.ma.filled(np.ma.asarray(arr).astype(float), np.nan)


def _reduce_axis(coords, axis, name):
    """
    Reduce a coordinate array to a 1-D strictly monotonic vector.

    Parameters
    ----------
    coords : array-like
        1-D vector, or 2-D array from ``np.meshgrid``.
    axis : int
        Axis along which the vector varies when ``coords`` is 2-D (1 for x,
        0 for y).
    name : str
        ``"x"`` or ``"y"``, for error messages.

    Returns
    -------
    numpy.ndarray
        1-D float vector.
    """
    arr = _to_float_nan(coords)
    if arr.ndim == 2:
        vec = arr[0, :] if axis == 1 else arr[:, 0]
        ref = np.broadcast_to(vec[None, :] if axis == 1 else vec[:, None], arr.shape)
        span = np.nanmax(np.abs(arr)) if arr.size else 0.0
        if not np.allclose(arr, ref, rtol=0.0, atol=1e-8 * max(span, 1e-300), equal_nan=False):
            raise ValueError(
                f"curved_quiver needs a rectilinear grid: 2-D {name} must come from np.meshgrid "
                "of two 1-D vectors (non-rectilinear grids are not supported)."
            )
        arr = vec
    elif arr.ndim != 1:
        raise ValueError(f"{name} must be 1-D or 2-D, got {arr.ndim}-D.")
    if arr.size < 2:
        raise ValueError(f"{name} needs at least two points.")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains non-finite values.")
    diff = np.diff(arr)
    if not (np.all(diff > 0) or np.all(diff < 0)):
        raise ValueError(f"{name} must be strictly monotonic.")
    return arr


class _Grid:
    """
    Rectilinear grid with bilinear sampling in index space.

    The grid is stored with ascending coordinates; descending inputs are
    flipped at construction.  A sampled point is valid only if it lies inside
    the grid and all four surrounding nodes hold data.
    """

    def __init__(self, x, y, u, v, speed):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        if u.shape != (y.size, x.size) or v.shape != u.shape or speed.shape != u.shape:
            raise ValueError(
                f"u, v (and speed) must have shape (len(y), len(x)) = {(y.size, x.size)}; "
                f"got {u.shape}, {v.shape} and {speed.shape}."
            )
        if x[0] > x[-1]:
            x, u, v, speed = x[::-1], u[:, ::-1], v[:, ::-1], speed[:, ::-1]
            self._flip_x = True
        else:
            self._flip_x = False
        if y[0] > y[-1]:
            y, u, v, speed = y[::-1], u[::-1, :], v[::-1, :], speed[::-1, :]
            self._flip_y = True
        else:
            self._flip_y = False
        self.x, self.y = x, y
        self.bad = ~(np.isfinite(u) & np.isfinite(v) & np.isfinite(speed))
        self.cell_bad = self.bad[:-1, :-1] | self.bad[1:, :-1] | self.bad[:-1, 1:] | self.bad[1:, 1:]
        self.uv = np.stack([np.where(self.bad, 0.0, u), np.where(self.bad, 0.0, v)])
        self.speed = np.where(self.bad, 0.0, speed)
        self.dx = float(np.median(np.diff(x)))
        self.dy = float(np.median(np.diff(y)))
        finite_speed = self.speed[~self.bad]
        top = float(np.max(np.abs(finite_speed))) if finite_speed.size else 0.0
        self.max_speed = top
        mag = np.hypot(self.uv[0], self.uv[1])
        self.tiny = 1e-9 * float(mag.max()) if mag.size else 0.0

    def orient(self, field):
        """Reorder a field given in input orientation to the grid orientation."""
        field = np.asarray(field, dtype=float)
        if field.shape != (self.y.size, self.x.size):
            raise ValueError(f"Array of shape {field.shape} does not match the grid {(self.y.size, self.x.size)}.")
        if self._flip_x:
            field = field[:, ::-1]
        if self._flip_y:
            field = field[::-1, :]
        return field

    def domain_points(self):
        """Return a 3 x 3 lattice of points over the grid domain, shape (9, 2)."""
        xs = np.linspace(self.x[0], self.x[-1], 3)
        ys = np.linspace(self.y[0], self.y[-1], 3)
        gx, gy = np.meshgrid(xs, ys)
        return np.column_stack([gx.ravel(), gy.ravel()])

    def _locate(self, px, py):
        """Return cell indices, fractions, and an in-grid mask."""
        inside = (px >= self.x[0]) & (px <= self.x[-1]) & (py >= self.y[0]) & (py <= self.y[-1])
        i = np.clip(np.searchsorted(self.x, px, side="right") - 1, 0, self.x.size - 2)
        j = np.clip(np.searchsorted(self.y, py, side="right") - 1, 0, self.y.size - 2)
        tx = (px - self.x[i]) / (self.x[i + 1] - self.x[i])
        ty = (py - self.y[j]) / (self.y[j + 1] - self.y[j])
        return i, j, tx, ty, inside

    def sample(self, fields, px, py):
        """
        Sample fields bilinearly.

        Parameters
        ----------
        fields : numpy.ndarray
            Array of shape ``(k, ny, nx)`` in grid orientation.
        px, py : numpy.ndarray
            Data coordinates of the sample points.

        Returns
        -------
        values : numpy.ndarray
            Shape ``(k, n)``.
        valid : numpy.ndarray
            Boolean, shape ``(n,)``: inside the grid with data at all four nodes.
        """
        i, j, tx, ty, inside = self._locate(px, py)
        valid = inside & ~self.cell_bad[j, i]
        f00 = fields[:, j, i]
        f01 = fields[:, j, i + 1]
        f10 = fields[:, j + 1, i]
        f11 = fields[:, j + 1, i + 1]
        bottom = f00 + tx * (f01 - f00)
        top = f10 + tx * (f11 - f10)
        return bottom + ty * (top - bottom), valid

    def valid(self, px, py):
        """Return whether points are inside the grid with data at all four nodes."""
        i, j, _, _, inside = self._locate(px, py)
        return inside & ~self.cell_bad[j, i]

    def segment_valid(self, p, q):
        """
        Return whether the straight segments ``p -> q`` lie on valid cells throughout.

        ``p`` must be valid.  Missing data blocks at least two cells in each direction (a bad node
        spoils the four cells around it), so testing points spaced at most one cell apart in index
        space cannot miss it.  The number of test points follows the longest segment in index space
        (one, the end point, for the usual steps of less than a cell), and the tests are vectorised
        over the segments.
        """
        ok = self.valid(q[:, 0], q[:, 1])
        if ok.size == 0:
            return ok
        di = np.abs(self._index(q[:, 0], self.x) - self._index(p[:, 0], self.x))
        dj = np.abs(self._index(q[:, 1], self.y) - self._index(p[:, 1], self.y))
        longest = np.maximum(di, dj)
        longest = longest[np.isfinite(longest)]
        k = int(np.ceil(longest.max())) if longest.size else 1
        for m in range(1, k):
            pt = p + (m / k) * (q - p)
            ok &= self.valid(pt[:, 0], pt[:, 1])
        return ok

    @staticmethod
    def _index(coord, axis):
        """Return fractional grid indices of coordinates (clamped to the grid)."""
        return np.interp(coord, axis, np.arange(axis.size))

    def direction(self, p):
        """
        Return the unit flow direction at points, shape ``(n, 2)``, and a mask.

        The mask is False where the point is invalid or the field is zero.
        """
        (u, v), valid = self.sample(self.uv, p[:, 0], p[:, 1])
        mag = np.hypot(u, v)
        ok = valid & (mag > self.tiny)
        safe = np.where(ok, mag, 1.0)
        return np.column_stack([np.where(ok, u / safe, 0.0), np.where(ok, v / safe, 0.0)]), ok


def _resolve_density(density):
    if density is None:
        return _DEFAULT_DENSITY, _DEFAULT_DENSITY
    if np.ndim(density) == 0:
        nx = ny = int(density)
    else:
        nx, ny = (int(d) for d in density)
    if nx < 1 or ny < 1:
        raise ValueError(f"density must be positive, got {density!r}.")
    return nx, ny


def _lattice_seeds(grid, nx, ny):
    """Return the centres of an ``nx`` by ``ny`` lattice over the grid domain."""
    xs = grid.x[0] + (np.arange(nx) + 0.5) / nx * (grid.x[-1] - grid.x[0])
    ys = grid.y[0] + (np.arange(ny) + 0.5) / ny * (grid.y[-1] - grid.y[0])
    gx, gy = np.meshgrid(xs, ys)
    return np.column_stack([gx.ravel(), gy.ravel()])


def _is_field(value, shape):
    """Return whether ``value`` is a 2-D array shaped like the data."""
    if value is None or isinstance(value, str):
        return False
    try:
        arr = np.ma.asarray(value)
    except (TypeError, ValueError):
        return False
    if arr.ndim != 2:
        return False
    if arr.shape != shape:
        raise ValueError(f"2-D colour/linewidth arrays must have the shape of u, {shape}; got {arr.shape}.")
    return True


# ---------------------------------------------------------------------------
# Tracing
# ---------------------------------------------------------------------------


class _Traces:
    """Container for the result of :func:`_trace`."""

    def __init__(self, pos, disp, arc, count, complete):
        self.pos = pos  # (n, T, 2) data coordinates
        self.disp = disp  # (n, T, 2) display pixels
        self.arc = arc  # (n, T) cumulative display arc length
        self.count = count  # (n,) number of valid points per path
        self.complete = complete  # (n,) reached its target length


def _trace(grid, transform, seeds, lengths, step, max_steps):
    """
    Trace all seeds together.

    Parameters
    ----------
    grid : _Grid
        Field sampler.
    transform : matplotlib.transforms.Transform
        Data-to-display transform.
    seeds : numpy.ndarray
        Seed positions in data coordinates, shape ``(n, 2)``.
    lengths : numpy.ndarray
        Target arc length of each path, in display pixels.
    step : float
        Nominal step in display pixels.
    max_steps : int
        Maximum number of steps.

    Returns
    -------
    _Traces
    """
    n = len(seeds)
    cols = max_steps + 1
    pos = np.full((n, cols, 2), np.nan)
    disp = np.full((n, cols, 2), np.nan)
    arc = np.zeros((n, cols))
    count = np.ones(n, dtype=int)
    complete = np.zeros(n, dtype=bool)

    cur = seeds.astype(float).copy()
    cur_disp = transform.transform(cur)
    cur_arc = np.zeros(n)
    pos[:, 0] = cur
    disp[:, 0] = cur_disp

    # Local display scale (pixels per data unit along the flow) from a small probe.
    d0, ok0 = grid.direction(cur)
    h0 = 0.01 * np.hypot(d0[:, 0] * grid.dx, d0[:, 1] * grid.dy)
    h0 = np.where(h0 > 0, h0, 1.0)
    probe = transform.transform(cur + h0[:, None] * d0)
    with np.errstate(invalid="ignore", divide="ignore"):
        scale = np.hypot(*(probe - cur_disp).T) / h0
    traceable = ok0 & np.isfinite(scale) & (scale > 0) & np.all(np.isfinite(cur_disp), axis=1)
    active = np.flatnonzero(traceable)

    for _ in range(max_steps):
        if active.size == 0:
            break
        p = cur[active]
        disp_p = cur_disp[active]
        a = cur_arc[active]
        target = lengths[active]
        h = (step / scale[active])[:, None]

        d1, ok1 = grid.direction(p)
        d2, ok2 = grid.direction(p + 0.5 * h * d1)
        d = np.where(ok2[:, None], d2, d1)
        p1 = p + h * d
        disp1 = transform.transform(p1)
        seg = np.hypot(*(disp1 - disp_p).T)
        good = ok1 & np.isfinite(seg) & (seg > 0)
        new_arc = a + seg
        reached = good & (new_arc >= target)

        # Where the step ends: the full step, or for paths that reach their target the last step
        # clipped to land exactly on it.  The whole step must lie on valid cells, so that a step
        # never jumps across missing data narrower than itself.
        frac = np.where(reached, (target - a) / np.where(seg > 0, seg, 1.0), 1.0)[:, None]
        q = np.where(reached[:, None], p + frac * (p1 - p), p1)
        step_ok = grid.segment_valid(p, q)
        keep = good & ~reached & step_ok

        # Paths that reach their target.
        ends = np.flatnonzero(reached & step_ok)
        if ends.size:
            p_end = q[ends]
            disp_end = transform.transform(p_end)
            valid_end = np.all(np.isfinite(disp_end), axis=1)
            sel = np.flatnonzero(valid_end)
            rows = active[ends[sel]]
            slot = count[rows]
            pos[rows, slot] = p_end[sel]
            disp[rows, slot] = disp_end[sel]
            arc[rows, slot] = a[ends[sel]] + np.hypot(*(disp_end[sel] - disp_p[ends[sel]]).T)
            count[rows] += 1
            complete[rows] = True

        # Paths that continue.
        cont = np.flatnonzero(keep)
        if cont.size:
            rows = active[cont]
            slot = count[rows]
            pos[rows, slot] = p1[cont]
            disp[rows, slot] = disp1[cont]
            arc[rows, slot] = new_arc[cont]
            count[rows] += 1
            cur[rows] = p1[cont]
            cur_disp[rows] = disp1[cont]
            cur_arc[rows] = new_arc[cont]
            scale[rows] = seg[cont] / h[cont, 0]
        active = active[cont]

    width = int(count.max()) if n else 1
    return _Traces(pos[:, :width], disp[:, :width], arc[:, :width], count, complete)


def _point_at_arc(disp, arc, count, s):
    """
    Return the display point at arc position ``s`` along each path.

    Every path must have at least two points.
    """
    rows = np.arange(len(count))
    inside = np.arange(arc.shape[1])[None, :] < count[:, None]
    k = np.clip(((arc <= s[:, None]) & inside).sum(axis=1) - 1, 0, count - 2)
    a0, a1 = arc[rows, k], arc[rows, k + 1]
    w = np.clip((s - a0) / np.where(a1 > a0, a1 - a0, 1.0), 0.0, 1.0)
    return disp[rows, k] + w[:, None] * (disp[rows, k + 1] - disp[rows, k])


# ---------------------------------------------------------------------------
# Artist
# ---------------------------------------------------------------------------


class CurvedQuiver(Quiver):
    """
    A vector field drawn as curved arrows.

    Create instances with :func:`curved_quiver`.  The artist is a
    :class:`matplotlib.quiver.Quiver` created with ``scale_units="width"``, so
    :meth:`matplotlib.axes.Axes.quiverkey` works: a key arrow of value ``K`` has
    the same on-screen length as a curved arrow whose seed speed is ``K``.

    The arrows are drawn by two child collections in display coordinates:

    Attributes
    ----------
    lines : matplotlib.collections.LineCollection
        The shafts.  Mappable when ``color`` was an array, so use it with
        ``fig.colorbar``.
    heads : matplotlib.collections.PolyCollection
        The filled arrowheads of complete paths.  It shares colormap and norm
        with ``lines``.
    paths : list of numpy.ndarray
        The traced paths, ``(M_i, 2)`` arrays in the data coordinates of
        ``x`` and ``y``, including the part covered by the head.  Empty until
        the figure is first drawn.
    complete : numpy.ndarray
        Boolean array, one per path: True if the path reached its target length
        (and so has a head).  Empty until the figure is first drawn.
    """

    def __init__(
        self,
        ax,
        grid,
        seeds,
        seed_speeds,
        seed_uv,
        *,
        scale,
        data_transform,
        colour_field=None,
        colour="k",
        linewidth_field=None,
        linewidth=1.5,
        cmap=None,
        norm=None,
        headwidth=3.0,
        headlength=4.0,
        step=_DEFAULT_STEP,
        max_steps=None,
        **kwargs,
    ):
        self._grid = grid
        self._seeds = np.asarray(seeds, dtype=float).reshape(-1, 2)
        self._seed_speeds = np.asarray(seed_speeds, dtype=float)
        self._setting_units_transform = False
        self._colour_field = colour_field
        self._linewidth_field = linewidth_field
        self._linewidth = float(linewidth)
        self._step = float(step)
        self._max_steps = max_steps
        self._sig = None
        self._n_traces = 0
        self._paths = []
        self._complete = np.zeros(0, dtype=bool)

        super().__init__(
            ax,
            self._seeds[:, 0],
            self._seeds[:, 1],
            np.asarray(seed_uv, dtype=float).reshape(-1, 2)[:, 0],
            np.asarray(seed_uv, dtype=float).reshape(-1, 2)[:, 1],
            scale=scale,
            scale_units="width",
            units="width",
            angles="uv",
            pivot="tail",
            width=0.004,  # placeholder; set from the line width in _init
            headwidth=headwidth,
            headlength=headlength,
            headaxislength=headlength,  # plain triangular head, like the curved arrows
            minshaft=1,  # a key arrow shorter than its head is scaled down whole, as are the curved arrows
            minlength=0,  # never replace a short key arrow by a hexagonal dot
            color=colour,
            transform=data_transform,
            **kwargs,
        )

        per_segment = colour_field is not None or linewidth_field is not None
        line_kw = dict(
            transform=mtransforms.IdentityTransform(),
            linewidths=self._linewidth,
            capstyle="round" if per_segment else "butt",
            joinstyle="round",
        )
        if colour_field is not None:
            self.lines = LineCollection([], cmap=cmap, norm=norm, **line_kw)
            finite = colour_field[np.isfinite(colour_field)]
            if finite.size:
                # Needed so that fig.colorbar can work before the first draw.
                self.lines.set_array(finite)
                self.lines.autoscale_None()
            self.heads = PolyCollection(
                [],
                cmap=self.lines.get_cmap(),
                norm=self.lines.norm,
                edgecolors="none",
                linewidths=0,
                transform=mtransforms.IdentityTransform(),
            )
        else:
            self.lines = LineCollection([], colors=colour, **line_kw)
            self.heads = PolyCollection(
                [],
                facecolors=colour,
                edgecolors="none",
                linewidths=0,
                transform=mtransforms.IdentityTransform(),
            )
        for child in (self.lines, self.heads):
            child.stale_callback = self._child_stale
        # Mark the arrow-units transform as set, so that ``Axes.add_collection`` does not replace the
        # data transform with ``ax.transData`` through ``set_transform``.
        Quiver.set_transform(self, mtransforms.IdentityTransform())

    # -- bookkeeping -------------------------------------------------------

    @property
    def _data_transform(self):
        """The transform from data coordinates to display, which is also the offset transform."""
        return self.get_offset_transform()

    def set_transform(self, t):
        """
        Set the transform of the data coordinates of ``x``, ``y`` and the seeds.

        ``Quiver`` itself uses its transform for the arrow-width units and sets it at every draw (the
        quiver key reads it), so for a curved quiver the public ``set_transform`` replaces the data
        transform instead, as ``set_offset_transform`` does.  The paths are traced again at the next draw.
        A Cartopy CRS is converted with its ``_as_mpl_transform`` method.
        """
        if self._setting_units_transform:
            super().set_transform(t)
            return
        if hasattr(t, "_as_mpl_transform"):
            t = t._as_mpl_transform(self.axes)
        self.set_offset_transform(t)
        self.transform = t
        self.stale = True

    def _child_stale(self, _artist, val):
        self.stale = val

    @property
    def paths(self):
        """The traced paths, ``(M_i, 2)`` arrays in data coordinates (after draw)."""
        return self._paths

    @property
    def complete(self):
        """Boolean array: which paths reached their target length (after draw)."""
        return self._complete

    def get_children(self):
        """Return the child collections."""
        return [self.lines, self.heads]

    def get_datalim(self, transData):
        """Return the bounding box of the seed points in data coordinates of the axes."""
        bbox = mtransforms.Bbox.null()
        if len(self._seeds):
            xy = (self._data_transform - transData).transform(self._seeds)
            bbox.update_from_data_xy(xy[np.all(np.isfinite(xy), axis=1)], ignore=True)
        return bbox

    # -- sizes -------------------------------------------------------------

    def _linewidth_nominal(self):
        """Nominal line width in points (the median when it varies along the path)."""
        if self._linewidth_field is not None:
            finite = self._linewidth_field[np.isfinite(self._linewidth_field)]
            if finite.size:
                return float(np.median(finite))
        return self._linewidth

    def _px_per_point(self):
        return self.axes.figure.dpi / 72.0

    def _init(self):
        """Set the arrow width of the underlying ``Quiver`` (used by the key) from the line width."""
        self._setting_units_transform = True
        try:
            super()._init()  # sets the arrow-units transform through set_transform
        finally:
            self._setting_units_transform = False
        axes_width = max(float(self.axes.bbox.width), 1.0)
        self.width = self._linewidth_nominal() * self._px_per_point() / axes_width

    # -- re-trace logic ----------------------------------------------------

    def _is_degenerate(self):
        """
        Return whether the axes cannot be drawn on right now.

        This happens when the axes bbox has no area, or ``transData`` is singular, as in a transient layout
        or measuring pass (for example by a Cartopy gridliner).  Nothing is traced, cached or drawn then, and
        the next valid draw traces as usual.  ``Quiver._init`` would otherwise fail inverting the transform.
        """
        bbox = self.axes.bbox
        extents = np.asarray(bbox.extents, dtype=float)
        if not np.all(np.isfinite(extents)) or bbox.width <= 0 or bbox.height <= 0:
            return True
        m = np.asarray(self.axes.transData.get_affine().get_matrix(), dtype=float)[:2, :2]
        det = m[0, 0] * m[1, 1] - m[0, 1] * m[1, 0]
        return not np.isfinite(det) or det == 0.0

    def _signature(self):
        """Summarise everything the display geometry depends on."""
        probes = self._data_transform.transform(self._grid.domain_points())
        return np.concatenate([
            np.asarray(self.axes.bbox.extents, dtype=float),
            [self.axes.figure.dpi, self._linewidth_nominal()],
            np.asarray(probes, dtype=float).ravel(),
        ])

    def _update_paths(self):
        """Trace the paths again if the display geometry changed since the last time."""
        sig = self._signature()
        if self._sig is not None and np.array_equal(sig, self._sig, equal_nan=True):
            return
        self._sig = sig
        self._n_traces += 1
        axes_width = float(self.axes.bbox.width)
        n = len(self._seeds)
        if n == 0 or axes_width <= 0:
            self._paths, self._complete = [], np.zeros(0, dtype=bool)
            self.lines.set_segments([])
            self.heads.set_verts([])
            return
        lengths = self._seed_speeds / self.scale * axes_width
        max_steps = self._max_steps
        if max_steps is None:
            max_steps = min(int(math.ceil(lengths.max() / self._step)) + 10, _MAX_STEPS_CAP)
        traces = _trace(self._grid, self._data_transform, self._seeds, lengths, self._step, int(max_steps))
        self._paths = [traces.pos[i, : traces.count[i]].copy() for i in range(n)]
        self._complete = traces.complete.copy()
        self._build_geometry(traces)

    # -- geometry ----------------------------------------------------------

    def _sample_along(self, traces, field):
        """Sample a field (input orientation) at every path point; returns a list per path."""
        oriented = self._grid.orient(field)[None]
        mask = np.arange(traces.pos.shape[1])[None, :] < traces.count[:, None]
        pts = traces.pos[mask]
        values, _ = self._grid.sample(oriented, pts[:, 0], pts[:, 1])
        return np.split(values[0], np.cumsum(traces.count)[:-1])

    @staticmethod
    def _cut(points, arc, values, s):
        """Cut a polyline at arc position ``s``; returns None if nothing remains."""
        if s <= 0:
            return None
        k = int(np.searchsorted(arc, s, side="left"))
        if k >= len(arc):
            return points, arc, values
        a0, a1 = arc[k - 1], arc[k]
        w = (s - a0) / (a1 - a0)
        new_pt = points[k - 1] + w * (points[k] - points[k - 1])
        new_val = None if values is None else values[k - 1] + w * (values[k] - values[k - 1])
        return (
            np.vstack([points[:k], new_pt]),
            np.append(arc[:k], s),
            None if values is None else np.append(values[:k], new_val),
        )

    def _build_geometry(self, traces):
        """Build shaft segments and arrowhead polygons in display coordinates."""
        n = len(self._seeds)
        px = self._px_per_point()
        colour_vals = self._sample_along(traces, self._colour_field) if self._colour_field is not None else None
        lw_vals = self._sample_along(traces, self._linewidth_field) if self._linewidth_field is not None else None
        per_segment = colour_vals is not None or lw_vals is not None

        # Line width at the tip of each path, in pixels (for the head size).
        if lw_vals is not None:
            tip_lw = np.array([v[-1] for v in lw_vals]) * px
        else:
            tip_lw = np.full(n, self._linewidth * px)
        tip_lw = np.where(np.isfinite(tip_lw), tip_lw, self._linewidth_nominal() * px)
        head_len = self.headlength * tip_lw
        head_wid = self.headwidth * tip_lw
        # An arrow shorter than its head is a smaller copy of the whole arrow, scaled so that it spans
        # exactly its length from seed to tip.  This is what Matplotlib does with ``minshaft=1``, so
        # the key arrow and the curved arrows of the same speed agree.
        count_all = traces.count
        last_all = traces.arc[np.arange(n), count_all - 1]
        short = traces.complete & (last_all < head_len)
        eff_len = np.where(short, last_all, head_len)
        eff_wid = np.where(short, head_wid * last_all / np.where(head_len > 0, head_len, 1.0), head_wid)
        # Let the shaft run a little into the head to avoid an antialiasing seam, but never
        # beyond where the head is narrower than the shaft.
        if self.headwidth > 1.0:
            overlap = np.minimum(0.5 * tip_lw, 0.5 * head_len * (1.0 - 1.0 / self.headwidth))
        else:
            overlap = np.zeros(n)

        segments, seg_colour, seg_lw = [], [], []
        for i in range(n):
            m = traces.count[i]
            if m < 2:
                continue
            points = traces.disp[i, :m]
            arc = traces.arc[i, :m]
            c = colour_vals[i] if colour_vals is not None else None
            w = lw_vals[i] * 1.0 if lw_vals is not None else None
            if traces.complete[i]:
                if short[i]:
                    continue  # the head is the whole arrow
                cut = self._cut(points, arc, None, arc[-1] - head_len[i] + overlap[i])
                if cut is None:
                    continue
                keep = cut[0]
                kept_arc = cut[1]
                if c is not None:
                    c = np.interp(kept_arc, arc, c)
                if w is not None:
                    w = np.interp(kept_arc, arc, w)
                points = keep
            if len(points) < 2:
                continue
            if per_segment:
                segments.append(np.stack([points[:-1], points[1:]], axis=1))
                if c is not None:
                    seg_colour.append(0.5 * (c[:-1] + c[1:]))
                if w is not None:
                    seg_lw.append(0.5 * (w[:-1] + w[1:]))
            else:
                segments.append(points)

        if per_segment:
            segs = np.concatenate(segments) if segments else np.zeros((0, 2, 2))
            self.lines.set_segments(segs)
            if colour_vals is not None:
                self.lines.set_array(np.concatenate(seg_colour) if seg_colour else np.zeros(0))
            if lw_vals is not None:
                lws = np.concatenate(seg_lw) if seg_lw else np.zeros(0)
                self.lines.set_linewidth(np.where(np.isfinite(lws), lws, self._linewidth_nominal()))
        else:
            self.lines.set_segments(segments)

        # Arrowheads of complete paths: tip at the path end, aligned with the last tangent.
        done = np.flatnonzero(traces.complete)
        if done.size:
            count = traces.count[done]
            disp = traces.disp[done]
            arc = traces.arc[done]
            last = arc[np.arange(done.size), count - 1]
            tip = disp[np.arange(done.size), count - 1]
            back = _point_at_arc(disp, arc, count, last - np.minimum(self._step, last))
            tangent = tip - back
            norm_t = np.hypot(tangent[:, 0], tangent[:, 1])
            tangent = np.where(
                (norm_t > 1e-9)[:, None], tangent / np.where(norm_t > 1e-9, norm_t, 1.0)[:, None], [[1.0, 0.0]]
            )
            normal = np.column_stack([-tangent[:, 1], tangent[:, 0]])
            base = tip - eff_len[done, None] * tangent
            half = 0.5 * eff_wid[done, None] * normal
            self.heads.set_verts(np.stack([tip, base + half, base - half], axis=1))
            if colour_vals is not None:
                self.heads.set_array(np.array([colour_vals[i][-1] for i in done]))
        else:
            self.heads.set_verts([])
            if colour_vals is not None:
                self.heads.set_array(np.zeros(0))

    # -- drawing -----------------------------------------------------------

    def _sync_children(self):
        """Pass the artist-level properties on to the child collections."""
        for child in (self.lines, self.heads):
            if child.axes is None:
                child.axes = self.axes
            child.set_figure(self.axes.figure)
            child.set_clip_on(self.get_clip_on())
            if self.get_clip_on():
                child.set_clip_path(self.axes.patch)
            child.set_alpha(self.get_alpha())
            child.set_rasterized(self.get_rasterized())
            child.set_visible(self.get_visible())
            child.set_zorder(self.get_zorder())
        if self._colour_field is not None:
            self.heads.set_cmap(self.lines.get_cmap())
            self.heads.norm = self.lines.norm

    def draw(self, renderer):
        """Draw the curved arrows, tracing the paths again first if the display geometry changed."""
        if not self.get_visible() or self._is_degenerate():
            return
        self._init()
        self._sync_children()
        self._update_paths()
        renderer.open_group("curved_quiver", self.get_gid())
        self.lines.draw(renderer)
        self.heads.draw(renderer)
        renderer.close_group("curved_quiver")
        self.stale = False


# ---------------------------------------------------------------------------
# Function
# ---------------------------------------------------------------------------


def curved_quiver(
    ax,
    x,
    y,
    u,
    v,
    *,
    speed=None,
    start_points=None,
    density=None,
    scale=None,
    color=None,
    cmap=None,
    norm=None,
    linewidth=None,
    headwidth=3.0,
    headlength=4.0,
    step=None,
    max_steps=None,
    transform=None,
    zorder=None,
    **kwargs,
):
    """
    Draw a vector field as short curved arrows.

    Each arrow starts at a seed point and follows the local flow direction.  Its
    arc length on screen is proportional to the speed at the seed point, using
    the same scale as :meth:`matplotlib.axes.Axes.quiver` with
    ``scale_units="width"``.  A key made with :meth:`matplotlib.axes.Axes.quiverkey`
    therefore shows the length of a curved arrow of that seed speed.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        The axes to draw on.
    x, y : array-like
        Grid coordinates: 1-D, strictly monotonic (ascending or descending), or
        2-D arrays from ``numpy.meshgrid`` of such vectors.  Other 2-D
        (non-rectilinear) grids raise a ``ValueError``.
    u, v : array-like
        Vector components in data coordinates, shape ``(len(y), len(x))``.
        NaN, infinite and masked values mean "no data".
    speed : array-like, optional
        Array shaped like ``u``.  If given, it sets the arrow lengths (and is
        the natural quantity to colour by), and ``u`` and ``v`` only give the
        direction.  Default ``hypot(u, v)``.
    start_points : array-like, optional
        Seed points, shape ``(N, 2)``, in the data coordinates given by
        ``transform``.  Default: the centres of a ``density`` lattice over the
        data domain.  Seeds outside the grid, without data, or with zero speed
        are dropped.
    density : int or (int, int), optional
        Seed lattice size, ``n`` or ``(nx, ny)``.  Default 15.
    scale : float, optional
        Speed units per axes width, as for ``quiver(scale_units="width")``.  If
        ``None``, chosen so that an arrow at the 90th-percentile seed speed
        spans about one lattice cell, unless that would make the fastest seed
        arrow longer than about 1.5 cells, in which case the fastest arrow
        spans 1.5 cells (``max(p90_seed_speed * n_cells_x,
        max_seed_speed * n_cells_x / 1.5)``; ``sqrt(N)`` cells for given
        seeds).  A larger value of ``scale`` than this default makes arrows
        shorter, a smaller one longer and prone to overlap.
    color : color or array-like, optional
        A single colour, or an array shaped like ``u``.  An array is
        interpolated along each path and drawn through ``cmap`` and ``norm``;
        ``.lines`` is then mappable for a colorbar.  Default black, like
        ``quiver``.
    cmap, norm : optional
        Colormap and normalisation for an array ``color``.
    linewidth : float or array-like, optional
        Line width in points: a scalar, or an array shaped like ``u`` that
        varies along each path.  Default ``rcParams["lines.linewidth"]``.
    headwidth, headlength : float, optional
        Arrowhead width and length, as multiples of the line width.  The head
        is a filled triangle.
    step : float, optional
        Nominal tracing step in display pixels.  Default 1.5.
    max_steps : int, optional
        Maximum number of steps per path.  Default
        ``ceil(max target length / step) + 10``, capped at 5000.
    transform : matplotlib.transforms.Transform or cartopy.crs.CRS, optional
        The coordinate system of ``x``, ``y`` and ``start_points``.  A Cartopy
        CRS is converted with its ``_as_mpl_transform(ax)`` method.  Default
        ``ax.transData``.
    zorder : float, optional
        Drawing order.
    **kwargs
        Further artist properties (for example ``alpha``, ``label``,
        ``rasterized``).

    Returns
    -------
    CurvedQuiver
        The artist, a :class:`matplotlib.quiver.Quiver` subclass that has been
        added to ``ax``.

    Notes
    -----
    A path that reaches its target length is *complete* and ends in a filled
    arrowhead whose tip is exactly at the path end.  A path that stops early
    (it meets missing data, the grid edge or zero speed) has no head.

    Known limitation: each step checks the grid at points about one cell
    apart. A step that cuts diagonally through the corner of a single missing
    cell, or crosses a very narrow cell on an unevenly spaced grid, can pass
    over that gap without stopping.

    The paths are traced at draw time, in display pixels, and traced again when
    the axes size, the view limits, the dpi or the transform change.
    """
    x1 = _reduce_axis(x, 1, "x")
    y1 = _reduce_axis(y, 0, "y")
    u_arr = _to_float_nan(u)
    v_arr = _to_float_nan(v)
    if u_arr.shape != (y1.size, x1.size):
        raise ValueError(f"u must have shape (len(y), len(x)) = {(y1.size, x1.size)}; got {u_arr.shape}.")
    if v_arr.shape != u_arr.shape:
        raise ValueError(f"v must have the shape of u, {u_arr.shape}; got {v_arr.shape}.")
    speed_arr = np.hypot(u_arr, v_arr) if speed is None else _to_float_nan(speed)
    grid = _Grid(x1, y1, u_arr, v_arr, speed_arr)

    # Data coordinate transform.
    if transform is None:
        data_transform = ax.transData
    elif hasattr(transform, "_as_mpl_transform"):
        data_transform = transform._as_mpl_transform(ax)
    else:
        data_transform = transform

    # Seeds.
    if start_points is None:
        nx, ny = _resolve_density(density)
        seeds = _lattice_seeds(grid, nx, ny)
        n_cells = nx
    else:
        seeds = np.asarray(start_points, dtype=float)
        if seeds.ndim != 2 or seeds.shape[1] != 2:
            raise ValueError(f"start_points must have shape (N, 2); got {seeds.shape}.")
        n_cells = math.sqrt(max(len(seeds), 1))
    sampled, valid = grid.sample(
        np.stack([grid.speed, grid.uv[0], grid.uv[1]]),
        seeds[:, 0] if len(seeds) else seeds[:0, 0],
        seeds[:, 1] if len(seeds) else seeds[:0, 1],
    )
    seed_speed = sampled[0]
    seed_mag = np.hypot(sampled[1], sampled[2])
    keep = valid & (seed_speed > 0) & (seed_mag > grid.tiny)
    seeds, seed_speed, seed_uv = seeds[keep], seed_speed[keep], sampled[1:, keep].T

    # Scale.
    if scale is None:
        if seed_speed.size:
            typical = float(np.percentile(seed_speed, _AUTO_SCALE_PERCENTILE))
            fastest = float(seed_speed.max())
        else:
            typical = fastest = grid.max_speed
        scale = max(typical * n_cells / _AUTO_SCALE_CELLS, fastest * n_cells / _AUTO_SCALE_MAX_CELLS)
        if not scale > 0:
            scale = 1.0
    scale = float(scale)
    if not scale > 0:
        raise ValueError(f"scale must be positive; got {scale!r}.")

    # Colour and line width.
    colour_field = None
    colour = "k"
    if _is_field(color, u_arr.shape):
        colour_field = _to_float_nan(color)
    elif color is not None:
        colour = color
    linewidth_field = None
    if _is_field(linewidth, u_arr.shape):
        linewidth_field = _to_float_nan(linewidth)
        lw = float(np.nanmedian(linewidth_field)) if np.isfinite(linewidth_field).any() else 1.0
    else:
        lw = mpl.rcParams["lines.linewidth"] if linewidth is None else float(linewidth)

    if zorder is not None:
        kwargs["zorder"] = zorder
    quiver = CurvedQuiver(
        ax,
        grid,
        seeds,
        seed_speed,
        seed_uv,
        scale=scale,
        data_transform=data_transform,
        colour_field=colour_field,
        colour=colour,
        linewidth_field=linewidth_field,
        linewidth=lw,
        cmap=cmap,
        norm=norm,
        headwidth=headwidth,
        headlength=headlength,
        step=_DEFAULT_STEP if step is None else step,
        max_steps=max_steps,
        **kwargs,
    )
    ax.add_collection(quiver, autolim=True)
    ax.autoscale_view()
    return quiver
