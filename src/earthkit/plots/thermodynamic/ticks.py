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

"""
Axis ticks of thermodynamic diagrams.

Temperature ticks are placed where the isotherms cross the bottom edge of the
diagram and pressure ticks where the isobars cross its left edge. On a skew-T
or tephigram these positions are not evenly spaced in diagram coordinates.

On a tephigram the bottom edge is instead conventionally labelled with the
saturation mixing ratio (g/kg) of the mixing-ratio lines crossing it, and the
isotherms are labelled inside the diagram.
"""

import numpy as np
from matplotlib.ticker import FixedFormatter, FixedLocator

from earthkit.plots.thermodynamic.transforms import T_C2K, thermo_backend

#: Pressure levels (hPa) labelled by default.
DEFAULT_PRESSURE_TICKS = (1000, 900, 800, 700, 600, 500, 400, 300, 200, 100, 70, 50, 30, 20, 10, 5, 2, 1)


def _format_number(value):
    return f"{value:g}"


def _label(value, format_spec=None):
    """A tick label: the default number format, or *format_spec* (as for ``Subplot.format_x_ticks``)."""
    if format_spec is None:
        return _format_number(value)
    from earthkit.plots.components.subplots import _build_tick_formatter

    return _build_tick_formatter(format_spec)(float(value), 0)


def temperature_ticks(geometry, extent, interval=10.0, values=None, label_format=None):
    """
    Positions (diagram x) and labels of the temperature ticks on the bottom edge.

    Parameters
    ----------
    geometry : DiagramGeometry
        The geometry of the diagram.
    extent : tuple of float
        The diagram box ``(x0, x1, y0, y1)``.
    interval : float
        Spacing (°C) of the ticks when ``values`` is not given.
    values : list of float, optional
        Explicit tick temperatures (°C).
    """
    x0, x1, y0, _ = extent
    if values is None:
        # The temperatures along the bottom edge
        t_left, _ = geometry.inverse(x0, y0)
        t_right, _ = geometry.inverse(x1, y0)
        t_lo, t_hi = sorted((float(t_left), float(t_right)))
        values = np.arange(np.ceil(t_lo / interval) * interval, t_hi + 1e-9, interval)
    values = np.asarray(values, dtype=float)
    positions = geometry.isotherm_x(values, y0)
    inside = (positions >= x0 - 1e-9) & (positions <= x1 + 1e-9)
    return positions[inside], [_label(v, label_format) for v in values[inside]]


def mixing_ratio_ticks(geometry, extent, values, label_format=None):
    """
    Positions (diagram x) and labels of the saturation mixing ratio ticks on the bottom edge.

    Parameters
    ----------
    geometry : DiagramGeometry
        The geometry of the diagram.
    extent : tuple of float
        The diagram box ``(x0, x1, y0, y1)``.
    values : list of float
        Saturation mixing ratios (g/kg) of the ticks, normally those of the
        mixing-ratio lines.
    """
    thermo = thermo_backend()
    x0, x1, y0, _ = extent
    # The pressures along the bottom edge bracket the crossing points
    _, p_edge = geometry.inverse(np.linspace(x0, x1, 50), np.full(50, y0))
    p_edge = p_edge[np.isfinite(p_edge) & (p_edge > 0)]
    if not len(p_edge):
        return np.array([]), []
    p = np.geomspace(1.05 * p_edge.max(), 0.95 * p_edge.min(), 400)

    positions, labels = [], []
    for w in np.asarray(values, dtype=float):
        t = thermo.dewpoint_from_mixing_ratio(w / 1000.0, p * 100.0) - T_C2K
        x, y = geometry.forward(t, p)
        ok = np.isfinite(x) & np.isfinite(y)
        x, y = x[ok], y[ok]
        # Where the line crosses the bottom edge
        crossing = np.flatnonzero(np.diff(np.sign(y - y0)) != 0)
        if not len(crossing):
            continue
        k = crossing[0]
        frac = (y0 - y[k]) / (y[k + 1] - y[k])
        xc = float(x[k] + frac * (x[k + 1] - x[k]))
        if x0 - 1e-9 <= xc <= x1 + 1e-9:
            positions.append(xc)
            labels.append(_label(w, label_format))
    return np.asarray(positions), labels


def pressure_ticks(geometry, extent, values=DEFAULT_PRESSURE_TICKS, label_format=None):
    """
    Positions (diagram y) and labels of the pressure ticks on the left edge.

    Parameters
    ----------
    geometry : DiagramGeometry
        The geometry of the diagram.
    extent : tuple of float
        The diagram box ``(x0, x1, y0, y1)``.
    values : list of float
        Candidate tick pressures (hPa). Only those inside the diagram are kept.
    """
    x0, _, y0, y1 = extent
    values = np.asarray(values, dtype=float)
    positions = np.asarray(geometry.isobar_y(values, x0), dtype=float)
    inside = np.isfinite(positions) & (positions >= min(y0, y1) - 1e-9) & (positions <= max(y0, y1) + 1e-9)
    return positions[inside], [_label(v, label_format) for v in values[inside]]


def apply_ticks(
    ax,
    extent,
    temperature_interval=10.0,
    temperature_values=None,
    pressure_values=None,
    mixing_ratio_values=None,
    x_format=None,
    y_format=None,
):
    """
    Set the bottom and left ticks of a :class:`ThermoAxes`.

    The bottom edge is labelled with temperature, or with saturation mixing
    ratio when ``mixing_ratio_values`` is given.

    ``x_format`` and ``y_format`` are optional format specs of the bottom
    (temperature or mixing ratio) and left (pressure) labels, with the syntax
    of :meth:`Subplot.format_x_ticks`; they apply to the physical values.
    """
    geometry = ax.geometry
    if mixing_ratio_values is not None:
        xpos, xlabels = mixing_ratio_ticks(geometry, extent, mixing_ratio_values, label_format=x_format)
    else:
        xpos, xlabels = temperature_ticks(
            geometry, extent, interval=temperature_interval, values=temperature_values, label_format=x_format
        )
    ax.xaxis.set_major_locator(FixedLocator(xpos))
    ax.xaxis.set_major_formatter(FixedFormatter(xlabels))

    kwargs = {"label_format": y_format}
    if pressure_values is not None:
        kwargs["values"] = pressure_values
    ypos, ylabels = pressure_ticks(geometry, extent, **kwargs)
    ax.yaxis.set_major_locator(FixedLocator(ypos))
    ax.yaxis.set_major_formatter(FixedFormatter(ylabels))

    ax.xaxis.set_minor_locator(FixedLocator([]))
    ax.yaxis.set_minor_locator(FixedLocator([]))
