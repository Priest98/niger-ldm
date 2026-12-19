"""Search and load Sentinel-2 L2A from Microsoft Planetary Computer (free, no key)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .indices import compute_indices, monthly_median

STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
COLLECTION = "sentinel-2-l2a"
BANDS = ["B04", "B08", "B11", "SCL"]


def search_items(bbox, start: str, end: str, max_cloud: float):
    import planetary_computer as pc
    from pystac_client import Client

    catalog = Client.open(STAC_URL, modifier=pc.sign_inplace)
    search = catalog.search(
        collections=[COLLECTION],
        bbox=bbox,
        datetime=f"{start}/{end}",
        query={"eo:cloud_cover": {"lt": max_cloud}},
    )
    items = list(search.items())
    print(f"Found {len(items)} scenes ({start} to {end}, cloud < {max_cloud}%)")
    return items


def load_cube(items, bbox, crs: str, resolution: int):
    import odc.stac

    ds = odc.stac.load(
        items,
        bands=BANDS,
        bbox=bbox,
        crs=crs,
        resolution=resolution,
        groupby="solar_day",  # merge tiles from the same overpass
        chunks={"x": 1024, "y": 1024},
    )
    return ds.chunk({"time": -1})


def offsets_for(items, times):
    """Per-time BOA offset (0 or 1000) from each item's processing baseline.

    odc-stac groups items by solar day, so map each item to its day and take
    the day's baseline (tiles from one overpass share a baseline).
    """
    import numpy as np
    import xarray as xr

    from .indices import BOA_OFFSET, has_offset

    by_day = {}
    for it in items:
        day = pd.Timestamp(it.datetime).tz_localize(None).normalize()
        flag = has_offset(it.properties.get("s2:processing_baseline"), np.datetime64(day))
        by_day[day] = by_day.get(day, False) or flag
    vals = [BOA_OFFSET if by_day.get(pd.Timestamp(t).normalize(), False) else 0 for t in times.values]
    return xr.DataArray(vals, dims="time", coords={"time": times})


def build_composites(cfg, aoi_geom) -> tuple[Path, pd.DataFrame]:
    """Pull scenes, compute monthly NDVI/NDMI composites clipped to the AOI, write COGs."""
    import rioxarray  # noqa: F401  (registers .rio)

    bbox = aoi_geom.bounds
    items = search_items(bbox, cfg.start, cfg.end, cfg.max_cloud)
    if not items:
        raise SystemExit("No scenes found. Widen the dates or raise max_cloud_cover.")

    cube = load_cube(items, bbox, cfg.crs, cfg.resolution)
    comp = monthly_median(compute_indices(cube, offsets_for(items, cube.time)))
    comp = comp.rio.write_crs(cfg.crs).rio.clip([aoi_geom], crs="EPSG:4326", drop=True)

    out = cfg.composite_dir
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for t in comp.time.values:
        month = pd.Timestamp(t).strftime("%Y-%m")
        sl = comp.sel(time=t).compute()
        clear_px = int((sl["n_clear"] > 0).sum())
        if clear_px == 0:
            print(f"  {month}: no clear pixels, skipped")
            continue
        for name in ("ndvi", "ndmi"):
            path = out / f"{name}_{month}.tif"
            sl[name].rio.to_raster(path, driver="COG", compress="DEFLATE")
            rows.append({"month": f"{month}-01", "index": name, "path": str(path)})
        print(f"  {month}: written ({clear_px:,} clear pixels)")

    manifest = pd.DataFrame(rows)
    manifest.to_csv(out / "manifest.csv", index=False)
    return out, manifest
