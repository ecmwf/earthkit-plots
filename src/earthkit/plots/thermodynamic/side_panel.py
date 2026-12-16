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
Side panels of thermodynamic diagrams.

A side panel is a strip of axes alongside the right edge of a diagram, sharing
its vertical pressure scale, for quantities other than temperature: e.g. the
dewpoint depression, the wind or the relative humidity.

On a skew-T or emagram the isobars are horizontal, so a pressure level is at
the same height in the panel as everywhere in the diagram. On a tephigram the
isobars are curved, and a pressure level is placed at the height where its
isobar meets the right edge of the diagram, so that the isobars continue as
horizontal lines into the panel.
"""

import numpy as np
from matplotlib.ticker import FixedFormatter, FixedLocator, MaxNLocator, NullLocator
from matplotlib.transforms import blended_transform_factory

from earthkit.plots.thermodynamic import profiles
from earthkit.plots.thermodynamic.ticks import format_number

#: Default colour of the lines and bands of a side panel.
PANEL_COLOR = "#0060ff"

#: Default colour of wind barbs and arrows (on the diagram and in a side panel).
WIND_COLOR = "#1a6b1a"


#: Speed (knots) drawn as an arrow one inch long by ``quiver``.
QUIVER_KNOTS_PER_INCH = 125.0


def wind_style(method, kwargs, knots=True):
    """The style of a column of wind ``"barbs"`` or ``"quiver"`` arrows, updated by ``kwargs``."""
    if method == "barbs":
        base = {"length": 6, "linewidth": 0.8}
    else:
        # Arrows centred on the column, like barbs on their staff
        # Shafts sized in inches too, else they vanish in a narrow panel; and
        # out of constrained layout, which cannot size unclipped arrows
        base = {"pivot": "middle", "units": "inches", "width": 0.02, "in_layout": False}
        if "scale" not in kwargs and "scale_units" not in kwargs:
            # The same length for the same wind on the diagram and in a narrow
            # panel (matplotlib scales arrows to the width of the axes)
            base["scale_units"] = "inches"
            base["scale"] = QUIVER_KNOTS_PER_INCH if knots else QUIVER_KNOTS_PER_INCH / profiles.KNOTS_PER_MS
    return {**base, "color": WIND_COLOR, "zorder": 3, "clip_on": False, **kwargs}


class SidePanel:
    """
    A strip of axes alongside the right edge of a thermodynamic diagram.

    Values are plotted against pressure: the x axis of the panel is in the
    units of the data and its y axis follows the pressure of the diagram.
    Create it with :meth:`ThermoDiagram.side_panel`.

    Parameters
    ----------
    diagram : ThermoDiagram
        The diagram the panel belongs to.
    width : float
        Width of the panel as a fraction of the width of the diagram.
    pad : float
        Gap between the diagram and the panel as a fraction of the width of the diagram.
    xlim : tuple of float, optional
        Limits of the x axis of the panel. By default they fit the data.
    xlabel : str, optional
        Label of the x axis.
    isobars : bool
        Continue the isobars of the diagram's background lines into the panel.
    pressure_labels : bool
        Label the pressure levels on the right edge of the panel.
    xaxis : bool
        Show the x axis (ticks, labels and vertical grid lines). Set it to
        ``False`` for panels without a horizontal scale, e.g. only wind barbs.
    """

    def __init__(
        self,
        diagram,
        width=0.25,
        pad=0.05,
        xlim=None,
        xlabel=None,
        isobars=True,
        pressure_labels=True,
        xaxis=True,
    ):
        self.diagram = diagram
        self.isobars = isobars
        self.pressure_labels = pressure_labels
        # Positioned in the axes coordinates of the diagram, so the panel
        # follows its box when the equal aspect ratio is applied.
        self.ax = diagram.ax.inset_axes([1.0 + pad, 0.0, width, 1.0])
        self._isobar_artists = []
        if xlim is not None:
            self.ax.set_xlim(*xlim)
        if xlabel is not None:
            self.ax.set_xlabel(xlabel)
        self.ax.tick_params(which="both", length=0)
        # The panel is narrow: a few round values, with vertical grid lines;
        # the isobars are the horizontal ones.
        self.ax.grid(False, axis="y")
        if xaxis:
            self.ax.xaxis.set_major_locator(MaxNLocator(nbins=3, steps=[1, 2, 2.5, 5, 10]))
            self.ax.grid(True, axis="x", color="#cccccc", linewidth=0.6, linestyle="--")
        else:
            self.ax.xaxis.set_major_locator(NullLocator())
            self.ax.grid(False, axis="x")
        self.ax.yaxis.tick_right()
        self.ax.yaxis.set_label_position("right")
        self._setup()

    # ------------------------------------------------------------------
    # Pressure scale
    # ------------------------------------------------------------------

    def pressure_to_y(self, p):
        """
        Vertical (diagram) coordinate of the pressure ``p`` (hPa) in the panel.

        It is where the isobar ``p`` meets the right edge of the diagram.
        """
        x1 = self.diagram.extent[1]
        return np.asarray(self.diagram.geometry.isobar_y(np.asarray(p, dtype=float), x1), dtype=float)

    def _setup(self):
        """Set the vertical scale, ticks and isobars from the extent of the diagram."""
        ax = self.ax
        _, _, y0, y1 = self.diagram.extent
        ax.set_ylim(y0, y1)
        ax.set_autoscaley_on(False)

        if self.pressure_labels:
            # The same pressures as on the left edge of the diagram
            # SidePanel is the diagram's companion and shares its internal helpers
            values = np.asarray(self.diagram._pressure_tick_values(), dtype=float)
            y = self.pressure_to_y(values)
            inside = np.isfinite(y) & (y >= y0 - 1e-9) & (y <= y1 + 1e-9)
            ax.yaxis.set_major_locator(FixedLocator(y[inside]))
            ax.yaxis.set_major_formatter(FixedFormatter([format_number(v) for v in values[inside]]))
        else:
            ax.yaxis.set_major_locator(NullLocator())
        ax.yaxis.set_minor_locator(NullLocator())

        for artist in self._isobar_artists:
            artist.remove()
        self._isobar_artists = []
        grid = self.diagram.thermo_grid
        if self.isobars and grid is not None and grid.families["isobars"].enabled:
            family = grid.families["isobars"]
            # SidePanel is the diagram's companion and shares its internal helpers
            values = np.asarray(self.diagram._isobar_values(), dtype=float)
            y = self.pressure_to_y(values)
            y = y[np.isfinite(y) & (y > y0) & (y < y1)]
            style = {"zorder": grid.zorder, **family.style}
            self._isobar_artists = [ax.axhline(v, **style) for v in y]

    # ------------------------------------------------------------------
    # Plotting
    # ------------------------------------------------------------------

    def line(self, data, p=None, p_units="hPa", units=None, **kwargs):
        """
        Plot a profile.

        Parameters
        ----------
        data : xarray.DataArray, pandas.Series or array-like
            The profile, e.g. the dewpoint depression.
        p : xarray.DataArray or array-like, optional
            Pressure of the profile, required when ``data`` is a plain array.
            Taken from the pressure coordinate of xarray objects.
        p_units : str, optional
            Units of the pressure when it has no units metadata. Default
            ``"hPa"``; pressures above 1500 hPa trigger a warning.
        units : str, optional
            The units to plot the profile in. Data with units metadata (the
            ``units`` attribute of xarray objects, ``attrs["units"]`` of pandas
            objects) are converted to them, e.g. ``units="K"`` for a profile in
            °C; data without are taken to be in them. Default: the units of
            the data, which are plotted as they are.
        **kwargs
            Passed to :meth:`matplotlib.axes.Axes.plot`.

        Returns
        -------
        matplotlib.lines.Line2D
        """
        values, p_hpa = profiles.extract(data, p=p, kind="raw", p_units=p_units)
        values = profiles.to_target(values, profiles._object_units(data), units)
        style = {"color": PANEL_COLOR, "linewidth": 2, "zorder": 3, **kwargs}
        (line,) = self.ax.plot(values, self.pressure_to_y(p_hpa), **style)
        return line

    def envelope(self, lower, upper, *, p=None, p_units="hPa", units=None, alpha=0.4, **kwargs):
        """
        Shade the band between two profiles, e.g. the spread of an ensemble.

        Parameters
        ----------
        lower, upper : xarray.DataArray or array-like
            The profiles bounding the band, on the same pressure levels.
        p : xarray.DataArray or array-like, optional
            Pressure of the profiles, required when they are plain arrays.
        p_units : str, optional
            Units of the pressure when it has no units metadata. Default ``"hPa"``.
        units : str, optional
            The units to plot the band in, see :meth:`line`. Default: the units
            of the profiles. A profile without units metadata is taken to be in
            ``units``, or when not given in the units of the other.
        alpha : float, optional
            Opacity of the band. Default 0.4.
        **kwargs
            Passed to :meth:`matplotlib.axes.Axes.fill_betweenx`.

        Returns
        -------
        matplotlib.collections.PolyCollection
        """
        p_lo, lo, hi = profiles.extract_pair(lower, upper, p=p, kind="raw", p_units=p_units)
        found_lo, found_hi = profiles._object_units(lower), profiles._object_units(upper)
        target = units if units is not None else found_lo or found_hi
        lo = profiles.to_target(lo, found_lo, target)
        hi = profiles.to_target(hi, found_hi, target)
        style = {"color": PANEL_COLOR, "alpha": alpha, "linewidth": 0, "zorder": 1.2, **kwargs}
        return self.ax.fill_betweenx(self.pressure_to_y(p_lo), lo, hi, **style)

    _WIND_PARAMETERS = """
        Parameters
        ----------
        u, v : xarray.DataArray, pandas.Series, array-like or str, optional
            Wind components. With ``data``, the names of its columns.
        p : xarray.DataArray, array-like or str, optional
            Pressure of the profile, required for plain arrays.
        speed, direction : xarray.DataArray, pandas.Series, array-like or str, optional
            Wind speed and meteorological direction (degrees, the direction the
            wind blows from), used instead of ``u`` and ``v``.
        p_units : str, optional
            Units of the pressure when it has no units metadata. Default ``"hPa"``.
        units : str, optional
            Units of the wind when it has no units metadata: 'm/s' (default) or
            'knots' (common spellings such as 'm s-1' and 'kt' are accepted), or
            other speed units such as 'km/h'. Wind with units metadata is
            converted from its own units, and ``units`` must then be speed
            units; it is drawn in knots or m/s, see ``knots``.
        knots : bool, optional
            Draw the wind in knots (default) rather than m/s."""

    def _wind_column(self, method, u, v, p, speed, direction, p_units, units, knots, x, every, data, kwargs):
        u, v, p_hpa = profiles.wind_profile(
            data, u=u, v=v, p=p, speed=speed, direction=direction, p_units=p_units, units=units, knots=knots
        )
        sel = slice(None, None, max(1, int(every)))
        u, v, p_hpa = u[sel], v[sel], p_hpa[sel]

        if x is None:
            # Centre of the panel (axes coordinates), whatever its x limits,
            # which then still fit the other data of the panel
            x = 0.5
            style_transform = blended_transform_factory(self.ax.transAxes, self.ax.transData)
        else:
            style_transform = None
        y = self.pressure_to_y(p_hpa)
        _, _, y0, y1 = self.diagram.extent
        ok = np.isfinite(y) & np.isfinite(u) & np.isfinite(v) & (y >= y0) & (y <= y1)
        style = wind_style(method, kwargs, knots)
        if style_transform is not None:
            style.setdefault("transform", style_transform)
        artist = getattr(self.ax, method)(np.full(ok.sum(), float(x)), y[ok], u[ok], v[ok], **style)
        if method == "quiver":
            self.diagram._register_quiver(artist, np.hypot(u[ok], v[ok]), knots)
        return artist

    def barbs(
        self,
        u=None,
        v=None,
        p=None,
        speed=None,
        direction=None,
        p_units="hPa",
        units=None,
        knots=True,
        x=None,
        every=1,
        *,
        data=None,
        **kwargs,
    ):
        """
        Plot a column of wind barbs in the panel.
        {parameters}
            With knots, a half barb is 5 kt, a full barb 10 kt and a flag 50 kt.
        x : float, optional
            Position of the column on the x axis of the panel, in data
            coordinates. Default: the centre of the panel, whatever its x limits.
        every : int, optional
            Plot every n-th level.
        data : pandas.DataFrame, optional
            A profile whose columns hold the wind: ``u``, ``v`` (or ``speed``,
            ``direction``) and ``p`` are then the names of its columns.
        **kwargs
            Passed to :meth:`matplotlib.axes.Axes.barbs`.

        Returns
        -------
        matplotlib.quiver.Barbs
        """
        return self._wind_column("barbs", u, v, p, speed, direction, p_units, units, knots, x, every, data, kwargs)

    def quiver(
        self,
        u=None,
        v=None,
        p=None,
        speed=None,
        direction=None,
        p_units="hPa",
        units=None,
        knots=True,
        x=None,
        every=1,
        *,
        data=None,
        **kwargs,
    ):
        """
        Plot a column of wind arrows in the panel.

        The arrows point the way the wind blows, with a length proportional to
        its speed: by default one inch for 125 kt, as on the diagram (pass
        ``scale`` and ``scale_units`` to change it). Add a reference arrow with
        :meth:`~earthkit.plots.thermodynamic.ThermoDiagram.quiverkey`.

        {parameters}
        x : float, optional
            Position of the column on the x axis of the panel, in data
            coordinates. Default: the centre of the panel, whatever its x limits.
        every : int, optional
            Plot every n-th level.
        data : pandas.DataFrame, optional
            A profile whose columns hold the wind: ``u``, ``v`` (or ``speed``,
            ``direction``) and ``p`` are then the names of its columns.
        **kwargs
            Passed to :meth:`matplotlib.axes.Axes.quiver`, e.g. ``scale``.

        Returns
        -------
        matplotlib.quiver.Quiver
        """
        return self._wind_column("quiver", u, v, p, speed, direction, p_units, units, knots, x, every, data, kwargs)

    def wind(self, *args, **kwargs):
        """Plot a column of wind barbs in the panel: an alias of :meth:`barbs`."""
        return self.barbs(*args, **kwargs)

    barbs.__doc__ = barbs.__doc__.replace("        {parameters}", _WIND_PARAMETERS.lstrip("\n"))
    quiver.__doc__ = quiver.__doc__.replace("        {parameters}", _WIND_PARAMETERS.lstrip("\n"))
