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


def list_to_human(iterable, conjunction="and", oxford_comma=False):
    """
    Convert an iterable to a human-readable string.

    Parameters
    ----------
    iterable : list or tuple
        The list of strings to convert to a single natural language string.
    conjunction : str, optional
        The conjunction with which to join the last two elements of the list,
        for example "and" (default).
    oxford_comma : bool, optional
        If `True`, an "Oxford comma" will be added before the conjunction when
        there are three or more elements in the list. Default is `False`.

    Returns
    -------
    str

    Example
    -------
    >>> list_to_human(["sausage", "egg", "chips"])
    'sausage, egg and chips'
    """
    list_of_strs = [str(item) for item in iterable]

    if len(list_of_strs) > 2:
        list_of_strs = [", ".join(list_of_strs[:-1]), list_of_strs[-1]]
        if oxford_comma:
            list_of_strs[0] += ","

    return f" {conjunction} ".join(list_of_strs)


def split_camel_case(string):
    """
    Split a CamelCase string into its constituent words.

    Parameters
    ----------
    string : str
        The string to split by camel case words.

    Returns
    -------
    list

    Example
    -------
    >>> split_camel_case("ACamelCaseString")
    ['A', 'Camel', 'Case', 'String']
    """
    import re

    matches = re.finditer(
        ".+?(?:(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|$)",
        string,
    )
    return [m.group(0) for m in matches]


def magnitude_string_from_components(u_name, v_name):
    """
    Create a magnitude string from vector component names.

    Identifies and removes U/V component indicators from the names to extract
    the underlying physical quantity. Handles various naming conventions including
    both slugified (underscores) and regular (spaces/hyphens) formats.

    Parameters
    ----------
    u_name : str
        The name of the U component.
    v_name : str
        The name of the V component.

    Returns
    -------
    str
        The magnitude string with component indicators removed.

    Examples
    --------
    >>> magnitude_string_from_components("U component of wind", "V component of wind")
    'wind'
    >>> magnitude_string_from_components("u_component_of_wind", "v_component_of_wind")
    'wind'
    >>> magnitude_string_from_components(
    ...     "10m u-component of wind", "10m v-component of wind"
    ... )
    '10m wind'
    >>> magnitude_string_from_components(
    ...     "10m_u_component_of_wind", "10m_v_component_of_wind"
    ... )
    '10m wind'
    >>> magnitude_string_from_components("eastward_wind", "northward_wind")
    'wind'
    """
    import re

    if not u_name or not v_name:
        return "magnitude"

    # Convert to lowercase for comparison
    u_lower = u_name.lower()
    v_lower = v_name.lower()

    # Use [_\s-]+ to match any combination of underscores, spaces, or hyphens
    SEP = r"[_\s-]+"

    patterns = [
        # "U component of X" / "u_component_of_X" -> "X"
        # Also handles "X u component of Y" -> "X Y"
        (rf"(.+?){SEP}[uv]{SEP}component{SEP}of{SEP}(.+)", r"\1 \2"),
        # "u component of X" with no prefix -> "X"
        (rf"^[uv]{SEP}component{SEP}of{SEP}(.+)", r"\1"),
        # "X U component" / "X_u_component" -> "X"
        (rf"(.+?){SEP}[uv]{SEP}component$", r"\1"),
        # "X U Y component" -> "X Y", e.g. "100 metre U wind component" -> "100 metre wind"
        (rf"^(.*?){SEP}?\b[uv]{SEP}(.+?){SEP}component$", r"\1 \2"),
        # "eastward_X" / "northward_X" (with underscore/hyphen/space) -> "X"
        (rf"(?:eastward|northward){SEP}(.+)", r"\1"),
        # "eastwardX" / "northwardX" (no separator) -> "X"
        (r"^(?:eastward|northward)(.+)", r"\1"),
        # "X eastward" / "X northward" / "X_eastward" -> "X"
        (rf"(.+?){SEP}(?:eastward|northward)$", r"\1"),
        # "uX" / "vX" where X is digits (like u10, v10) -> "Xm wind"
        (r"^[uv](\d+)$", r"\1m wind"),
        # "Xu" / "Xv" where X is digits (like 10u, 10v) -> "Xm wind"
        (r"^(\d+)[uv]$", r"\1m wind"),
    ]

    magnitude = None
    for pattern, replacement in patterns:
        match_u = re.search(pattern, u_lower)
        match_v = re.search(pattern, v_lower)

        if match_u and match_v:
            # Extract the magnitude part from both components
            magnitude_u = re.sub(pattern, replacement, u_lower).strip()
            magnitude_v = re.sub(pattern, replacement, v_lower).strip()

            # Check if both give the same result
            if magnitude_u == magnitude_v:
                magnitude = magnitude_u
                break

    # If no pattern matched, try simple prefix/suffix removal
    if magnitude is None:
        # Normalise separators for comparison (convert to underscores)
        u_norm = re.sub(r"[_\s-]+", "_", u_lower).strip("_")
        v_norm = re.sub(r"[_\s-]+", "_", v_lower).strip("_")

        # Remove leading 'u' or 'v'
        if u_norm.startswith("u_") and v_norm.startswith("v_"):
            u_stripped = u_norm[2:]
            v_stripped = v_norm[2:]
            if u_stripped == v_stripped and u_stripped:
                magnitude = u_stripped
        # Remove trailing '_u' or '_v'
        elif u_norm.endswith("_u") and v_norm.endswith("_v"):
            u_stripped = u_norm[:-2]
            v_stripped = v_norm[:-2]
            if u_stripped == v_stripped and u_stripped:
                magnitude = u_stripped

    # Clean up the result
    if magnitude:
        # Replace underscores/hyphens with spaces
        magnitude = re.sub(r"[_-]+", " ", magnitude)
        # Remove multiple spaces (including leading/trailing)
        magnitude = re.sub(r"\s+", " ", magnitude).strip()

    if not magnitude:
        # If we couldn't extract a common name, use both component names
        magnitude = f"{u_name} and {v_name}"

    return magnitude


