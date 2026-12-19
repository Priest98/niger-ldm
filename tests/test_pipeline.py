import numpy as np
import pandas as pd
import xarray as xr
from shapely.geometry import box

from ldm.indices import compute_indices, harmonize, monthly_median
from ldm.zonal import make_grid, zonal_mean


def _cube(dates, b04, b08, b11, scl):
    t = pd.to_datetime(dates)
    shape = (len(t), 2, 2)

    def arr(v):
        return xr.DataArray(np.full(shape, v, dtype="uint16"), dims=("time", "y", "x"), coords={"time": t})

    return xr.Dataset({"B04": arr(b04), "B08": arr(b08), "B11": arr(b11), "SCL": arr(scl)})


def test_baseline_offset_removed():
    old = harmonize(_cube(["2021-12-01"], 1000, 3000, 2000, 4))
    new = harmonize(_cube(["2022-12-01"], 2000, 4000, 3000, 4))
    # Same surface after removing the +1000 offset
    np.testing.assert_allclose(old["B04"].values, new["B04"].values)
    np.testing.assert_allclose(old["B08"].values, 0.3)


def test_baseline_from_item_not_date():
    from ldm.indices import has_offset

    # Reprocessed scene dated before the cutoff but on baseline 04.00 -> has offset
    assert has_offset("04.00", np.datetime64("2022-01-10"))
    assert has_offset("05.10", np.datetime64("2021-06-01"))
    assert not has_offset("03.00", np.datetime64("2022-03-01"))
    assert not has_offset(None, np.datetime64("2021-12-01"))  # date fallback
    assert has_offset(None, np.datetime64("2022-02-01"))


def test_explicit_offsets_override_date():
    ds = _cube(["2022-01-10"], 2000, 4000, 3000, 4)  # pre-cutoff date, offset data
    offs = xr.DataArray([1000], dims="time", coords={"time": ds.time})
    out = harmonize(ds, offs)
    np.testing.assert_allclose(out["B08"].values, 0.3)


def test_ndvi_ndmi_values():
    idx = compute_indices(_cube(["2021-12-01"], 1000, 3000, 2000, 4))
    np.testing.assert_allclose(idx["ndvi"].values, 0.5, rtol=1e-6)
    np.testing.assert_allclose(idx["ndmi"].values, 0.2, rtol=1e-6)


def test_cloud_pixels_masked():
    idx = compute_indices(_cube(["2021-12-01"], 1000, 3000, 2000, 9))  # SCL 9 = high cloud
    assert np.isnan(idx["ndvi"].values).all()


def test_nodata_zero_masked():
    idx = compute_indices(_cube(["2021-12-01"], 0, 0, 0, 4))
    assert np.isnan(idx["ndvi"].values).all()


def test_monthly_median_ignores_clouds():
    a = compute_indices(_cube(["2021-12-01"], 1000, 3000, 2000, 4))
    b = compute_indices(_cube(["2021-12-11"], 1000, 3000, 2000, 8))
    c = compute_indices(_cube(["2021-12-21"], 1000, 5000, 2000, 5))
    comp = monthly_median(xr.concat([a, b, c], dim="time"))
    assert comp.sizes["time"] == 1
    assert int(comp["n_clear"].values[0, 0, 0]) == 2
    expected = np.median([0.5, (5000 - 1000) / 6000])
    np.testing.assert_allclose(comp["ndvi"].values[0, 0, 0], expected, rtol=1e-6)


def test_zonal_mean():
    zones = np.array([[1, 1], [2, 0]])
    vals = np.array([[0.2, np.nan], [0.6, 0.9]])
    mean, frac = zonal_mean(vals, zones, 2)
    np.testing.assert_allclose(mean, [0.2, 0.6])
    np.testing.assert_allclose(frac, [0.5, 1.0])


def test_grid_covers_aoi():
    aoi = box(0, 0, 3500, 2500)
    cells = make_grid(aoi, 1000)
    total = sum(g.area for _, g in cells)
    assert abs(total - aoi.area) / aoi.area < 0.05
    assert [gid for gid, _ in cells] == list(range(1, len(cells) + 1))
