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

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

import earthkit.plots as ekp  # noqa: E402
from earthkit.plots.thermodynamic import Hodograph  # noqa: E402
from earthkit.plots.thermodynamic.hodograph import LAYER_COLORS, nice_ring_interval, split_layers  # noqa: E402

pd = pytest.importorskip("pandas")

P = np.array([1000.0, 850.0, 700.0, 500.0, 300.0, 200.0])
U = np.array([-2.0, 3.0, 5.0, 10.0, 20.0, 25.0])
V = np.array([1.0, 4.0, 6.0, 8.0, 15.0, 10.0])


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


def _xy(lines):
    return np.concatenate([line.get_xdata() for line in lines]), np.concatenate([line.get_ydata() for line in lines])


def test_wind_components_are_plotted():
    hodo = Hodograph()
    (line,) = hodo.wind(U, V, p=P)
    np.testing.assert_allclose(line.get_xdata(), U)
    np.testing.assert_allclose(line.get_ydata(), V)


def test_profile_ordered_from_the_bottom_up():
    (line,) = Hodograph().wind(U[::-1], V[::-1], p=P[::-1])
    np.testing.assert_allclose(line.get_xdata(), U)


def test_westerly_wind_points_east():
    # A wind from the west blows towards the east: it is plotted at +u
    (line,) = Hodograph().wind(speed=[10.0, 10.0], direction=[270.0, 180.0], p=[1000.0, 500.0])
    np.testing.assert_allclose(line.get_xdata(), [10.0, 0.0], atol=1e-9)
    np.testing.assert_allclose(line.get_ydata(), [0.0, 10.0], atol=1e-9)


def test_knots():
    hodo = Hodograph(units="knots")
    (line,) = hodo.wind([10.0], [0.0], p=[1000.0])
    np.testing.assert_allclose(line.get_xdata(), 10.0 * 3600.0 / 1852.0)
    (line,) = hodo.wind([10.0], [0.0], p=[1000.0], units="knots")
    np.testing.assert_allclose(line.get_xdata(), 10.0)


def test_invalid_units():
    with pytest.raises(ValueError, match="units"):
        Hodograph(units="km/h")


@pytest.mark.parametrize("speed, interval", [(4, 1), (12, 2), (20, 2.5), (35, 5), (70, 10), (150, 20)])
def test_nice_ring_interval(speed, interval):
    assert nice_ring_interval(speed) == interval


def test_rings_fit_the_data():
    # As in the Metview gallery hodograph: a maximum of 34 m/s gives rings
    # every 5 m/s up to 35, highlighted every 10
    hodo = Hodograph()
    hodo.wind([0.0, 34.0], [0.0, 0.0], p=[1000.0, 500.0])
    assert hodo.max_speed == 35
    assert hodo.ring_interval == 5
    np.testing.assert_allclose(hodo.rings, [5, 10, 15, 20, 25, 30, 35])
    np.testing.assert_allclose(hodo.highlighted_rings, [10, 20, 30])
    assert hodo.ax.get_xlim() == (-35, 35) and hodo.ax.get_ylim() == (-35, 35)


def test_rings_grow_with_more_data():
    hodo = Hodograph()
    hodo.wind([0.0, 8.0], [0.0, 0.0], p=[1000.0, 500.0])
    small = hodo.max_speed
    hodo.wind([0.0, 0.0], [0.0, 40.0], p=[1000.0, 500.0])
    assert hodo.max_speed > small >= 8
    assert hodo.ax.get_xlim()[1] == hodo.max_speed


def test_fixed_rings():
    hodo = Hodograph(max_speed=60, ring_interval=10, highlight=[20, 40])
    hodo.wind(U, V, p=P)
    assert hodo.max_speed == 60
    np.testing.assert_allclose(hodo.rings, [10, 20, 30, 40, 50, 60])
    widths = sorted({line.get_linewidth() for line in hodo._grid_artists if hasattr(line, "get_linewidth")})
    assert len(widths) == 2
    hodo.set_max_speed(30, ring_interval=5)
    assert hodo.ax.get_xlim() == (-30, 30)


def test_equal_aspect():
    hodo = Hodograph()
    hodo.wind(U, V, p=P)
    assert hodo.ax.get_aspect() == 1.0