#: Matches a leading height qualifier such as "100 metre ", "10m " or "2 meters ".
_HEIGHT_PREFIX = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b\s*(.*)$", re.IGNORECASE)


def vector_name(u_name, v_name, height=None):
    """
    Get a human-readable name for a vector field from its component names.

    The name describes the magnitude of the vector (e.g. "wind speed"), with
    any height qualifier moved to the end, so that equivalent data encoded
    differently get the same name; for example, a GRIB1 "100 metre U wind
    component" and a GRIB2 "U component of wind" at 100 m above ground are both
    named "Wind speed at 100m".

    Parameters
    ----------
    u_name : str
        The name of the U component.
    v_name : str
        The name of the V component.
    height : float, optional
        The height of the data above ground in metres, used if the component
        names do not contain a height.

    Returns
    -------
    str or None
        The vector name, or None if no common name could be found.

    Examples
    --------
    >>> vector_name("100 metre U wind component", "100 metre V wind component")
    'Wind speed at 100m'
    >>> vector_name("U component of wind", "V component of wind", height=100)
    'Wind speed at 100m'
    >>> vector_name("U component of wind", "V component of wind")
    'Wind speed'
    """
    if not u_name or not v_name:
        return None
    magnitude = magnitude_string_from_components(u_name, v_name)
    if magnitude == f"{u_name} and {v_name}":
        return None

    match = _HEIGHT_PREFIX.match(magnitude)
    if match and match.group(2):
        height, magnitude = float(match.group(1)), match.group(2)

    if magnitude.split()[-1] == "wind":
        magnitude += " speed"

    name = magnitude[0].upper() + magnitude[1:]
    if height is not None:
        name += f" at {float(height):g}m"
    return name
