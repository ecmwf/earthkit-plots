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

from earthkit.plots.metadata.formatters import TimeFormatter, format_month, time_range_start
from earthkit.plots.utils.string_utils import (
    list_to_human,
    magnitude_string_from_components,
)


class LocationInfo:
    """Container for location information with formatting support."""

    def __init__(self, city=None, country=None, lat=None, lon=None):
        self.city = city
        self.country = country
        self.lat = lat
        self.lon = lon

    def __str__(self):
        """Default string representation - city name or coordinates."""
        if self.city:
            return self.city
        elif self.lat is not None and self.lon is not None:
            return (
                f"{self.lat:.2f}°{'N' if self.lat >= 0 else 'S'}, {abs(self.lon):.2f}°{'E' if self.lon >= 0 else 'W'}"
            )
        else:
            return "Unknown location"


def get_location(data):
    """
    Get the nearest city name using reverse geocoding with fallback logic.

    Tries to find the nearest city with decreasing population thresholds:
    1. min_population=10000, distance <= 0.1 degrees
    2. min_population=5000, distance <= 0.1 degrees
    3. no min_population, distance <= 0.1 degrees
    4. If still > 0.1 degrees away, return lat/lon coordinates

    Parameters
    ----------
    data : earthkit.plots.sources.Source
        The data source containing coordinate information.

    Returns
    -------
    LocationInfo
        Location information with city, country, and coordinates.
    """
    try:
        import reverse_geocode
    except ImportError:
        raise ImportError("The reverse-geocode package is required to get the location.")

    # Extract coordinates from the data source
    # Try different ways to get lat/lon based on data source type
    lat, lon = None, None

    # Method 1: Try metadata access
    try:
        lat = data.metadata("latitude")
        lon = data.metadata("longitude")
    except (AttributeError, KeyError, ValueError, TypeError):
        pass

    # Method 2: Try coordinate values (take first/mean if arrays)
    if lat is None or lon is None:
        try:
            if hasattr(data, "y") and hasattr(data, "x"):
                y_vals = data.y.values
                x_vals = data.x.values
                if isinstance(y_vals, np.ndarray):
                    lat = float(np.mean(y_vals)) if y_vals.size > 1 else float(y_vals.flat[0])
                else:
                    lat = float(y_vals)
                if isinstance(x_vals, np.ndarray):
                    lon = float(np.mean(x_vals)) if x_vals.size > 1 else float(x_vals.flat[0])
                else:
                    lon = float(x_vals)
        except (AttributeError, ValueError, TypeError, IndexError):
            pass

    if lat is None or lon is None:
        return None

    def calculate_distance(lat1, lon1, lat2, lon2):
        """Calculate distance in degrees between two points."""
        return ((lat1 - lat2) ** 2 + (lon1 - lon2) ** 2) ** 0.5

    # Try with different population thresholds
    for min_pop in [10000, 5000, None]:
        try:
            if min_pop is not None:
                result = reverse_geocode.get((lat, lon), min_population=min_pop)
            else:
                result = reverse_geocode.get((lat, lon))

            if result:
                result_lat = float(result.get("lat", lat))
                result_lon = float(result.get("lon", lon))
                distance = calculate_distance(lat, lon, result_lat, result_lon)

                if distance <= 0.1:
                    return LocationInfo(
                        city=result.get("city", "Unknown city"),
                        country=result.get("country", "Unknown country"),
                        lat=lat,
                        lon=lon,
                    )
        except (ImportError, AttributeError, KeyError, ValueError, TypeError):
            continue

    # If no city found within 0.1 degrees, return coordinates
    return LocationInfo(lat=lat, lon=lon)


#: Default title for forecast plots.
DEFAULT_FORECAST_TITLE = (
    "{variable_name}\n"
    "Base time: {base_time:%H:%M} on {base_time:%Y-%m-%d}   "
    "Valid time: {valid_time:%H:%M} on {valid_time:%Y-%m-%d} (T+{lead_time})"
)

#: Default title for forecast plots of fields valid over a time range.
DEFAULT_FORECAST_RANGE_TITLE = (
    "{variable_name}\n"
    "Base time: {base_time:%H:%M} on {base_time:%Y-%m-%d}   "
    "Valid time: {valid_time:%H:%M} on {valid_time:%Y-%m-%d} (T+{start_lead_time} to T+{lead_time})"
)

