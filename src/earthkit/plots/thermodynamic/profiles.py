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

"""Helpers to extract vertical profiles (soundings) for thermodynamic diagrams."""

import sys
import warnings

import numpy as np

from earthkit.plots.sources.extractors.pandas import units_from_attrs
from earthkit.plots.thermodynamic.transforms import T_C2K, wind_backend

#: Names of pressure coordinates recognised in xarray objects.
PRESSURE_NAMES = ("pressure_level", "isobaricInhPa", "isobaricInPa", "plev", "pressure", "level", "lev", "pres")

_PRESSURE_FACTORS = {"hpa": 1.0, "mbar": 1.0, "mb": 1.0, "millibar": 1.0, "pa": 0.01, "kpa": 10.0}
_TEMPERATURE_OFFSETS = {
    "k": -T_C2K,
    "kelvin": -T_C2K,
    "degc": 0.0,
    "celsius": 0.0,
    "degree_celsius": 0.0,
    "degrees_celsius": 0.0,
    "°c": 0.0,
    "c": 0.0,
}


def is_xarray(data):
    return hasattr(data, "dims") and hasattr(data, "coords")


def is_pandas(data):
    """Whether ``data`` is a pandas DataFrame or Series."""
    from earthkit.plots.sources.extractors.pandas import is_pandas as _is_pandas

    return _is_pandas(data)


def _pandas_units(data, name):
    """Units of the Series ``name`` from its ``attrs`` (a string, or a mapping from column names)."""
    return units_from_attrs(data.attrs, name, single=True)


#: Name of the pressure column added to a profile when the pressure is given as an array.
PRESSURE_COLUMN = "pressure"


def pandas_profile(data, column=None, p=None, kind="temperature", units=None, p_units="hPa", dropna=True):
    """
    Prepare a profile from a pandas object for plotting through the standard pipeline.

    The returned DataFrame keeps all the columns of ``data``, so that its
    metadata (e.g. the constant latitude and longitude columns of a station)
    remain available to titles. The plotted values are converted to diagram
    units, the levels with missing values are dropped, and the frame is
    indexed by pressure (hPa), ordered from the bottom up.

    Parameters
    ----------
    data : pandas.DataFrame or pandas.Series
        The profile. For a DataFrame, ``column`` names the plotted column
        (it may be omitted when there is a single column besides the pressure).
    column : str, optional
        The column of ``data`` holding the profile values.
    p : str, pandas.Series or array-like, optional
        The pressure: the name of a column, or the values. Defaults to the
        index of ``data`` when it is named.
    kind : {"temperature", "relative_humidity", "raw"}
        How the values are converted: temperatures to °C, relative humidities
        to percent (fractions are recognised from their units).
    units : str, optional
        For values with units in ``attrs["units"]``, the units to convert them
        to (temperatures are plotted in °C whatever they are, so they are only
        checked to be temperature units). For values without, their units;
        temperatures default to °C, and values above 100 °C trigger a warning.
        For relative humidities, the units of the values, overriding
        ``attrs["units"]``.
    p_units : str
        Units of the pressure when ``attrs["units"]`` does not give them, else
        the units to convert it to (it is returned in hPa whatever they are).
        Default hPa; pressures above 1500 hPa trigger a warning.
    dropna : bool
        Drop the levels where the value or the pressure is missing (default).
        Callers combining several profiles disable it and drop the levels
        jointly (see :func:`joint_finite`).

    Returns
    -------
    frame : pandas.DataFrame
        The profile, indexed by pressure.
    column : str
        The name of the plotted column.
    p_name : str
        The name of the pressure index.
    """
    # Units of the columns, from attrs["units"]
    units_map = _units_mapping(data)
    if type(data).__name__ == "Series":
        column = data.name if data.name is not None else "values"
        frame = data.to_frame(name=column)
    else:
        frame = data.copy()

    # The pressure
    if isinstance(p, str):
        if p in frame.columns:
            p_name = p
        elif p == frame.index.name:
            frame = frame.reset_index()
            p_name = p
        else:
            raise ValueError(f"Pressure column {p!r} not found; available columns are {list(frame.columns)}")
    elif p is not None:
        p_name = getattr(p, "name", None) or PRESSURE_COLUMN
        if p_name == column:
            p_name = "__pressure__"
        values = p.to_numpy() if is_pandas(p) else np.asarray(p, dtype=float)
        if len(values) != len(frame):
            raise ValueError(f"p has {len(values)} values but the profile has {len(frame)}")
        if column is None and p_name in frame.columns:
            # Fine if p is the frame's own pressure column; otherwise it would be overwritten
            try:
                same = np.array_equal(
                    frame[p_name].to_numpy(dtype=float), np.asarray(values, dtype=float), equal_nan=True
                )
            except (TypeError, ValueError):
                same = False
            if not same:
                raise ValueError(
                    f"p has the same name as the data column {p_name!r}; rename the pressure Series or pass column=..."
                )
        frame[p_name] = values
        units_map[p_name] = _pandas_units(p, p.name) if is_pandas(p) else None
    elif frame.index.name is not None:
        p_name = frame.index.name
        frame = frame.reset_index()
    else:
        raise ValueError("Give the pressure with p=: the name of a column, or the values")

    # The plotted column
    if column is None:
        others = [c for c in frame.columns if c != p_name]
        if len(others) != 1:
            raise ValueError(f"The DataFrame has several columns {others}; name the plotted one with column=...")
        column = others[0]
    elif column not in frame.columns:
        raise ValueError(f"Column {column!r} not found; available columns are {list(frame.columns)}")

    values = frame[column].to_numpy(dtype=float)
    pressure = pressure_hpa(frame[p_name].to_numpy(dtype=float), units_map.get(p_name), p_units)
    found = units_map.get(column)
    if kind == "temperature":
        values = to_celsius(values, found, units)
        value_units = "celsius"
    elif kind == "relative_humidity":
        # relative_humidity_units override the metadata, often wrong for humidities
        values = relative_humidity_to_percent(values, units or found)
        value_units = "%"
    else:
        value_units = found or units

    frame[column] = values
    frame[p_name] = pressure
    if dropna:
        frame = frame[np.isfinite(values) & np.isfinite(pressure)]
    frame = frame.sort_values(p_name, ascending=False, kind="stable").set_index(p_name)
    units_map.update({column: value_units, p_name: "hPa"})
    frame.attrs = {**data.attrs, "units": {k: v for k, v in units_map.items() if v is not None}}
    return frame, column, p_name


