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
from earthkit.plots.thermodynamic import Emagram, SkewT, Tephigram, ThermoGrid  # noqa: E402
from earthkit.plots.thermodynamic.axes import ThermoAxes  # noqa: E402
from earthkit.plots.thermodynamic.grid import LineFamily  # noqa: E402
from earthkit.plots.thermodynamic.ticks import mixing_ratio_ticks, pressure_ticks, temperature_ticks  # noqa: E402
from earthkit.plots.thermodynamic.transforms import T_C2K, thermo_backend  # noqa: E402

DIAGRAMS = [Tephigram, SkewT, Emagram]

P = np.array([1000.0, 925.0, 850.0, 700.0, 500.0, 300.0, 200.0])
T = np.array([25.0, 20.0, 16.0, 7.0, -10.0, -38.0, -55.0])
Q = np.array([15.0, 12.0, 9.0, 4.0, 1.0, 0.1, 0.02]) / 1000.0


@pytest.fixture(autouse=True)
def _close_figures():
    yield
    plt.close("all")


def _profile_da(values, units, p_units="hPa"):
    xr = pytest.importorskip("xarray")
    p = P if p_units == "hPa" else P * 100.0
    return xr.DataArray(
        values,
        dims=["pressure_level"],
        coords={"pressure_level": ("pressure_level", p, {"units": p_units})},
        attrs={"units": units},
    )


def _line_tp(line):
    """The (T, p) data of a line drawn on a ThermoAxes."""
    return np.asarray(line.get_xdata(), dtype=float), np.asarray(line.get_ydata(), dtype=float)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_axes_and_extent(cls):
    d = cls(temperature_range=(-30, 40), pressure_range=(1000, 200))
    ax = d.ax
    assert isinstance(ax, ThermoAxes)
    x0, x1, y0, y1 = d.extent
    assert ax.get_xlim() == pytest.approx((x0, x1))
    assert ax.get_ylim() == pytest.approx((y0, y1))
    # The bottom-left corner is (minimum temperature, bottom pressure) except
    # on the tephigram, whose bottom isobar arches upwards.
    t, p = d.geometry.inverse(x0, d.geometry.isobar_y(1000.0, x0))
    assert float(t) == pytest.approx(-30.0, abs=0.05)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_defaults(cls):
    d = cls()
    assert d.temperature_range == cls.default_temperature_range
    assert d.pressure_range == cls.default_pressure_range


@pytest.mark.parametrize("cls", DIAGRAMS)
@pytest.mark.parametrize(
    "kwargs",
    [{"pressure_range": (100, 1000)}, {"temperature_range": (40, -30)}],
)
def test_invalid_ranges(cls, kwargs):
    with pytest.raises(ValueError):
        cls(**kwargs)


def test_reject_non_thermo_axes():
    _, ax = plt.subplots()
    with pytest.raises(TypeError):
        SkewT(ax=ax)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_plot_uses_temperature_pressure(cls):
    d = cls()
    (line,) = d.ax.plot(T, P)
    # The line keeps its (T, p) data and is mapped through the diagram transform
    t, p = _line_tp(line)
    np.testing.assert_array_equal(t, T)
    np.testing.assert_array_equal(p, P)
    x, y = d.geometry.forward(T, P)
    expected = d.ax.transData.transform(np.column_stack([x, y]))
    np.testing.assert_allclose(line.get_transform().transform(np.column_stack([T, P])), expected)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_ticks_on_edges(cls):
    d = cls()
    x0, x1, y0, y1 = d.extent
    xpos, xlabels = temperature_ticks(d.geometry, d.extent)
    t, _ = d.geometry.inverse(xpos, np.full_like(xpos, y0))
    np.testing.assert_allclose(t, [float(v) for v in xlabels], atol=1e-6)
    assert np.all((xpos >= x0 - 1e-9) & (xpos <= x1 + 1e-9))

    ypos, ylabels = pressure_ticks(d.geometry, d.extent)
    _, p = d.geometry.inverse(np.full_like(ypos, x0), ypos)
    np.testing.assert_allclose(p, [float(v) for v in ylabels], rtol=1e-4)
    assert "500" in ylabels


def _xticklabels(d):
    return list(d.ax.xaxis.get_major_formatter().seq)


def _isotherm_labels(d):
    return [a for a in d._grid_artists if a.get_gid() == "isotherms-label"]


def test_tephigram_mixing_ratio_ticks():
    d = Tephigram()
    d.ax
    values = d.thermo_grid.families["mixing_ratios"].values
    assert _xticklabels(d) == [f"{v:g}" for v in values]
    assert d.ax.get_xlabel() == ""
    # The ticks are where the mixing-ratio lines cross the bottom edge
    x0, x1, y0, _ = d.extent
    xpos = d.ax.get_xticks()
    assert np.all((xpos >= x0) & (xpos <= x1))
    t, p = d.geometry.inverse(xpos, np.full_like(xpos, y0))
    td = thermo_backend().dewpoint_from_mixing_ratio(np.asarray(values) / 1000.0, p * 100.0) - T_C2K
    np.testing.assert_allclose(t, td, atol=0.05)


def _mixing_ratio_labels(d):
    return [a for a in d._grid_artists if a.get_gid() == "mixing_ratios-label"]


_ONLY_MIXING_RATIOS = {"isobars": False, "isotherms": False, "dry_adiabats": False, "saturated_adiabats": False}


def _mixing_ratio_lines(d):
    d.ax
    return [a for a in d._grid_artists if hasattr(a, "get_xdata")]


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_mixing_ratio_lines_stop_at_600_hpa_by_default(cls):
    d = cls(grid=_ONLY_MIXING_RATIOS)
    lines = _mixing_ratio_lines(d)
    assert len(lines) == len(d.thermo_grid.families["mixing_ratios"].values)
    assert all(_line_tp(line)[1].min() == pytest.approx(600.0, rel=1e-3) for line in lines)