#: Default title for analysis plots (with time).
DEFAULT_ANALYSIS_TITLE = "{variable_name} at {valid_time:%H:%M} on {valid_time:%Y-%m-%d}"

#: Default title when no time information is available.
DEFAULT_NO_TIME_TITLE = "{variable_name}"

#: Keys that are related to time.
TIME_KEYS = [
    "base_time",
    "valid_time",
    "lead_time",
    "start_lead_time",
    "time",
    "utc_offset",
    "time.valid_datetime",
    "time.base_datetime",
    "time.step",
]

#: Magic keys that can be used to extract metadata.
MAGIC_KEYS = {
    "variable_name": {
        "preference": ["long_name", "parameter.long_name", "standard_name", "name", "short_name", "parameter.variable"],
        "remove_underscores": True,
    },
    "short_name": {
        "preference": ["short_name", "parameter.variable", "name", "standard_name", "long_name"],
    },
    "location": {
        "function": get_location,
    },
    "ensemble_member": {
        "preference": [
            "ensemble_member",
            "realization",
            "number",
            "ensemble",
            "member",
        ],
    },
    "month": {
        "function": format_month,
    },
    "values": {
        "function": lambda data: data.y.values if data.y is not None else None,
    },
    "value": {
        "function": lambda data: data.y.values.flat[0] if data.y is not None and data.y.values is not None else None,
    },
}

#: Nice names for coordinate reference systems.
CRS_NAMES = {
    "PlateCarree": "Plate Carrée",
    "NorthPolarStereo": "North Polar Stereographic",
    "SouthPolarStereo": "South Polar Stereographic",
}


def default_label(data):
    """
    Get the default label type for a given data object (analysis or forecast).

    Parameters
    ----------
    data : earthkit.plots.sources.Source
        The data source to get the label for.
    """
    if data.metadata("type") == "an":
        format_string = DEFAULT_ANALYSIS_TITLE
    elif time_range_start(data) is not None:
        format_string = DEFAULT_FORECAST_RANGE_TITLE
    else:
        format_string = DEFAULT_FORECAST_TITLE
    return format_string


CHEM_NAME_KEYS = ["chemName", "parameter.chem_long_name", "GRIB_chemName"]
_MISSING_CHEM_VALUES = {"", "unknown", "missing"}


def _collapse(value):
    """Collapse a list/tuple of equal non-None values to one value, else None."""
    if isinstance(value, (list, tuple)):
        unique = {v for v in value if v is not None}
        return unique.pop() if len(unique) == 1 else None
    return value


def _chem_name(search):
    """Find a usable chemical constituent name via ``search``, or None."""
    for key in CHEM_NAME_KEYS:
        try:
            value = search(key, None)
        except Exception:
            continue
        value = _collapse(value)
        if not isinstance(value, str):
            continue
        value = value.strip()
        if value.lower() not in _MISSING_CHEM_VALUES:
            return value
    return None


def _append_chem_name(label, search):
    """Append " of {chemName}" to a variable name label if a chem name exists."""
    chem = _chem_name(search)
    if chem is None or chem.lower() in label.lower():
        return label
    if len(chem) > 1 and chem[1].islower():
        chem = chem[0].lower() + chem[1:]
    return f"{label} of {chem}"


WAVE_FREQUENCY_KEYS = ["parameter.wave_frequency", "wave_frequency"]
WAVE_DIRECTION_KEYS = ["parameter.wave_direction", "wave_direction"]


def _first_float(search, keys):
    """Return the first usable numeric value for ``keys`` via ``search``, or None."""
    for key in keys:
        try:
            value = _collapse(search(key, None))
            if value is None or isinstance(value, (str, bool)):
                continue
            value = float(value)
        except Exception:
            continue
        if value == value:  # not NaN
            return value
    return None


def _append_wave_spectra(label, search):
    """Append ", {f} Hz, {d}°" if both wave frequency and direction exist."""
    freq = _first_float(search, WAVE_FREQUENCY_KEYS)
    direction = _first_float(search, WAVE_DIRECTION_KEYS)
    if freq is None or direction is None:
        return label
    return f"{label}, {freq:g} Hz, {direction:g}\N{DEGREE SIGN}"


