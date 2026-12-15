Installation
============

Installing **earthkit-plots**
----------------------------

The easiest way to install **earthkit-plots** is with `pip`:

.. code-block:: bash

    pip install earthkit-plots

Optional dependencies
---------------------

To take advantage of all **earthkit-plots** features, you will need a few
additional dependencies.

- `SciPy <https://scipy.org/install/>`_: required for efficiently extracting
  sub-domains from data to speed up plotting.
- `cf-units <https://github.com/SciTools/cf-units>`_: required for advanced
  units features, including automatic unit conversion for styles with units
  attached.
- `earthkit-meteo <https://earthkit-meteo.readthedocs.io>`_ (>=1.4.0): required
  for thermodynamic diagrams and hodographs. Install it with
  ``pip install 'earthkit-plots[thermo]'``.