@pytest.mark.parametrize("cls", DIAGRAMS)
@pytest.mark.parametrize("override", [{"top_pressure": None}, {"top_pressure": 300}])
def test_mixing_ratio_lines_top_pressure_override(cls, override):
    d = cls(grid={**_ONLY_MIXING_RATIOS, "mixing_ratios": override})
    lines = _mixing_ratio_lines(d)
    if override["top_pressure"] is None:
        # up to the top of the diagram
        assert all(_line_tp(line)[1].min() <= d.pressure_range[1] * 1.01 for line in lines)
    else:
        assert all(_line_tp(line)[1].min() == pytest.approx(300.0, rel=1e-3) for line in lines)


def test_mixing_ratio_lines_in_a_diagram_above_600_hpa():
    d = SkewT(pressure_range=(500, 200), grid=_ONLY_MIXING_RATIOS)
    d.ax  # must not fail


def test_mixing_ratio_lines_low_top():
    d = SkewT(pressure_range=(1050, 700), grid=_ONLY_MIXING_RATIOS)
    lines = _mixing_ratio_lines(d)
    assert all(_line_tp(line)[1].min() == pytest.approx(700.0, rel=1e-3) for line in lines)


def test_mixing_ratio_labels():
    # On a tephigram the mixing ratios are labelled along the bottom edge only
    d = Tephigram()
    d.ax
    assert not _mixing_ratio_labels(d)
    for d in (Tephigram(x_axis="temperature"), SkewT()):
        d.ax
        assert _mixing_ratio_labels(d)


def _xticklabel_colors(d):
    import matplotlib.colors as mcolors

    return {mcolors.to_hex(tick.label1.get_color()) for tick in d.ax.xaxis.get_major_ticks()}


def test_mixing_ratio_tick_colours():
    d = Tephigram()
    d.ax
    default = d._xtick_labelcolor
    assert _xticklabel_colors(d) == {d.thermo_grid.families["mixing_ratios"].style["color"]}
    # The labels follow the colour of the lines
    d = Tephigram(grid={"mixing_ratios": {"color": "#0000ff"}})
    d.ax
    assert _xticklabel_colors(d) == {"#0000ff"}
    d.grid(mixing_ratios={"color": "#00ff00"})
    assert _xticklabel_colors(d) == {"#00ff00"}
    # and go back to the default colour with the temperature
    d.grid(mixing_ratios=False)
    import matplotlib.colors as mcolors

    assert _xticklabel_colors(d) == {mcolors.to_hex(default)}
    s = SkewT()
    s.ax
    assert _xticklabel_colors(s) == {mcolors.to_hex(default)}


def _family_labels(d, name):
    return [a for a in d._grid_artists if a.get_gid() == f"{name}-label"]


def test_labels_follow_line_colour():
    import matplotlib.colors as mcolors

    d = SkewT(grid={"mixing_ratios": {"color": "#0000ff"}, "dry_adiabats": {"color": "#00ff00"}})
    d.ax
    for name, color in (("mixing_ratios", "#0000ff"), ("dry_adiabats", "#00ff00")):
        labels = _family_labels(d, name)
        assert labels
        assert {mcolors.to_hex(a.get_color()) for a in labels} == {color}
    # An explicit label colour wins
    d = SkewT(grid={"mixing_ratios": {"color": "#0000ff", "label_style": {"color": "#ff0000"}}})
    d.ax
    assert {mcolors.to_hex(a.get_color()) for a in _family_labels(d, "mixing_ratios")} == {"#ff0000"}


def test_label_style_defaults():
    # Labels switched on for a family unlabelled by default, or of a
    # LineFamily built by hand, get the default label style
    d = SkewT(grid={"isobars": {"labels": True}, "dry_adiabats": LineFamily(interval=20.0)})
    d.ax
    for name in ("isobars", "dry_adiabats"):
        labels = _family_labels(d, name)
        assert labels
        for a in labels:
            assert a.get_fontsize() == 7
            assert a.get_ha() == "center"


def _yticklabels(ax):
    return list(ax.yaxis.get_major_formatter().seq)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_pressure_ticks_follow_isobars(cls):
    levels = [1000, 925, 850, 700, 500, 400, 300, 250, 200, 150, 100]
    d = cls(grid={"isobars": {"values": levels}}, pressure_range=(1050, 100))
    d.ax
    # Every tick is an isobar, and the isobars in the diagram are all labelled
    assert set(_yticklabels(d.ax)) <= {f"{v:g}" for v in levels}
    assert {"925", "850", "250", "150"} <= set(_yticklabels(d.ax))
    assert "900" not in _yticklabels(d.ax)
    # and are updated with the grid
    d.grid(isobars={"interval": 200})
    assert "800" in _yticklabels(d.ax) and "925" not in _yticklabels(d.ax)


@pytest.mark.parametrize("grid", [True, False, {"isobars": False}])
def test_default_pressure_ticks(grid):
    d = SkewT(grid=grid)
    d.ax
    labels = _yticklabels(d.ax)
    assert "900" in labels and "950" not in labels


def test_side_panel_pressure_labels_follow_isobars():
    levels = [1000, 925, 850, 700, 500, 300, 200, 100]
    d = Tephigram(grid={"isobars": {"values": levels}}, pressure_range=(1050, 100))
    panel = d.side_panel()
    assert {"925", "850"} <= set(_yticklabels(panel.ax))
    assert "900" not in _yticklabels(panel.ax)


def test_side_panel_isobars_from_interval():
    d = SkewT(grid={"isobars": {"values": None, "interval": 100}})
    panel = d.side_panel()
    assert len(panel._isobar_artists) > 5


