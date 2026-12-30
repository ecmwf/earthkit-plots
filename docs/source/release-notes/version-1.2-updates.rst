Version 1.2 Updates
///////////////////

Version 1.2.0
=============

New features
++++++++++++

- Added ``curved_quiver`` for plotting vector data such as wind as short curved arrows that follow the
  flow. It is available as ``Map.curved_quiver()`` and ``ekp.geo.curved_quiver()``, and takes the same
  inputs as ``quiver``: a field with automatically detected *u* and *v* components, the ``u`` and ``v``
  arguments, or two fields.

  - The arc length of each arrow is proportional to the vector magnitude at its starting point, using the
    scale of a straight ``quiver`` arrow, so ``quiverkey()`` can be used to read the arrows.
  - By default the data are resampled with ``Bilinear(100)`` and arrows start from a 20 by 20 lattice of
    points. Both can be changed with the ``resample`` and ``density`` arguments, and the arrow length with
    ``scale``.
  - Arrows can be coloured by magnitude with a ``Style``, with a colourbar.
  - The vector components are rotated into the map projection, so arrows follow the flow on any
    projection, including polar ones.
  - The underlying function, ``earthkit.plots.plottypes.curved_quiver.curved_quiver()``, can also be used
    on any Matplotlib axes.

- Added a gallery example and a tutorial for curved quivers.
