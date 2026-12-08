# Migrating from the retired pyplot backend

`module://vispy2.mpl_backend` has been removed. Select the
[native backend](matplotlib-native.md) before importing pyplot:

```python
import vispy2
vispy2.use_matplotlib_backend()
import matplotlib.pyplot as plt
```

The standard selector is `module://vispy2.mpl_native`. Review the native backend's
supported line/scatter/image subset and source-update contract before migrating.
Unsupported figures fail explicitly; there is no hybrid fallback.