def test_mixing_ratio_ticks_outside_skipped():
    d = Tephigram(temperature_range=(-10, 20))
    xpos, labels = mixing_ratio_ticks(d.geometry, d.extent, [0.1, 4, 1000])
    assert labels == ["4"]


@pytest.mark.parametrize("cls", [SkewT, Emagram])
def test_temperature_ticks_default(cls):
    d = cls()
    d.ax
    assert d.ax.get_xlabel() == "Temperature (°C)"
    assert "0" in _xticklabels(d)


@pytest.mark.parametrize("kwargs", [{"x_axis": "temperature"}, {"grid": {"mixing_ratios": False}}, {"grid": False}])
def test_tephigram_temperature_ticks(kwargs):
    d = Tephigram(**kwargs)
    d.ax
    assert d.ax.get_xlabel() == "Temperature (°C)"
    assert "0" in _xticklabels(d)


def test_tephigram_grid_method_updates_ticks():
    d = Tephigram()
    d.ax
    d.grid(mixing_ratios=False)
    assert d.ax.get_xlabel() == "Temperature (°C)"
    d.grid(mixing_ratios={"values": [1, 10]})
    assert _xticklabels(d) == ["1", "10"]


def test_invalid_x_axis():
    with pytest.raises(ValueError, match="x_axis"):
        Tephigram(x_axis="theta")


def _label_value(label):
    return float(label.get_text().removeprefix("T = "))


def test_tephigram_isotherm_labels():
    d = Tephigram()
    d.ax
    labels = _isotherm_labels(d)
    texts = [a.get_text() for a in labels]
    for value in ("-80", "-40", "0", "20"):
        assert f"T = {value}" in texts
    # Each isotherm is labelled once
    assert len(texts) == len(set(texts))
    x0, x1, y0, y1 = d.extent
    for a in labels:
        x, y = a.get_position()
        # on its isotherm ...
        t, _ = d.geometry.inverse(x, y)
        assert float(t) == pytest.approx(_label_value(a), abs=1e-3)
        # ... and on the top-left to bottom-right diagonal
        assert (x - x0) / (x1 - x0) + (y - y0) / (y1 - y0) == pytest.approx(1.0, abs=0.05)
    # Isotherms are not labelled when the bottom edge shows the temperature
    d = Tephigram(x_axis="temperature")
    d.ax
    assert not _isotherm_labels(d)


def test_label_position_pressures():
    d = Tephigram(grid={"isotherms": {"label_position": [700, 500]}})
    d.ax
    labels = _isotherm_labels(d)
    assert labels
    for a in labels:
        x, y = a.get_position()
        _, p = d.geometry.inverse(x, y)
        assert float(p) == pytest.approx(700, rel=1e-3) or float(p) == pytest.approx(500, rel=1e-3)


def test_label_position_and_format():
    d = SkewT(grid={"dry_adiabats": {"label_position": "diagonal", "label_format": "θ={value:g}"}})
    d.ax
    labels = [a for a in d._grid_artists if a.get_gid() == "dry_adiabats-label"]
    assert labels
    assert all(a.get_text().startswith("θ=") for a in labels)


def test_label_position_invalid():
    with pytest.raises(ValueError, match="label_position"):
        Tephigram(grid={"isotherms": {"label_position": "top"}}).ax


def test_grid_defaults_unknown_family():
    with pytest.raises(ValueError, match="Unknown line family"):
        ThermoGrid(defaults={"isohumes": {}})


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_grid_drawn_and_removed(cls):
    d = cls()
    d.ax
    n = len(d._grid_artists)
    assert n > 50
    d.grid(False)
    assert d._grid_artists == []
    assert len(d.ax.lines) == 0
    d.grid(mixing_ratios=False)
    assert 0 < len(d._grid_artists) < n


def test_set_extent_redraws():
    d = SkewT()
    d.ax
    before = d.extent
    d.set_extent(pressure_range=(1000, 300))
    assert d.extent != before
    assert d.ax.get_ylim() == pytest.approx(d.extent[2:])


def test_grid_layer():
    assert ThermoGrid().zorder < 2 < ThermoGrid(layer="foreground").zorder
    with pytest.raises(ValueError):
        ThermoGrid(layer="middle")


def test_line_family_update():
    fam = LineFamily(style={"color": "red"})
    assert fam.update(False).enabled is False
    new = fam.update({"color": "grey", "label_frequency": 2, "values": [1, 2]})
    assert new.style["color"] == "grey"
    assert new.label_frequency == 2
    assert new.values == [1, 2]
    assert fam.style["color"] == "red"  # the original is unchanged


def test_saturated_adiabats_reach_the_top():
    # The cold saturated adiabats must not be clamped at about 133 K
    d = Tephigram(
        pressure_range=(1050, 20),
        grid={
            "isobars": False,
            "isotherms": False,
            "dry_adiabats": False,
            "mixing_ratios": False,
            "saturated_adiabats": {"top_pressure": None, "top_temperature": None},
        },
    )
    d.ax
    lines = [a for a in d._grid_artists if hasattr(a, "get_xdata")]
    t_top = [_line_tp(line)[0][-1] for line in lines]
    assert min(t_top) < -140.0


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_saturated_adiabats_stop_at_200hpa_or_minus_40(cls):
    d = cls(grid={"isobars": False, "isotherms": False, "dry_adiabats": False, "mixing_ratios": False})
    d.ax
    lines = [a for a in d._grid_artists if hasattr(a, "get_xdata")]
    assert lines
    ends = set()
    for line in lines:
        t, p = _line_tp(line)
        assert p.min() >= 200.0 - 1e-6
        assert t.min() >= -40.0 - 1e-6
        if t.min() > d.temperature_range[1]:
            # Too warm to be seen (and not computable at low pressure)
            continue
        # Each line ends on one of the two limits
        if t[-1] == pytest.approx(-40.0):
            ends.add("temperature")
        elif p[-1] == pytest.approx(200.0):
            ends.add("pressure")
        else:
            ends.add("other")
    assert ends == {"temperature", "pressure"}


