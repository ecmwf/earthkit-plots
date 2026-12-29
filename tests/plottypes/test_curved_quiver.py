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

"""Tests for the low-level ``curved_quiver`` function and ``CurvedQuiver`` artist."""

import time

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from matplotlib.quiver import Quiver  # noqa: E402
from matplotlib.transforms import Affine2D  # noqa: E402

from earthkit.plots.plottypes.curved_quiver import CurvedQuiver, curved_quiver  # noqa: E402


def display_length(path, transform):
    """Arc length of a data-coordinate path, in display pixels."""
    pts = transform.transform(path)
    return float(np.hypot(*np.diff(pts, axis=0).T).sum())


def key_length(qk):
    """On-screen length (tail to tip) of a quiverkey arrow, in pixels."""
    verts = qk.vector.get_paths()[0].vertices
    pix = qk.vector.get_transform().transform(verts)
    return float(pix[3, 0] - pix[0, 0])


def rotation_field(n=41, extent=1.0):
    x = np.linspace(-extent, extent, n)
    y = np.linspace(-extent, extent, n)
    X, Y = np.meshgrid(x, y)
    return x, y, -Y, X


def make_axes(figsize=(6, 6), dpi=100):
    fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
    return fig, ax


def assert_length_relation(q, speed_fn, transform=None, rtol=0.02):
    """Every complete path has display arc length ``speed / scale * axes_width_px``."""
    transform = q.axes.transData if transform is None else transform
    width = q.axes.bbox.width
    assert q.complete.any()
    for path, done in zip(q.paths, q.complete):
        if not done:
            continue
        expected = speed_fn(path[0]) / q.scale * width
        assert display_length(path, transform) == pytest.approx(expected, rel=rtol)


def rotation_speed(p):
    return float(np.hypot(*p))


def test_returns_quiver_subclass():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v)
    assert isinstance(q, CurvedQuiver)
    assert isinstance(q, Quiver)
    assert q.scale_units == "width"
    assert q.minshaft == 1
    assert q.minlength == 0
    assert q in ax.collections
    fig.canvas.draw()
    assert len(q.paths) == len(q.complete)


def test_solid_body_rotation_stays_on_circles():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=8)
    fig.canvas.draw()
    assert q.complete.sum() > 20
    for path, done in zip(q.paths, q.complete):
        if not done:
            continue
        radius = np.hypot(path[:, 0], path[:, 1])
        assert np.all(np.abs(radius / radius[0] - 1) < 0.02)


def test_complete_arrow_length_matches_speed_over_scale():
    x, y, u, v = rotation_field()
    fig, ax = make_axes(figsize=(7, 4.5))
    q = curved_quiver(ax, x, y, u, v, density=9)
    fig.canvas.draw()
    assert_length_relation(q, rotation_speed)


def test_explicit_scale_is_used():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, scale=10.0, density=6)
    assert q.scale == 10.0
    fig.canvas.draw()
    assert_length_relation(q, rotation_speed)


def test_default_scale_p90_arrow_spans_one_cell():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=10)
    fig.canvas.draw()
    centres = np.linspace(-0.9, 0.9, 10)  # seed lattice centres
    seed_speeds = np.hypot(*np.meshgrid(centres, centres))
    p90 = np.percentile(seed_speeds, 90)
    assert p90 < seed_speeds.max()
    assert q.scale == pytest.approx(p90 * 10)
    # An arrow at the p90 speed spans one lattice cell, so a complete arrow of speed s spans s / p90 cells.
    complete = [p for p, d in zip(q.paths, q.complete) if d]
    assert complete
    for path in complete:
        cells = rotation_speed(path[0]) / p90
        assert display_length(path, ax.transData) == pytest.approx(cells / 10 * ax.bbox.width, rel=0.02)


