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

import re

from earthkit.plots.schemas import schema

_ureg = None


#: Units which can be treated as equivalent to another unit when a direct
#: conversion is impossible or the unit is unrecognised.
UNIT_STR_ALIASES = {
    # Water mass per unit area is equivalent to water depth in mm (assuming a
    # water density of 1000 kg m-3).
    "kg m-2": "mm",
}


def _get_ureg():
    """Return the shared UnitRegistry, creating it (and registering formatters) on first call."""
    global _ureg
    if _ureg is None:
        import pint
        from pint import UnitRegistry

        _ureg = UnitRegistry()

        @pint.register_unit_format("E")
        def _format_unit_simple(unit, registry, **options):
            return _format_unit_simple_impl(unit, registry, **options)

    return _ureg


def _convert_whole_numbers(strings):
    """
    Converts strings that are whole numbers with decimals into strings of integers.

    Args:
    strings (list of str): List of strings to process.

    Returns:
    list of str: List with converted whole numbers.
    """
    converted = []
    for item in strings:
        try:
            # Try to convert the string to a float
            float_value = float(item)
            # Check if the float is a whole number
            if float_value.is_integer():
                # Convert it to an integer and then back to a string
                converted.append(str(int(float_value)))
            else:
                # If it's not a whole number, keep the original string
                converted.append(item)
        except ValueError:
            # If the string cannot be converted to a float, keep it as is
            converted.append(item)
    return converted


def _format_unit_simple_impl(unit, registry, **options):
    # Generating unit string with powers
    unit_str = " * ".join(f"{u} ** {p}" for u, p in unit.items())
    # Split the unit string correctly handling spaces and asterisks
    units = unit_str.replace(" ", "").split("*")
    units = _convert_whole_numbers(units)
    formatted_units = []

    # Iterate through the split units to format correctly
    i = 0
    while i < len(units):
        if i + 1 < len(units) and units[i + 1] == "":
            base = units[i]
            exponent = units[i + 2]
            if exponent != "1":
                formatted_units.append(f"{base}^{{{exponent}}}")
            else:
                formatted_units.append(base)
            i += 3  # move past the base, '**', and exponent
        else:
            formatted_units.append(units[i])
            i += 1

    # Join all formatted units with LaTeX multiplication, avoiding empty elements
    latex_string = " \\cdot ".join(filter(None, formatted_units))
    return latex_string


def _pintify(unit_str):
    if unit_str is None:
        unit_str = "dimensionless"
    elif not isinstance(unit_str, str):
        # earthkit-data's parameter.units() can return a units wrapper
        # object (e.g. PintUnits) rather than a plain string.
        # TODO: Consider whether we should instead be using the units wrapper object directly
        unit_str = str(unit_str)

    result = _parse_units(unit_str)
    # Only fall back to an alias if the units could not be parsed into
    # meaningful units, so that valid units (e.g. "kg m-2") keep their own label
    if unit_str in UNIT_STR_ALIASES and (isinstance(result, str) or result.dimensionless):
        result = _parse_units(UNIT_STR_ALIASES[unit_str])
    return result


def _parse_units(unit_str):
    """Parse a unit string into pint units, returning the (normalised) string on failure."""
    # Insert ^ between characters and numbers (including negative numbers)
    unit_str = re.sub(r"([a-zA-Z])(-?\d+)", r"\1^\2", unit_str)

    import pint

    ureg = _get_ureg()
    try:
        quantity = ureg(unit_str)
        if not hasattr(quantity, "units"):
            result = unit_str
        else:
            result = quantity.units
    except pint.errors.UndefinedUnitError:
        result = unit_str
    return result


#: Units for temperature anomalies.
TEMPERATURE_ANOM_UNITS = [
    "kelvin",
    "celsius",
]


def are_equal(unit_1, unit_2):
    """
    Check if two units are equivalent.

    Parameters
    ----------
    unit_1 : str
        The first unit.
    unit_2 : str
        The second unit.
    """
    from earthkit.utils.units import are_equal as _are_equal

    return _are_equal(unit_1, unit_2)


def anomaly_equivalence(units):
    """
    Check if units are equivalent for temperature anomalies.

    This is a special case for temperature anomalies, for which Kelvin and
    Celsius are considered equivalent.

    Parameters
    ----------
    units : str
        The units to check for equivalence.
    """
    return any(are_equal(units, t_units) for t_units in TEMPERATURE_ANOM_UNITS)


def convert(data, source_units, target_units):
    """
    Convert data from one set of units to another.

    Parameters
    ----------
    data : numpy.ndarray
        The data to convert.
    source_units : str
        The units of the data.
    target_units : str
        The units to convert to.

    Raises
    ------
    ValueError
        If the data cannot be converted, e.g. the units are incompatible or unrecognised.
    """
    from earthkit.utils.units import convert_array

    try:
        return convert_array(data, target_units=target_units, source_units=source_units, errors="raise")
    except ValueError as err:
        # The units may be incompatible but have a known equivalent which is
        # compatible, e.g. "kg m-2" of water can be treated as "mm"
        source_alias = _get_alias(source_units)
        target_alias = _get_alias(target_units)
        candidates = [
            (source_alias, target_units),
            (source_units, target_alias),
            (source_alias, target_alias),
        ]
        for alt_source, alt_target in candidates:
            if alt_source is None or alt_target is None:
                continue
            try:
                return convert_array(data, target_units=alt_target, source_units=alt_source, errors="raise")
            except ValueError:
                continue
        raise err


def _get_alias(units):
    """Return the equivalent unit from ``UNIT_STR_ALIASES`` for ``units``, or None."""
    if units is None:
        return None
    units = str(units)
    if units in UNIT_STR_ALIASES:
        return UNIT_STR_ALIASES[units]
    for alias, equivalent in UNIT_STR_ALIASES.items():
        try:
            if are_equal(units, alias):
                return equivalent
        except Exception:
            continue
    return None


def format_units(units, format=None):
    """
    Format units for display in LaTeX.

    Parameters
    ----------
    units : str
        The units to format.
    format : str, optional
        The format to use. If not provided, the default format from the schema is used.

    Example
    -------
    >>> format_units("kg m-2")
    "$kg m^{-2}$"
    """
    format = format or schema.units_format
    if format == "R":
        return units
    if format == "~R":
        raise ValueError("Format '~R' is not supported.")
    units = _pintify(units)
    if isinstance(units, str):
        return units
    if units.dimensionless:
        return "dimensionless"
    else:
        latex_str = "{0:{1}}".format(units, format)
    return f"${latex_str}$"
