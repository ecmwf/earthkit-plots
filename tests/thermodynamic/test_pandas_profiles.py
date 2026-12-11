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

import warnings

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

pd = pytest.importorskip("pandas")

from earthkit.plots.thermodynamic import SkewT, Tephigram  # noqa: E402
from earthkit.plots.thermodynamic.profiles import extract, pandas_profile  # noqa: E402

K = 273.15


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


@pytest.fixture
def sounding():
    """A BUFR-like sounding: Pa and K, top-down, with wind-only levels (NaN temperatures)."""
    return pd.DataFrame({
        "data_datetime": pd.to_datetime(["2008-12-08 12:00"] * 5),
        "latitude": [4.27] * 5,
        "longitude": [117.88] * 5,
        "pressure": [30000.0, 50000.0, 70000.0, 85000.0, 100000.0],
        "airTemperature": [240.0, 260.0, np.nan, 285.0, 300.0],
        "dewpointTemperature": [220.0, 250.0, 270.0, np.nan, 295.0],
    })


def test_pandas_profile(sounding):
    frame, column, p_name = pandas_profile(sounding, column="airTemperature", p="pressure", units="K", p_units="Pa")
    assert (column, p_name) == ("airTemperature", "pressure")
    # missing levels dropped, ordered from the bottom up, °C and hPa
    np.testing.assert_allclose(frame.index, [1000, 850, 500, 300])
    np.testing.assert_allclose(frame[column], np.array([300.0, 285.0, 260.0, 240.0]) - K)
    assert frame.attrs["units"] == {"airTemperature": "celsius", "pressure": "hPa"}
    # the other columns are kept as metadata
    assert (frame["latitude"] == 4.27).all()
    # the input is not modified
    assert sounding["pressure"].iloc[0] == 30000.0


def test_pandas_profile_pressure_series_named_like_the_data_column():
    frame = pd.DataFrame({"x": [1.0, 2.0, 3.0]})
    with pytest.raises(ValueError, match="same name as the data column 'x'"):
        pandas_profile(frame, p=pd.Series([1000.0, 900.0, 800.0], name="x"))


def test_pandas_profile_pressure_series_is_the_frames_own_column():
    frame = pd.DataFrame({"t": [10.0, 5.0, 0.0], "pressure": [1000.0, 900.0, 800.0]})
    out, column, p_name = pandas_profile(frame, p=frame["pressure"], units="celsius", p_units="hPa")
    assert (column, p_name) == ("t", "pressure")
    np.testing.assert_allclose(out.index, [1000, 900, 800])


def test_pandas_profile_units_from_attrs(sounding):
    sounding.attrs["units"] = {"airTemperature": "K", "pressure": "Pa"}
    frame, _, _ = pandas_profile(sounding, column="airTemperature", p="pressure")
    np.testing.assert_allclose(frame.index, [1000, 850, 500, 300])
    np.testing.assert_allclose(frame["airTemperature"].iloc[0], 300.0 - K)


def test_pandas_profile_pressure_index(sounding):
    indexed = sounding.set_index("pressure")
    frame, _, p_name = pandas_profile(indexed, column="airTemperature", units="K", p_units="Pa")
    assert p_name == "pressure"
    np.testing.assert_allclose(frame.index, [1000, 850, 500, 300])


def test_pandas_profile_series_with_pressure_values():
    t = pd.Series([20.0, 10.0, -5.0], name="t")
    frame, column, p_name = pandas_profile(t, p=[1000.0, 850.0, 700.0])
    assert column == "t"
    np.testing.assert_allclose(frame.index, [1000, 850, 700])
    np.testing.assert_allclose(frame["t"], [20, 10, -5])


def test_pandas_profile_needs_column(sounding):
    with pytest.raises(ValueError, match="column="):
        pandas_profile(sounding, p="pressure")


def test_pandas_profile_needs_pressure():
    with pytest.raises(ValueError, match="p="):
        pandas_profile(pd.DataFrame({"t": [1.0, 2.0]}), column="t")