def test_default_scale_caps_the_fastest_arrow_at_one_and_a_half_cells():
    n = 21
    x = np.linspace(0, 20, n)
    y = np.linspace(0, 4, 5)
    seeds = np.column_stack([x, np.full(n, 2.0)])
    cells = n**0.5  # sqrt(N) for given seeds
    for label, fast in (("plain", 1.0), ("outlier", 50.0)):
        u = np.ones((5, n))
        u[2, 10] = fast  # a single fast seed in the middle
        fig, ax = make_axes()
        q = curved_quiver(ax, x, y, u, np.zeros_like(u), start_points=seeds)
        fig.canvas.draw()
        width = ax.bbox.width
        if label == "plain":
            # No outlier: the 90th-percentile rule applies (every seed has speed 1).
            assert q.scale == pytest.approx(1.0 * cells)
        else:
            # The outlier would make the p90 arrow a fiftieth of its cell: the cap wins instead.
            assert q.scale == pytest.approx(50.0 * cells / 1.5)
        lengths = [display_length(p, ax.transData) for p, d in zip(q.paths, q.complete) if d]
        assert lengths
        # No default arrow is longer than 1.5 cells.
        assert max(lengths) <= 1.5 / cells * width * 1.02
        if label == "outlier":
            assert max(lengths) == pytest.approx(1.5 / cells * width, rel=0.02)
        plt.close(fig)


def test_default_scale_no_arrow_longer_than_one_and_a_half_cells_for_rotation():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=10)
    fig.canvas.draw()
    # The p90 rule gives 1.0 cell for the 90th percentile; the fastest seed (corner) is 1.27 / 1.16 of it.
    longest_seed = np.hypot(0.9, 0.9)
    assert longest_seed * 10 / q.scale <= 1.5
    for path in q.paths:
        assert display_length(path, ax.transData) <= 1.5 / 10 * ax.bbox.width * 1.02


def test_head_tip_is_exactly_at_path_end_and_aligned():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    fig.canvas.draw()
    verts = [p.vertices for p in q.heads.get_paths()]
    done = np.flatnonzero(q.complete)
    assert len(verts) == len(done)
    for vert, i in zip(verts, done):
        pts = ax.transData.transform(q.paths[i])
        tip, base_a, base_b = vert[:3]  # the polygon is closed: a fourth vertex repeats the tip
        assert np.allclose(tip, pts[-1], atol=1e-6)
        axis = tip - 0.5 * (base_a + base_b)
        last = pts[-1] - pts[-2]
        cos = axis @ last / (np.linalg.norm(axis) * np.linalg.norm(last))
        assert cos > 0.99


def test_shaft_stops_inside_head():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=5)
    fig.canvas.draw()
    segs = q.lines.get_segments()
    assert len(segs) == len(q.paths)
    lw_px = q.lines.get_linewidth()[0] * ax.figure.dpi / 72
    for seg, i in zip(segs, range(len(segs))):
        if not q.complete[i]:
            continue
        tip = ax.transData.transform(q.paths[i][-1])
        end = seg[-1]
        gap = np.hypot(*(tip - end))
        assert gap <= q.headlength * lw_px + 1e-6
        assert gap >= 0.5 * q.headlength * lw_px


def test_quiverkey_matches_complete_arrow():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    speed_key = 0.5
    qk = ax.quiverkey(q, 0.8, 1.02, speed_key, "0.5", labelpos="W")
    fig.canvas.draw()
    expected = speed_key / q.scale * ax.bbox.width
    assert key_length(qk) == pytest.approx(expected, rel=1e-6)
    # A complete curved arrow whose seed speed equals the key value has the same length.
    best = min((p for p, d in zip(q.paths, q.complete) if d), key=lambda p: abs(rotation_speed(p[0]) - speed_key))
    ratio = display_length(best, ax.transData) / (rotation_speed(best[0]) / q.scale * ax.bbox.width)
    assert ratio == pytest.approx(1.0, rel=0.02)
    assert key_length(qk) * rotation_speed(best[0]) / speed_key == pytest.approx(
        display_length(best, ax.transData), rel=0.02
    )