def test_truncate_at_temperature():
    from earthkit.plots.thermodynamic.grid import _truncate_at_temperature

    t = np.array([10.0, 0.0, -20.0, -60.0])
    p = np.array([1000.0, 800.0, 600.0, 400.0])
    tt, pp = _truncate_at_temperature(t, p, -40.0)
    np.testing.assert_allclose(tt, [10.0, 0.0, -20.0, -40.0])
    assert 400.0 < pp[-1] < 600.0
    tt, _ = _truncate_at_temperature(t, p, 20.0)
    assert len(tt) == 0
    tt, _ = _truncate_at_temperature(t, p, -100.0)
    assert len(tt) == 4


def test_temperature_from_xarray_kelvin_pa():
    d = SkewT()
    line = d.temperature(_profile_da(T + 273.15, "K", p_units="Pa"))
    line = line[0] if isinstance(line, list) else line
    t, p = _line_tp(line)
    np.testing.assert_allclose(t, T)
    np.testing.assert_allclose(p, P)
    assert line.get_label() == "Temperature"


def test_temperature_from_numpy():
    d = Emagram()
    line = d.temperature(T + 273.15, p=P * 100.0, units="K", p_units="Pa", label="T")
    line = line[0] if isinstance(line, list) else line
    t, p = _line_tp(line)
    np.testing.assert_allclose(t, T)
    np.testing.assert_allclose(p, P)


def test_temperature_numpy_requires_pressure():
    with pytest.raises(ValueError):
        SkewT().temperature(T)


def test_dewpoint_from_specific_humidity():
    from earthkit.meteo.thermo import array as thermo

    d = Tephigram()
    line = d.dewpoint(specific_humidity=_profile_da(Q, "kg kg**-1"))
    line = line[0] if isinstance(line, list) else line
    t, p = _line_tp(line)
    np.testing.assert_allclose(p, P)
    np.testing.assert_allclose(t, thermo.dewpoint_from_specific_humidity(Q, P * 100.0) - 273.15)
    assert line.get_linestyle() == "--"


def test_dewpoint_from_relative_humidity():
    d = SkewT()
    line = d.dewpoint(relative_humidity=np.full_like(T, 100.0), temperature=T, p=P)
    line = line[0] if isinstance(line, list) else line
    t, _ = _line_tp(line)
    # saturated air: the dewpoint equals the temperature
    np.testing.assert_allclose(t, T, atol=0.01)


def test_dewpoint_requires_input():
    with pytest.raises(ValueError):
        SkewT().dewpoint()


@pytest.mark.parametrize(
    "method, cls",
    [("add_tephigram", Tephigram), ("add_skewt", SkewT), ("add_emagram", Emagram)],
)
def test_figure_add(method, cls):
    fig = ekp.Figure(rows=1, columns=2)
    d = getattr(fig, method)(pressure_range=(1000, 200))
    assert isinstance(d, cls)
    assert d in fig.subplots
    assert d.pressure_range == (1000.0, 200.0)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_show_without_data(cls, tmp_path):
    # The background lines are drawn even if nothing is plotted
    d = cls()
    d.save(tmp_path / "diagram.png")
    assert d._ax is not None
    assert len(d._grid_artists) > 50


def test_figure_without_data(tmp_path):
    fig = ekp.Figure(rows=1, columns=2)
    tephi, skewt = fig.add_tephigram(), fig.add_skewt()
    fig.save(tmp_path / "figure.png")
    assert tephi._grid_artists and skewt._grid_artists


def test_top_level_exports():
    assert ekp.Tephigram is Tephigram
    assert ekp.SkewT is SkewT
    assert ekp.Emagram is Emagram


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_wind_barbs_on_isobars(cls):
    d = cls()
    u = np.array([5.0, 10.0, 20.0, 30.0, 40.0, 30.0, 20.0])
    v = np.zeros_like(u)
    barbs = d.wind(u, v, p=P, position=0.9)
    offsets = barbs.get_offsets()
    x0, x1, _, _ = d.extent
    np.testing.assert_allclose(offsets[:, 0], x0 + 0.9 * (x1 - x0))
    # each barb is at the height where its isobar crosses the column
    _, p = d.geometry.inverse(offsets[:, 0], offsets[:, 1])
    np.testing.assert_allclose(p, P, rtol=1e-4)
    # drawn in knots by default
    np.testing.assert_allclose(barbs.u, u * 3600.0 / 1852.0)


def test_wind_speed_direction_matches_components():
    d = SkewT()
    speed = np.full(P.shape, 10.0)
    direction = np.full(P.shape, 270.0)  # westerly
    barbs = d.wind(speed=speed, direction=direction, p=P, knots=False)
    np.testing.assert_allclose(barbs.u, 10.0)
    np.testing.assert_allclose(barbs.v, 0.0, atol=1e-12)


def test_wind_every_and_outside_levels():
    d = SkewT(pressure_range=(1000, 300))
    barbs = d.wind(np.ones_like(P), np.ones_like(P), p=P, every=2)
    # levels 1000, 850, 500, 200 -> 200 hPa is above the top of the diagram
    assert len(barbs.get_offsets()) == 3


def test_wind_requires_input():
    with pytest.raises(ValueError):
        SkewT().wind()


