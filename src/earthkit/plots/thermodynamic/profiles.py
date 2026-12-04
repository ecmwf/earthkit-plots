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
        Units of the values. Read from ``attrs["units"]`` when not given;
        temperatures default to °C; values above 100 °C trigger a warning.
    p_units : str
        Units of the pressure when ``attrs["units"]`` does not give them. Default hPa;
        pressures above 1500 hPa trigger a warning.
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
        units_map[p_name] = (_pandas_units(p, p.name) if is_pandas(p) else None) or p_units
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
    pressure = pressure_to_hpa(frame[p_name].to_numpy(dtype=float), units_map.get(p_name) or p_units)
    value_units = units or units_map.get(column)
    if kind == "temperature":
        values = temperature_to_celsius(values, value_units or "celsius")
        value_units = "celsius"
    elif kind == "relative_humidity":
        values = relative_humidity_to_percent(values, value_units)
        value_units = "%"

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


def pressure_to_hpa(p, units="hPa"):
    """
    Convert pressure values in ``units`` to hPa.

    Warns, without altering the values, when the result exceeds 1500 hPa,
    which usually means the units were not given as Pa.
    """
    key = str(units).replace(" ", "").lower()
    if key not in _PRESSURE_FACTORS:
        raise ValueError(f"Unsupported pressure units {units!r}; expected one of hPa, Pa, kPa")
    hpa = np.asarray(p, dtype=float) * _PRESSURE_FACTORS[key]
    finite = hpa[np.isfinite(hpa)]
    if finite.size and finite.max() > _MAX_PLAUSIBLE_HPA:
        _warn_implausible(
            f"Pressures up to {finite.max():.0f} hPa are implausible; are they in Pa? "
            "Pass p_units='Pa' (or set the units attribute)."
        )
    return hpa


def temperature_to_celsius(t, units="celsius"):
    """
    Convert temperature values in ``units`` to °C.

    Warns, without altering the values, when the result exceeds 100 °C,
    which usually means the units were not given as K.
    """
    key = str(units).replace(" ", "").lower()
    if key not in _TEMPERATURE_OFFSETS:
        raise ValueError(f"Unsupported temperature units {units!r}; expected K or celsius")
    celsius = np.asarray(t, dtype=float) + _TEMPERATURE_OFFSETS[key]
    finite = celsius[np.isfinite(celsius)]
    if finite.size and finite.max() > _MAX_PLAUSIBLE_CELSIUS:
        _warn_implausible(
            f"Temperatures up to {finite.max():.0f} °C are implausible; are they in kelvin? "
            "Pass units='K' (or set the units attribute)."
        )
    return celsius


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


def pressure_units(data, name):
    """
    Units of the pressure coordinate ``name``.

    Taken from its ``units`` attribute; when unset, ``isobaricInPa`` and ``plev``
    (CF/CMIP) are taken as Pa and any other name as hPa.
    """
    units = _units(data.coords[name])
    if units:
        return units
    # GRIB-style names imply the units
    return "Pa" if name in ("isobaricInPa", "plev") else "hPa"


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
        Units of ``data``. Read from the ``units`` attribute of xarray objects;
        for plain arrays temperatures default to °C and relative humidities
        to %. Implausible magnitudes
        (above 100 °C) trigger a warning.
    p_units : str
        Units of ``p`` when it is a plain array. Default hPa; pressures above
        1500 hPa trigger a warning.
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
            p_hpa = pressure_to_hpa(data.coords[name].values, pressure_units(data, name))
            values = data.transpose(name, ...).values if data.ndim > 1 else data.values
        else:
            values = data.values
            p_hpa = _pressure_values(p, p_units)
        units = units or _units(data) or None
    else:
        if p is None:
            raise ValueError("p must be given when the profile is not an xarray object")
        if units is None and kind == "relative_humidity" and is_pandas(data):
            units = _pandas_units(data, data.name)
        values = np.asarray(data, dtype=float)
        p_hpa = _pressure_values(p, p_units)

    values = np.asarray(values, dtype=float)
    p_hpa = np.asarray(p_hpa, dtype=float)
    if values.ndim != 1 or values.shape != p_hpa.shape:
        raise ValueError(
            f"Expected a 1-D profile with one value per pressure level; got values {values.shape}, p {p_hpa.shape}"
        )

    if kind == "temperature":
        values = temperature_to_celsius(values, units or "celsius")
    elif kind == "relative_humidity":
        values = relative_humidity_to_percent(values, units)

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
    if is_xarray(p):
        return pressure_to_hpa(p.values, _units(p) or p_units)
    return pressure_to_hpa(p, p_units)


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
        "or 'knots' (also 'kt', 'kts', 'kn'). Pass units=... to override the units found in the data."
    )