def test_short_arrows_and_key_keep_exact_proportionality():
    x = np.linspace(0, 1, 51)
    y = np.linspace(0, 1, 51)
    X, Y = np.meshgrid(x, y)
    u = 1.0 + 0.0 * X + 49.0 * X  # speed 1 at x=0, 50 at x=1
    v = 0.3 * u
    speed = np.hypot(u, v)
    fig, ax = make_axes()
    seeds = np.array([[0.0, 0.5], [0.5, 0.5], [1.0, 0.5]])
    seeds[0, 0] = 0.0
    q = curved_quiver(ax, x, y, u, v, start_points=seeds, scale=speed.max() * 2.0)
    key_values = [0.02 * speed.max(), speed.max()]
    keys = [ax.quiverkey(q, 0.2, 0.2 + 0.1 * k, val, str(val), labelpos="W") for k, val in enumerate(key_values)]
    fig.canvas.draw()
    width = ax.bbox.width
    # Seed at x=0 has speed ~1.04 (2% of the maximum): a very short arrow.
    short = q.paths[0]
    s0 = float(np.hypot(1.0, 0.3))
    assert q.complete[0]
    assert display_length(short, ax.transData) == pytest.approx(s0 / q.scale * width, rel=0.02)
    assert display_length(short, ax.transData) < 0.05 * width
    # The head tip is at the path end, whatever its length.
    tip = q.heads.get_paths()[0].vertices[0]
    assert np.allclose(tip, ax.transData.transform(short[-1]), atol=1e-6)
    # Keys: exact proportionality, never shortened.
    lengths = [key_length(k) for k in keys]
    assert lengths[0] == pytest.approx(key_values[0] / q.scale * width, rel=1e-6)
    assert lengths[1] == pytest.approx(key_values[1] / q.scale * width, rel=1e-6)
    assert lengths[0] / lengths[1] == pytest.approx(0.02, rel=1e-6)
    for k, length in zip(keys, lengths):
        # The key arrow keeps its shape (no hexagonal dot): the tip is at the key length from the tail.
        verts = k.vector.get_transform().transform(k.vector.get_paths()[0].vertices)
        assert verts[:, 0].max() == pytest.approx(length, rel=1e-6)


def test_descending_y_gives_same_paths():
    x, y, u, v = rotation_field(n=31)
    seeds = np.array([[0.5, 0.2], [-0.3, 0.6], [0.1, -0.7]])
    fig1, ax1 = make_axes()
    q1 = curved_quiver(ax1, x, y, u, v, start_points=seeds, scale=3.0)
    fig2, ax2 = make_axes()
    q2 = curved_quiver(ax2, x, y[::-1], u[::-1, :], v[::-1, :], start_points=seeds, scale=3.0)
    ax2.set_xlim(ax1.get_xlim())
    ax2.set_ylim(ax1.get_ylim())
    fig1.canvas.draw()
    fig2.canvas.draw()
    assert len(q1.paths) == len(q2.paths) == 3
    for p1, p2 in zip(q1.paths, q2.paths):
        assert np.allclose(p1, p2)
    assert_length_relation(q2, rotation_speed)


def test_descending_x_works():
    x, y, u, v = rotation_field(n=31)
    fig, ax = make_axes()
    q = curved_quiver(ax, x[::-1], y, u[:, ::-1], v[:, ::-1], density=6)
    fig.canvas.draw()
    assert_length_relation(q, rotation_speed)


def test_meshgrid_input_matches_1d():
    x, y, u, v = rotation_field(n=31)
    X, Y = np.meshgrid(x, y)
    fig1, ax1 = make_axes()
    q1 = curved_quiver(ax1, x, y, u, v, density=5, scale=3.0)
    fig2, ax2 = make_axes()
    q2 = curved_quiver(ax2, X, Y, u, v, density=5, scale=3.0)
    fig1.canvas.draw()
    fig2.canvas.draw()
    assert len(q1.paths) == len(q2.paths)
    for p1, p2 in zip(q1.paths, q2.paths):
        assert np.allclose(p1, p2)


def test_non_rectilinear_input_raises():
    x, y, u, v = rotation_field(n=21)
    X, Y = np.meshgrid(x, y)
    fig, ax = make_axes()
    with pytest.raises(ValueError, match="rectilinear"):
        curved_quiver(ax, X + 0.2 * Y, Y, u, v)
    with pytest.raises(ValueError, match="rectilinear"):
        curved_quiver(ax, X, Y + 0.2 * X, u, v)