def _units_mapping(data):
    """The ``attrs["units"]`` of a pandas object as a mapping from column names."""
    units = data.attrs.get("units")
    if isinstance(units, dict):
        return dict(units)
    if isinstance(units, str) and type(data).__name__ == "Series":
        return {data.name: units}
    return {}


def _units(obj):
    return str(getattr(obj, "attrs", {}).get("units", "")).strip()


def _key(units):
    return str(units).replace(" ", "").lower()


def convert(values, source, target):
    """
    Convert ``values`` from ``source`` to ``target`` units with pint.

    Used for the units missing from the tables of this module (e.g. ``degF``,
    ``mph``, ``g kg-1``). Raises a :class:`ValueError` when the units are
    unknown or incompatible.
    """
    from earthkit.plots.metadata.units import convert as _convert

    try:
        return np.asarray(_convert(np.asarray(values, dtype=float), source, target), dtype=float)
    except Exception as exc:  # pint raises various errors for unknown units
        raise ValueError(f"Cannot convert {source!r} to {target!r}") from exc


def source_units(found, units, default):
    """
    The units of input data, following the ``units`` rule of the diagrams.

    For data with units metadata (``found``), the metadata give the units of
    the data and ``units`` is a conversion target. For data without, ``units``
    gives the units of the data, defaulting to ``default``.

    Returns
    -------
    units : str
        The units of the data.
    from_metadata : bool
        Whether they come from the metadata.
    """
    if found:
        return found, True
    return (units if units is not None else default), False


def to_target(values, found, units):
    """
    Values in ``units``, following the ``units`` rule (see :func:`source_units`).

    Values with units metadata (``found``) are converted to ``units`` when
    given; values without are taken to be in ``units`` already.
    """
    if found and units is not None:
        try:
            return convert(values, found, units)
        except ValueError:
            raise ValueError(
                f"Cannot convert the data from {found!r} (their units metadata) to units={units!r}"
            ) from None
    return np.asarray(values, dtype=float)


