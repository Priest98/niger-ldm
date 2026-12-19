"""Pure array logic: harmonisation, cloud masking, spectral indices.

Kept free of network/STAC imports so it can be unit-tested offline.
"""
from __future__ import annotations

import numpy as np
import xarray as xr

# Sentinel-2 L2A processing baseline 04.00 (from 25 Jan 2022) adds a +1000
# offset to reflectance. Subtract it so the time series is consistent.
BASELINE_04_CUTOFF = np.datetime64("2022-01-25")
BOA_OFFSET = 1000
SCALE = 1e-4

# Scene Classification Layer classes kept as clear observations:
# 4 vegetation, 5 bare soil, 6 water, 7 unclassified.
# Dropped: 0 nodata, 1 saturated, 2 dark area, 3 cloud shadow,
# 8/9 cloud medium/high probability, 10 thin cirrus, 11 snow.
CLEAR_SCL = (4, 5, 6, 7)

REFLECTANCE_BANDS = ("B04", "B08", "B11")


def has_offset(baseline: str | None, acquired: np.datetime64) -> bool:
    """True if the scene carries the +1000 offset (processing baseline >= 04.00).

    Use the item's own baseline: reprocessed scenes dated before the
    2022-01-25 cutoff can still be 04.00+. Fall back to the date only when
    the baseline is missing.
    """
    if baseline:
        return float(baseline) >= 4.0
    return acquired >= BASELINE_04_CUTOFF


def harmonize(ds: xr.Dataset, offsets: xr.DataArray | None = None) -> xr.Dataset:
    """Convert DN to surface reflectance, removing the baseline-04 offset.

    offsets: per-time DataArray of 0/1000 built from item baselines. If None,
    falls back to the acquisition-date rule.
    """
    offset = offsets if offsets is not None else xr.where(ds.time >= BASELINE_04_CUTOFF, BOA_OFFSET, 0)
    out = ds.copy()
    for b in REFLECTANCE_BANDS:
        dn = ds[b].astype("float32")
        dn = dn.where(dn > 0)  # 0 is nodata
        out[b] = ((dn - offset).clip(min=0) * SCALE).astype("float32")
    return out


def clear_mask(scl: xr.DataArray) -> xr.DataArray:
    return scl.isin(CLEAR_SCL)


def normalized_difference(a: xr.DataArray, b: xr.DataArray) -> xr.DataArray:
    denom = a + b
    return ((a - b) / denom.where(denom != 0)).astype("float32")


def compute_indices(ds: xr.Dataset, offsets: xr.DataArray | None = None) -> xr.Dataset:
    """Harmonise, mask clouds, return NDVI and NDMI per acquisition."""
    ds = harmonize(ds, offsets)
    ok = clear_mask(ds["SCL"])
    ndvi = normalized_difference(ds["B08"], ds["B04"]).where(ok)
    ndmi = normalized_difference(ds["B08"], ds["B11"]).where(ok)
    return xr.Dataset({"ndvi": ndvi, "ndmi": ndmi})


def monthly_median(idx: xr.Dataset) -> xr.Dataset:
    """Monthly median composites; also counts clear observations per pixel."""
    comp = idx.resample(time="1MS").median(skipna=True)
    comp["n_clear"] = idx["ndvi"].notnull().resample(time="1MS").sum().astype("int16")
    return comp
