-- Read-only functions the web map calls via Supabase RPC (anon key).
set search_path = ldm, public, extensions;

create or replace function public.ldm_months(p_aoi text)
returns setof date
language sql stable security definer
set search_path = ldm, public, extensions
as $$
  select distinct m.month
  from ldm.monthly_index m join ldm.aoi a on a.id = m.aoi_id
  where a.name = p_aoi
  order by 1;
$$;

create or replace function public.ldm_month_geojson(p_aoi text, p_month date)
returns json
language sql stable security definer
set search_path = ldm, public, extensions
as $$
  select json_build_object(
    'type', 'FeatureCollection',
    'features', coalesce(json_agg(json_build_object(
      'type', 'Feature',
      'id', g.cell_no,
      'geometry', ST_AsGeoJSON(g.geom, 5)::json,
      'properties', json_build_object(
        'ndvi', round(m.ndvi_mean::numeric, 3),
        'ndmi', round(m.ndmi_mean::numeric, 3),
        'valid', round(m.valid_frac::numeric, 2)
      )
    )), '[]'::json)
  )
  from ldm.grid_cell g
  join ldm.aoi a on a.id = g.aoi_id
  join ldm.monthly_index m on m.aoi_id = g.aoi_id and m.cell_no = g.cell_no
  where a.name = p_aoi and m.month = p_month;
$$;

create or replace function public.ldm_trend_geojson(p_aoi text)
returns json
language sql stable security definer
set search_path = ldm, public, extensions
as $$
  select json_build_object(
    'type', 'FeatureCollection',
    'features', coalesce(json_agg(json_build_object(
      'type', 'Feature',
      'id', g.cell_no,
      'geometry', ST_AsGeoJSON(g.geom, 5)::json,
      'properties', json_build_object(
        'slope', round(t.ndvi_slope_per_year::numeric, 4),
        'r2', round(t.r2::numeric, 2),
        'seasons', t.n_seasons,
        'status', t.status
      )
    )), '[]'::json)
  )
  from ldm.grid_cell g
  join ldm.aoi a on a.id = g.aoi_id
  join ldm.ndvi_trend t on t.aoi_id = g.aoi_id and t.cell_no = g.cell_no
  where a.name = p_aoi;
$$;

revoke all on function public.ldm_months(text) from public;
revoke all on function public.ldm_month_geojson(text, date) from public;
revoke all on function public.ldm_trend_geojson(text) from public;
grant execute on function public.ldm_months(text) to anon, authenticated;
grant execute on function public.ldm_month_geojson(text, date) to anon, authenticated;
grant execute on function public.ldm_trend_geojson(text) to anon, authenticated;