def test_extract_dataframe(sounding):
    values, p = extract(sounding, p="pressure", column="dewpointTemperature", units="K", p_units="Pa")
    np.testing.assert_allclose(p, [1000, 700, 500, 300])
    np.testing.assert_allclose(values, np.array([295.0, 270.0, 250.0, 220.0]) - K)


def test_temperature_from_dataframe(sounding):
    d = Tephigram()
    d.temperature(sounding, column="airTemperature", p="pressure", units="K", p_units="Pa")
    (line,) = (ln for ln in d.ax.lines if ln.get_label() == "Temperature")
    np.testing.assert_allclose(line.get_xdata(), np.array([300.0, 285.0, 260.0, 240.0]) - K)
    np.testing.assert_allclose(line.get_ydata(), [1000, 850, 500, 300])


def test_title_from_dataframe_metadata(sounding):
    d = SkewT()
    d.temperature(sounding, column="airTemperature", p="pressure", units="K", p_units="Pa")
    d.dewpoint(sounding, column="dewpointTemperature", p="pressure", units="K", p_units="Pa")
    title = d.title("{latitude:%Lt}, {longitude:%Ln} {time:%Y-%m-%d %H} UTC")
    assert title.get_text() == "4.27°N, 117.88°E 2008-12-08 12 UTC"


def test_envelope_from_dataframes(sounding):
    d = SkewT()
    band = d.envelope(sounding, sounding, p="pressure", column="airTemperature", units="K", p_units="Pa")
    assert len(band.get_paths()) > 0


def test_series_still_supported(sounding):
    t = sounding.dropna(subset=["airTemperature"])
    d = Tephigram()
    d.temperature(t["airTemperature"], p=t["pressure"], units="K", p_units="Pa")
    (line,) = (ln for ln in d.ax.lines if ln.get_label() == "Temperature")
    np.testing.assert_allclose(line.get_ydata(), [1000, 850, 500, 300])


# ---------------------------------------------------------------------------
# Plausibility warnings for units left at their defaults
# ---------------------------------------------------------------------------

P_PA = np.array([100000.0, 85000.0, 50000.0])
T_K = np.array([288.0, 280.0, 250.0])


def test_pressure_in_pa_given_as_hpa_warns():
    with pytest.warns(UserWarning, match="p_units='Pa'"):
        _, p = extract(np.array([10.0, 0.0, -20.0]), p=P_PA)
    assert p[0] == 100000.0  # plotted as given, not converted


def test_temperature_in_kelvin_given_as_celsius_warns():
    with pytest.warns(UserWarning, match="units='K'"):
        values, _ = extract(T_K, p=[1000.0, 850.0, 500.0])
    assert values[0] == 288.0 or values[-1] == 288.0


def test_pandas_implausible_units_warn():
    import pandas as pd

    df = pd.DataFrame({"pressure": P_PA, "t": T_K})
    with pytest.warns(UserWarning) as record:
        pandas_profile(df, column="t", p="pressure")
    messages = " ".join(str(w.message) for w in record)
    assert "p_units='Pa'" in messages and "units='K'" in messages


def test_pandas_correct_units_do_not_warn():
    import pandas as pd

    df = pd.DataFrame({"pressure": P_PA, "t": T_K})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        pandas_profile(df, column="t", p="pressure", units="K", p_units="Pa")
        extract(T_K, p=P_PA, units="K", p_units="Pa")
        extract(np.array([np.nan, np.nan]), p=[np.nan, np.nan])
        extract(np.array([50.0, 20.0]), p=[900.0, 500.0], kind="relative_humidity")


def test_xarray_unitless_pressure_warns_for_pa():
    import xarray as xr

    da = xr.DataArray([15.0, 0.0, -20.0], dims="pressure", coords={"pressure": P_PA})
    with pytest.warns(UserWarning, match="Pa"):
        extract(da)


def test_xarray_unitless_plev_is_pa():
    import xarray as xr

    da = xr.DataArray([15.0, 0.0, -20.0], dims="plev", coords={"plev": P_PA})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _, p = extract(da)
    assert list(p) == [1000.0, 850.0, 500.0]