@pytest.mark.parametrize("temperature_range", [(-110.0, 30.0), (-60.0, 60.0), (-20.0, 50.0)])
def test_tephigram_bottom_isobar_level(temperature_range):
    d = Tephigram(temperature_range=temperature_range, pressure_range=(1015, 100))
    # isobars are horizontal at T = a
    t_a = d.geometry.a - 273.15
    assert temperature_range[0] < t_a < temperature_range[1]
    x, y = d.geometry.forward(np.array([t_a - 0.5, t_a + 0.5]), 1015.0)
    assert np.degrees(np.arctan2(y[1] - y[0], x[1] - x[0])) == pytest.approx(0.0, abs=0.1)
    # the ends of the bottom isobar are level, so both bottom corners are on it
    x0, x1, y0, _ = d.extent
    _, p_corners = d.geometry.inverse(np.array([x0, x1]), np.array([y0, y0]))
    np.testing.assert_allclose(p_corners, 1015.0, rtol=0.02)


def test_tephigram_explicit_a():
    assert Tephigram(a=273.15).geometry.a == 273.15


def _fill_tp(collection):
    """The (T, p) vertices of the polygons of a fill on a ThermoAxes."""
    return np.concatenate([path.vertices for path in collection.get_paths()])


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_envelope_numpy(cls):
    d = cls()
    band = d.envelope(T - 2.0, T + 3.0, p=P, color="green", label="spread")
    verts = _fill_tp(band)
    # the band spans the pressure levels and the two bounding profiles
    assert verts[:, 1].min() == pytest.approx(P.min())
    assert verts[:, 1].max() == pytest.approx(P.max())
    for t_lo, t_hi, p in zip(T - 2.0, T + 3.0, P):
        at_p = verts[np.isclose(verts[:, 1], p), 0]
        assert at_p.min() == pytest.approx(t_lo)
        assert at_p.max() == pytest.approx(t_hi)
    assert band.get_label() == "spread"
    # drawn in (T, p) data coordinates through the diagram transform
    assert band.get_transform() == d.ax.transThermoData or band.get_transform().contains_branch(d.ax.transThermo)


def test_envelope_xarray_kelvin_pa():
    d = SkewT()
    lo = _profile_da(T + 273.15 - 1.0, "K", p_units="Pa")
    hi = _profile_da(T + 273.15 + 1.0, "K", p_units="Pa")
    verts = _fill_tp(d.envelope(lo, hi))
    np.testing.assert_allclose(sorted(set(np.round(verts[:, 1], 6))), sorted(P))
    assert verts[:, 0].min() == pytest.approx(T.min() - 1.0)
    assert verts[:, 0].max() == pytest.approx(T.max() + 1.0)


def test_envelope_numpy_units():
    d = SkewT()
    verts = _fill_tp(d.envelope(T + 273.15, T + 274.15, p=P * 100.0, units="K", p_units="Pa"))
    assert verts[:, 0].min() == pytest.approx(T.min())
    assert verts[:, 1].max() == pytest.approx(P.max())


def test_envelope_requires_same_levels():
    d = SkewT()
    lower = _profile_da(T, "degC")
    upper = _profile_da(T + 1.0, "degC").assign_coords(pressure_level=P - 5.0)
    with pytest.raises(ValueError, match="same pressure levels"):
        d.envelope(lower, upper)


def test_envelope_numpy_requires_pressure():
    with pytest.raises(ValueError):
        SkewT().envelope(T, T + 1.0)


def _gridliners(ax):
    from cartopy.mpl.gridliner import Gridliner

    return [a for a in ax.get_children() if isinstance(a, Gridliner)]


def test_diagram_has_no_gridlines_method():
    # Thermodynamic diagrams use ``grid()``; ``gridlines`` is the map-only API
    fig = ekp.Figure(rows=1, columns=1)
    tephi = fig.add_tephigram()
    with pytest.raises(NotImplementedError):
        tephi.gridlines()


def test_figure_gridlines_skips_diagrams():
    fig = ekp.Figure(rows=1, columns=2)
    ekp_map = fig.add_map(row=0, column=0)
    tephi = fig.add_tephigram(row=0, column=1)
    grid_before = tephi.thermo_grid
    fig.gridlines()
    assert len(_gridliners(ekp_map.ax)) == 1
    assert tephi.thermo_grid is grid_before


def test_figure_gridlines_two_diagrams():
    fig = ekp.Figure(rows=1, columns=2)
    fig.add_tephigram(row=0, column=0)
    fig.add_skewt(row=0, column=1)
    fig.gridlines()


def test_figure_gridlines_sharex_ignores_diagrams():
    fig = ekp.Figure(rows=3, columns=2)
    top = fig.add_map(row=0, column=0)
    bottom = fig.add_map(row=1, column=0)
    fig.add_tephigram(row=0, column=1)
    fig.add_tephigram(row=2, column=0)  # below the maps, same column
    fig.gridlines()
    assert _gridliners(top.ax)[0].bottom_labels is False
    assert _gridliners(bottom.ax)[0].bottom_labels is True


@pytest.mark.parametrize("cls", DIAGRAMS)
@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"pressure_range": (100, 1000)}, "bottom > top"),
        ({"temperature_range": (50, -40)}, "temperature_range must be"),
        ({"pressure_range": (1000, -10)}, "must be positive"),
        ({"pressure_range": (1000, 0)}, "must be positive"),
        ({"pressure_range": (1000, 500, 100)}, "exactly two values"),
        ({"temperature_range": (-40,)}, "exactly two values"),
    ],
)
def test_invalid_ranges_rejected(cls, kwargs, message):
    with pytest.raises(ValueError, match=message):
        cls(**kwargs)
    d = cls()
    before = (d.temperature_range, d.pressure_range)
    with pytest.raises(ValueError, match=message):
        d.set_extent(**kwargs)
    assert (d.temperature_range, d.pressure_range) == before


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_failed_set_extent_is_atomic(cls):
    d = cls()
    before = (d.temperature_range, d.pressure_range)
    with pytest.raises(ValueError, match="bottom > top"):
        d.set_extent(temperature_range=(-20, 30), pressure_range=(100, 1000))
    assert (d.temperature_range, d.pressure_range) == before
    with pytest.raises(ValueError, match="temperature_range must be"):
        d.set_extent(temperature_range=(30, -20), pressure_range=(900, 200))
    assert (d.temperature_range, d.pressure_range) == before


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_valid_set_extent_updates_ranges(cls):
    d = cls()
    d.set_extent(temperature_range=(-20, 30), pressure_range=(900, 200))
    assert d.temperature_range == (-20.0, 30.0)
    assert d.pressure_range == (900.0, 200.0)
    d.set_extent(pressure_range=(800, 300))
    assert d.temperature_range == (-20.0, 30.0)
    assert d.pressure_range == (800.0, 300.0)