def _fix_hint(from_metadata, argument):
    return (
        "Check the units attribute of the data." if from_metadata else f"Pass {argument} (or set the units attribute)."
    )


#: Pressures above this (hPa) are taken to be mislabelled Pa.
_MAX_PLAUSIBLE_HPA = 1500.0
#: Temperatures above this (°C) are taken to be mislabelled kelvin.
_MAX_PLAUSIBLE_CELSIUS = 100.0


def _warn_implausible(message):
    """Emit a UserWarning attributed to the first caller outside earthkit.plots."""
    level = 1
    frame = sys._getframe(1)
    while frame is not None and frame.f_globals.get("__name__", "").startswith("earthkit.plots"):
        frame = frame.f_back
        level += 1
    warnings.warn(message, UserWarning, stacklevel=level + 1)


def pressure_to_hpa(p, units="hPa", from_metadata=False):
    """
    Convert pressure values in ``units`` to hPa.

    Units other than hPa, Pa and kPa (and their spellings) are converted with
    pint, e.g. ``"millibars"``. Warns, without altering the values, when the
    result exceeds 1500 hPa, which usually means the units were not given as
    Pa; ``from_metadata`` says whether ``units`` come from the data's
    metadata, to word the warning.
    """
    key = _key(units)
    if key in _PRESSURE_FACTORS:
        hpa = np.asarray(p, dtype=float) * _PRESSURE_FACTORS[key]
    else:
        try:
            hpa = convert(p, units, "hPa")
        except ValueError:
            raise ValueError(
                f"Unsupported pressure units {units!r}; expected pressure units such as hPa or Pa"
            ) from None
    finite = hpa[np.isfinite(hpa)]
    if finite.size and finite.max() > _MAX_PLAUSIBLE_HPA:
        _warn_implausible(
            f"Pressures up to {finite.max():.0f} hPa are implausible; are they in Pa? "
            + _fix_hint(from_metadata, "p_units='Pa'")
        )
    return hpa


def temperature_to_celsius(t, units="celsius", from_metadata=False):
    """
    Convert temperature values in ``units`` to °C.

    Units other than K and °C (and their spellings) are converted with pint,
    e.g. ``"degF"``. Warns, without altering the values, when the result
    exceeds 100 °C, which usually means the units were not given as K;
    ``from_metadata`` says whether ``units`` come from the data's metadata,
    to word the warning.
    """
    key = _key(units)
    if key in _TEMPERATURE_OFFSETS:
        celsius = np.asarray(t, dtype=float) + _TEMPERATURE_OFFSETS[key]
    else:
        try:
            celsius = convert(t, units, "celsius")
        except ValueError:
            raise ValueError(
                f"Unsupported temperature units {units!r}; expected temperature units such as K or celsius"
            ) from None
    finite = celsius[np.isfinite(celsius)]
    if finite.size and finite.max() > _MAX_PLAUSIBLE_CELSIUS:
        _warn_implausible(
            f"Temperatures up to {finite.max():.0f} °C are implausible; are they in kelvin? "
            + _fix_hint(from_metadata, "units='K'")
        )
    return celsius


def check_target(units, to_base, kind, argument="units"):
    """
    Check that the conversion target ``units`` are ``kind`` units (e.g. temperature).

    ``to_base`` converts values in some units to the base units of ``kind``
    (e.g. :func:`temperature_to_celsius`). ``None`` passes.
    """
    if units is None:
        return
    try:
        to_base(np.zeros(1), units)
    except ValueError:
        raise ValueError(
            f"{argument}={units!r} are not {kind} units. The data have units metadata, so {argument} "
            "is the units to convert them to."
        ) from None


def check_temperature_target(units, argument="units"):
    """Check that ``units`` are temperature units (see :func:`check_target`)."""
    check_target(units, temperature_to_celsius, "temperature", argument)


def check_pressure_target(units, argument="p_units"):
    """Check that ``units`` are pressure units (see :func:`check_target`)."""
    check_target(units, pressure_to_hpa, "pressure", argument)