@pytest.mark.parametrize("name", ["pressure", "level", "lev"])
def test_xarray_other_unitless_coordinates_are_hpa(name):
    import xarray as xr

    da = xr.DataArray([15.0, 0.0, -20.0], dims=name, coords={name: [1000.0, 850.0, 500.0]})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _, p = extract(da)
    assert list(p) == [1000.0, 850.0, 500.0]


def _wind_frame(units):
    df = pd.DataFrame({"u": [5.0, 10.0, 20.0], "v": [1.0, 2.0, 3.0], "pressure": [1000.0, 850.0, 500.0]})
    if units is not None:
        df.attrs["units"] = units
    return df


def test_pandas_wind_units_from_attrs_dict():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    out = pandas_wind(_wind_frame({"u": "kt", "v": "kt"}), u="u", v="v", p="pressure", knots=True)
    np.testing.assert_allclose(out["u"], [5.0, 10.0, 20.0])
    out = pandas_wind(_wind_frame({"u": "m s-1", "v": "m s-1"}), u="u", v="v", p="pressure", knots=True)
    np.testing.assert_allclose(out["u"], np.array([5.0, 10.0, 20.0]) * 3600 / 1852)
    # the metadata win: units= is a conversion target
    out = pandas_wind(_wind_frame({"u": "kt", "v": "kt"}), u="u", v="v", p="pressure", knots=True, units="m/s")
    np.testing.assert_allclose(out["u"], [5.0, 10.0, 20.0])


def test_pandas_wind_string_units_ignored_for_multi_column():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    out = pandas_wind(_wind_frame("kt"), u="u", v="v", p="pressure", knots=True)
    np.testing.assert_allclose(out["u"], np.array([5.0, 10.0, 20.0]) * 3600 / 1852)


def test_pandas_wind_mismatched_units_converts_each_component():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    out = pandas_wind(_wind_frame({"u": "kt", "v": "m/s"}), u="u", v="v", p="pressure", knots=True)
    np.testing.assert_allclose(out["u"], [5.0, 10.0, 20.0])
    np.testing.assert_allclose(out["v"], np.array([1.0, 2.0, 3.0]) * 3600 / 1852)


def test_pandas_wind_unknown_units_raises():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    with pytest.raises(ValueError, match="Unsupported wind units 'furlongs'"):
        pandas_wind(_wind_frame({"u": "furlongs", "v": "furlongs"}), u="u", v="v", p="pressure")
    # Other speed units are converted with pint
    out = pandas_wind(_wind_frame({"u": "mph", "v": "mph"}), u="u", v="v", p="pressure")
    np.testing.assert_allclose(out["u"], np.array([5.0, 10.0, 20.0]) * 0.44704)


# ---------------------------------------------------------------------------
# Relative humidity: percent or fraction, from every input type
# ---------------------------------------------------------------------------

P_RH = np.array([1000.0, 850.0, 500.0])
T_RH = np.array([15.0, 8.0, -20.0])
RH_PCT = np.array([80.0, 60.0, 40.0])


def _rh_dewpoint(rh, **kwargs):
    d = Tephigram()
    t = kwargs.pop("temperature", T_RH)
    p = kwargs.pop("p", P_RH)
    d.dewpoint(relative_humidity=rh, temperature=t, p=p, **kwargs)
    (line,) = (ln for ln in d.ax.lines if ln.get_label() == "Dewpoint")
    return d, line


def _rh_reference():
    from earthkit.plots.thermodynamic.profiles import dewpoint_from_relative_humidity

    return dewpoint_from_relative_humidity(T_RH, RH_PCT)


def _xr_rh(values, units):
    import xarray as xr

    return xr.DataArray(
        values, dims="level", coords={"level": ("level", P_RH, {"units": "hPa"})}, attrs={"units": units}
    )


def test_relative_humidity_helper():
    from earthkit.plots.thermodynamic.profiles import relative_humidity_to_percent as f

    np.testing.assert_allclose(f([50.0, 60.0]), [50.0, 60.0])
    for u in ("%", "Percent", " pct "):
        np.testing.assert_allclose(f([50.0], u), [50.0])
    for u in ("1", "", "Fraction", "dimensionless", "0-1"):
        np.testing.assert_allclose(f([0.5], u), [50.0])
    with pytest.raises(ValueError, match="g/kg"):
        f([0.5], "g/kg")


