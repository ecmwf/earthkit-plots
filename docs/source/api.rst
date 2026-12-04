API Reference
=============

This section contains the API reference for earthkit-plots. Each class and
function is documented on its own page; the tables below link through to them.

Core Components
---------------

.. currentmodule:: earthkit.plots

.. autosummary::
   :toctree: generated
   :nosignatures:

   Figure
   Subplot

High-level API
--------------

The shortcut API is exposed through three namespace objects on the top-level
``earthkit.plots`` package. Each groups the shortcut methods for one chart
type; the method tables on the pages below link through to the underlying
:mod:`~earthkit.plots.quickplot` functions.

.. list-table::
   :widths: 30 70
   :header-rows: 1

   * - Namespace
     - Description
   * - :doc:`ekp.geo <namespaces/geo>`
     - Geographic / map plots.
   * - :doc:`ekp.timeseries <namespaces/timeseries>`
     - Time series plots.
   * - :doc:`ekp.climatology <namespaces/climatology>`
     - Climatology (annual-cycle) plots.

.. toctree::
   :hidden:

   namespaces/geo
   namespaces/timeseries
   namespaces/climatology

Quickplot
---------

.. currentmodule:: earthkit.plots

.. autosummary::
   :toctree: generated

   quickplot

Styles
------

.. currentmodule:: earthkit.plots

.. autosummary::
   :toctree: generated
   :nosignatures:

   Style

.. autosummary::
   :toctree: generated

   load_style
   list_styles

Thermodynamic diagrams
----------------------

Thermodynamic diagrams are an experimental feature and their API may change.
See the tutorials for :doc:`tephigrams <examples/examples/thermodynamic/thermodynamic-tephigram>`,
:doc:`Skew-T diagrams <examples/examples/thermodynamic/thermodynamic-skewt>`,
:doc:`emagrams <examples/examples/thermodynamic/thermodynamic-emagram>` and
:doc:`grids of diagrams <examples/examples/thermodynamic/thermodynamic-grids>`.

Diagrams
~~~~~~~~

.. currentmodule:: earthkit.plots.thermodynamic

.. autosummary::
   :toctree: generated
   :nosignatures:

   Tephigram
   SkewT
   Emagram
   Hodograph

Configuration and panels
~~~~~~~~~~~~~~~~~~~~~~~~

.. currentmodule:: earthkit.plots.thermodynamic

.. autosummary::
   :toctree: generated
   :nosignatures:

   ThermoGrid
   LineFamily
   SidePanel

Metadata
--------

.. currentmodule:: earthkit.plots

.. autosummary::
   :toctree: generated
   :template: module.rst

   earthkit.plots.metadata.formatters
   earthkit.plots.metadata.labels