def test_ring_labels():
    hodo = Hodograph(max_speed=35, ring_interval=5)
    texts = [t.get_text() for t in hodo.ax.texts]
    assert texts.count("10") == 2 and texts.count("20") == 2
    assert "30 m/s" in texts and "30" in texts
    hodo.grid(labels=False)
    assert len(hodo.ax.texts) == 0


def test_grid_off_and_unknown_settings():
    hodo = Hodograph(grid=False)
    hodo.wind(U, V, p=P)
    assert hodo._grid_artists == []
    with pytest.raises(ValueError, match="Unknown grid settings"):
        hodo.grid(colour="red")


def test_split_layers_join_at_boundaries():
    layers = split_layers(U, V, P, [1050, 700, 400, 100])
    (u0, v0, p0, i0), (u1, v1, p1, i1), (u2, v2, p2, i2) = layers
    # 700 hPa is a level of the profile, so it ends one layer and starts the next
    np.testing.assert_allclose(p0, [1000, 850, 700])
    assert p1[0] == 700
    # 400 hPa is interpolated in log-pressure between 500 and 300 hPa
    w = np.log(500 / 400) / np.log(500 / 300)
    expected = (1 - w) * np.array([10.0, 8.0]) + w * np.array([20.0, 15.0])
    np.testing.assert_allclose([u1[-1], v1[-1]], expected)
    np.testing.assert_allclose([u2[0], v2[0]], expected)
    assert p1[-1] == p2[0] == 400 and i1[-1] == i2[0] == -1
    # 1050 hPa is below the profile and is not extrapolated
    assert p0[0] == 1000


@pytest.mark.parametrize("bins", [[1000], [500, 700, 300]])
def test_split_layers_invalid_bins(bins):
    with pytest.raises(ValueError, match="bins"):
        split_layers(U, V, P, bins)


def test_layers_colours_and_labels():
    hodo = Hodograph()
    lines = hodo.wind(U, V, p=P, bins=[1050, 700, 400, 100])
    assert [line.get_color() for line in lines] == list(LAYER_COLORS[:3])
    assert [line.get_label() for line in lines] == ["1050–700", "700–400", "400–100"]
    legend = hodo.legend()
    assert [t.get_text() for t in legend.get_texts()] == ["1050–700", "700–400", "400–100"]


def test_layers_custom_colours_and_labels():
    lines = Hodograph().wind(U, V, p=P, bins=[1050, 500, 100], colors=["red", "blue"], labels=["low", "high"])
    assert [line.get_label() for line in lines] == ["low", "high"]
    with pytest.raises(ValueError, match="2 layers need 2 colors"):
        Hodograph().wind(U, V, p=P, bins=[1050, 500, 100], colors=["red"])


def test_empty_layers_skipped():
    lines = Hodograph().wind(U, V, p=P, bins=[1050, 700, 100, 50])
    assert len(lines) == 2


JET_P = [1000.0, 700.0, 500.0, 300.0, 200.0]
JET_U = [5.0, 8.0, 10.0, 12.0, 60.0]
JET_V = [0.0] * 5


def test_rings_fit_the_drawn_layers():
    # the jet at 200 hPa is above the top bin: it is not drawn, nor fitted
    hodo = Hodograph()
    hodo.wind(JET_U, JET_V, p=JET_P, bins=[1050, 700, 500, 300])
    assert 12 <= hodo.max_speed < 60
    assert max(hodo.rings) < 60


def test_rings_fit_the_whole_profile_without_bins():
    hodo = Hodograph()
    hodo.wind(JET_U, JET_V, p=JET_P)
    assert hodo.max_speed >= 60


def test_rings_include_interpolated_boundary_points():
    hodo = Hodograph()
    # the wind at 400 hPa is interpolated between 10 at 500 and 12 at 300
    hodo.wind(JET_U, JET_V, p=[1000.0, 700.0, 500.0, 300.0, 200.0], bins=[1050, 700, 400])
    assert 10 <= hodo.max_speed < 60


