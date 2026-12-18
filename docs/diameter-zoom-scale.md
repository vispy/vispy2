# Opt-in scatter diameter scaling

Set ranges before creating the visual to establish its initial home:

```python
axes.set_xlim(-4, 4)
axes.set_ylim(-3, 3)
points = axes.scatter(x, y, size=3, zoom_scale=.5)
markers = axes.markers(x, y, size=3, zoom_scale=.5,
                       min_scale=.5, max_scale=4)
```

A fourfold magnification in both axes gives a twofold diameter. Zooming only X
fourfold gives a square-root-of-two diameter factor. Panning and resizing do not
alter the factor. The default `zoom_scale=0` preserves fixed logical pixel sizes.
Stroke width remains fixed. Pixels are a separate family and do not accept this
option.

`axes.reset_zoom_scale_home()` authors the current ranges as the new home for all
opted-in points and markers. Create/apply a fresh scene afterward. Immutable scene
snapshots preserve both home spans and the rule; export uses current view ranges.
Scaling supports linear 2D DATA with no extra visual transform; backend
support and qualification gaps are documented in GSP's diameter-zoom-scale.md.