def to_celsius(values, found, units):
    """
    Temperatures in °C, following the ``units`` rule (see :func:`source_units`).

    ``found`` are the units in the metadata of the data (``None`` or empty when
    there are none) and ``units`` those given by the caller.
    """
    source, from_metadata = source_units(found, units, "celsius")
    if from_metadata:
        check_temperature_target(units)
    return temperature_to_celsius(values, source, from_metadata=from_metadata)


def pressure_hpa(values, found, p_units):
    """Pressures in hPa, following the ``units`` rule (see :func:`to_celsius`)."""
    source, from_metadata = source_units(found, p_units, "hPa")
    if from_metadata:
        check_pressure_target(p_units)
    return pressure_to_hpa(values, source, from_metadata=from_metadata)


_RH_PERCENT_UNITS = {"%", "percent", "pct"}
_RH_FRACTION_UNITS = {"1", "", "fraction", "dimensionless", "0-1"}


def relative_humidity_to_percent(values, units=None):
    """
    Convert relative humidity values in ``units`` to percent.

    ``units`` of ``None`` means percent. Percent (``"%"``, ``"percent"``,
    ``"pct"``) is returned unchanged, fractions (``"1"``, ``""``,
    ``"fraction"``, ``"dimensionless"``, ``"0-1"``) are multiplied by 100;
    spellings are case- and space-insensitive. Any other units raise a
    ``ValueError``.

    Warns, without altering the values, when values taken as percent are all
    at most 1 (and not all zero), which usually means they are fractions.
    """
    values = np.asarray(values, dtype=float)
    if units is None:
        key = "%"
    else:
        key = str(units).replace(" ", "").lower()
    if key in _RH_FRACTION_UNITS:
        return values * 100.0
    if key not in _RH_PERCENT_UNITS:
        raise ValueError(
            f"Unsupported relative humidity units {units!r}; expected '%' (also 'percent', 'pct') "
            "or a fraction ('1', 'fraction', 'dimensionless', '0-1')"
        )
    finite = values[np.isfinite(values)]
    if finite.size and finite.max() <= 1.0 and finite.max() > 0.0:
        _warn_implausible(
            "Relative humidity values are all <= 1 %; are they fractions? "
            "Set the units to '1' (relative_humidity_units='1' or the units attribute)."
        )
    return values


def find_pressure_coord(data):
    """
    Find the name of the pressure coordinate of an xarray object.

    A coordinate is recognised by its units (Pa, hPa, ...) or by its name.

    Raises
    ------
    ValueError
        If no pressure coordinate is found.
    """
    candidates = list(data.dims) + [c for c in data.coords if c not in data.dims]
    for name in candidates:
        if name in data.coords and _units(data.coords[name]).replace(" ", "").lower() in _PRESSURE_FACTORS:
            return name
    for name in PRESSURE_NAMES:
        if name in data.coords:
            return name
    raise ValueError(
        f"Could not find a pressure coordinate in {list(data.coords)}; pass the pressure explicitly with p=..."
    )


def pressure_units(data, name, default="hPa"):
    """
    Units of the pressure coordinate ``name``, and whether they come from its metadata.

    Taken from its ``units`` attribute; when unset, ``isobaricInPa`` and ``plev``
    (CF/CMIP) are taken as Pa and any other name as ``default``.
    """
    units = _units(data.coords[name])
    if units:
        return units, True
    # GRIB-style names imply the units
    return ("Pa" if name in ("isobaricInPa", "plev") else default), False