def test_envelope_options_are_keyword_only():
    with pytest.raises(TypeError):
        Tephigram().envelope(T - 1.0, T + 1.0, P)


# ----------------------------------------------------------------------
# Tick format specs act on the physical tick values
# ----------------------------------------------------------------------


def _labels(d, axis):
    d.figure.fig.canvas.draw()
    mpl_axis = d.ax.yaxis if axis == "y" else d.ax.xaxis
    return [t.get_text() for t in mpl_axis.get_ticklabels()]


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_format_y_ticks_before_and_after_axes(cls):
    before = cls()
    before.format_y_ticks(".1f")
    after = cls()
    after.ax
    after.format_y_ticks(".1f")
    default = _labels(cls(), "y")
    expected = [f"{float(v):.1f}" for v in default]
    assert "1000.0" in expected
    assert _labels(before, "y") == expected
    assert _labels(after, "y") == expected


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_format_y_ticks_survives_extent_and_grid(cls):
    d = cls()
    d.format_y_ticks(".1f")
    d.ax
    d.set_extent(pressure_range=(900, 300))
    labels = _labels(d, "y")
    assert labels and all(lbl.endswith(".0") or "." in lbl for lbl in labels)
    d.grid(mixing_ratios=False)
    labels = _labels(d, "y")
    assert labels and all("." in lbl for lbl in labels)


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_format_x_ticks(cls):
    default_d = cls()
    default = [lbl for lbl in _labels(default_d, "x") if lbl]
    d = cls()
    d.format_x_ticks(".2f")
    labels = [lbl for lbl in _labels(d, "x") if lbl]
    assert labels == [f"{float(v):.2f}" for v in default]


def test_format_x_ticks_temperature_axis():
    d = Tephigram(x_axis="temperature")
    d.format_x_ticks(".1f")
    labels = [lbl for lbl in _labels(d, "x") if lbl]
    assert labels and all(lbl.endswith(".0") for lbl in labels)
    assert "0.0" in labels or "10.0" in labels


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_default_tick_labels_without_format(cls):
    d = cls()
    assert "1000" in _labels(d, "y")
    assert not any("." in lbl for lbl in _labels(d, "y"))


@pytest.mark.parametrize(
    "method, value, match",
    [
        ("mixing_ratio_line", 0, "must be greater than 0"),
        ("mixing_ratio_line", -1, "must be greater than 0"),
        ("saturated_adiabat", 200, "gives no line"),
        ("isotherm", -300, "below absolute zero"),
        ("dry_adiabat", -500, "below absolute zero"),
        ("saturated_adiabat", -300, "below absolute zero"),
        ("isobar", 5000, "outside the range"),
        ("isobar", 0, "must be greater than 0"),
        ("isobar", -10, "must be greater than 0"),
    ],
)
def test_single_line_invalid_values_raise(method, value, match):
    d = Tephigram()
    n_lines = len(d.ax.lines)
    with pytest.raises(ValueError, match=match):
        getattr(d, method)(value)
    assert len(d.ax.lines) == n_lines


@pytest.mark.parametrize(
    "method, value",
    [("isotherm", 0), ("isobar", 500), ("dry_adiabat", 30), ("saturated_adiabat", 20), ("mixing_ratio_line", 5)],
)
@pytest.mark.parametrize("cls", [SkewT, Emagram, Tephigram])
def test_single_line_valid_values_draw(cls, method, value):
    d = cls()
    line = getattr(d, method)(value)
    assert len(line.get_xdata()) >= 2


# ----------------------------------------------------------------------
# grid() argument handling


def _families(d):
    return {name: fam.enabled if hasattr(fam, "enabled") else fam for name, fam in d.thermo_grid.families.items()}


def test_grid_unknown_keyword_raises_value_error():
    d = Tephigram()
    d.ax
    with pytest.raises(ValueError, match="Unknown grid settings"):
        d.grid(foo=1)


def test_grid_unknown_setting_in_dict_and_constructor():
    d = Tephigram()
    with pytest.raises(ValueError, match="Unknown grid settings"):
        d.grid({"foo": 1})
    with pytest.raises(ValueError, match="Unknown grid settings"):
        Tephigram(grid={"foo": 1})
    with pytest.raises(ValueError, match="Unknown grid settings"):
        Tephigram(grid={"defaults": {}})


def test_grid_dict_merged_with_kwargs():
    d = Tephigram()
    d.ax
    d.grid({"isobars": False}, mixing_ratios=False)
    only_isobars = _families(Tephigram(grid={"isobars": False}))
    only_mixing = _families(Tephigram(grid={"mixing_ratios": False}))
    both = _families(d)
    assert both["isobars"] == only_isobars["isobars"] != _families(Tephigram(grid=True))["isobars"]
    assert both["mixing_ratios"] == only_mixing["mixing_ratios"] != _families(Tephigram(grid=True))["mixing_ratios"]