def test_non_monotonic_and_bad_shapes_raise():
    x, y, u, v = rotation_field(n=21)
    fig, ax = make_axes()
    bad_x = x.copy()
    bad_x[5] = bad_x[3]
    with pytest.raises(ValueError, match="monotonic"):
        curved_quiver(ax, bad_x, y, u, v)
    with pytest.raises(ValueError, match="shape"):
        curved_quiver(ax, x, y, u[:-1], v)
    with pytest.raises(ValueError, match="scale"):
        curved_quiver(ax, x, y, u, v, scale=-1.0)


@pytest.mark.parametrize("use_mask", [False, True])
def test_missing_data_stops_paths_and_drops_seeds(use_mask):
    x = np.linspace(0, 1, 101)
    y = np.linspace(0, 1, 101)
    X, Y = np.meshgrid(x, y)
    u = np.ones_like(X)
    v = np.zeros_like(X)
    hole = (X > 0.45) & (X < 0.8)
    if use_mask:
        u = np.ma.masked_array(u, mask=hole)
        v = np.ma.masked_array(v, mask=hole)
    else:
        u = np.where(hole, np.nan, u)
        v = np.where(hole, np.nan, v)
    fig, ax = make_axes()
    # Seeds: left of the hole (long arrows run into it), inside the hole, and right of it.
    seeds = np.array([[0.40, 0.5], [0.1, 0.3], [0.6, 0.5], [0.9, 0.5]])
    q = curved_quiver(ax, x, y, u, v, start_points=seeds, scale=1.0)  # arrows of 1 axes width
    fig.canvas.draw()
    # The seed inside the hole is dropped.
    assert len(q.paths) == 3
    # Paths from 0.40 and 0.1 are stopped by the hole (the first one early), the one from 0.9 by the edge.
    assert not q.complete.any()
    assert q.paths[0][-1, 0] <= 0.45 + 1e-9
    assert q.paths[1][-1, 0] <= 0.45 + 1e-9
    assert q.paths[2][-1, 0] <= 1.0 + 1e-9
    assert len(q.heads.get_paths()) == 0
    # Without a hole, complete arrows have heads, so the head count follows ``complete``.
    short = curved_quiver(ax, x, y, u, v, start_points=seeds[[0]], scale=100.0)
    fig.canvas.draw()
    assert short.complete.all()
    assert len(short.heads.get_paths()) == 1


def test_all_nan_field_draws_nothing():
    x, y, u, v = rotation_field(n=11)
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, np.full_like(u, np.nan), np.full_like(v, np.nan))
    fig.canvas.draw()
    assert q.paths == []
    assert len(q.complete) == 0


def test_array_color_gives_mappable_lines_and_colorbar():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, color=np.hypot(u, v), cmap="viridis", density=7)
    cbar = fig.colorbar(q.lines, ax=ax)
    fig.canvas.draw()
    assert q.lines.get_array() is not None
    assert len(q.lines.get_array()) == len(q.lines.get_segments())
    assert q.lines.norm.vmin == pytest.approx(0.0)
    assert q.lines.norm.vmax == pytest.approx(np.hypot(1, 1))
    assert cbar.mappable is q.lines
    assert q.heads.norm is q.lines.norm
    assert len(q.heads.get_array()) == q.complete.sum()


def test_array_color_with_explicit_norm():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    norm = matplotlib.colors.Normalize(0.2, 0.9)
    q = curved_quiver(ax, x, y, u, v, color=np.hypot(u, v), norm=norm, density=6)
    fig.canvas.draw()
    assert q.lines.norm is norm
    assert (norm.vmin, norm.vmax) == (0.2, 0.9)


def test_scalar_color_and_linewidth_array():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, color="tab:red", linewidth=1 + np.hypot(u, v), density=6)
    fig.canvas.draw()
    lws = np.asarray(q.lines.get_linewidth())
    assert len(lws) == len(q.lines.get_segments())
    assert lws.max() > lws.min()
    assert q.lines.get_array() is None


def test_speed_overrides_length_and_uv_give_direction():
    x = np.linspace(0, 1, 41)
    y = np.linspace(0, 1, 41)
    X, Y = np.meshgrid(x, y)
    u = np.full_like(X, 5.0)  # magnitude must not matter
    v = np.zeros_like(X)
    speed = 1.0 + X  # 1 at the left, 2 at the right
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, speed=speed, density=5, scale=4.0)
    fig.canvas.draw()
    assert_length_relation(q, lambda p: 1.0 + p[0])
    for path in q.paths:
        assert np.allclose(path[:, 1], path[0, 1])
        assert np.all(np.diff(path[:, 0]) > 0)


