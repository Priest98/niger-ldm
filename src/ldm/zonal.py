"""Analysis grid and fast zonal means (rasterise once, then bincount)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from shapely.geometry import box
from shapely.ops import transform as shp_transform


def _project(geom, src: str, dst: str):
    from pyproj import Transformer

    t = Transformer.from_crs(src, dst, always_xy=True)
    return shp_transform(t.transform, geom)


def make_grid(aoi_geom_proj, size_m: int) -> list[tuple[int, object]]:
    """Square cells (projected CRS) intersecting the AOI, clipped to it."""
    minx, miny, maxx, maxy = aoi_geom_proj.bounds
    x0 = np.floor(minx / size_m) * size_m
    y0 = np.floor(miny / size_m) * size_m
    cells, gid = [], 1
    for x in np.arange(x0, maxx, size_m):
        for y in np.arange(y0, maxy, size_m):
            c = box(x, y, x + size_m, y + size_m)
            if c.intersects(aoi_geom_proj):
                clipped = c.intersection(aoi_geom_proj)
                if clipped.area > 0.05 * size_m * size_m:  # drop slivers
                    cells.append((gid, clipped))
                    gid += 1
    return cells


def zone_ids(cells, transform, shape) -> np.ndarray:
    from rasterio.features import rasterize

    return rasterize(
        ((geom, gid) for gid, geom in cells),
        out_shape=shape,
        transform=transform,
        fill=0,
        dtype="int32",
    )


def zonal_mean(values: np.ndarray, zones: np.ndarray, n_zones: int):
    """Mean of finite values per zone id (1..n). Returns (mean, valid_fraction)."""
    z = zones.ravel()
    v = values.ravel()
    ok = np.isfinite(v) & (z > 0)
    total = np.bincount(z[z > 0], minlength=n_zones + 1).astype(float)
    cnt = np.bincount(z[ok], minlength=n_zones + 1).astype(float)
    s = np.bincount(z[ok], weights=v[ok], minlength=n_zones + 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(cnt > 0, s / cnt, np.nan)
        frac = np.where(total > 0, cnt / total, 0.0)
    return mean[1:], frac[1:]


def grid_stats(manifest: pd.DataFrame, cells, n_zones: int) -> pd.DataFrame:
    import rasterio

    zones, frames = None, []
    for month, grp in manifest.groupby("month"):
        rec = {"grid_id": np.arange(1, n_zones + 1), "month": month}
        for _, row in grp.iterrows():
            with rasterio.open(row["path"]) as src:
                arr = src.read(1, masked=True).filled(np.nan).astype("float32")
                if zones is None:
                    zones = zone_ids(cells, src.transform, arr.shape)
            mean, frac = zonal_mean(arr, zones, n_zones)
            rec[f"{row['index']}_mean"] = mean
            rec["valid_frac"] = frac
        frames.append(pd.DataFrame(rec))
    df = pd.concat(frames, ignore_index=True)
    return df.dropna(subset=["ndvi_mean"])


def cells_to_wgs84(cells, src_crs: str):
    return [(gid, _project(g, src_crs, "EPSG:4326")) for gid, g in cells]