def test_single_level_layer_is_a_marker():
    hodo = Hodograph()
    # only the 1000 hPa level is in the first layer, and the profile ends there
    lines = hodo.wind(U, V, p=P, bins=[1050, 1000, 500])
    assert len(lines) == 2
    single, other = lines
    assert single.get_marker() == "o" and single.get_linestyle() == "None"
    assert single.get_color() == LAYER_COLORS[0]
    assert other.get_marker() in ("None", None, "")
    legend = hodo.legend()
    assert [t.get_text() for t in legend.get_texts()] == ["1050–1000", "1000–500"]
    assert single.get_label() in [t.get_text() for t in legend.get_texts()]


def test_zero_level_layer_has_no_artist_or_legend_entry():
    hodo = Hodograph()
    lines = hodo.wind(U, V, p=P, bins=[1050, 700, 100, 50])
    assert [line.get_label() for line in lines] == ["1050–700", "700–100"]
    assert [t.get_text() for t in hodo.legend().get_texts()] == ["1050–700", "700–100"]


@pytest.fixture
def station():
    """A sounding like the output of earthkit-data's BUFR to_pandas()."""
    return pd.DataFrame({
        "data_datetime": pd.to_datetime(["2008-12-08 12:00"] * 5),
        "latitude": [17.53] * 5,
        "longitude": [-88.3] * 5,
        "pressure": [100000.0, 92500.0, 85000.0, 70000.0, 50000.0],
        "windSpeed": [5.0, np.nan, 10.0, 4.0, 7.0],
        "windDirection": [180.0, np.nan, 270.0, 90.0, 360.0],
    })


def test_dataframe_columns(station):
    hodo = Hodograph()
    (line,) = hodo.wind(station, speed="windSpeed", direction="windDirection", p="pressure", p_units="Pa")
    # the missing level is dropped
    np.testing.assert_allclose(line.get_xdata(), [0.0, 10.0, -4.0, 0.0], atol=1e-9)
    np.testing.assert_allclose(line.get_ydata(), [5.0, 0.0, 0.0, -7.0], atol=1e-9)


def test_dataframe_layers_in_hpa(station):
    lines = Hodograph().wind(
        station, speed="windSpeed", direction="windDirection", p="pressure", p_units="Pa", bins=[1050, 800, 400]
    )
    assert len(lines) == 2
    # the 800 hPa boundary joins the layers
    assert (lines[0].get_xdata()[-1], lines[0].get_ydata()[-1]) == (lines[1].get_xdata()[0], lines[1].get_ydata()[0])


def test_dataframe_metadata_in_title(station):
    hodo = Hodograph()
    hodo.wind(station, speed="windSpeed", direction="windDirection", p="pressure", p_units="Pa", bins=[1050, 800, 400])
    title = hodo.title("({latitude:%Lt}, {longitude:%Ln})  {time:%Y-%m-%d %H} UTC")
    assert title.get_text() == "(17.53°N, 88.30°W)  2008-12-08 12 UTC"


def test_dataframe_components_must_be_column_names(station):
    with pytest.raises(TypeError, match="column names"):
        Hodograph().wind(station, station["windSpeed"], p="pressure")


@pytest.fixture
def profile():
    return pd.DataFrame({"pressure": P, "uu": U, "vv": V})


def test_data_keyword_with_components(profile):
    (line,) = Hodograph().wind(data=profile, u="uu", v="vv", p="pressure")
    np.testing.assert_allclose(line.get_xdata(), U)
    np.testing.assert_allclose(line.get_ydata(), V)


def test_data_keyword_with_components_in_knots(profile):
    (line,) = Hodograph(units="knots").wind(data=profile, u="uu", v="vv", p="pressure")
    np.testing.assert_allclose(line.get_xdata(), U / 0.514444, rtol=1e-4)
    np.testing.assert_allclose(line.get_ydata(), V / 0.514444, rtol=1e-4)


def test_data_keyword_with_speed_direction(station):
    (line,) = Hodograph().wind(data=station, speed="windSpeed", direction="windDirection", p="pressure", p_units="Pa")
    np.testing.assert_allclose(line.get_xdata(), [0.0, 10.0, -4.0, 0.0], atol=1e-9)
    np.testing.assert_allclose(line.get_ydata(), [5.0, 0.0, 0.0, -7.0], atol=1e-9)