#: Keys giving the level type, and the values of those keys for numbered
#: layers (GRIB typeOfLevel / earthkit-data vertical.level_type).
LEVEL_TYPE_KEYS = ["typeOfLevel", "vertical.level_type"]
LAYER_LEVEL_TYPES = {"soilLayer", "soil_layer", "seaIceLayer", "sea_ice_layer"}


def _append_layer_level(label, search):
    """Append " level {n}" for numbered layer data, e.g. "Soil temperature level 2".

    In GRIB2, layered parameters such as soil or sea ice temperature are
    encoded once with the layer number in the level metadata, rather than as
    one parameter per level (e.g. "Soil temperature level 2" in GRIB1).
    """
    level_type = None
    for key in LEVEL_TYPE_KEYS:
        try:
            level_type = _collapse(search(key, None))
        except Exception:
            continue
        if level_type is not None:
            break
    if level_type not in LAYER_LEVEL_TYPES or "level" in label.lower():
        return label
    level = _first_float(search, ["level", "vertical.level"])
    if level is None:
        return label
    return f"{label} level {level:g}"


def extract(data, attr, default=None, issue_warnings=True, axis=None):
    """
    Extract an attribute from a data object.

    Parameters
    ----------
    data : earthkit.plots.sources.Source
        The data source to extract the label from.
    attr : str
        The attribute to extract.
    default : str, optional
        The default label to use if the attribute is not found.
    axis : str, optional
        The axis to extract the label from. If None, the label will be extracted
        from the general metadata of the data.
    """
    if attr in TIME_KEYS:
        # Map earthkit-data namespace keys to canonical TimeFormatter property names.
        _TIME_KEY_MAP = {
            "time.valid_datetime": "valid_time",
            "time.base_datetime": "base_time",
            "time.step": "lead_time",
        }
        handler_attr = _TIME_KEY_MAP.get(attr, attr)
        try:
            # Pass the source directly; TimeFormatter calls .datetime() itself.
            handler = TimeFormatter(data)
            dt_info = handler.times[0] if handler.times else {}
            # datetime() returns all-None when the source has no scalar/single
            # time coord — treat that as missing rather than returning None values.
            if not dt_info or not any(v is not None for v in dt_info.values()):
                label = default
            else:
                label = getattr(handler, handler_attr)
                if isinstance(label, list) and len(label) == 1:
                    label = label[0]
        except Exception:
            label = default

    else:
        if axis is not None:
            # Get the dimension object (e.g., data.x, data.y, data.z)
            dimension = getattr(data, axis)

            def search(x, default):
                # Use the dimension's metadata() method
                return dimension.metadata(x, default)

        elif hasattr(data, "metadata"):
            search = data.metadata
        else:
            data_key = [key for key in data.attrs["reduce_attrs"] if "reduce_dims" in data.attrs["reduce_attrs"][key]][
                0
            ]

            def search(x, default):
                return data.attrs["reduce_attrs"][data_key].get(x, default)

        candidates = [attr]
        remove_underscores = False
        if attr in MAGIC_KEYS:
            if "function" in MAGIC_KEYS[attr]:
                return MAGIC_KEYS[attr]["function"](data)
            else:
                candidates = MAGIC_KEYS[attr]["preference"] + candidates
                remove_underscores = MAGIC_KEYS[attr].get("remove_underscores", False)

        for item in candidates:
            label = search(item, default=None)
            if label is not None:
                break

        if isinstance(label, list):
            if data.is_vector() and len(label) == 2:
                label = magnitude_string_from_components(label[0], label[1])
            else:
                label = list_to_human(label)

        if remove_underscores:
            if isinstance(label, (list, tuple)):
                label = [lab.replace("_", " ") if isinstance(lab, str) else lab for lab in label]
            elif isinstance(label, str):
                label = label.replace("_", " ")

        if attr == "variable_name" and axis is None and isinstance(label, str) and label:
            label = _append_layer_level(label, search)
            label = _append_chem_name(label, search)
            label = _append_wave_spectra(label, search)

    if label is None:
        label = default
    return label
