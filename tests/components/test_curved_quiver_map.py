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

"""Tests for ``Map.curved_quiver`` (network-free, synthetic fields)."""

import cartopy.crs as ccrs
import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
import pytest  # noqa: E402
import xarray as xr  # noqa: E402
from matplotlib.colorbar import Colorbar  # noqa: E402
from matplotlib.quiver import Quiver  # noqa: E402

import earthkit.plots as ekp  # noqa: E402
from earthkit.plots.components.maps import Map  # noqa: E402
from earthkit.plots.plottypes.curved_quiver import CurvedQuiver  # noqa: E402

PLATE = ccrs.PlateCarree()
POLAR = ccrs.NorthPolarStereo()


def latlon_grid(lon=None, lat=None):
    lon = np.arange(-180.0, 180.0, 2.0) if lon is None else lon
    lat = np.arange(20.0, 90.5, 1.0) if lat is None else lat
    return np.meshgrid(lon, lat)


def key_length(qk):
    """On-screen length (tail to tip) of a quiverkey arrow, in pixels."""
    verts = qk.vector.get_paths()[0].vertices
    pix = qk.vector.get_transform().transform(verts)
    return float(pix[3, 0] - pix[0, 0])


def polar_map():
    return Map(crs=POLAR, domain=[-90, 90, 55, 85])


def to_map(path, mode):
    """Path in data coordinates -> map (projection) coordinates."""
    if mode == "resampled":
        return np.asarray(path)
    return POLAR.transform_points(PLATE, path[:, 0], path[:, 1])[:, :2]


def draw(chart):
    chart.fig.canvas.draw()
    return chart.layers[-1].mappable


# --------------------------------------------------------------------------
# Basic behaviour on regular and curvilinear lat/lon grids
# --------------------------------------------------------------------------


def test_regular_latlon_numpy_draws_with_key():
    lon, lat = latlon_grid(np.arange(-20.0, 20.5, 1.0), np.arange(30.0, 60.5, 1.0))
    chart = Map(domain=[-20, 20, 30, 60])
    q = chart.curved_quiver(x=lon, y=lat, u=np.full(lon.shape, 10.0), v=np.full(lon.shape, 5.0))
    assert isinstance(q, CurvedQuiver)
    assert isinstance(q, Quiver)
    chart.quiverkey(u=10)
    q = draw(chart)
    assert len(q.paths) > 0
    assert q.complete.any()
    # 20 x 20 default seed lattice (some seeds may be dropped at the grid edge)
    assert 300 <= len(q.paths) <= 400


def test_xarray_dataset_auto_detects_components():
    lon = np.arange(-20.0, 20.5, 1.0)
    lat = np.arange(30.0, 60.5, 1.0)
    shape = (lat.size, lon.size)
    ds = xr.Dataset(
        {"u": (("latitude", "longitude"), np.full(shape, 8.0)), "v": (("latitude", "longitude"), np.full(shape, 3.0))},
        coords={"latitude": lat, "longitude": lon},
    )
    chart = Map(domain=[-20, 20, 30, 60])
    chart.curved_quiver(ds)
    q = draw(chart)
    assert isinstance(q, CurvedQuiver)
    assert q.complete.any()


def test_quiverkey_matches_arrow_length():
    lon, lat = latlon_grid(np.arange(-20.0, 20.5, 1.0), np.arange(30.0, 60.5, 1.0))
    chart = Map(domain=[-20, 20, 30, 60])
    chart.curved_quiver(x=lon, y=lat, u=np.full(lon.shape, 10.0), v=np.zeros(lon.shape))
    chart.quiverkey(u=10, x=0.8, y=1.02)
    q = draw(chart)
    qk = next(a for a in chart.ax.get_children() if type(a).__name__ == "QuiverKey")
    expected = 10.0 / q.scale * chart.ax.bbox.width
    assert key_length(qk) == pytest.approx(expected, rel=1e-6)