def test_data_keyword_with_bins(profile):
    lines = Hodograph().wind(data=profile, u="uu", v="vv", p="pressure", bins=[1050, 600, 150])
    assert len(lines) == 2
    assert (lines[0].get_xdata()[-1], lines[0].get_ydata()[-1]) == (lines[1].get_xdata()[0], lines[1].get_ydata()[0])


def test_positional_dataframe_with_components_is_an_error(profile):
    with pytest.raises(TypeError, match=r"data=df, u="):
        Hodograph().wind(profile, "uu", "vv", "pressure")
    with pytest.raises(TypeError, match=r"data=df, u="):
        Hodograph().wind(profile, v="vv", p="pressure")


def test_data_and_positional_dataframe_is_an_error(profile):
    with pytest.raises(TypeError, match="once"):
        Hodograph().wind(profile, data=profile, speed="uu", direction="vv", p="pressure")


def test_data_must_be_a_dataframe():
    with pytest.raises(TypeError, match="DataFrame"):
        Hodograph().wind(data=U, u="uu", v="vv", p="pressure")


def test_figure_add_hodograph():
    fig = ekp.Figure(rows=1, columns=2)
    skewt = fig.add_skewt()
    hodo = fig.add_hodograph(max_speed=30)
    assert isinstance(hodo, Hodograph) and fig.subplots == [skewt, hodo]
    hodo.wind(U, V, p=P)
    assert hodo.max_speed == 30


def test_no_frame():
    hodo = Hodograph()
    hodo.wind(U, V, p=P)
    assert not hodo.ax.get_frame_on()


def test_background_not_clipped():
    # The outermost ring is on the edge of the axes, and is drawn at its full width
    hodo = Hodograph(max_speed=35, ring_interval=5)
    hodo.ax  # draws the background
    lines = [a for a in hodo._grid_artists if isinstance(a, matplotlib.lines.Line2D)]
    assert len(lines) == 9 and not any(line.get_clip_on() for line in lines)


def _da(values, units, name):
    xr = pytest.importorskip("xarray")
    return xr.DataArray(values, dims="level", coords={"level": P}, name=name, attrs={"units": units})


KT = 3600.0 / 1852.0


def test_hodograph_knots_metadata_in_ms_hodograph():
    (line,) = Hodograph().wind(_da(U, "kt", "u"), _da(V, "kt", "v"), p=P)
    np.testing.assert_allclose(line.get_xdata(), U / KT)
    np.testing.assert_allclose(line.get_ydata(), V / KT)


def test_hodograph_knots_metadata_in_knots_hodograph():
    hodo = Hodograph(units="knots")
    (line,) = hodo.wind(_da(U, "kt", "u"), _da(V, "kt", "v"), p=P)
    np.testing.assert_allclose(line.get_xdata(), U)
    # ms data are converted
    (line,) = Hodograph(units="knots").wind(_da(U, "m s-1", "u"), _da(V, "m s-1", "v"), p=P)
    np.testing.assert_allclose(line.get_xdata(), U * KT)


def test_hodograph_units_with_metadata_are_a_target():
    # The metadata give the units of the data; the hodograph draws in its own units
    (line,) = Hodograph().wind(_da(U, "kt", "u"), _da(V, "kt", "v"), p=P, units="m/s")
    np.testing.assert_allclose(line.get_xdata(), U / KT)


def test_hodograph_pandas_attrs_units():
    df = pd.DataFrame({"u": U, "v": V, "pressure": P})
    df.attrs["units"] = {"u": "kt", "v": "kt"}
    (line,) = Hodograph().wind(data=df, u="u", v="v", p="pressure")
    np.testing.assert_allclose(line.get_xdata(), U / KT)


def test_hodograph_mismatched_units_converts_each_component():
    (line,) = Hodograph().wind(_da(U, "kt", "u"), _da(V, "m/s", "v"), p=P)
    np.testing.assert_allclose(line.get_xdata(), U / KT)
    np.testing.assert_allclose(line.get_ydata(), V)


def test_empty_hodograph_in_figure_draws_rings(tmp_path):
    figure = ekp.Figure(rows=1, columns=2)
    hodo = figure.add_hodograph(0, 0)
    assert hodo._ax is None
    figure.save(tmp_path / "empty_hodograph.png")
    assert hodo._ax is not None
    assert len(hodo._grid_artists) > 0
