"""Fetch a Niger State LGA boundary from geoBoundaries (CC BY 4.0)."""
from __future__ import annotations

import difflib
import json
from pathlib import Path

GB_API = "https://www.geoboundaries.org/api/current/gbOpen/NGA/ADM2/"

# Rough Niger State extent (lon/lat). geoBoundaries ADM2 has no state field,
# and some LGA names repeat across Nigerian states, so we filter by centroid.
NIGER_STATE_BBOX = (3.3, 8.2, 7.6, 11.6)


def _in_niger_state(geom) -> bool:
    c = geom.centroid
    minx, miny, maxx, maxy = NIGER_STATE_BBOX
    return minx <= c.x <= maxx and miny <= c.y <= maxy


def fetch_lga(name: str, out_path: Path) -> Path:
    import geopandas as gpd
    import requests

    meta = requests.get(GB_API, timeout=60).json()
    gj = requests.get(meta["gjDownloadURL"], timeout=300).json()
    gdf = gpd.GeoDataFrame.from_features(gj["features"], crs="EPSG:4326")
    gdf = gdf[gdf.geometry.apply(_in_niger_state)]

    sel = gdf[gdf["shapeName"].str.lower() == name.lower()]
    if sel.empty:
        close = difflib.get_close_matches(name, gdf["shapeName"].tolist(), n=5)
        raise SystemExit(f"LGA '{name}' not found in Niger State. Close matches: {close}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sel = sel[["shapeName", "shapeID", "geometry"]].dissolve(by="shapeName").reset_index()
    out_path.write_text(sel.to_json())
    print(f"Saved {name} boundary -> {out_path}")
    return out_path


def read_boundary(path: Path):
    """Return (shapely geometry in EPSG:4326, LGA name)."""
    from shapely.geometry import shape

    fc = json.loads(Path(path).read_text())
    feat = fc["features"][0]
    return shape(feat["geometry"]), feat["properties"]["shapeName"]