def test_speed_with_nan_drops_seed():
    x, y, u, v = rotation_field(n=21)
    speed = np.hypot(u, v)
    speed[:, :] = np.where(x[None, :] > 0.5, np.nan, speed)
    fig, ax = make_axes()
    seeds = np.array([[0.7, 0.0], [0.2, 0.0]])
    q = curved_quiver(ax, x, y, u, v, speed=speed, start_points=seeds, scale=3.0)
    fig.canvas.draw()
    assert len(q.paths) == 1
    assert q.paths[0][0, 0] == pytest.approx(0.2)


def test_cartopy_transform_on_polar_stereo_axes():
    ccrs = pytest.importorskip("cartopy.crs")
    lon = np.arange(-180, 181, 5.0)
    lat = np.arange(30, 86, 5.0)
    LON, LAT = np.meshgrid(lon, lat)
    u = np.full_like(LON, 2.0)
    v = 0.3 * np.cos(np.deg2rad(LON))
    fig = plt.figure(figsize=(5, 5), dpi=100)
    ax = fig.add_subplot(1, 1, 1, projection=ccrs.NorthPolarStereo())
    ax.set_extent([-180, 180, 40, 90], crs=ccrs.PlateCarree())
    q = curved_quiver(ax, lon, lat, u, v, density=(12, 5), transform=ccrs.PlateCarree())
    fig.canvas.draw()
    assert len(q.paths) > 20
    assert q.complete.sum() > 20
    transform = ccrs.PlateCarree()._as_mpl_transform(ax)
    for path, done in zip(q.paths, q.complete):
        if not done:
            continue
        expected = float(np.hypot(2.0, 0.3 * np.cos(np.deg2rad(path[0, 0])))) / q.scale * ax.bbox.width
        assert display_length(path, transform) == pytest.approx(expected, rel=0.02)


def test_retrace_on_figure_resize():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    fig.canvas.draw()
    assert q._n_traces == 1
    fig.canvas.draw()
    assert q._n_traces == 1  # cached
    assert_length_relation(q, rotation_speed)
    first_width = ax.bbox.width
    fig.set_size_inches(9, 4)
    fig.canvas.draw()
    assert q._n_traces == 2
    assert ax.bbox.width != first_width
    assert_length_relation(q, rotation_speed)


def test_retrace_on_dpi_change():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    fig.canvas.draw()
    fig.set_dpi(50)
    fig.canvas.draw()
    assert q._n_traces == 2
    assert_length_relation(q, rotation_speed)


def test_retrace_on_view_limit_change():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    fig.canvas.draw()
    before = [p.copy() for p in q.paths]
    ax.set_xlim(-3, 3)
    fig.canvas.draw()
    assert q._n_traces == 2
    assert_length_relation(q, rotation_speed)
    # The same arrow is now shorter in data units: the paths changed.
    assert any(len(a) != len(b) or not np.allclose(a, b) for a, b in zip(before, q.paths))


def test_retrace_on_transform_change():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    affine = Affine2D()
    q = curved_quiver(ax, x, y, u, v, density=6, transform=affine + ax.transData)
    fig.canvas.draw()
    assert q._n_traces == 1
    transform = affine + ax.transData
    assert_length_relation(q, rotation_speed, transform=transform)
    affine.scale(1.0, 2.0)
    fig.canvas.draw()
    assert q._n_traces == 2
    assert_length_relation(q, rotation_speed, transform=transform)


def test_zorder_and_alpha_are_passed_on():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=4, zorder=7, alpha=0.4)
    fig.canvas.draw()
    assert q.get_zorder() == 7
    assert q.lines.get_alpha() == 0.4
    assert q.heads.get_alpha() == 0.4