def test_curvilinear_latlon_grid_draws_and_resample_none_raises():
    # A 2-D lat/lon grid that is rotated, so it is not rectilinear in lon/lat.
    a, b = np.meshgrid(np.linspace(-15, 15, 41), np.linspace(-12, 12, 33))
    angle = np.radians(20.0)
    lon = 5.0 + a * np.cos(angle) - b * np.sin(angle)
    lat = 45.0 + a * np.sin(angle) + b * np.cos(angle)
    u = np.full(lon.shape, 10.0)
    v = np.zeros(lon.shape)

    chart = Map(domain=[-20, 30, 25, 65])
    chart.curved_quiver(x=lon, y=lat, u=u, v=v)
    q = draw(chart)
    assert q.complete.any()
    # Eastward wind: heading east (+x) in a PlateCarree map.
    for path, done in zip(q.paths, q.complete):
        if done and len(path) > 3:
            assert path[-1][0] > path[0][0]
            assert abs(path[-1][1] - path[0][1]) < 0.2 * abs(path[-1][0] - path[0][0]) + 1e-3

    with pytest.raises(ValueError, match="resample"):
        Map(domain=[-20, 30, 25, 65]).curved_quiver(x=lon, y=lat, u=u, v=v, resample=None)


def test_defaults_density_and_resample_can_be_overridden():
    lon, lat = latlon_grid(np.arange(-20.0, 20.5, 1.0), np.arange(30.0, 60.5, 1.0))
    u = np.full(lon.shape, 10.0)
    v = np.zeros(lon.shape)
    default = Map(domain=[-20, 20, 30, 60])
    default.curved_quiver(x=lon, y=lat, u=u, v=v)
    sparse = Map(domain=[-20, 20, 30, 60])
    sparse.curved_quiver(x=lon, y=lat, u=u, v=v, density=5, resample=ekp.resample.Bilinear(60))
    assert len(draw(sparse).paths) <= 25 < len(draw(default).paths)


def test_unsupported_resample_raises():
    lon, lat = latlon_grid(np.arange(-20.0, 20.5, 1.0), np.arange(30.0, 60.5, 1.0))
    chart = Map(domain=[-20, 20, 30, 60])
    with pytest.raises(ValueError, match="curved_quiver"):
        chart.curved_quiver(x=lon, y=lat, u=np.ones(lon.shape), v=np.ones(lon.shape), resample=ekp.resample.Resample())


# --------------------------------------------------------------------------
# Colour by magnitude, colourbar and legend
# --------------------------------------------------------------------------


def test_colour_by_magnitude_gives_colourbar():
    lon, lat = latlon_grid(np.arange(-20.0, 20.5, 1.0), np.arange(30.0, 60.5, 1.0))
    u = 2.0 + lon / 4.0
    v = np.full(lon.shape, 3.0)
    chart = Map(domain=[-20, 20, 30, 60])
    mappable = chart.curved_quiver(x=lon, y=lat, u=u, v=v, cmap="viridis")
    assert isinstance(mappable, CurvedQuiver)
    assert mappable.norm is not None and mappable.norm.vmin is not None
    n_axes = len(chart.fig.axes)

    chart.legend()
    chart.quiverkey(u=5)
    chart.fig.canvas.draw()

    layer = chart.layers[-1]
    assert isinstance(layer.legend, Colorbar)
    assert len(chart.fig.axes) == n_axes + 1
    # The colour range is the range of the speed.
    speed = np.hypot(u, v)
    assert mappable.norm.vmin <= speed.min() + 1e-6
    assert mappable.norm.vmax >= speed.max() - 1e-6
    # The shafts are coloured through the same colormap and norm.
    assert mappable.lines.norm is mappable.norm
    assert mappable.lines.get_array() is not None and len(mappable.lines.get_array()) > 0


