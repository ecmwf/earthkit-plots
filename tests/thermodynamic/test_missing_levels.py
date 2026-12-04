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

"""Levels with a missing value or pressure are dropped, whatever the type of the input."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from earthkit.plots.thermodynamic import Hodograph, SkewT  # noqa: E402
from earthkit.plots.thermodynamic.profiles import extract, wind_components  # noqa: E402

pd = pytest.importorskip("pandas")
xr = pytest.importorskip("xarray")

P = np.array([1000.0, 925.0, 850.0, 700.0, 500.0, 300.0])
T = np.array([25.0, 20.0, 16.0, 7.0, -10.0, -38.0])
U = np.array([-2.0, 3.0, 5.0, 10.0, 20.0, 25.0])
V = np.array([1.0, 4.0, 6.0, 8.0, 15.0, 10.0])


def _nan_at(values, *idx):
    values = values.copy()
    values[list(idx)] = np.nan
    return values


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


def _da(values):
    return xr.DataArray(values, dims="pressure", coords={"pressure": ("pressure", P, {"units": "hPa"})})


def _xy(line):
    line = line[0] if isinstance(line, list) else line
    return np.asarray(line.get_xdata(), dtype=float), np.asarray(line.get_ydata(), dtype=float)


def _inputs(t):
    """The same sounding as array, xarray and pandas (Series and DataFrame)."""
    return {
        "array": dict(data=t, p=P),
        "xarray": dict(data=_da(t)),
        "series": dict(data=pd.Series(t, index=pd.Index(P, name="pressure"))),
        "frame": dict(data=pd.DataFrame({"pressure": P, "t": t}), p="pressure", column="t"),
    }


@pytest.mark.parametrize("kind", ["array", "xarray", "series", "frame"])
def test_temperature_drops_nan_level(kind):
    t, p = _xy(SkewT().temperature(**_inputs(_nan_at(T, 2))[kind]))
    keep = [0, 1, 3, 4, 5]
    np.testing.assert_allclose(t, T[keep])
    np.testing.assert_allclose(p, P[keep])


def test_extract_dropna_false_keeps_nan_and_drops_nan_pressure():
    t = _nan_at(T, 2)
    values, p = extract(t, p=P, dropna=False)
    assert np.isnan(values[2]) and len(values) == len(P)
    values, p = extract(T, p=_nan_at(P, 1))
    np.testing.assert_allclose(p, np.delete(P, 1))
    np.testing.assert_allclose(values, np.delete(T, 1))


def test_all_missing_gives_empty_line():
    t, p = _xy(SkewT().temperature(np.full(len(P), np.nan), p=P))
    assert t.size == 0 and p.size == 0


def _fill_tp(band):
    return np.concatenate([path.vertices for path in band.get_paths()])


def test_envelope_identical_nan_pressure():
    p = _nan_at(P, 2)
    verts = _fill_tp(SkewT().envelope(T - 1, T + 1, p=p))
    np.testing.assert_allclose(sorted(set(np.round(verts[:, 1], 6))), sorted(np.delete(P, 2)))


@pytest.mark.parametrize("kind", ["array", "xarray", "frame"])
def test_envelope_nan_values_at_different_levels(kind):
    lo, hi = _nan_at(T - 1, 1), _nan_at(T + 1, 3)
    if kind == "array":
        args = (lo, hi)
        kw = dict(p=P)
    elif kind == "xarray":
        args = (_da(lo), _da(hi))
        kw = {}
    else:
        args = (pd.DataFrame({"pressure": P, "t": lo}), pd.DataFrame({"pressure": P, "t": hi}))
        kw = dict(p="pressure", column="t")
    verts = _fill_tp(SkewT().envelope(*args, **kw))
    np.testing.assert_allclose(sorted(set(np.round(verts[:, 1], 6))), sorted(np.delete(P, [1, 3])))


def test_side_panel_envelope_nan():
    panel = SkewT().side_panel()
    verts = _fill_tp(panel.envelope(_nan_at(T - 1, 1), _nan_at(T + 1, 3), p=P))
    assert len(set(np.round(verts[:, 1], 6))) == len(P) - 2
    line = panel.line(_nan_at(T, 2), p=P)
    assert len(line.get_xdata()) == len(P) - 1


def test_dewpoint_from_rh_with_nan_level():
    r = _nan_at(np.full(len(P), 100.0), 1)
    t = _nan_at(T, 3)
    tt, pp = _xy(SkewT().dewpoint(relative_humidity=r, temperature=t, p=P))
    np.testing.assert_allclose(pp, np.delete(P, [1, 3]))
    np.testing.assert_allclose(tt, np.delete(T, [1, 3]), atol=0.01)


def _wind_inputs():
    u, v = _nan_at(U, 1), _nan_at(V, 3)
    return {
        "array": dict(u=u, v=v, p=P),
        "xarray": dict(u=_da(u), v=_da(v)),
        "series": dict(u=pd.Series(u), v=pd.Series(v), p=pd.Series(P, name="pressure")),
    }


@pytest.mark.parametrize("kind", ["array", "xarray", "series"])
def test_wind_components_nan_at_different_levels(kind):
    u, v, p = wind_components(**_wind_inputs()[kind], knots=False)
    keep = [0, 2, 4, 5]
    np.testing.assert_allclose(p, P[keep])
    np.testing.assert_allclose(u, U[keep])
    np.testing.assert_allclose(v, V[keep])
    SkewT().wind(**_wind_inputs()[kind])


def test_wind_speed_direction_nan():
    speed, direction = _nan_at(np.full(len(P), 5.0), 1), _nan_at(np.full(len(P), 270.0), 2)
    u, v, p = wind_components(speed=speed, direction=direction, p=P, knots=False)
    np.testing.assert_allclose(p, np.delete(P, [1, 2]))


@pytest.mark.parametrize("kind", ["array", "xarray", "series", "frame"])
def test_hodograph_nan_at_different_levels(kind):
    if kind == "frame":
        frame = pd.DataFrame({"pressure": P, "u": _nan_at(U, 1), "v": _nan_at(V, 3)})
        (line,) = Hodograph(units="m/s").wind(data=frame, u="u", v="v", p="pressure")
    else:
        (line,) = Hodograph(units="m/s").wind(**_wind_inputs()[kind])
    keep = [0, 2, 4, 5]
    np.testing.assert_allclose(line.get_xdata(), U[keep])
    np.testing.assert_allclose(line.get_ydata(), V[keep])