def test_start_points_and_dropping():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    seeds = np.array([[0.0, 0.0], [5.0, 5.0], [0.5, 0.5], [-0.4, 0.2]])  # zero speed, outside, ok, ok
    q = curved_quiver(ax, x, y, u, v, start_points=seeds)
    fig.canvas.draw()
    assert len(q.paths) == 2
    assert np.allclose([p[0] for p in q.paths], seeds[2:])
    # 90th percentile of the two valid seed speeds; sqrt(N) = 2 cells for the four given seeds.
    p90 = np.percentile([np.hypot(0.5, 0.5), np.hypot(-0.4, 0.2)], 90)
    assert q.scale == pytest.approx(p90 * 2)


def test_draw_time_400_seeds_on_200x200_grid():
    # Warm up fonts and the renderer so that only the curved quiver is measured.
    warm_fig, warm_ax = make_axes()
    warm_ax.plot([0, 1])
    warm_fig.canvas.draw()

    x = np.linspace(-1, 1, 200)
    y = np.linspace(-1, 1, 200)
    X, Y = np.meshgrid(x, y)
    u = -Y + 0.3 * np.sin(3 * X)
    v = X + 0.3 * np.cos(3 * Y)
    fig, ax = make_axes(figsize=(8, 6))
    q = curved_quiver(ax, x, y, u, v, density=20, color=np.hypot(u, v))
    assert len(q.get_offsets()) == 400
    start = time.perf_counter()
    fig.canvas.draw()
    elapsed = time.perf_counter() - start
    print(f"curved_quiver draw, 400 seeds on 200x200: {elapsed:.3f} s")
    assert len(q.paths) >= 350
    assert elapsed < 1.0


def test_degenerate_axes_skip_draw_and_recover():
    """A zero-size axes (transient layout pass) must not crash, trace or cache anything."""
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    fig.canvas.draw()
    assert q._n_traces == 1

    ax.set_position([0.5, 0.1, 0.0, 0.8])  # zero width: singular transData and bbox
    fig.canvas.draw()  # used to raise numpy.linalg.LinAlgError: Singular matrix
    assert q._n_traces == 1

    ax.set_position([0.1, 0.1, 0.8, 0.8])
    fig.canvas.draw()
    assert q._n_traces == 2  # the bad state was not cached; the next valid draw re-traces
    assert_length_relation(q, rotation_speed)


def test_degenerate_axes_on_first_draw():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, density=6)
    ax.set_position([0.1, 0.5, 0.8, 0.0])  # zero height
    fig.canvas.draw()
    assert q._n_traces == 0
    assert q.paths == []
    ax.set_position([0.1, 0.1, 0.8, 0.8])
    fig.canvas.draw()
    assert q._n_traces == 1
    assert_length_relation(q, rotation_speed)


def uniform_east_field(speed, n=21):
    x = np.linspace(0, 2, n)
    y = np.linspace(0, 1, n)
    return x, y, np.full((n, n), speed), np.zeros((n, n))


@pytest.mark.parametrize("speed", [0.3, 1.0, 1.8, 2.2, 5.0])
def test_visible_arrow_and_key_span_exactly_the_length(speed):
    """Short arrows (shorter than their head) are scaled-down whole arrows, like the key arrow."""
    x, y, u, v = uniform_east_field(speed)
    fig, ax = make_axes()
    q = curved_quiver(ax, x, y, u, v, start_points=[[0.5, 0.5]], scale=100.0)
    ax.set_xlim(0, 2)
    ax.set_ylim(0, 1)
    qk = ax.quiverkey(q, 0.2, 0.2, speed, "key", labelpos="W")
    fig.canvas.draw()
    length = speed / 100.0 * ax.bbox.width
    head_length = q.headlength * q.lines.get_linewidth()[0] * fig.dpi / 72
    assert q.complete.all()
    assert display_length(q.paths[0], ax.transData) == pytest.approx(length, rel=1e-6)

    # Visible geometry of the curved arrow: head polygon and shaft, in display pixels.
    head = q.heads.get_paths()[0].vertices[:3]
    pieces = [head] + [seg for seg in q.lines.get_segments()]
    visible = np.vstack(pieces)
    seed_px = ax.transData.transform(q.paths[0][0])
    assert visible[:, 0].max() - seed_px[0] == pytest.approx(length, rel=1e-6)
    assert visible[:, 0].min() == pytest.approx(seed_px[0], abs=1e-6)
    tip, base_a, base_b = head
    assert tip[0] - 0.5 * (base_a[0] + base_b[0]) == pytest.approx(min(length, head_length), rel=1e-6)
    if length < head_length:
        assert len(q.lines.get_segments()) == 0  # no shaft: the head is the whole arrow
        # The head is a smaller copy of the full head.
        assert abs(base_a[1] - base_b[1]) == pytest.approx(q.headwidth / q.headlength * length, rel=1e-6)

    # The key arrow's visible extent equals the curved arrow's.
    key = qk.vector.get_transform().transform(qk.vector.get_paths()[0].vertices)
    assert key[:, 0].max() - key[:, 0].min() == pytest.approx(length, rel=1e-6)
    assert key[:, 0].max() - key[:, 0].min() == pytest.approx(visible[:, 0].max() - visible[:, 0].min(), rel=1e-6)