def test_relative_humidity_same_dewpoint_for_all_inputs():
    ref = _rh_reference()
    frac = RH_PCT / 100.0
    inputs = [
        extract(RH_PCT, p=P_RH, kind="relative_humidity")[0],
        extract(frac, p=P_RH, kind="relative_humidity", units="1")[0],
        extract(_xr_rh(RH_PCT, "%"), kind="relative_humidity")[0],
        extract(_xr_rh(frac, "1"), kind="relative_humidity")[0],
        extract(_xr_rh(RH_PCT, "Percent"), kind="relative_humidity")[0],
    ]
    series = pd.Series(RH_PCT, name="r")
    series.attrs["units"] = "%"
    inputs.append(extract(series, p=P_RH, kind="relative_humidity")[0])
    series_f = pd.Series(frac, name="r")
    series_f.attrs["units"] = "1"
    inputs.append(extract(series_f, p=P_RH, kind="relative_humidity")[0])
    for units, vals in (("%", RH_PCT), ("1", frac)):
        df = pd.DataFrame({"pressure": P_RH, "r": vals})
        df.attrs["units"] = {"r": units, "pressure": "hPa"}
        inputs.append(extract(df, column="r", p="pressure", kind="relative_humidity")[0])
        df.attrs["units"] = {"r": units}
        frame, column, _ = pandas_profile(df, column="r", p="pressure", kind="relative_humidity")
        assert frame.attrs["units"]["r"] == "%"
        inputs.append(frame[column].to_numpy())
    from earthkit.plots.thermodynamic.profiles import dewpoint_from_relative_humidity

    for r in inputs:
        np.testing.assert_allclose(r, RH_PCT)
        np.testing.assert_allclose(dewpoint_from_relative_humidity(T_RH, r), ref)


def test_dewpoint_relative_humidity_units_argument():
    d1, l1 = _rh_dewpoint(RH_PCT)
    d2, l2 = _rh_dewpoint(RH_PCT / 100.0, relative_humidity_units="1")
    np.testing.assert_allclose(l1.get_xdata(), l2.get_xdata())
    np.testing.assert_allclose(l1.get_ydata(), l2.get_ydata())
    d3, l3 = _rh_dewpoint(_xr_rh(RH_PCT / 100.0, "1"), temperature=T_RH)
    np.testing.assert_allclose(l1.get_xdata(), l3.get_xdata())


def test_relative_humidity_unknown_units_raise():
    with pytest.raises(ValueError, match="g/kg"):
        extract(RH_PCT, p=P_RH, kind="relative_humidity", units="g/kg")
    with pytest.raises(ValueError, match="g/kg"):
        extract(_xr_rh(RH_PCT, "g/kg"), kind="relative_humidity")
    df = pd.DataFrame({"pressure": P_RH, "r": RH_PCT})
    df.attrs["units"] = {"r": "g/kg"}
    with pytest.raises(ValueError, match="g/kg"):
        extract(df, column="r", p="pressure", kind="relative_humidity")


def test_relative_humidity_all_below_one_percent_warns():
    with pytest.warns(UserWarning, match="fractions"):
        extract(RH_PCT / 100.0, p=P_RH, kind="relative_humidity")
    with pytest.warns(UserWarning, match="fractions"):
        extract(_xr_rh(RH_PCT / 100.0, "%"), kind="relative_humidity")


def test_relative_humidity_normal_data_does_not_warn():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        extract(RH_PCT, p=P_RH, kind="relative_humidity")
        extract(RH_PCT / 100.0, p=P_RH, kind="relative_humidity", units="1")
        extract(np.zeros(3), p=P_RH, kind="relative_humidity")


# ---- pandas_wind: the ways of giving the pressure and the error paths ----


def _pw_frame():
    return pd.DataFrame({
        "pres": [500.0, 850.0, 700.0],
        "uu": [10.0, 2.0, 5.0],
        "vv": [0.0, 1.0, -3.0],
        "lat": [1.0] * 3,
    })


