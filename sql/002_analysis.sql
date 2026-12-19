-- Spatial SQL analysis: dry-season NDVI trend per grid cell.
set search_path = ldm, public, extensions;

-- Dry season = Nov-Mar, labelled by the year it ends (Nov 2025-Mar 2026 -> 2026).
create or replace view ldm.dry_season_ndvi as
select aoi_id, cell_no,
       extract(year from month + interval '2 months')::int as season,
       avg(ndvi_mean) as ndvi,
       avg(ndmi_mean) as ndmi,
       count(*) filter (where valid_frac >= 0.5) as good_months
from ldm.monthly_index
where extract(month from month) in (11, 12, 1, 2, 3)
group by 1, 2, 3;

-- Least-squares slope of dry-season NDVI per year. Needs 3+ seasons.
-- Cells that are open water in any season (reservoir margins move with water
-- level) are labelled separately: their NDVI change is hydrology, not land
-- degradation.
create or replace view ldm.ndvi_trend as
select aoi_id, cell_no,
       regr_slope(ndvi, season)  as ndvi_slope_per_year,
       regr_r2(ndvi, season)     as r2,
       count(*)                  as n_seasons,
       case
         when min(ndvi) < 0 or max(ndmi) > 0.2 then 'water / shoreline'
         when count(*) < 3 then 'insufficient data'
         when regr_slope(ndvi, season) <= -0.01 then 'declining'
         when regr_slope(ndvi, season) >=  0.01 then 'improving'
         else 'stable'
       end as status
from ldm.dry_season_ndvi
where good_months >= 2
group by 1, 2;
