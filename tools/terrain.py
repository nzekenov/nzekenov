# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "rasterio", "scipy"]
# ///
"""Fetch the ground around Oskemen into terrain.json: uv run tools/terrain.py

Source: Copernicus DEM GLO-30 on AWS open data, no account needed.
"""
import json
import math
import os
from pathlib import Path

os.environ |= {"AWS_NO_SIGN_REQUEST": "YES", "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR"}
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from scipy.ndimage import gaussian_filter

CITY = (49.95, 82.61)            # latitude, longitude
CENTRE, WIDTH_KM = (49.93, 82.75), 36
COLS, ROWS, FINE = 300, 180, 3   # the grid kept, and how much finer it is read before smoothing
SMOOTH = 3.5                     # in fine cells

lat, lon = CENTRE
dx = WIDTH_KM / (111.32 * math.cos(math.radians(lat))) / 2
dy = WIDTH_KM * ROWS / COLS / 111.2 / 2
west, south, east, north = lon - dx, lat - dy, lon + dx, lat + dy
z = np.full((ROWS * FINE, COLS * FINE), np.nan)
for a in range(math.floor(south), math.floor(north) + 1):
    for o in range(math.floor(west), math.floor(east) + 1):
        n = f"Copernicus_DSM_COG_10_N{a:02d}_00_E{o:03d}_00_DEM"
        with rasterio.open(f"/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif") as d:
            part = d.read(1, window=from_bounds(west, south, east, north, d.transform), out_shape=z.shape,
                          boundless=True, fill_value=-9999, resampling=Resampling.bilinear).astype(float)
        use = np.isnan(z) & (part > -1000)
        z[use] = part[use]
assert not np.isnan(z).any(), "part of the area has no elevation"
z = gaussian_filter(z, SMOOTH)[FINE // 2::FINE, FINE // 2::FINE]
city = [(CITY[1] - west) / (east - west), (north - CITY[0]) / (north - south)]
Path(__file__).with_name("terrain.json").write_text(json.dumps({"city": city, "metres": z.round(1).tolist()}))
print(f"{z.min():.0f} to {z.max():.0f} m, city at {city[0]:.2f}, {city[1]:.2f}")
