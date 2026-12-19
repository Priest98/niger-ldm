-- Core schema. Tables live in a private "ldm" schema (not exposed by the
-- Supabase REST API); the map reads them only through the functions in 002.
create schema if not exists extensions;  -- exists on Supabase; created for plain Postgres
create extension if not exists postgis with schema extensions;
create schema if not exists ldm;
set search_path = ldm, public, extensions;

create table if not exists ldm.aoi (
  id    serial primary key,
  name  text unique not null,
  geom  geometry(MultiPolygon, 4326) not null
);

create table if not exists ldm.grid_cell (
  aoi_id  int not null references ldm.aoi(id) on delete cascade,
  cell_no int not null,
  geom    geometry(MultiPolygon, 4326) not null,
  primary key (aoi_id, cell_no)
);
create index if not exists grid_cell_geom_idx on ldm.grid_cell using gist (geom);

create table if not exists ldm.monthly_index (
  aoi_id     int  not null,
  cell_no    int  not null,
  month      date not null,
  ndvi_mean  real,
  ndmi_mean  real,
  valid_frac real,           -- share of the cell with a clear observation
  primary key (aoi_id, cell_no, month),
  foreign key (aoi_id, cell_no) references ldm.grid_cell(aoi_id, cell_no) on delete cascade
);
create index if not exists monthly_index_month_idx on ldm.monthly_index (month);

create table if not exists ldm.composite (
  aoi_id     int  not null references ldm.aoi(id) on delete cascade,
  month      date not null,
  index_name text not null check (index_name in ('ndvi', 'ndmi')),
  path       text not null,
  primary key (aoi_id, month, index_name)
);
