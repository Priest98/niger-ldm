"""CLI: python -m ldm {boundary|pull|migrate|load|all}"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from .config import load_config


def cmd_boundary(cfg):
    from .boundaries import fetch_lga

    fetch_lga(cfg.lga, cfg.boundary_path)


def cmd_pull(cfg):
    from shapely.geometry import mapping

    from .boundaries import read_boundary
    from .sentinel import build_composites
    from .zonal import _project, cells_to_wgs84, grid_stats, make_grid

    geom, name = read_boundary(cfg.boundary_path)
    _, manifest = build_composites(cfg, geom)

    cells = make_grid(_project(geom, "EPSG:4326", cfg.crs), cfg.grid_size_m)
    stats = grid_stats(manifest, cells, len(cells))
    stats.to_csv(cfg.data_dir / "monthly_index.csv", index=False)

    fc = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "id": gid, "properties": {"cell_no": gid}, "geometry": mapping(g)}
            for gid, g in cells_to_wgs84(cells, cfg.crs)
        ],
    }
    (cfg.data_dir / "grid.geojson").write_text(json.dumps(fc))
    print(f"{name}: {len(cells)} grid cells, {len(stats)} cell-month rows")


def cmd_migrate(cfg):
    from .db import migrate

    migrate()


def cmd_load(cfg):
    from shapely.geometry import shape

    from .boundaries import read_boundary
    from .db import load

    geom, name = read_boundary(cfg.boundary_path)
    grid = json.loads((cfg.data_dir / "grid.geojson").read_text())
    cells = [(f["properties"]["cell_no"], shape(f["geometry"])) for f in grid["features"]]
    stats = pd.read_csv(cfg.data_dir / "monthly_index.csv")
    manifest = pd.read_csv(cfg.composite_dir / "manifest.csv")
    load(name, geom, cells, stats, manifest)


COMMANDS = {"boundary": cmd_boundary, "pull": cmd_pull, "migrate": cmd_migrate, "load": cmd_load}


def main():
    p = argparse.ArgumentParser(prog="ldm", description="Niger State Land Degradation Monitor")
    p.add_argument("command", choices=[*COMMANDS, "all"])
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--start", help="override period.start (YYYY-MM-DD)")
    p.add_argument("--end", help="override period.end (YYYY-MM-DD)")
    p.add_argument("--resolution", type=int, help="override sentinel.resolution_m")
    p.add_argument("--data-dir", help="override data_dir (e.g. one folder per season)")
    args = p.parse_args()
    cfg = load_config(args.config)
    if args.start:
        cfg.start = args.start
    if args.end:
        cfg.end = args.end
    if args.resolution:
        cfg.resolution = args.resolution
    if args.data_dir:
        from pathlib import Path

        cfg.data_dir = Path(args.data_dir)
    steps = ["boundary", "pull", "migrate", "load"] if args.command == "all" else [args.command]
    for s in steps:
        print(f"== {s} ==")
        COMMANDS[s](cfg)


if __name__ == "__main__":
    main()