def test_grid_kwargs_win_over_dict():
    d = Tephigram()
    d.ax
    d.grid({"layer": "background"}, layer="foreground")
    assert d.thermo_grid.layer == "foreground"


def test_grid_thermogrid_with_kwargs_raises():
    d = Tephigram()
    d.ax
    with pytest.raises(TypeError, match="not both"):
        d.grid(ThermoGrid(), isobars=False)


@pytest.mark.parametrize("off", [False, None])
def test_grid_off_with_kwargs_raises(off):
    d = Tephigram()
    d.ax
    with pytest.raises(ValueError, match="ignored"):
        d.grid(off, mixing_ratios=False)


def test_grid_existing_usages_still_work():
    d = Tephigram()
    d.ax
    d.grid(mixing_ratios=False)
    assert d.thermo_grid is not None
    d.grid(False)
    assert d.thermo_grid is None
    g = ThermoGrid(isobars=False)
    d.grid(g)
    assert d.thermo_grid is g
    d.grid()
    assert d.thermo_grid is not None
    assert Tephigram(grid={"isobars": False}).thermo_grid is not None
    assert Tephigram(grid=False).thermo_grid is None


# ---- wind units from metadata ------------------------------------------------

KT = 3600.0 / 1852.0


def _wind_da(values, units=None, name="u"):
    xr = pytest.importorskip("xarray")
    attrs = {} if units is None else {"units": units}
    return xr.DataArray(values, dims="level", coords={"level": P}, name=name, attrs=attrs)


def test_wind_knots_metadata_not_converted():
    u = np.array([5.0, 10.0, 20.0, 30.0, 40.0, 30.0, 20.0])
    v = u / 2
    kt = SkewT().wind(_wind_da(u, "kt"), _wind_da(v, "kt", "v"), p=P)
    ms = SkewT().wind(_wind_da(u / KT, "m/s"), _wind_da(v / KT, "m/s", "v"), p=P)
    np.testing.assert_allclose(kt.u, u)
    np.testing.assert_allclose(kt.v, v)
    np.testing.assert_allclose(kt.u, ms.u)


@pytest.mark.parametrize("spelling", ["m s-1", "m s**-1", "m s^-1", "m/s", "M/S"])
def test_wind_ms_metadata_spellings(spelling):
    u = np.full(P.shape, 10.0)
    barbs = SkewT().wind(_wind_da(u, spelling), _wind_da(u, spelling, "v"), p=P)
    np.testing.assert_allclose(barbs.u, 10.0 * KT)


def test_wind_units_with_metadata_are_a_target():
    # The metadata give the units of the data; units= is a conversion target,
    # which leaves the barbs in knots
    u = np.full(P.shape, 10.0)
    barbs = SkewT().wind(_wind_da(u, "kt"), _wind_da(u, "kt", "v"), p=P, units="m/s")
    np.testing.assert_allclose(barbs.u, 10.0)
    with pytest.raises(ValueError, match="units='K' are not speed units.*convert"):
        SkewT().wind(_wind_da(u, "kt"), _wind_da(u, "kt", "v"), p=P, units="K")


def test_wind_one_component_with_units():
    u = np.full(P.shape, 10.0)
    barbs = SkewT().wind(_wind_da(u, "kt"), _wind_da(u, None, "v"), p=P)
    np.testing.assert_allclose(barbs.u, 10.0)


def test_wind_mismatched_metadata_converts_each_component():
    u = np.full(P.shape, 10.0)
    barbs = SkewT().wind(_wind_da(u, "kt"), _wind_da(u, "m/s", "v"), p=P)
    np.testing.assert_allclose(barbs.u, 10.0)
    np.testing.assert_allclose(barbs.v, 10.0 * KT)


def test_wind_unknown_units_raises():
    u = np.full(P.shape, 10.0)
    with pytest.raises(ValueError, match="Unsupported wind units 'furlongs'.*units=") as exc:
        SkewT().wind(u, u, p=P, units="furlongs")
    assert "knots" in str(exc.value)
    with pytest.raises(ValueError, match="Unsupported wind units 'furlongs'.*units attribute"):
        SkewT().wind(_wind_da(u, "furlongs"), _wind_da(u, "furlongs", "v"), p=P)
    # Other speed units are converted with pint
    barbs = SkewT().wind(_wind_da(u, "mph"), _wind_da(u, "mph", "v"), p=P)
    np.testing.assert_allclose(barbs.u, 10.0 * 0.44704 * KT)


def test_wind_plain_arrays_default_ms():
    u = np.full(P.shape, 10.0)
    np.testing.assert_allclose(SkewT().wind(u, u, p=P).u, 10.0 * KT)
    np.testing.assert_allclose(SkewT().wind(u, u, p=P, units="kts").u, 10.0)


def test_wind_speed_direction_units_from_speed_only():
    speed = _wind_da(np.full(P.shape, 10.0), "kt", "speed")
    direction = _wind_da(np.full(P.shape, 270.0), "degree", "direction")
    barbs = SkewT().wind(speed=speed, direction=direction, p=P)
    np.testing.assert_allclose(barbs.u, 10.0)


def test_wind_panel_reads_metadata():
    u = np.full(P.shape, 10.0)
    d = SkewT()
    barbs = d.wind(_wind_da(u, "kt"), _wind_da(u, "kt", "v"), p=P, panel=True)
    np.testing.assert_allclose(barbs.u, 10.0)


