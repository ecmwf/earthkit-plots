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

"""
The ``units`` rule of the thermodynamic diagrams.

As in :class:`~earthkit.plots.components.subplots.Subplot`, ``units`` is the
units of what is plotted: data with units metadata are converted from their
own units (``units`` is a conversion target), data without are taken to be in
``units``. The diagrams are drawn in °C and hPa, so there a target does not
move what is plotted, but must be compatible.
"""

import warnings

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
import xarray as xr  # noqa: E402

pytest.importorskip("earthkit.meteo")

from earthkit.plots.thermodynamic import Hodograph, SkewT  # noqa: E402

P = np.array([1000.0, 850.0, 700.0, 500.0])
T = np.array([20.0, 12.0, 2.0, -15.0])


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _da(values, units=None, p=P, p_units="hPa", name="pressure"):
    coord_attrs = {"units": p_units} if p_units else {}
    attrs = {"units": units} if units else {}
    return xr.DataArray(values, dims=name, coords={name: (name, p, coord_attrs)}, attrs=attrs)


def _x(result):
    line = result[0] if isinstance(result, (list, tuple)) else result
    return np.asarray(line.get_xdata(), dtype=float)


def _y(result):
    line = result[0] if isinstance(result, (list, tuple)) else result
    return np.asarray(line.get_ydata(), dtype=float)


# ---------------------------------------------------------------------------
# Temperature: metadata give the units; units is a target
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("units", [None, "celsius", "degC", "K"])
def test_kelvin_metadata_whatever_the_target(units):
    # units="celsius" used to override the metadata, plotting K as °C
    np.testing.assert_allclose(_x(SkewT().temperature(_da(T + 273.15, "K"), units=units)), T)


def test_metadata_through_extract_path():
    # p given explicitly goes through profiles.extract rather than the pipeline
    da = _da(T + 273.15, "K")
    np.testing.assert_allclose(_x(SkewT().temperature(da, p=P, units="celsius")), T)


def test_target_must_be_temperature_units():
    with pytest.raises(ValueError, match="units='%' are not temperature units.*convert"):
        SkewT().temperature(_da(T + 273.15, "K"), units="%")
    with pytest.raises(ValueError, match="units='%' are not temperature units"):
        SkewT().temperature(_da(T + 273.15, "K"), p=P, units="%")


def test_metadata_must_be_temperature_units():
    with pytest.raises(ValueError, match="Unsupported temperature units '%'"):
        SkewT().temperature(_da(T, "%"))


def test_unitless_data_are_in_units():
    np.testing.assert_allclose(_x(SkewT().temperature(T + 273.15, p=P, units="K")), T)
    # xarray without a units attribute, through the pipeline
    np.testing.assert_allclose(_x(SkewT().temperature(_da(T + 273.15), units="K")), T)
    np.testing.assert_allclose(_x(SkewT().temperature(_da(T))), T)


def test_other_temperature_units_converted_with_pint():
    t_f = T * 9 / 5 + 32
    np.testing.assert_allclose(_x(SkewT().temperature(_da(t_f, "degF"))), T)
    np.testing.assert_allclose(_x(SkewT().temperature(t_f, p=P, units="degF")), T)


def test_pandas_attrs_win_over_units():
    df = pd.DataFrame({"t": T + 273.15, "pressure": P})
    df.attrs["units"] = {"t": "K", "pressure": "hPa"}
    np.testing.assert_allclose(_x(SkewT().temperature(df, column="t", p="pressure", units="celsius")), T)
    # A Series with units attrs, e.g. as a bound of an envelope
    series = pd.Series(T + 273.15, name="t")
    series.attrs["units"] = "K"
    band = SkewT().envelope(series, series + 1, p=P, units="celsius")
    assert band is not None


def test_implausible_warning_points_to_metadata():
    # Kelvin values labelled °C: units= no longer helps, the attribute must be fixed
    with pytest.warns(UserWarning, match="Check the units attribute"):
        SkewT().temperature(_da(T + 273.15, "celsius"), p=P)
    with pytest.warns(UserWarning, match="Pass units='K'"):
        SkewT().temperature(T + 273.15, p=P)


# ---------------------------------------------------------------------------
# Pressure: p_units follow the same rule
# ---------------------------------------------------------------------------