@pytest.mark.parametrize("slope", [0.0, 0.5])
def test_steps_do_not_jump_over_a_narrow_gap(slope):
    """A one-column gap, much narrower than a display step, stops the path instead of being jumped."""
    x = np.linspace(0, 1, 2001)
    y = np.linspace(0, 1, 2001)
    u = np.ones((y.size, x.size))
    v = slope * u
    u[:, 1000] = np.nan  # x = 0.5
    v[:, 1000] = np.nan
    fig, ax = make_axes()
    speed = np.where(y[:, None] < 0.5, 1.0, 0.1) * np.ones_like(u)
    # The first arrow would end at x = 0.701 on the far side of the gap; the second is short and ends before it.
    seeds = [[0.201, 0.2], [0.3, 0.8]]
    q = curved_quiver(ax, x, y, u, v, speed=speed, start_points=seeds, scale=2.0)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    fig.canvas.draw()
    assert len(q.paths) == 2
    assert not q.complete[0]
    assert q.paths[0][-1, 0] < 0.5
    assert q.complete[1]
    assert len(q.heads.get_paths()) == 1


def test_gap_check_does_not_slow_fine_grids():
    # Grid cells much smaller than a display step: every step is validated on several sub-points.
    x = np.linspace(0, 1, 2001)
    y = np.linspace(0, 1, 2001)
    X, Y = np.meshgrid(x, y)
    fig, ax = make_axes(figsize=(8, 6))
    q = curved_quiver(ax, x, y, -(Y - 0.5), X - 0.5, density=20)
    start = time.perf_counter()
    fig.canvas.draw()
    assert time.perf_counter() - start < 1.0
    assert q.complete.sum() > 100


def test_set_transform_replaces_data_transform_and_retraces():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    first = Affine2D()
    q = curved_quiver(ax, x, y, u, v, density=6, transform=first + ax.transData)
    fig.canvas.draw()
    assert q._n_traces == 1
    paths_before = [p.copy() for p in q.paths]

    second = Affine2D().scale(1.0, 2.0)
    new = second + ax.transData
    q.set_transform(new)
    assert q.get_offset_transform() is new
    fig.canvas.draw()
    assert q._n_traces == 2
    assert_length_relation(q, rotation_speed, transform=new)
    assert any(len(a) != len(b) or not np.allclose(a, b) for a, b in zip(paths_before, q.paths))

    # Changing the new transform in place re-traces too, and the arrow-units transform still works.
    second.scale(1.5, 1.0)
    qk = ax.quiverkey(q, 0.8, 1.02, 0.5, "0.5", labelpos="W")
    fig.canvas.draw()
    assert q._n_traces == 3
    assert_length_relation(q, rotation_speed, transform=new)
    assert key_length(qk) == pytest.approx(0.5 / q.scale * ax.bbox.width, rel=1e-6)


def test_add_collection_keeps_the_data_transform():
    x, y, u, v = rotation_field()
    fig, ax = make_axes()
    shifted = Affine2D().translate(0.3, 0.0) + ax.transData
    q = curved_quiver(ax, x, y, u, v, density=4, transform=shifted)
    assert q.get_offset_transform() is shifted
    fig.canvas.draw()
    assert q.get_offset_transform() is shifted