def test_pandas_wind_pressure_column():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    out = pandas_wind(_pw_frame(), u="uu", v="vv", p="pres")
    assert out.index.name == "pres"
    np.testing.assert_allclose(out.index, [500, 850, 700])
    np.testing.assert_allclose(out["u"], [10, 2, 5])
    np.testing.assert_allclose(out["v"], [0, 1, -3])
    assert "lat" in out.columns
    assert out.attrs["units"]["u"] == "m/s"
    assert out.attrs["units"]["pres"] == "hPa"


@pytest.mark.parametrize("p", [None, "pres"])
def test_pandas_wind_pressure_from_named_index(p):
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    df = _pw_frame().set_index("pres")
    out = pandas_wind(df, u="uu", v="vv", p=p)
    assert out.index.name == "pres"
    np.testing.assert_allclose(out.index, [500, 850, 700])
    np.testing.assert_allclose(out["u"], [10, 2, 5])


@pytest.mark.parametrize("kind", ["array", "series"])
def test_pandas_wind_pressure_values(kind):
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    df = _pw_frame().drop(columns="pres")
    values = [50000.0, 85000.0, 70000.0]
    p = np.array(values) if kind == "array" else pd.Series(values, name="plev")
    out = pandas_wind(df, u="uu", v="vv", p=p, p_units="Pa")
    assert out.index.name == ("pressure" if kind == "array" else "plev")
    np.testing.assert_allclose(out.index, [500, 850, 700])


def test_pandas_wind_knots_and_dropna():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    df = _pw_frame()
    df.loc[1, "uu"] = np.nan
    out = pandas_wind(df, u="uu", v="vv", p="pres", knots=True)
    np.testing.assert_allclose(out.index, [500, 700])
    np.testing.assert_allclose(out["u"], np.array([10, 5]) / 0.514444, rtol=1e-4)
    assert out.attrs["units"]["u"] == "knots"


def test_pandas_wind_speed_direction():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    df = pd.DataFrame({"p": [500.0, 700.0], "ff": [10.0, 5.0], "dd": [270.0, 180.0]})
    out = pandas_wind(df, speed="ff", direction="dd", p="p")
    # from the west blows towards +x; from the south towards +y
    np.testing.assert_allclose(out["u"], [10, 0], atol=1e-9)
    np.testing.assert_allclose(out["v"], [0, 5], atol=1e-9)


@pytest.mark.parametrize("kw", [{"u": "nope", "v": "vv"}, {"u": "uu", "v": "nope"}])
def test_pandas_wind_missing_component_column(kw):
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    with pytest.raises(ValueError, match="nope"):
        pandas_wind(_pw_frame(), p="pres", **kw)


def test_pandas_wind_missing_speed_column():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    with pytest.raises(ValueError, match="speed"):
        pandas_wind(_pw_frame(), speed="nope", direction="vv", p="pres")


def test_pandas_wind_missing_pressure_column():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    with pytest.raises(ValueError, match="Pressure column 'nope'"):
        pandas_wind(_pw_frame(), u="uu", v="vv", p="nope")


def test_pandas_wind_wrong_length_array():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    with pytest.raises(ValueError, match="2 values but the profile has 3"):
        pandas_wind(_pw_frame(), u=[1.0, 2.0], v="vv", p="pres")


def test_pandas_wind_no_pressure():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    df = _pw_frame().drop(columns="pres")
    with pytest.raises(ValueError, match="Give the pressure"):
        pandas_wind(df, u="uu", v="vv")


def test_pandas_wind_no_wind_given():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    with pytest.raises(ValueError, match="Provide u and v, or speed and direction"):
        pandas_wind(_pw_frame(), p="pres")
    with pytest.raises(ValueError, match="Provide u and v"):
        pandas_wind(_pw_frame(), p="pres", u="uu")


def test_pandas_wind_array_components_and_no_dropna():
    from earthkit.plots.thermodynamic.profiles import pandas_wind

    df = _pw_frame()
    out = pandas_wind(df, u=np.array([1.0, np.nan, 3.0]), v=pd.Series([4.0, 5.0, 6.0]), p="pres", dropna=False)
    np.testing.assert_allclose(out["u"], [1, np.nan, 3])
    np.testing.assert_allclose(out["v"], [4, 5, 6])
    assert len(out) == 3
