Version 1.1 Updates
///////////////////

Version 1.1.0
=============

New features
++++++++++++

- Added thermodynamic diagrams: tephigrams (``ekp.Tephigram``), skew-T log-p diagrams
  (``ekp.SkewT``) and emagrams (``ekp.Emagram``). They can be created on their own or added to a
  figure with ``Figure.add_tephigram()``, ``Figure.add_skewt()`` and ``Figure.add_emagram()``.
  Thermodynamic diagrams are an experimental feature and their API may change. (:pr:`288`)

  - Plot temperature and dewpoint profiles with ``temperature()`` and ``dewpoint()``, arbitrary
    profiles with ``line()`` and ``scatter()``, ensemble spread with ``envelope()``, and wind
    profiles with ``wind()``, ``barbs()`` and ``quiver()``.
  - Plot lifted parcel paths with ``parcel()``, shade CAPE and CIN with ``cape_cin()``, and add a
    text summary (e.g. of derived indices) with ``info_box()``.
  - The background grid of isotherms, isobars, dry adiabats, saturated adiabats and mixing ratio
    lines can be configured with ``grid()`` (see ``ThermoGrid`` and ``LineFamily``), and
    individual lines can be highlighted with ``isotherm()``, ``isobar()``, ``dry_adiabat()``,
    ``saturated_adiabat()`` and ``mixing_ratio_line()``.
  - Add side panels sharing the diagram's pressure axis with ``side_panel()``, e.g. for wind
    barbs or other profiles (see ``SidePanel``).
  - Profiles can be passed as earthkit-data, xarray or pandas objects, or as arrays. Units are
    read from metadata where available, and a warning is raised when pressures or temperatures
    look like they were given in the wrong units (e.g. Pa as hPa, or kelvin as °C).

- Added hodographs (``ekp.Hodograph``, or ``Figure.add_hodograph()``), which plot wind profiles
  with optional colouring by pressure layer. (:pr:`288`)

- Added tutorials for tephigrams, skew-T diagrams, emagrams and grids of diagrams, and gallery
  examples for thermodynamic diagrams and hodographs, including BUFR soundings, ensembles and
  parcel paths. (:pr:`288`)

- pandas ``DataFrame`` and ``Series`` objects are now handled by a dedicated extractor, which
  reads column names, the index, units and metadata (e.g. constant columns such as a station's
  latitude and longitude, and ``DataFrame.attrs``) in the same way as for xarray objects.
  (:pr:`288`)

- A ``Series`` or single-column ``DataFrame`` is now plotted against its index (when that is
  named or holds datetimes) rather than against the position ``0..n-1`` of the values.
  (:pr:`288`)

- A multi-column ``DataFrame`` plotted without naming a column (e.g. ``Subplot().line(df)``)
  keeps its previous behaviour: one line per column, against the position of the values. To
  plot against the index, name the column, e.g. ``line(df, y="column")``. (:pr:`288`)

- Units of pandas objects are read from ``attrs["units"]``. A string is the units of a ``Series``
  or single-column ``DataFrame`` only, and is not applied to the columns of a multi-column
  ``DataFrame`` (nor to its index); use a mapping from column names to units,
  e.g. ``df.attrs["units"] = {"t": "K", "pressure": "Pa"}``, for those. (:pr:`288`)

Bug fixes
+++++++++

- ``Figure.gridlines()`` now only draws gridlines on maps, so figures that mix maps with other
  subplots no longer raise an error. (:pr:`288`)

Packaging
+++++++++

- Added a ``thermo`` optional dependency group. Thermodynamic diagrams and hodographs require
  ``earthkit-meteo>=1.4.0``, installed with ``pip install 'earthkit-plots[thermo]'``.
  (:pr:`288`)
