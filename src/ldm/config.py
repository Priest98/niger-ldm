"""Load project settings from config.yaml."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass
class Config:
    lga: str
    start: str
    end: str
    max_cloud: float
    crs: str
    resolution: int
    grid_size_m: int
    data_dir: Path

    @property
    def boundary_path(self) -> Path:
        return self.data_dir / "boundary.geojson"

    @property
    def composite_dir(self) -> Path:
        return self.data_dir / "composites"


def load_config(path: str | Path = "config.yaml") -> Config:
    raw = yaml.safe_load(Path(path).read_text())
    return Config(
        lga=raw["aoi"]["lga"],
        start=raw["period"]["start"],
        end=raw["period"]["end"],
        max_cloud=float(raw["sentinel"]["max_cloud_cover"]),
        crs=raw["sentinel"]["crs"],
        resolution=int(raw["sentinel"]["resolution_m"]),
        grid_size_m=int(raw["analysis"]["grid_size_m"]),
        data_dir=Path(raw.get("data_dir", "data")),
    )
