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

"""Tests for the ``grouped`` and ``separator`` arguments of titles and labels."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
import xarray as xr  # noqa: E402

import earthkit.plots as ekp  # noqa: E402
from earthkit.plots.metadata import formatters  # noqa: E402

T2M = "2m temperature"
MSL = "Mean sea level pressure"
TP = "Total precipitation"


def _field(name, long_name, units, time="2026-12-15T12"):
    return xr.DataArray(
        np.random.default_rng(0).random((5, 6)),
        dims=("latitude", "longitude"),
        coords={
            "latitude": np.linspace(40, 60, 5),
            "longitude": np.linspace(-10, 10, 6),
            "time": np.datetime64(time),
        },
        name=name,
        attrs={"long_name": long_name, "units": units},
    )


@pytest.fixture
def figure():
    """A 1x2 figure: left map has shaded + contoured 2t and contoured msl; right map has tp."""
    fig = ekp.Figure(rows=1, columns=2)
    left = fig.add_map(0, 0)
    left.pcolormesh(_field("t2m", T2M, "K"))
    left.contour(_field("t2m", T2M, "K"))
    left.contour(_field("msl", MSL, "Pa"))
    right = fig.add_map(0, 1)
    right.pcolormesh(_field("tp", TP, "m", time="2026-12-16T00"))
    yield fig, left, right
    plt.close("all")


# --- Subplot -------------------------------------------------------------------


def test_subplot_default_unchanged(figure):
    _, left, _ = figure
    assert left.format_string("{variable_name}\n{time:%H UTC}") == f"{T2M} and {MSL}\n12 UTC"


def test_subplot_grouped_false_unchanged(figure):
    _, left, _ = figure
    assert left.format_string("{variable_name}", grouped=False) == f"{T2M}, {T2M} and {MSL}"


def test_subplot_grouped_layer_with_separator(figure):
    _, left, _ = figure
    assert left.format_string("{variable_name}", grouped="layer", separator="; ") == f"{T2M}; {T2M}; {MSL}"
    assert left.format_string("{variable_name}", grouped=False, separator="; ") == f"{T2M}; {T2M}; {MSL}"


def test_subplot_grouped_by_key_merges_layers(figure):
    _, left, _ = figure
    template = "{variable_name}\n{time:%H UTC %-d %B %Y}"
    result = left.format_string(template, grouped="variable_name", separator="\n")
    assert result == f"{T2M}\n12 UTC 15 December 2026\n{MSL}\n12 UTC 15 December 2026"


def test_subplot_grouped_by_key_auto_separator(figure):
    _, left, _ = figure
    assert left.format_string("{variable_name} at {time:%H}", grouped="variable_name") == (
        f"{T2M} at 12 and {MSL} at 12"
    )


def test_subplot_grouped_by_multiple_keys(figure):
    _, left, _ = figure
    result = left.format_string("{variable_name}", grouped=["variable_name", "time"], separator="|")
    assert result == f"{T2M}|{MSL}"


def test_subplot_grouped_by_key_shared_value_gives_one_block(figure):
    _, left, _ = figure
    # All layers share the same time, so grouping by time gives a single block
    assert left.format_string("{variable_name}", grouped="time", separator="\n") == f"{T2M} and {MSL}"


def test_subplot_grouped_subplot_is_single_block(figure):
    _, left, _ = figure
    assert left.format_string("{variable_name}", grouped="subplot", separator="\n") == f"{T2M} and {MSL}"


def test_subplot_title_grouped(figure):
    _, left, _ = figure
    title = left.title("{variable_name}", grouped="variable_name", separator="\n")
    assert title.get_text() == f"{T2M}\n{MSL}"


def test_subplot_title_capitalizes_each_repetition(figure):
    _, left, _ = figure
    title = left.title("x {variable_name}", grouped="variable_name", separator="\n", capitalize=True)
    assert title.get_text() == f"X {T2M}\nX {MSL}"
    title = left.title("x {variable_name}", grouped="variable_name", separator="\n", capitalize=False)
    assert title.get_text() == f"x {T2M}\nx {MSL}"


def test_subplot_title_auto_separator_capitalizes_first_only(figure):
    _, left, _ = figure
    title = left.title("x {variable_name}", grouped="variable_name", capitalize=True)
    assert title.get_text() == f"X {T2M} and x {MSL}"


# --- Figure --------------------------------------------------------------------


def test_figure_default_unchanged(figure):
    fig, _, _ = figure
    assert fig.format_string("{variable_name}") == f"{T2M}, {MSL} and {TP}"


def test_figure_grouped_false_unchanged(figure):
    fig, _, _ = figure
    assert fig.format_string("{variable_name}", grouped=False) == f"{T2M}, {T2M} and {MSL} and {TP}"


def test_figure_grouped_false_with_separator(figure):
    fig, _, _ = figure
    assert fig.format_string("{variable_name}", grouped=False, separator="|") == f"{T2M}|{T2M}|{MSL}|{TP}"


def test_figure_grouped_subplot(figure):
    fig, _, _ = figure
    result = fig.format_string("{variable_name} {time:%H}", grouped="subplot", separator="\n")
    assert result == f"{T2M} and {MSL} 12\n{TP} 00"


def test_figure_grouped_layer(figure):
    fig, _, _ = figure
    result = fig.format_string("{variable_name}", grouped="layer", separator="|")
    assert result == f"{T2M}|{T2M}|{MSL}|{TP}"


def test_figure_grouped_by_key_across_subplots(figure):
    fig, _, _ = figure
    result = fig.format_string("{variable_name}", grouped="time", separator="\n")
    assert result == f"{T2M} and {MSL}\n{TP}"


def test_figure_title_grouped(figure):
    fig, _, _ = figure
    fig.title("{variable_name} {time:%H}", grouped="variable_name", separator="\n")
    assert fig.fig._suptitle.get_text() == f"{T2M} 12\n{MSL} 12\n{TP} 00"


# --- Labels --------------------------------------------------------------------


def test_axis_label_grouped():
    fig = ekp.Figure(rows=1, columns=1)
    subplot = fig.add_subplot(0, 0)
    for name, long_name, factor in [("a", "alpha", 1.0), ("b", "beta", 2.0)]:
        data = xr.DataArray(
            np.arange(3) * factor,
            dims="x",
            coords={"x": np.arange(3)},
            name=name,
            attrs={"long_name": long_name, "units": "m"},
        )
        subplot.line(data)
    label = subplot.ylabel("{variable_name}", grouped="variable_name", separator=" / ")
    assert label.get_text() == "alpha / beta"
    plt.close("all")


# --- Validation and helpers ----------------------------------------------------


@pytest.mark.parametrize("bad", [1, None, [], ["variable_name", 3]])
def test_invalid_grouped_type(bad):
    with pytest.raises(TypeError):
        formatters.validate_grouped(bad)


def test_grouped_cannot_mix_units_with_keys():
    with pytest.raises(ValueError):
        formatters.validate_grouped(["layer", "variable_name"])


def test_join_blocks():
    assert formatters.join_blocks(["a", "b", "c"]) == "a, b and c"
    assert formatters.join_blocks(["a", "b", "c"], separator="\n") == "a\nb\nc"
    assert formatters.join_blocks(["a"]) == "a"
