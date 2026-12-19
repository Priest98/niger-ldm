"""Load results into Supabase Postgres/PostGIS."""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def connect():
    import psycopg
    from dotenv import load_dotenv

    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("Set DATABASE_URL in .env (Supabase > Connect > Session pooler).")
    return psycopg.connect(url)


def migrate():
    with connect() as conn:
        for f in sorted(SQL_DIR.glob("*.sql")):
            print(f"Applying {f.name}")
            conn.execute(f.read_text())
        conn.commit()


def load(aoi_name: str, aoi_geom, cells_wgs84, stats: pd.DataFrame, manifest: pd.DataFrame):
    with connect() as conn, conn.cursor() as cur:
        cur.execute("set search_path = ldm, public, extensions")
        cur.execute(
            """insert into ldm.aoi (name, geom)
               values (%s, ST_Multi(ST_GeomFromText(%s, 4326)))
               on conflict (name) do update set geom = excluded.geom
               returning id""",
            (aoi_name, aoi_geom.wkt),
        )
        aoi_id = cur.fetchone()[0]

        # Upsert (not delete + insert): deleting cells would cascade and wipe
        # months loaded by earlier runs. The grid is deterministic per AOI/size.
        cur.executemany(
            """insert into ldm.grid_cell (aoi_id, cell_no, geom)
               values (%s, %s, ST_Multi(ST_GeomFromText(%s, 4326)))
               on conflict (aoi_id, cell_no) do update set geom = excluded.geom""",
            [(aoi_id, gid, g.wkt) for gid, g in cells_wgs84],
        )

        cur.executemany(
            """insert into ldm.monthly_index (aoi_id, cell_no, month, ndvi_mean, ndmi_mean, valid_frac)
               values (%s, %s, %s, %s, %s, %s)
               on conflict (aoi_id, cell_no, month) do update
               set ndvi_mean = excluded.ndvi_mean, ndmi_mean = excluded.ndmi_mean,
                   valid_frac = excluded.valid_frac""",
            [
                (aoi_id, int(r.grid_id), r.month, _f(r.ndvi_mean), _f(r.ndmi_mean), _f(r.valid_frac))
                for r in stats.itertuples()
            ],
        )

        cur.executemany(
            """insert into ldm.composite (aoi_id, month, index_name, path)
               values (%s, %s, %s, %s)
               on conflict (aoi_id, month, index_name) do update set path = excluded.path""",
            [(aoi_id, r.month, r.index, r.path) for r in manifest.itertuples()],
        )
        conn.commit()
    print(f"Loaded {len(cells_wgs84)} cells and {len(stats)} cell-months for {aoi_name}")


def _f(x):
    return None if pd.isna(x) else float(x)