def test_unitless_pressure_coordinate_in_p_units():
    # A pressure coordinate without a units attribute used to be taken as hPa
    da = _da(T, "celsius", p=P * 100.0, p_units=None)
    expected = _y(SkewT().temperature(_da(T, "celsius")))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        np.testing.assert_allclose(_y(SkewT().temperature(da, p_units="Pa")), expected)
    # also for a coordinate named as GRIB does for Pa
    da = _da(T, "celsius", p=P * 100.0, p_units=None, name="isobaricInPa")
    np.testing.assert_allclose(_y(SkewT().temperature(da)), expected)


def test_pressure_target_must_be_pressure_units():
    with pytest.raises(ValueError, match="p_units='K' are not pressure units"):
        SkewT().temperature(_da(T, "celsius"), p_units="K")


def test_pressure_metadata_win_over_p_units():
    expected = _y(SkewT().temperature(_da(T, "celsius")))
    da = _da(T, "celsius", p=P * 100.0, p_units="Pa")
    np.testing.assert_allclose(_y(SkewT().temperature(da, p_units="hPa")), expected)
    np.testing.assert_allclose(_y(SkewT().temperature(da, p=da.pressure, p_units="hPa")), expected)


def test_other_pressure_units_converted_with_pint():
    expected = _y(SkewT().temperature(_da(T, "celsius")))
    np.testing.assert_allclose(_y(SkewT().temperature(T, p=P, p_units="millibars")), expected)


# ---------------------------------------------------------------------------
# Specific humidity: converted from its metadata
# ---------------------------------------------------------------------------


def test_specific_humidity_metadata():
    q = np.array([0.012, 0.008, 0.004, 0.0008])
    expected = _x(SkewT().dewpoint(specific_humidity=q, p=P))
    np.testing.assert_allclose(_x(SkewT().dewpoint(specific_humidity=_da(q * 1000.0, "g kg-1"))), expected)
    np.testing.assert_allclose(_x(SkewT().dewpoint(specific_humidity=_da(q, "kg kg**-1"))), expected)
    with pytest.raises(ValueError, match="Unsupported specific humidity units 'K'"):
        SkewT().dewpoint(specific_humidity=_da(q, "K"))


# ---------------------------------------------------------------------------
# Side panels: units converts, as the x axis is free
# ---------------------------------------------------------------------------


def test_side_panel_line_units():
    panel = SkewT().side_panel()
    np.testing.assert_allclose(_x(panel.line(_da(T + 273.15, "K"), units="celsius")), T)
    # Without a target the data are plotted in their own units
    np.testing.assert_allclose(_x(panel.line(_da(T + 273.15, "K"))), T + 273.15)
    # Without metadata the data are taken to be in units
    np.testing.assert_allclose(_x(panel.line(T, p=P, units="K")), T)
    with pytest.raises(ValueError, match="Cannot convert the data from 'K'.*units='hPa'"):
        panel.line(_da(T + 273.15, "K"), units="hPa")


def test_side_panel_envelope_units():
    panel = SkewT().side_panel()
    band = panel.envelope(_da(T + 273.15, "K"), _da(T + 275.15, "K"), units="celsius")
    x = band.get_paths()[0].vertices[:, 0]
    assert np.nanmin(x) == pytest.approx(T.min())
    assert np.nanmax(x) == pytest.approx(T.max() + 2.0)
    # A profile without metadata is in units if given, else in the units of the other
    band = panel.envelope(_da(T + 273.15, "K"), T + 2.0, p=P, units="celsius")
    assert np.nanmax(band.get_paths()[0].vertices[:, 0]) == pytest.approx(T.max() + 2.0)
    band = panel.envelope(_da(T + 273.15, "K"), T + 275.15, p=P)
    assert np.nanmax(band.get_paths()[0].vertices[:, 0]) == pytest.approx(T.max() + 275.15)


# ---------------------------------------------------------------------------
# Wind: other speed units converted with pint
# ---------------------------------------------------------------------------


def test_hodograph_kmh_metadata():
    u = np.array([36.0, 72.0, 108.0, 144.0])
    (line,) = Hodograph(units="m/s").wind(_da(u, "km/h"), _da(u * 0, "km/h"), p=P)
    np.testing.assert_allclose(line.get_xdata(), u / 3.6)
    (line,) = Hodograph(units="m/s").wind(u, u * 0, p=P, units="km/h")
    np.testing.assert_allclose(line.get_xdata(), u / 3.6)