def extract(data, p=None, kind="temperature", units=None, p_units="hPa", column=None, dropna=True):
    """
    Extract a profile as numpy arrays in diagram units.

    Parameters
    ----------
    data : xarray.DataArray or array-like
        The profile values.
    p : xarray.DataArray or array-like, optional
        Pressure of the profile. Taken from the pressure coordinate of ``data``
        when not given.
    kind : {"temperature", "specific_humidity", "relative_humidity", "raw"}
        How the values are converted: temperatures to °C; humidities are
        returned as they are.
    units : str, optional
        Follows the ``units`` rule of the diagrams (see :func:`source_units`):
        for data with units metadata (the ``units`` attribute of xarray
        objects, ``attrs["units"]`` of pandas objects), the units to convert
        them to, checked to be temperature units as temperatures are returned
        in °C; for data without, their units, temperatures defaulting to °C.
        Implausible magnitudes (above 100 °C) trigger a warning. For relative
        humidities, the units of the values (default %), overriding the metadata.
    p_units : str
        Units of the pressure when it has no units metadata (a plain array, or a
        pressure coordinate without a ``units`` attribute), else the units to
        convert it to, checked to be pressure units. Default hPa; pressures
        above 1500 hPa trigger a warning.
    column : str, optional
        For a pandas DataFrame, the column holding the values; ``p`` may then
        be a column name too. See :func:`pandas_profile`.
    dropna : bool
        Drop the levels where the value or the pressure is missing (default),
        whatever the type of ``data``. Callers combining several profiles
        disable it and drop the levels jointly with :func:`joint_finite`.

    Returns
    -------
    values, p : numpy.ndarray
        The values and the pressure (hPa), ordered from the bottom up.
    """
    if is_pandas(data) and (column is not None or isinstance(p, str) or type(data).__name__ == "DataFrame"):
        frame, column, _ = pandas_profile(
            data,
            column=column,
            p=p,
            kind=kind if kind in ("temperature", "relative_humidity") else "raw",
            units=units,
            p_units=p_units,
            dropna=dropna,
        )
        return frame[column].to_numpy(dtype=float), frame.index.to_numpy(dtype=float)

    if is_xarray(data):
        if p is None:
            name = find_pressure_coord(data)
            coord_units, from_metadata = pressure_units(data, name, default=p_units)
            if from_metadata:
                check_pressure_target(p_units)
            p_hpa = pressure_to_hpa(data.coords[name].values, coord_units, from_metadata=from_metadata)
            values = data.transpose(name, ...).values if data.ndim > 1 else data.values
        else:
            values = data.values
            p_hpa = _pressure_values(p, p_units)
    else:
        if p is None:
            raise ValueError("p must be given when the profile is not an xarray object")
        values = np.asarray(data, dtype=float)
        p_hpa = _pressure_values(p, p_units)
    found = _object_units(data)

    values = np.asarray(values, dtype=float)
    p_hpa = np.asarray(p_hpa, dtype=float)
    if values.ndim != 1 or values.shape != p_hpa.shape:
        raise ValueError(
            f"Expected a 1-D profile with one value per pressure level; got values {values.shape}, p {p_hpa.shape}"
        )

    if kind == "temperature":
        values = to_celsius(values, found, units)
    elif kind == "relative_humidity":
        # relative_humidity_units override the metadata, often wrong for humidities
        values = relative_humidity_to_percent(values, units or found)

    if dropna:
        p_hpa, values = joint_finite(p_hpa, values)
    order = np.argsort(-p_hpa, kind="stable")
    return values[order], p_hpa[order]


def joint_finite(p, *arrays):
    """
    Drop the levels where the pressure or any of the ``arrays`` is not finite.

    Returns ``(p, *arrays)`` restricted to the levels where all are finite.
    """
    p = np.asarray(p, dtype=float)
    arrays = [np.asarray(a, dtype=float) for a in arrays]
    ok = np.isfinite(p)
    for a in arrays:
        ok &= np.isfinite(a)
    return (p[ok], *(a[ok] for a in arrays))


def same_levels(p_a, p_b):
    """Whether two pressure arrays are the same, levels missing in both (NaN) included."""
    p_a, p_b = np.asarray(p_a, dtype=float), np.asarray(p_b, dtype=float)
    return p_a.shape == p_b.shape and bool(np.allclose(p_a, p_b, equal_nan=True))


def extract_pair(a, b, *, names=("lower", "upper"), kw_a=None, kw_b=None, **kw):
    """
    Extract two profiles on the same pressure levels, dropping levels where either is missing.

    ``kw`` are passed to :func:`extract` for both, updated by ``kw_a`` and
    ``kw_b`` for each. Returns ``(p, values_a, values_b)``, pressure in hPa,
    from the bottom up. Raises a :class:`ValueError` naming ``names`` if the
    pressure levels of the two differ.
    """
    kw = {**kw, "dropna": False}
    values_a, p_a = extract(a, **{**kw, **(kw_a or {})})
    values_b, p_b = extract(b, **{**kw, **(kw_b or {})})
    if not same_levels(p_a, p_b):
        raise ValueError(f"{names[0]} and {names[1]} must be on the same pressure levels")
    return joint_finite(p_a, values_a, values_b)


