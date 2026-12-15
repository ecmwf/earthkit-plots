# Copyright 2026-, European Centre for Medium Range Weather Forecasts.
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

"""ThermoDiagram.barbs and ThermoDiagram.quiver: columns of wind on the diagram or in a side panel."""

import io
import warnings

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
import xarray as xr  # noqa: E402
from matplotlib.quiver import Barbs, Quiver, QuiverKey  # noqa: E402

pytest.importorskip("earthkit.meteo")

from earthkit.plots.thermodynamic import SkewT, Tephigram  # noqa: E402

P = np.array([1000.0, 850.0, 700.0, 500.0, 300.0])
U = np.array([5.0, 10.0, 15.0, 20.0, 30.0])
V = np.array([0.0, 5.0, -5.0, 10.0, 0.0])
KT = 3600.0 / 1852.0


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _frame():
    df = pd.DataFrame({"pressure": P, "uu": U, "vv": V, "latitude": 51.5})
    df.attrs["units"] = {"uu": "kt", "vv": "kt"}
    return df


def _keys(ax):
    return [a for a in ax.get_children() if isinstance(a, QuiverKey)]


# ---------------------------------------------------------------------------
# Barbs, and wind as their alias
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("panel", [False, True])
def test_wind_is_barbs(panel):
    barbs = SkewT().barbs(U, V, p=P, panel=panel)
    wind = SkewT().wind(U, V, p=P, panel=panel)
    assert isinstance(barbs, Barbs) and isinstance(wind, Barbs)
    np.testing.assert_allclose(barbs.u, wind.u)
    np.testing.assert_allclose(barbs.get_offsets(), wind.get_offsets())


def test_barbs_from_dataframe_columns():
    barbs = SkewT().barbs(data=_frame(), u="uu", v="vv", p="pressure")
    np.testing.assert_allclose(barbs.u, U)  # already in knots
    barbs = SkewT().barbs(data=_frame(), u="uu", v="vv", p="pressure", knots=False)
    np.testing.assert_allclose(barbs.u, U / KT)


def test_barbs_speed_direction_dataframe():
    df = pd.DataFrame({"pressure": P, "wspd": [10.0] * 5, "wdir": [270.0] * 5})
    df.attrs["units"] = {"wspd": "kt"}
    barbs = SkewT().barbs(data=df, speed="wspd", direction="wdir", p="pressure")
    np.testing.assert_allclose(barbs.u, 10.0)  # westerly
    np.testing.assert_allclose(barbs.v, 0.0, atol=1e-9)


# ---------------------------------------------------------------------------
# Quiver
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", [SkewT, Tephigram])
def test_quiver_on_diagram(cls):
    d = cls()
    arrows = d.quiver(U, V, p=P)
    assert isinstance(arrows, Quiver)
    assert arrows.axes is d.ax
    np.testing.assert_allclose(arrows.U, U * KT)
    np.testing.assert_allclose(arrows.V, V * KT)
    # A column at 0.9 of the width, at the height of each isobar there
    x0, x1, _, _ = d.extent
    x = x0 + 0.9 * (x1 - x0)
    offsets = arrows.get_offsets()
    np.testing.assert_allclose(offsets[:, 0], x)
    np.testing.assert_allclose(offsets[:, 1], d.geometry.isobar_y(P, x))


def test_quiver_position_and_every():
    d = SkewT()
    arrows = d.quiver(U, V, p=P, position=0.5, every=2)
    x0, x1, _, _ = d.extent
    np.testing.assert_allclose(arrows.get_offsets()[:, 0], x0 + 0.5 * (x1 - x0))
    np.testing.assert_allclose(arrows.U, U[::2] * KT)


def test_quiver_in_panel():
    d = SkewT()
    arrows = d.quiver(U, V, p=P, panel=True)
    assert arrows.axes is d._side_panels[-1].ax
    # into an existing panel, and directly on the panel
    panel = d.side_panel()
    assert d.quiver(U, V, p=P, panel=panel).axes is panel.ax
    np.testing.assert_allclose(panel.quiver(U, V, p=P, knots=False).U, U)


def test_quiver_same_physical_scale_on_diagram_and_panel():
    d = SkewT()
    on_diagram = d.quiver(U, V, p=P)
    in_panel = d.quiver(U, V, p=P, panel=True)
    for arrows in (on_diagram, in_panel):
        assert arrows.scale_units == "inches" and arrows.units == "inches"
    assert on_diagram.scale == in_panel.scale
    # m/s arrows as long as knots ones for the same wind
    assert SkewT().quiver(U, V, p=P, knots=False).scale == pytest.approx(on_diagram.scale / KT)
    # an explicit scale is matplotlib's
    arrows = SkewT().quiver(U, V, p=P, scale=50)
    assert arrows.scale == 50 and arrows.scale_units is None


def test_quiver_does_not_break_constrained_layout():
    d = SkewT()
    d.quiver(U, V, p=P, panel=True)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        d.ax.figure.savefig(io.BytesIO(), format="png")


def test_quiver_units_rule():
    da = xr.DataArray(U, dims="pressure", coords={"pressure": ("pressure", P, {"units": "hPa"})}, attrs={"units": "kt"})
    arrows = SkewT().quiver(da, da * 0, units="m/s")  # metadata win
    np.testing.assert_allclose(arrows.U, U)
    with pytest.raises(ValueError, match="units='K' are not speed units"):
        SkewT().quiver(da, da * 0, units="K")


# ---------------------------------------------------------------------------
# Quiverkey
# ---------------------------------------------------------------------------


def test_quiverkey_default():
    d = SkewT()
    d.quiver(U, V, p=P)
    d.quiverkey()
    (key,) = _keys(d.ax)
    assert key.U == 25  # nearest round value to the median speed (15.8 m/s, ~31 kt)
    assert key.text.get_text() == "25 kt"


def test_quiverkey_ms_and_explicit():
    d = SkewT()
    d.quiver(U, V, p=P, knots=False)
    d.quiverkey(u=5, label="five")
    (key,) = _keys(d.ax)
    assert key.U == 5 and key.text.get_text() == "five"
    d = SkewT()
    d.quiver(U, V, p=P, knots=False)
    d.quiverkey()
    assert _keys(d.ax)[0].text.get_text().endswith("m/s")


def test_quiverkey_in_panel():
    d = SkewT()
    arrows = d.quiver(U, V, p=P, panel=True)
    d.quiverkey()
    assert _keys(arrows.axes) and not _keys(d.ax)


def test_quiverkey_without_quiver():
    d = SkewT()
    d.barbs(U, V, p=P)
    with pytest.raises(ValueError, match="Call .quiver"):
        d.quiverkey()


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("method", ["barbs", "quiver"])
def test_errors(method):
    d = SkewT()
    with pytest.raises(TypeError, match="position="):
        getattr(d, method)(U, V, p=P, x=[20.0] * 5)
    with pytest.raises(TypeError, match="pressure twice"):
        getattr(d, method)(U, V, p=P, y=P)
    with pytest.raises(TypeError, match="data=df"):
        getattr(d, method)(_frame(), "vv", p="pressure")
    with pytest.raises(ValueError, match="u and v, or speed and direction"):
        getattr(d, method)(U, p=P)


@pytest.mark.parametrize("method", ["barbs", "quiver"])
def test_y_alias_for_p(method):
    np.testing.assert_allclose(
        getattr(SkewT(), method)(U, V, y=P).get_offsets(), getattr(SkewT(), method)(U, V, p=P).get_offsets()
    )