def test_public_methods_return_artists():
    import matplotlib.lines as mlines
    import matplotlib.quiver as mquiver

    xr = pytest.importorskip("xarray")
    pd = pytest.importorskip("pandas")
    from types import SimpleNamespace

    def lev(p_hpa, t_c):
        return SimpleNamespace(p=p_hpa * 100.0, t=t_c + 273.15)

    pp = np.array([200.0, 300.0, 500.0, 700.0, 850.0, 900.0, 1000.0, np.nan]) * 100.0
    tv_env = np.array([-50.0, -40.0, -10.0, 5.0, 15.0, 18.0, 25.0, np.nan]) + 273.15
    tv = tv_env + np.array([-3.0, 2.0, 4.0, 3.0, 1.0, -1.0, 0.0, np.nan])
    path = SimpleNamespace(
        p=pp, t=tv - 1.0, tv=tv, tv_env=tv_env, lcl=lev(920.0, 20.0), lfc=lev(880.0, 17.0), el=lev(250.0, -45.0)
    )

    p = np.array([1000.0, 850.0, 700.0, 500.0])
    t = np.array([15.0, 8.0, 0.0, -20.0])
    td = t - 5.0
    da = xr.DataArray(
        t, dims="pressure", coords={"pressure": ("pressure", p, {"units": "hPa"})}, attrs={"units": "degC"}
    )
    df = pd.DataFrame({"pressure": p, "t": t, "td": td})

    d = SkewT()
    for lines in (
        d.temperature(t, p=p),
        d.temperature(da),
        d.temperature(df, column="t", p="pressure"),
        d.dewpoint(td, p=p),
        d.dewpoint(da - 5),
        d.dewpoint(df, column="td", p="pressure"),
        d.parcel(path),
    ):
        assert isinstance(lines, list)
        assert all(isinstance(line, mlines.Line2D) for line in lines)

    u = np.full(p.shape, 10.0)
    assert isinstance(d.wind(u, u, p=p), mquiver.Barbs)
    assert isinstance(d.wind(u, u, p=p, panel=True), mquiver.Barbs)
    assert isinstance(d.isotherm(0), mlines.Line2D)


# ---- ThermoAxes coordinate helpers ----


@pytest.mark.parametrize("cls", [Tephigram, SkewT, Emagram])
def test_to_from_diagram_roundtrip(cls):
    d = cls()
    ax = d.ax
    t = np.array([-20.0, 0.0, 25.0])
    p = np.array([900.0, 500.0, 250.0])
    x, y = ax.to_diagram(t, p)
    t2, p2 = ax.from_diagram(x, y)
    np.testing.assert_allclose(t2, t, atol=1e-6)
    np.testing.assert_allclose(p2, p, rtol=1e-6)
    # the bottom of the diagram is the highest pressure
    x0, x1, y0, y1 = d.extent
    xb, yb = ax.to_diagram(0.0, 1000.0)
    xt, yt = ax.to_diagram(0.0, 200.0)
    assert yb < yt


@pytest.mark.parametrize("cls", [Tephigram, SkewT])
def test_annotate_at_temperature_pressure(cls):
    d = cls()
    ax = d.ax
    ann = ax.annotate("here", (10.0, 700.0))
    x, y = ax.to_diagram(10.0, 700.0)
    d.figure.fig.canvas.draw()
    disp = ax.transData.transform((x, y))
    np.testing.assert_allclose(ann._get_xy_display(), disp, atol=1e-6)


def test_annotate_respects_explicit_xycoords():
    d = SkewT()
    ax = d.ax
    ann = ax.annotate("here", (0.5, 0.5), xycoords="axes fraction")
    d.figure.fig.canvas.draw()
    np.testing.assert_allclose(ann._get_xy_display(), ax.transAxes.transform((0.5, 0.5)), atol=1e-6)


# ---- x_axis="mixing_ratio" ----


@pytest.mark.parametrize("cls", [SkewT, Emagram])
def test_x_axis_mixing_ratio_labels(cls):
    d = cls(x_axis="mixing_ratio")
    d.ax
    values = d.thermo_grid.families["mixing_ratios"].values
    assert _xticklabels(d) == [f"{v:g}" for v in values]
    assert d.ax.get_xlabel() == ""
    x0, x1, y0, _ = d.extent
    xpos = d.ax.get_xticks()
    t, p = d.geometry.inverse(xpos, np.full_like(xpos, y0))
    td = thermo_backend().dewpoint_from_mixing_ratio(np.asarray(values) / 1000.0, p * 100.0) - T_C2K
    np.testing.assert_allclose(t, td, atol=0.05)


@pytest.mark.parametrize("cls", [SkewT, Emagram, Tephigram])
def test_x_axis_mixing_ratio_without_lines_falls_back_to_temperature(cls):
    d = cls(x_axis="mixing_ratio", grid={"mixing_ratios": False})
    d.ax
    assert d.ax.get_xlabel() == "Temperature (°C)"
    labels = _xticklabels(d)
    assert labels  # temperatures, not mixing ratios
    x0, _, y0, _ = d.extent
    t, _ = d.geometry.inverse(d.ax.get_xticks(), np.full(len(labels), y0))
    np.testing.assert_allclose(t, [float(v) for v in labels], atol=0.5)


def test_x_axis_temperature_on_tephigram_labels_temperatures():
    d = Tephigram(x_axis="temperature")
    d.ax
    assert d.ax.get_xlabel() == "Temperature (°C)"


def test_x_axis_invalid():
    with pytest.raises(ValueError, match="x_axis"):
        SkewT(x_axis="dewpoint")


@pytest.mark.parametrize("cls", DIAGRAMS)
def test_saturated_adiabat_top_limits_truncate_the_line(cls):
    d = cls()
    full = d.saturated_adiabat(10)
    by_p = d.saturated_adiabat(10, top_pressure=500)
    by_t = d.saturated_adiabat(10, top_temperature=-20)
    assert min(by_p.get_ydata()) == pytest.approx(500)
    assert min(full.get_ydata()) < 500
    assert min(by_t.get_xdata()) == pytest.approx(-20)
    assert min(full.get_xdata()) < -20