def _pressure_values(p, p_units):
    values = p.values if is_xarray(p) else p.to_numpy(dtype=float) if is_pandas(p) else p
    return pressure_hpa(values, _object_units(p), p_units)


def dewpoint_from_specific_humidity(q, p):
    """Dewpoint (°C) from specific humidity (kg/kg) and pressure (hPa)."""
    from earthkit.plots.thermodynamic.transforms import thermo_backend

    with np.errstate(all="ignore"):
        return thermo_backend().dewpoint_from_specific_humidity(q, p * 100.0) - T_C2K


def dewpoint_from_relative_humidity(t, r):
    """Dewpoint (°C) from temperature (°C) and relative humidity (%)."""
    from earthkit.plots.thermodynamic.transforms import thermo_backend

    with np.errstate(all="ignore"):
        return thermo_backend().dewpoint_from_relative_humidity(t + T_C2K, r) - T_C2K


#: Conversion factor from m/s to knots.
KNOTS_PER_MS = 3600.0 / 1852.0


_MS_ALIASES = {
    "m/s", "ms-1", "ms**-1", "ms^-1", "m.s-1", "m.s**-1", "m.s^-1", "m/sec",
    "meter/second", "meters/second", "metre/second", "metres/second",
}  # fmt: skip
_KNOTS_ALIASES = {"knots", "knot", "kt", "kts", "kn"}


def normalise_wind_units(units):
    """
    The canonical spelling (``"m/s"`` or ``"knots"``) of wind units.

    Common spellings (``"m s-1"``, ``"m s**-1"``, ``"kt"``, ...) are accepted.
    """
    key = str(units).replace(" ", "").lower()
    if key in _MS_ALIASES:
        return "m/s"
    if key in _KNOTS_ALIASES:
        return "knots"
    raise ValueError(
        f"Unsupported wind units {units!r}; expected 'm/s' (also 'm s-1', 'm s**-1', 'm s^-1', ...) "
        "or 'knots' (also 'kt', 'kts', 'kn')."
    )


def _wind_sources(found, units):
    """
    Units of each wind input, following the ``units`` rule (see :func:`source_units`).

    ``found`` holds the units in the metadata of each input (``None`` or empty
    when unknown). An input without metadata is in ``units`` if given, else in
    the units of the other inputs (e.g. a ``v`` with no units beside a ``u`` in
    knots), else in m/s. ``units`` given with metadata are a conversion target,
    and are checked to be speed units.
    """
    known = [f for f in found if f]
    if known and units is not None:
        try:
            wind_to(np.zeros(1), units)
        except ValueError:
            raise ValueError(
                f"units={units!r} are not speed units. The data have units metadata, so units is "
                "the units to convert them to."
            ) from None
    default = units if units is not None else known[0] if known else "m/s"
    return [(f, True) if f else (default, False) for f in found]


def wind_to(values, units, knots=False, from_metadata=False):
    """
    Convert wind speeds or components in ``units`` to m/s, or knots if ``knots``.

    m/s and knots (in their usual spellings) are converted exactly, any other
    speed units (e.g. ``"km/h"``, ``"mph"``) with pint.
    """
    values = np.asarray(values, dtype=float)
    target = "knots" if knots else "m/s"
    try:
        source = normalise_wind_units(units)
    except ValueError:
        try:
            ms = convert(values, units, "m/s")
        except ValueError:
            hint = " Check the units attribute of the data." if from_metadata else " Pass units=... with speed units."
            raise ValueError(
                f"Unsupported wind units {units!r}; expected speed units such as 'm/s' or 'knots' "
                f"(also 'kt', 'm s-1', ...).{hint}"
            ) from None
        return ms * KNOTS_PER_MS if knots else ms
    if source == target:
        return values
    return values * KNOTS_PER_MS if knots else values / KNOTS_PER_MS


def _object_units(obj):
    """Units of a profile input (xarray object, pandas Series, or plain values) from its metadata, or None."""
    if obj is None or isinstance(obj, str) or type(obj).__name__ == "DataFrame":
        return None
    if is_pandas(obj):
        return _pandas_units(obj, getattr(obj, "name", None)) or None
    return _units(obj) or None


