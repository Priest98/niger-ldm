# Niger State Land Degradation Monitor

An open pipeline that tracks vegetation and surface-moisture change across Niger State, Nigeria, from free Sentinel-2 imagery. Results go into a PostGIS database and are served to a public web map.

![Bosso LGA, December 2025](docs/quicklook_bosso_2025-12.png)

*Bosso LGA, December 2025: cloud-masked monthly median NDVI (left) and NDMI (right). In the north, the Shiroro reservoir shows negative NDVI and high moisture.*

## Results: Bosso LGA, dry seasons 2020–2026

![Trend map and time series](docs/trend_bosso_2020-2026.png)

The pipeline processed 7 dry seasons (35 months, about 750 Sentinel-2 scenes) into 71,540 cell-month records over 2,044 one-km cells. The live database is on Supabase.

- **Land cover is mostly stable.** On 1,770 cells (86.6%), dry-season NDVI stayed between 0.27 and 0.31 every year from 2020 to 2026, a median trend of +0.0005 per year.
- **About 226 km² of land became open water in 2021.** These cells were dry savanna in the 2020 and 2021 dry seasons (raw reflectance checked: red 0.17, NIR 0.27, SWIR 0.35) and have been water every dry season since 2022. The timing matches the Zungeru hydropower reservoir on the Kaduna River: its diversion channel was closed for filling in 2021, and the first turbine generated power in March 2022. Without separating these cells, the LGA-wide average falls from 0.30 to 0.21, which would wrongly suggest widespread degradation.
- **Of 41 declining cells, 36 lie within 2 km of the new shoreline** (found with a PostGIS `ST_DWithin` query), so their decline is most likely an inundation-fringe effect. Only 5 cells show inland decline: a 4 km² cluster in the far north-west and one cell in the south. These are the candidates for field verification.

## Why

Many smallholder areas in Niger State are losing vegetation cover and soil moisture, both signs of land degradation, but nobody monitors them routinely. This project turns open satellite data into a 1 km grid of monthly indicators and a dry-season trend per cell. Anyone can then query the grid with SQL or explore it on a map.

## Pipeline

```
geoBoundaries (LGA)  ─┐
                      ├─► Sentinel-2 L2A (Planetary Computer STAC)
                      │     ├─ harmonise processing baseline 04.00 offset
                      │     ├─ mask cloud / shadow / cirrus (SCL)
                      │     ├─ NDVI, NDMI per acquisition
                      │     └─ monthly median composites ──► Cloud-Optimised GeoTIFFs
                      │
                      └─► 1 km analysis grid ──► zonal means ──► PostGIS (Supabase)
                                                                    ├─ dry-season NDVI trend (regr_slope)
                                                                    └─ RPC functions ──► MapLibre web map
```

| Step | Tooling |
|---|---|
| Ingest | `pystac-client`, `planetary-computer`, `odc-stac` (lazy, dask-backed) |
| Raster processing | `xarray`, `rioxarray`, `rasterio` |
| Vector + grid | `shapely`, `pyproj`, `geopandas` |
| Database | PostgreSQL + PostGIS on Supabase, `psycopg` |
| Analysis | Spatial SQL: seasonal aggregation, least-squares trend per cell |
| QA | `pytest` unit tests for indices, masking, harmonisation, zonal stats; `ruff`; GitHub Actions CI |

## Method notes