def test_uncoloured_curved_quiver_adds_no_colourbar():
    lon, lat = latlon_grid(np.arange(-20.0, 20.5, 1.0), np.arange(30.0, 60.5, 1.0))
    chart = Map(domain=[-20, 20, 30, 60])
    chart.curved_quiver(x=lon, y=lat, u=np.ones(lon.shape), v=np.ones(lon.shape))
    n_axes = len(chart.fig.axes)
    chart.legend()
    assert len(chart.fig.axes) == n_axes


# --------------------------------------------------------------------------
# Orientation on a polar stereographic map
# --------------------------------------------------------------------------

MODES = {"resampled": {}, "resample_none": {"resample": None}}


@pytest.fixture(params=list(MODES))
def mode(request):
    return request.param


def polar_chart(mode, u_value, v_value):
    lon, lat = latlon_grid()
    chart = polar_map()
    chart.curved_quiver(
        x=lon, y=lat, u=np.full(lon.shape, float(u_value)), v=np.full(lon.shape, float(v_value)), **MODES[mode]
    )
    chart.quiverkey(u=u_value or v_value)
    q = draw(chart)
    return chart, q


def test_polar_eastward_wind_follows_latitude_circles(mode):
    _, q = polar_chart(mode, 10.0, 0.0)
    assert len(q.paths) > 100
    checked = 0
    for path in q.paths:
        xy = to_map(path, mode)
        r = np.hypot(xy[:, 0], xy[:, 1])
        if len(path) < 3:
            continue
        assert (r.max() - r.min()) / r[0] < 0.03
        checked += 1
    assert checked > 100


def test_polar_arrow_lengths_match_key(mode):
    chart, q = polar_chart(mode, 10.0, 0.0)
    qk = next(a for a in chart.ax.get_children() if type(a).__name__ == "QuiverKey")
    expected = 10.0 / q.scale * chart.ax.bbox.width
    assert key_length(qk) == pytest.approx(expected, rel=1e-6)

    n_complete = 0
    for path, done in zip(q.paths, q.complete):
        if not done:
            continue
        pix = chart.ax.transData.transform(to_map(path, mode))
        length = float(np.hypot(*np.diff(pix, axis=0).T).sum())
        assert length == pytest.approx(expected, rel=0.02)
        n_complete += 1
    assert n_complete > 100


def reference_heading(lon, lat, bearing_deg):
    """Heading (degrees, in the map projection) of a 1 km great-circle step."""
    from cartopy.geodesic import Geodesic

    end = Geodesic().direct([lon, lat], bearing_deg, 1000.0)[0]
    p0 = POLAR.transform_point(lon, lat, PLATE)
    p1 = POLAR.transform_point(end[0], end[1], PLATE)
    return np.degrees(np.arctan2(p1[1] - p0[1], p1[0] - p0[0]))


def angle_difference(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


@pytest.mark.parametrize("u_value, v_value", [(10.0, 10.0), (-6.0, 8.0), (3.0, -10.0)])
def test_polar_start_heading_matches_great_circle_reference(mode, u_value, v_value):
    _, q = polar_chart(mode, u_value, v_value)
    bearing = np.degrees(np.arctan2(u_value, v_value))

    n_checked = 0
    n_at_60 = 0
    for path in q.paths:
        if len(path) < 4:
            continue
        xy = to_map(path, mode)
        lon, lat = PLATE.transform_point(xy[0, 0], xy[0, 1], POLAR)
        if lat > 80.0:
            # Within ~1100 km of the pole the path turns so fast that a 3 px chord is not its tangent.
            continue
        measured = np.degrees(np.arctan2(xy[2, 1] - xy[0, 1], xy[2, 0] - xy[0, 0]))
        assert angle_difference(measured, reference_heading(lon, lat, bearing)) < 3.0, (lon, lat)
        n_checked += 1
        n_at_60 += abs(lat - 60.0) < 3.0
    assert n_checked > 100
    assert n_at_60 > 0
