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

"""ThermoDiagram.line and ThermoDiagram.scatter: profiles in temperature and pressure."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
import xarray as xr  # noqa: E402

pytest.importorskip("earthkit.meteo")

from earthkit.plots.thermodynamic import Emagram, SkewT, Tephigram  # noqa: E402

P = np.array([1000.0, 850.0, 700.0, 500.0])
T = np.array([20.0, 12.0, 2.0, -15.0])
DIAGRAMS = [Tephigram, SkewT, Emagram]


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _da(values, units="celsius", name="pressure"):
    return xr.DataArray(
        values, dims=name, coords={name: (name, P, {"units": "hPa"})}, attrs={"units": units} if units else {}
    )


def _line_xy(result):
    line = result[0] if isinstance(result, (list, tuple)) else result
    return np.asarray(line.get_xdata(), dtype=float), np.asarray(line.get_ydata(), dtype=float)


def _points(result):
    return np.asarray(result.get_offsets(), dtype=float)


def _in_place(diagram, artist_xy, t, p):
    """Whether data plotted at ``artist_xy`` lands where (t, p) is on the diagram."""
    ax = diagram.ax
    return np.allclose(ax.transThermoData.transform(artist_xy), ax.transThermoData.transform(np.column_stack([t, p])))


# ---------------------------------------------------------------------------
# Input types
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_line_plain_arrays(cls):
    d = cls()
    x, y = _line_xy(d.line(T, p=P))
    np.testing.assert_allclose(x, T)
    np.testing.assert_allclose(y, P)
    assert _in_place(d, np.column_stack([x, y]), T, P)
    # Subplot style
    np.testing.assert_allclose(_line_xy(cls().line(x=T, y=P))[0], T)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_scatter_plain_arrays(cls):
    d = cls()
    points = _points(d.scatter(T, p=P))
    np.testing.assert_allclose(points, np.column_stack([T, P]))
    np.testing.assert_allclose(_points(cls().scatter(x=T, y=P)), np.column_stack([T, P]))


@pytest.mark.parametrize("method", ["line", "scatter"])
def test_xarray_kelvin_converted(method):
    # Used to be plotted at 293 °C, and with pressure on x when y was not given
    for kwargs in ({}, {"y": "pressure"}, {"p": "pressure"}):
        result = getattr(SkewT(), method)(_da(T + 273.15, "K"), **kwargs)
        xy = np.column_stack(_line_xy(result)) if method == "line" else _points(result)
        np.testing.assert_allclose(xy, np.column_stack([T, P]))


def test_dataset_variable():
    ds = xr.Dataset({"t": _da(T + 273.15, "K"), "td": _da(T + 268.15, "K")})
    np.testing.assert_allclose(_line_xy(SkewT().line(ds, x="t"))[0], T)
    np.testing.assert_allclose(_line_xy(SkewT().line(ds, column="td"))[0], T - 5.0)


@pytest.mark.parametrize("method", ["line", "scatter"])
def test_pandas_columns(method):
    df = pd.DataFrame({"tw": T + 273.15, "pressure": P * 100.0, "latitude": 51.5, "longitude": -1.0})
    df.attrs["units"] = {"tw": "K", "pressure": "Pa"}
    d = SkewT()
    result = getattr(d, method)(df, x="tw", y="pressure")
    xy = np.column_stack(_line_xy(result)) if method == "line" else _points(result)
    np.testing.assert_allclose(xy, np.column_stack([T, P]))
    # The other columns remain available to titles
    d.title("{latitude}")
    assert d.ax.get_title()


def test_missing_levels_dropped():
    t = T.copy()
    t[1] = np.nan
    np.testing.assert_allclose(_points(SkewT().scatter(t, p=P)), np.column_stack([T, P])[[0, 2, 3]])
    np.testing.assert_allclose(_line_xy(SkewT().line(_da(t)))[0], T[[0, 2, 3]])


@pytest.mark.parametrize("method", ["line", "temperature"])
def test_pressure_as_non_dimension_coordinate(method):
    # e.g. the pressure of model levels, a coordinate along the "level" dimension
    t = T.copy()
    t[1] = np.nan
    da = xr.DataArray(t + 273.15, dims="level", coords={"level": [137, 120, 100, 80]}, attrs={"units": "K"})
    da = da.assign_coords(pressure=("level", P * 100.0, {"units": "Pa"}))
    x, y = _line_xy(getattr(SkewT(), method)(da))
    np.testing.assert_allclose(x, T[[0, 2, 3]])
    np.testing.assert_allclose(y, P[[0, 2, 3]])


def test_ensemble_colorby():
    members = np.stack([T + i for i in range(3)]) + 273.15
    ens = xr.DataArray(
        members,
        dims=("number", "pressure"),
        coords={"number": [0, 1, 2], "pressure": ("pressure", P, {"units": "hPa"})},
        attrs={"units": "K"},
    )
    d = SkewT()
    d.line(ens, colorby="number")
    lines = d.ax.lines[-3:]
    for i, line in enumerate(lines):
        np.testing.assert_allclose(line.get_xdata(), T + i)
    assert len({line.get_color() for line in lines}) == 3


# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------


def test_units_aliases():
    np.testing.assert_allclose(_line_xy(SkewT().line(T + 273.15, P, x_units="K"))[0], T)
    np.testing.assert_allclose(_line_xy(SkewT().line(x=T, y=P * 100.0, y_units="Pa"))[1], P)
    with pytest.raises(TypeError, match="both units='K' and x_units='celsius'"):
        SkewT().line(T, P, units="K", x_units="celsius")


def test_units_rule_applies():
    with pytest.raises(ValueError, match="units='%' are not temperature units"):
        SkewT().line(_da(T + 273.15, "K"), units="%")
    with pytest.raises(ValueError, match="units='%' are not temperature units"):
        SkewT().scatter(_da(T + 273.15, "K"), units="%")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


def test_errors():
    with pytest.raises(TypeError, match="needs a profile"):
        SkewT().line(x=T)
    with pytest.raises(TypeError, match="x= is the name of the plotted column"):
        SkewT().line(pd.DataFrame({"t": T, "p": P}), x=T)
    with pytest.raises(TypeError, match="pressure twice"):
        SkewT().scatter(T, P, y=P)
    with pytest.raises(TypeError, match="both column='a' and x='b'"):
        SkewT().line(pd.DataFrame({"a": T, "b": T, "p": P}), column="a", x="b", y="p")
    with pytest.raises(ValueError, match="Pressure coordinate 'nope' not found"):
        SkewT().line(_da(T), p="nope")
    with pytest.raises(ValueError, match="colorby"):
        SkewT().line(xr.DataArray(np.ones((2, 4)), dims=("number", "pressure"), coords={"pressure": P}))
    with pytest.raises(ValueError, match="p must be given"):
        SkewT().scatter(T)


# ---------------------------------------------------------------------------
# The profile methods are styled lines
# ---------------------------------------------------------------------------


def test_temperature_and_dewpoint_keep_their_style():
    d = SkewT()
    (t_line,) = d.temperature(_da(T))
    (td_line,) = d.dewpoint(_da(T - 5.0))
    assert t_line.get_label() == "Temperature"
    assert td_line.get_label() == "Dewpoint"
    assert td_line.get_linestyle() == "--"
    (plain,) = d.line(_da(T))
    assert plain.get_label() != "Temperature"