- **Baseline harmonisation.** Sentinel-2 L2A scenes on processing baseline 04.00 or later carry a +1000 reflectance offset. The offset is read from each scene's own `s2:processing_baseline`, not inferred from the 25 Jan 2022 cutoff date. Over Bosso, 7 scenes from the 2021/22 season were already on 04.00 before that date, and a date-based rule under-read December 2021 NDVI by 0.04 (0.208 instead of 0.248). A unit test covers this case.
- **Water masking.** A cell with NDVI below 0 or NDMI above 0.2 in any season is labelled `water / shoreline` and excluded from the degradation trend. Reservoir margins change with water level and hydrology, not with land condition.
- **Resolution.** The multi-year run uses 60 m composites: about 280 pixels per 1 km cell, and roughly 5× faster than 20 m because it reads the imagery's lower-resolution overviews. Use 20 m for detailed maps of a single month.
- **Cloud masking.** The pipeline keeps only SCL classes 4–7 (vegetation, bare soil, water, unclassified) and drops cloud, cloud shadow, cirrus and saturated pixels. Each composite records a per-pixel count of clear observations.
- **Seasonality.** Niger State is very cloudy from June to October, so trends use dry-season (Nov–Mar) means, labelled by the year each season ends. Cells need at least 2 months with ≥50% clear coverage, and the trend needs at least 3 seasons.
- **Trend classes.** NDVI change of ≤ −0.01 per year is *declining*, ≥ +0.01 is *improving*, and anything in between is *stable*. These thresholds are a starting point and should be calibrated against field observations.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest -q

cp .env.example .env        # paste your Supabase session-pooler connection string

python -m ldm boundary      # fetch the LGA in config.yaml from geoBoundaries
python -m ldm pull          # Sentinel-2 -> COG composites + 1 km grid stats in data/
python -m ldm migrate       # create schema, analysis views, API functions
python -m ldm load          # push results to PostGIS
# or: python -m ldm all
```

Edit `config.yaml` to change the LGA or the date range. The default covers one dry season, which makes a quick end-to-end test. Widen it to `2019-11-01 .. 2026-03-31` to fill the trend view.

**Runtime (Bosso, ~1,600 km², 2-core machine):** about 10 minutes per dry season at 60 m, or about 5 minutes per month at 20 m. Most of that time is downloading imagery. To pull several seasons, run one per data dir: `python -m ldm pull --start 2023-11-01 --end 2024-03-31 --resolution 60 --data-dir data/seasons/2024`.

## Database

| Object | Purpose |
|---|---|
| `ldm.aoi` | Study area boundary |
| `ldm.grid_cell` | 1 km analysis cells (GiST-indexed) |
| `ldm.monthly_index` | NDVI / NDMI mean and clear-coverage fraction per cell per month |
| `ldm.composite` | Paths to the COG composites |
| `ldm.dry_season_ndvi` | Seasonal aggregation view |
| `ldm.ndvi_trend` | Per-cell slope, R² and status |
| `public.ldm_months(aoi)` | RPC: list of available months |
| `public.ldm_month_geojson(aoi, month)` | RPC: GeoJSON for one month |
| `public.ldm_trend_geojson(aoi)` | RPC: GeoJSON of trend status |

The tables sit in a private `ldm` schema, so the public key can only call the read-only RPC functions and can't read the tables directly.

### Example query

```sql
-- Cells in Bosso with the steepest dry-season NDVI decline
select cell_no, round(ndvi_slope_per_year::numeric, 4) as slope, n_seasons
from ldm.ndvi_trend t join ldm.aoi a on a.id = t.aoi_id
where a.name = 'Bosso' and status = 'declining'
order by ndvi_slope_per_year
limit 10;
```

## Roadmap

- [x] Ingest, harmonise and cloud-mask Sentinel-2; monthly NDVI/NDMI composites
- [x] 1 km grid, zonal statistics, PostGIS schema, trend analysis, RPC API
- [x] Multi-year run (dry seasons 2020–2026), water masking, reservoir-fringe analysis
- [ ] Field-verify the 5 inland declining cells
- [ ] MapLibre web map (month slider, trend layer, cell pop-ups)
- [ ] Add CHIRPS rainfall so vegetation decline can be separated from drought
- [ ] Add ISRIC SoilGrids (texture, organic carbon) to describe soil context per cell
- [ ] Scheduled monthly update via GitHub Actions

## Data and licences

- Sentinel-2 L2A: Copernicus / ESA, via Microsoft Planetary Computer
- LGA boundaries: [geoBoundaries](https://www.geoboundaries.org) (CC BY 4.0)

Author: Abdulrasaq Adam Olayinka, M.Sc. Soil Science (Soil Survey), University of Ilorin (thesis submitted, award pending).
