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
Hodographs: the wind profile of a sounding as the path of the tip of the wind vector.

Each level of the profile is plotted at its wind components ``(u, v)``, so the
distance from the centre is the wind speed and the angle is its direction. A
point above the centre is a wind blowing towards the north (a southerly wind).

The axes are ordinary Cartesian axes with an equal aspect ratio, and the
speed rings are drawn as background lines.
"""

import numpy as np

from earthkit.plots.components.subplots import Subplot
from earthkit.plots.thermodynamic import profiles

#: Colour of the speed rings, cross-hairs and their labels.
GRID_COLOR = "#666666"

#: Default colour of a hodograph without layers.
LINE_COLOR = "#1a6b1a"

#: Default colours of the layers of a hodograph, from the bottom up.
LAYER_COLORS = ("#e41a1c", "#4daf4a", "#56b4e9", "#0033cc", "#cc00cc", "#ff7f00", "#a65628", "#999999")

#: Default size (inches) of the figure of a standalone hodograph.
DEFAULT_FIGSIZE = (7, 7)

#: Candidate intervals between speed rings, in the units of the hodograph.
_RING_INTERVALS = (1, 2, 2.5, 5, 10, 20, 25, 50, 100)

#: Maximum number of rings chosen automatically.
_MAX_RINGS = 8

#: Default settings of the background lines (see :meth:`Hodograph.grid`).
_GRID_DEFAULTS = {
    "color": GRID_COLOR,
    "linewidth": 0.6,
    "highlight_linewidth": 1.6,
    "labels": True,
    "fontsize": 8,
}


def _format_number(value):
    return f"{value:g}"


def nice_ring_interval(max_speed):
    """The smallest of the usual ring intervals giving at most eight rings up to ``max_speed``."""
    for interval in _RING_INTERVALS:
        if max_speed / interval <= _MAX_RINGS:
            return float(interval)
    return float(10 ** np.ceil(np.log10(max_speed / _MAX_RINGS)))


def split_layers(u, v, p, bins):
    """
    Split a wind profile into layers between pressure boundaries.

    The wind is interpolated (linearly in log-pressure) at each boundary inside
    the profile, and the interpolated level is added to the layers on both
    sides, so consecutive layers join up.

    Parameters
    ----------
    u, v, p : numpy.ndarray
        The profile, ordered from the bottom up (decreasing pressure).
    bins : sequence of float
        The pressure boundaries of the layers (hPa), from the bottom up.

    Returns
    -------
    list of (numpy.ndarray, numpy.ndarray, numpy.ndarray, numpy.ndarray)
        For each layer, the ``u``, ``v`` and ``p`` of its levels, and the
        index of each level in the profile (``-1`` for interpolated levels).
    """
    bins = np.asarray(bins, dtype=float)
    if bins.ndim != 1 or len(bins) < 2:
        raise ValueError("bins must have at least two pressure boundaries")
    if np.any(np.diff(bins) >= 0):
        raise ValueError(f"bins must be decreasing pressures (from the bottom up), got {list(bins)}")

    log_p = np.log(p)

    def _at(boundary):
        """The wind interpolated at a boundary, or None outside the profile."""
        if len(p) < 2 or not (p.min() < boundary < p.max()):
            return None
        # np.interp needs increasing abscissae: the profile goes up in -log(p)
        x = -log_p
        return np.interp(-np.log(boundary), x, u), np.interp(-np.log(boundary), x, v)

    layers = []
    for bottom, top in zip(bins[:-1], bins[1:]):
        inside = np.flatnonzero((p <= bottom) & (p >= top))
        lu, lv, lp, idx = list(u[inside]), list(v[inside]), list(p[inside]), list(inside)
        for boundary, at_start in ((bottom, True), (top, False)):
            if np.any(np.isclose(p, boundary)):
                continue
            wind = _at(boundary)
            if wind is None:
                continue
            if at_start:
                lu, lv, lp, idx = [wind[0]] + lu, [wind[1]] + lv, [boundary] + lp, [-1] + idx
            else:
                lu, lv, lp, idx = lu + [wind[0]], lv + [wind[1]], lp + [boundary], idx + [-1]
        layers.append((np.asarray(lu), np.asarray(lv), np.asarray(lp), np.asarray(idx, dtype=int)))
    return layers


def _layer_frame(frame, u, v, p, idx):
    """The rows of a layer as a DataFrame, with a copy of a neighbouring row for interpolated levels."""
    import pandas as pd

    if len(frame) == 0:
        return frame
    nearest = np.where(idx >= 0, idx, 0)
    for k in np.flatnonzero(idx < 0):
        # the neighbouring level inside the layer, so constant columns stay constant
        others = idx[idx >= 0]
        nearest[k] = others[0] if len(others) else 0
    rows = frame.iloc[nearest].copy()
    rows["u"] = u
    rows["v"] = v
    rows.index = pd.Index(p, name=frame.index.name)
    rows.attrs = dict(frame.attrs)
    return rows


class Hodograph(Subplot):
    """
    A hodograph: the wind profile plotted as the path of the tip of the wind vector.

    .. warning::
        This is an experimental new feature. We welcome feedback and bug reports
        on GitHub issues: https://github.com/ecmwf/earthkit-plots/issues

    Parameters
    ----------
    max_speed : float, optional
        Radius of the outermost speed ring, in ``units``. By default it fits the
        plotted winds, rounded up to a whole ring.
    ring_interval : float, optional
        Speed between consecutive rings, in ``units``. By default between four
        and eight rings fit in ``max_speed``.
    highlight : list of float, optional
        Speeds of the rings drawn thicker and labelled. By default every
        second ring.
    units : {"m/s", "knots"}, optional
        Units of the hodograph. Default ``"m/s"``.
    grid : bool or dict, optional
        The background lines. ``False`` draws none; a dict sets their style
        (see :meth:`grid`).
    **kwargs
        Passed to :class:`~earthkit.plots.components.subplots.Subplot`.

    Examples
    --------
    >>> hodo = ekp.Hodograph()
    >>> hodo.wind(u, v, p=p, bins=[1050, 700, 500, 300, 200, 50])
    >>> hodo.legend()
    """

    def __init__(
        self,
        *args,
        max_speed=None,
        ring_interval=None,
        highlight=None,
        units="m/s",
        grid=True,
        **kwargs,
    ):
        if units not in ("m/s", "knots"):
            raise ValueError(f"units must be 'm/s' or 'knots', got {units!r}")
        # u and v are plotted against each other in the same units
        kwargs.setdefault("auto_twin_axes", False)
        # A hodograph is square
        if kwargs.get("figure") is None and kwargs.get("ax") is None:
            kwargs.setdefault("figsize", DEFAULT_FIGSIZE)
        super().__init__(*args, **kwargs)
        self.units = units
        self._max_speed = None if max_speed is None else float(max_speed)
        self._ring_interval = None if ring_interval is None else float(ring_interval)
        self._highlight = highlight
        self._grid_style = None
        self._grid_artists = []
        self._data_max = 0.0
        self.grid(grid)

    # ------------------------------------------------------------------
    # Axes and background
    # ------------------------------------------------------------------

    @property
    def ax(self):
        """The underlying :class:`matplotlib.axes.Axes`."""
        if self._ax is None:
            super().ax  # creates the axes
            self._setup_axes()
        return self._ax

    def _pre_render(self):
        # Draw the hodograph (its rings and cross-hairs) even if no data
        # has been plotted on it
        self.ax

    @property
    def max_speed(self):
        """Radius of the outermost speed ring."""
        if self._max_speed is not None:
            return self._max_speed
        data_max = self._data_max if self._data_max > 0 else (20.0 if self.units == "m/s" else 40.0)
        interval = self._ring_interval or nice_ring_interval(data_max)
        # rounded up to a whole ring, with some room beyond the data
        return float(np.ceil(data_max * 1.02 / interval) * interval)

    @property
    def ring_interval(self):
        """Speed between consecutive rings."""
        if self._ring_interval is not None:
            return self._ring_interval
        return nice_ring_interval(self.max_speed)

    @property
    def rings(self):
        """Speeds of the rings."""
        interval = self.ring_interval
        n = int(np.floor(self.max_speed / interval + 1e-9))
        return interval * np.arange(1, n + 1)

    @property
    def highlighted_rings(self):
        """Speeds of the highlighted (thicker, labelled) rings."""
        if self._highlight is not None:
            return np.asarray(self._highlight, dtype=float)
        rings = self.rings
        return rings[1::2]

    def set_max_speed(self, max_speed, ring_interval=None):
        """
        Set the radius of the outermost ring and optionally the interval between rings.

        Returns
        -------
        Hodograph
            The hodograph itself, so calls can be chained.
        """
        self._max_speed = float(max_speed)
        if ring_interval is not None:
            self._ring_interval = float(ring_interval)
        if self._ax is not None:
            self._setup_axes()
        return self

    def grid(self, grid=True, **kwargs):
        """
        Set the background lines: the speed rings, the cross-hairs and the labels.

        Parameters
        ----------
        grid : bool or dict
            ``False`` removes the background lines; a dict sets their style.
        **kwargs
            Style of the background lines:

            - ``color``: colour of the lines and labels
            - ``linewidth``: width of the rings and cross-hairs
            - ``highlight_linewidth``: width of the highlighted rings
            - ``labels``: label the highlighted rings along the horizontal axis
            - ``fontsize``: size of the labels

        Returns
        -------
        Hodograph
            The hodograph itself, so calls can be chained.
        """
        if isinstance(grid, dict):
            kwargs = {**grid, **kwargs}
            grid = True
        unknown = set(kwargs) - set(_GRID_DEFAULTS)
        if unknown:
            raise ValueError(f"Unknown grid settings {sorted(unknown)}; expected some of {list(_GRID_DEFAULTS)}")
        self._grid_style = {**_GRID_DEFAULTS, **kwargs} if grid else None
        if self._ax is not None:
            self._draw_grid()
        return self

    def _setup_axes(self):
        ax = self._ax
        r = self.max_speed
        ax.set_xlim(-r, r)
        ax.set_ylim(-r, r)
        ax.set_aspect("equal", adjustable="box")
        ax.set_autoscale_on(False)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.grid(False)
        # The outermost ring bounds the hodograph: no box around it
        ax.set_frame_on(False)
        self._draw_grid()

    def _draw_grid(self):
        for artist in self._grid_artists:
            artist.remove()
        self._grid_artists = []
        style = self._grid_style
        if style is None:
            return
        ax = self._ax
        r = self.max_speed
        color = style["color"]
        highlighted = self.highlighted_rings
        angle = np.linspace(0, 2 * np.pi, 361)
        # The outermost ring is on the edge of the axes: it is not clipped, so
        # it is drawn at its full width
        line = {"color": color, "zorder": 0.5, "clip_on": False}
        for ring in self.rings:
            thick = np.any(np.isclose(ring, highlighted))
            width = style["highlight_linewidth"] if thick else style["linewidth"]
            (artist,) = ax.plot(ring * np.cos(angle), ring * np.sin(angle), linewidth=width, **line)
            self._grid_artists.append(artist)
        (horizontal,) = ax.plot([-r, r], [0, 0], linewidth=style["linewidth"], **line)
        (vertical,) = ax.plot([0, 0], [-r, r], linewidth=style["linewidth"], **line)
        self._grid_artists += [horizontal, vertical]

        if style["labels"]:
            labelled = [s for s in highlighted if 0 < s < r * (1 - 1e-9)] or list(self.rings[:-1])
            text = {"color": color, "fontsize": style["fontsize"], "ha": "center", "va": "top", "zorder": 0.6}
            outermost = max(labelled) if labelled else None
            for speed in labelled:
                label = _format_number(speed)
                for sign in (-1, 1):
                    content = f"{label} {self.units}" if (sign == 1 and speed == outermost) else label
                    self._grid_artists.append(
                        ax.annotate(
                            content,
                            (sign * speed, 0),
                            xytext=(0, -3),
                            textcoords="offset points",
                            **text,
                        )
                    )

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def _wind_frame(self, data, u, v, p, speed, direction, p_units, units):
        """The wind profile as a DataFrame of ``u`` and ``v`` indexed by pressure (hPa), from the bottom up."""
        import pandas as pd

        knots = self.units == "knots"
        if data is None:
            u, v, p_hpa = profiles.wind_components(
                u=u, v=v, p=p, speed=speed, direction=direction, p_units=p_units, units=units, knots=knots
            )
            frame = pd.DataFrame({"u": u, "v": v}, index=pd.Index(p_hpa, name="pressure"))
        else:
            frame = profiles.pandas_wind(
                data, u=u, v=v, p=p, speed=speed, direction=direction, p_units=p_units, units=units, knots=knots
            )
        return frame.iloc[np.argsort(-frame.index.to_numpy(dtype=float), kind="stable")]

    def wind(
        self,
        u=None,
        v=None,
        p=None,
        speed=None,
        direction=None,
        p_units="hPa",
        units=None,
        bins=None,
        colors=None,
        labels=None,
        *,
        data=None,
        **kwargs,
    ):
        """
        Plot a wind profile as a line through the tips of the wind vectors.

        Parameters
        ----------
        u, v : xarray.DataArray, array-like or str, optional
            Wind components. With ``data``, the names of its columns.
        p : xarray.DataArray, array-like or str, optional
            Pressure of the profile, required for plain arrays.
        speed, direction : xarray.DataArray, array-like or str, optional
            Wind speed and meteorological direction (degrees, the direction the
            wind blows from), used instead of ``u`` and ``v``.
        p_units : str, optional
            Units of ``p`` when they are not known from the data. Default ``"hPa"``.
        data : pandas.DataFrame, optional
            A profile whose columns hold the wind: ``u``, ``v`` (or ``speed``,
            ``direction``) and ``p`` are then the names of its columns. For
            ``speed`` and ``direction`` the DataFrame may also be given as the
            first positional argument.
        units : str, optional
            Units of the wind when it has no units metadata: 'm/s' (default) or
            'knots' (common spellings such as 'm s-1' and 'kt' are accepted), or
            other speed units such as 'km/h'. Wind with units metadata is
            converted from its own units, and ``units`` must then be speed
            units. Either way the wind is drawn in the units of the hodograph.
        bins : sequence of float, optional
            Pressure boundaries (hPa, from the bottom up) splitting the profile
            into layers of different colours, e.g. ``[1050, 700, 500, 300]``.
            The wind is interpolated at the boundaries so the layers join up.
            The rings fit the drawn layers, not the whole profile. A layer
            with a single level is shown as a marker.
        colors : sequence of colours, optional
            Colour of each layer. Default: :data:`LAYER_COLORS`.
        labels : sequence of str, optional
            Legend label of each layer. Default: the pressure range (hPa) of
            the layer, e.g. ``"1050–700"``.
        **kwargs
            Passed to :meth:`matplotlib.axes.Axes.plot`.

        Returns
        -------
        list of matplotlib.lines.Line2D
            The lines, one per layer.

        Examples
        --------
        >>> hodo.wind(u, v, p=p)
        >>> hodo.wind(data=df, u="u", v="v", p="pressure")
        >>> hodo.wind(df, speed="wind_speed", direction="wind_dir", p="pressure", p_units="Pa")
        """
        is_frame = profiles.is_pandas(u) and type(u).__name__ == "DataFrame"
        if is_frame and data is not None:
            raise TypeError("Give the DataFrame once: either as data=df or as the first argument, not both")
        if is_frame:
            # shortcut hodo.wind(df, speed=..., direction=...): the first argument is the DataFrame
            if v is not None:
                raise TypeError(
                    "With a DataFrame as the first argument, the u column cannot be told from v; "
                    "give the wind components as column names with data=df, u='...', v='...'"
                )
            data, u = u, None
        elif data is not None and type(data).__name__ != "DataFrame":
            raise TypeError("data must be a pandas DataFrame, with the wind components given as column names")
        frame = self._wind_frame(data, u, v, p, speed, direction, p_units, units)

        layers = None
        if bins is not None:
            n = len(bins) - 1
            if colors is None:
                colors = [LAYER_COLORS[k % len(LAYER_COLORS)] for k in range(n)]
            if len(colors) != n:
                raise ValueError(f"{n} layers need {n} colors, got {len(colors)}")
            if labels is None:
                labels = [f"{_format_number(b)}–{_format_number(t)}" for b, t in zip(bins[:-1], bins[1:])]
            if len(labels) != n:
                raise ValueError(f"{n} layers need {n} labels, got {len(labels)}")
            p_hpa = frame.index.to_numpy(dtype=float)
            layers = split_layers(frame["u"].to_numpy(dtype=float), frame["v"].to_numpy(dtype=float), p_hpa, bins)
            # the rings fit what is drawn: the layers, not the whole profile
            speeds = [np.hypot(lu, lv).max() for lu, lv, _, _ in layers if len(lu)]
            drawn_max = float(max(speeds)) if speeds else 0.0
        else:
            drawn_max = float(np.hypot(frame["u"], frame["v"]).max()) if len(frame) else 0.0
        self._data_max = max(self._data_max, drawn_max)
        if self._ax is None:
            self.ax  # creates the axes, sized to the data
        elif self._max_speed is None:
            self._setup_axes()  # the rings follow the data

        style = {"linewidth": 2.5, "zorder": 2, **kwargs}
        if layers is None:
            style.setdefault("color", LINE_COLOR)
            return self._line(frame, **style)

        lines = []
        for (lu, lv, lp, idx), color, label in zip(layers, colors, labels):
            if len(lu) < 1:
                continue
            layer = _layer_frame(frame, lu, lv, lp, idx)
            layer_style = {**style, "color": color, "label": label}
            if len(lu) == 1:
                # a single level makes no line: show it as a marker
                layer_style.setdefault("marker", "o")
                layer_style["linestyle"] = "none"
                layer_style.setdefault("markersize", 2 * float(style["linewidth"]))
            lines += self._line(layer, **layer_style)
        return lines

    def _line(self, frame, **style):
        result = self.line(frame, x="u", y="v", **style)
        return list(result) if isinstance(result, (list, tuple)) else [result]