def _wind_units(*found, units=None):
    """
    Units of the input wind: ``units`` if given, else the metadata ``found``, else m/s.

    ``found`` holds the units of the wind inputs (``None`` or empty when unknown).
    They must agree once normalised.
    """
    if units:
        return normalise_wind_units(units)
    normalised = {normalise_wind_units(u) for u in found if u}
    if len(normalised) > 1:
        raise ValueError(
            f"The wind components have different units ({', '.join(str(u) for u in found if u)}); "
            "pass units=... to say which units to use"
        )
    return normalised.pop() if normalised else "m/s"


def _object_units(obj):
    """Units of a wind input (xarray or pandas object, or plain values) from its metadata, or None."""
    if obj is None or isinstance(obj, str):
        return None
    if is_pandas(obj):
        return _pandas_units(obj, getattr(obj, "name", None)) or None
    return _units(obj) or None


def _convert_wind(u, v, units, knots):
    units = normalise_wind_units(units)
    if knots and units == "m/s":
        return u * KNOTS_PER_MS, v * KNOTS_PER_MS
    if not knots and units == "knots":
        return u / KNOTS_PER_MS, v / KNOTS_PER_MS
    return u, v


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
    units : {"m/s", "knots"}, optional
        Units of the input wind (not a conversion target): 'm/s' or 'knots' (common
        spellings such as 'm s-1' and 'kt' are accepted). Default: read from the
        data's metadata, else m/s.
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
        units = _wind_units(_spec_units(u), _spec_units(v), units=units)
        u_values, v_values = _values(u, "u"), _values(v, "v")
    elif speed is not None and direction is not None:
        units = _wind_units(_spec_units(speed), units=units)
        wind = wind_backend()

        u_values, v_values = wind.polar_to_xy(_values(speed, "speed"), _values(direction, "direction"))
    else:
        raise ValueError("Provide u and v, or speed and direction")
    u_values, v_values = _convert_wind(np.asarray(u_values), np.asarray(v_values), units, knots)

    frame["u"] = u_values
    frame["v"] = v_values
    frame[p_name] = pressure_to_hpa(frame[p_name].to_numpy(dtype=float), units_map.get(p_name) or p_units)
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
    units : {"m/s", "knots"}, optional
        Units of the input wind (not a conversion target): 'm/s' or 'knots' (common
        spellings such as 'm s-1' and 'kt' are accepted). Default: read from the
        data's metadata, else m/s.
    knots : bool
        Return the components in knots (as usual for barbs) rather than m/s.

    Returns
    -------
    u, v, p : numpy.ndarray
        The components and the pressure (hPa), ordered from the bottom up.
    """
    if u is not None and v is not None:
        units = _wind_units(_object_units(u), _object_units(v), units=units)
        u, p_hpa = extract(u, p=p, kind="raw", p_units=p_units, dropna=False)
        v, p_v = extract(v, p=p, kind="raw", p_units=p_units, dropna=False)
    elif speed is not None and direction is not None:
        units = _wind_units(_object_units(speed), units=units)
        wind = wind_backend()

        speed, p_hpa = extract(speed, p=p, kind="raw", p_units=p_units, dropna=False)
        direction, p_v = extract(direction, p=p, kind="raw", p_units=p_units, dropna=False)
        u, v = wind.polar_to_xy(speed, direction)
    else:
        raise ValueError("Provide u and v, or speed and direction")
    if not same_levels(p_hpa, p_v):
        raise ValueError("The wind components must be on the same pressure levels")

    p_hpa, u, v = joint_finite(p_hpa, u, v)
    u, v = _convert_wind(u, v, units, knots)
    return u, v, p_hpa
