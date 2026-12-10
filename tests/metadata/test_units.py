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

import numpy as np
import pytest

from earthkit.plots.metadata import units


@pytest.mark.parametrize(
    "unit_str, expected",
    [
        ("K days", "day * kelvin"),
        ("mm d-1", "millimeter / day"),
        ("kg m-2", "kilogram / meter ** 2"),
        ("m s-1", "meter / second"),
        ("mm / day", "millimeter / day"),
    ],
)
def test_pintify_compound_units_with_spaces(unit_str, expected):
    ureg = units._get_ureg()
    assert units._pintify(unit_str) == ureg(expected).units


def test_format_units_compound_units_with_spaces():
    assert units.format_units("K days", format="~L") == r"$\mathrm{d} \cdot \mathrm{K}$"


@pytest.mark.parametrize(
    "source_units, target_units, expected",
    [
        ("kg m-2", "m", [0.001, 0.002]),
        ("kg m-2", "cm", [0.1, 0.2]),
        ("kg m**-2", "m", [0.001, 0.002]),
        ("m", "kg m-2", [1000.0, 2000.0]),
    ],
)
def test_convert_falls_back_to_unit_alias(source_units, target_units, expected):
    result = units.convert(np.array([1.0, 2.0]), source_units, target_units)
    np.testing.assert_allclose(result, expected)


def test_convert_alias_to_itself_is_noop():
    data = np.array([1.0, 2.0])
    np.testing.assert_allclose(units.convert(data, "kg m-2", "mm"), data)


def test_convert_incompatible_alias_still_raises():
    with pytest.raises(ValueError, match="kg m-2 -> K"):
        units.convert(np.array([1.0]), "kg m-2", "K")