def pandas_wind(
    data, u=None, v=None, p=None, speed=None, direction=None, p_units="hPa", units=None, knots=False, dropna=True
):
    """
    Prepare a wind profile from the columns of a DataFrame.

    The returned DataFrame keeps all the columns of ``data`` (e.g. the constant
    latitude and longitude of a station, for titles), with the wind
    components in columns ``u`` and ``v``, indexed by pressure (hPa).

    Parameters
    ----------
    data : pandas.DataFrame
        The profile.
    u, v, speed, direction : str or array-like, optional
        The wind components, or the speed and meteorological direction
        (degrees, the direction the wind blows from): names of columns, or values.
    p : str or array-like, optional
        The pressure: the name of a column, or the values. Defaults to the
        index of ``data`` when it is named.
    p_units : str
        Units of the pressure when ``attrs["units"]`` does not give them. Default hPa.
    units : str, optional
        For wind without units metadata, its units: 'm/s' (default) or 'knots'
        (common spellings such as 'm s-1' and 'kt' are accepted), or other speed
        units such as 'km/h'. For wind with units metadata, the units to convert
        it to, which must be speed units: the components are returned in m/s or
        knots (see ``knots``) whatever they are.
    knots : bool
        Return the components in knots rather than m/s.
    dropna : bool
        Drop the levels where ``u``, ``v`` or the pressure is missing (default).

    Returns
    -------
    pandas.DataFrame
    """
    units_map = _units_mapping(data)
    frame = data.copy()

    if isinstance(p, str):
        if p == frame.index.name and p not in frame.columns:
            frame = frame.reset_index()
        elif p not in frame.columns:
            raise ValueError(f"Pressure column {p!r} not found; available columns are {list(frame.columns)}")
        p_name = p
    elif p is not None:
        p_name = getattr(p, "name", None) or PRESSURE_COLUMN
        frame[p_name] = p.to_numpy() if is_pandas(p) else np.asarray(p, dtype=float)
    elif frame.index.name is not None:
        p_name = frame.index.name
        frame = frame.reset_index()
    else:
        raise ValueError("Give the pressure with p=: the name of a column, or the values")

    def _values(spec, role):
        if isinstance(spec, str):
            if spec not in frame.columns:
                raise ValueError(
                    f"Column {spec!r} given for {role} not found; available columns are {list(frame.columns)}"
                )
            return frame[spec].to_numpy(dtype=float)
        values = spec.to_numpy(dtype=float) if is_pandas(spec) else np.asarray(spec, dtype=float)
        if values.shape != (len(frame),):
            raise ValueError(f"{role} has {values.size} values but the profile has {len(frame)}")
        return values

    single = len(data.columns) == 1 if hasattr(data, "columns") else True

    def _spec_units(spec):
        if isinstance(spec, str):
            return units_from_attrs(data.attrs, spec, single=single)
        return _object_units(spec)

    if u is not None and v is not None:
        (u_units, u_meta), (v_units, v_meta) = _wind_sources([_spec_units(u), _spec_units(v)], units)
        u_values = wind_to(_values(u, "u"), u_units, knots, from_metadata=u_meta)
        v_values = wind_to(_values(v, "v"), v_units, knots, from_metadata=v_meta)
    elif speed is not None and direction is not None:
        ((speed_units, speed_meta),) = _wind_sources([_spec_units(speed)], units)
        wind = wind_backend()

        speed_values = wind_to(_values(speed, "speed"), speed_units, knots, from_metadata=speed_meta)
        u_values, v_values = wind.polar_to_xy(speed_values, _values(direction, "direction"))
    else:
        raise ValueError("Provide u and v, or speed and direction")

    frame["u"] = np.asarray(u_values, dtype=float)
    frame["v"] = np.asarray(v_values, dtype=float)
    p_found = units_map.get(p_name) or (_object_units(p) if p is not None and not isinstance(p, str) else None)
    frame[p_name] = pressure_hpa(frame[p_name].to_numpy(dtype=float), p_found, p_units)
    if dropna:
        ok = np.isfinite(frame[[p_name, "u", "v"]].to_numpy(dtype=float)).all(axis=1)
        frame = frame[ok]
    frame = frame.set_index(p_name)
    wind_units = "knots" if knots else "m/s"
    units_map.update({"u": wind_units, "v": wind_units, p_name: "hPa"})
    frame.attrs = {**data.attrs, "units": units_map}
    return frame


def wind_components(u=None, v=None, p=None, speed=None, direction=None, p_units="hPa", units=None, knots=True):
    """
    Extract a wind profile as ``(u, v, p)`` arrays for :meth:`matplotlib.axes.Axes.barbs`.

    Parameters
    ----------
    u, v : xarray.DataArray or array-like, optional
        Wind components.
    p : xarray.DataArray or array-like, optional
        Pressure of the profile, required for plain arrays.
    speed, direction : xarray.DataArray or array-like, optional
        Wind speed and meteorological direction (degrees, the direction the
        wind blows from), used instead of ``u`` and ``v``.
    p_units : str
        Units of ``p`` when it is a plain array. Default hPa.
    units : str, optional
        For wind without units metadata, its units: 'm/s' (default) or 'knots'
        (common spellings such as 'm s-1' and 'kt' are accepted), or other speed
        units such as 'km/h'. For wind with units metadata, the units to convert
        it to, which must be speed units: the components are returned in m/s or
        knots (see ``knots``) whatever they are.
    knots : bool
        Return the components in knots (as usual for barbs) rather than m/s.

    Returns
    -------
    u, v, p : numpy.ndarray
        The components and the pressure (hPa), ordered from the bottom up.
    """
    if u is not None and v is not None:
        (u_units, u_meta), (v_units, v_meta) = _wind_sources([_object_units(u), _object_units(v)], units)
        u, p_hpa = extract(u, p=p, kind="raw", p_units=p_units, dropna=False)
        v, p_v = extract(v, p=p, kind="raw", p_units=p_units, dropna=False)
        u = wind_to(u, u_units, knots, from_metadata=u_meta)
        v = wind_to(v, v_units, knots, from_metadata=v_meta)
    elif speed is not None and direction is not None:
        ((speed_units, speed_meta),) = _wind_sources([_object_units(speed)], units)
        wind = wind_backend()

        speed, p_hpa = extract(speed, p=p, kind="raw", p_units=p_units, dropna=False)
        direction, p_v = extract(direction, p=p, kind="raw", p_units=p_units, dropna=False)
        speed = wind_to(speed, speed_units, knots, from_metadata=speed_meta)
        u, v = wind.polar_to_xy(speed, direction)
    else:
        raise ValueError("Provide u and v, or speed and direction")
    if not same_levels(p_hpa, p_v):
        raise ValueError("The wind components must be on the same pressure levels")

    p_hpa, u, v = joint_finite(p_hpa, u, v)
    return u, v, p_hpa


def wind_profile(data=None, u=None, v=None, p=None, speed=None, direction=None, p_units="hPa", units=None, knots=True):
    """
    Extract a wind profile as ``(u, v, p)`` arrays, from a DataFrame or from arrays.

    With ``data``, a pandas DataFrame, ``u``, ``v`` (or ``speed``,
    ``direction``) and ``p`` name its columns or give values, see
    :func:`pandas_wind`; else they are the profiles, see
    :func:`wind_components`. The components are returned in knots if
    ``knots``, else in m/s, and the pressure in hPa, from the bottom up.
    """
    if data is None:
        if type(u).__name__ == "DataFrame" or type(speed).__name__ == "DataFrame":
            raise TypeError(
                "Give a DataFrame as data=df, with its wind columns named by u= and v= "
                "(or speed= and direction=), and the pressure by p="
            )
        return wind_components(
            u=u, v=v, p=p, speed=speed, direction=direction, p_units=p_units, units=units, knots=knots
        )
    if type(data).__name__ != "DataFrame":
        raise TypeError("data must be a pandas DataFrame, with the wind components given as column names")
    frame = pandas_wind(
        data, u=u, v=v, p=p, speed=speed, direction=direction, p_units=p_units, units=units, knots=knots
    )
    p_hpa = frame.index.to_numpy(dtype=float)
    order = np.argsort(-p_hpa, kind="stable")
    return frame["u"].to_numpy(dtype=float)[order], frame["v"].to_numpy(dtype=float)[order], p_hpa[order]
