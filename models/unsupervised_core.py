"""QGIS-independent unsupervised K-Means classification for stacked GeoTIFFs.

Input: one stacked multispectral GeoTIFF.
Outputs:
  1) single-band classified GeoTIFF where values 1..N are clusters
  2) dissolved cluster polygons GeoPackage/GeoJSON for direct map display
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import shapes, sieve
from shapely.geometry import shape
from sklearn.cluster import MiniBatchKMeans
from sklearn.preprocessing import StandardScaler


def compute_unsupervised(
    raster_path: str,
    out_dir: str,
    *,
    n_clusters: int = 5,
    sample_size: int = 250_000,
    random_state: int = 42,
    sieve_size: int = 16,
) -> dict:
    """Run K-Means clustering on a stacked raster and polygonize clusters.

    This version is intended for direct GUI map display. It does NOT summarize
    by census tract. Instead, it converts the classified raster into cluster
    polygons and dissolves them by cluster id.
    """
    raster_path = str(raster_path)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    with rasterio.open(raster_path) as src:
        if src.count < 2:
            raise ValueError(
                f"Expected a stacked raster with at least 2 bands; got {src.count}."
            )

        image = src.read().astype("float32")
        profile = src.profile.copy()
        nodata = src.nodata
        crs = src.crs
        crs_text = str(src.crs)
        transform = src.transform

    bands, rows, cols = image.shape
    pixels = image.reshape(bands, rows * cols).T

    valid_mask = np.all(np.isfinite(pixels), axis=1)
    valid_mask &= ~np.all(pixels == 0, axis=1)
    if nodata is not None:
        valid_mask &= ~np.any(pixels == nodata, axis=1)

    valid_pixels = pixels[valid_mask]
    if valid_pixels.size == 0:
        raise ValueError("No valid pixels found. Check NoData values and raster bands.")

    rng = np.random.default_rng(random_state)
    if valid_pixels.shape[0] > sample_size:
        sample_idx = rng.choice(valid_pixels.shape[0], size=sample_size, replace=False)
        train_pixels = valid_pixels[sample_idx]
    else:
        train_pixels = valid_pixels

    scaler = StandardScaler()
    train_scaled = scaler.fit_transform(train_pixels)
    all_scaled = scaler.transform(valid_pixels)

    kmeans = MiniBatchKMeans(
        n_clusters=n_clusters,
        random_state=random_state,
        batch_size=10_000,
        n_init="auto",
    )
    kmeans.fit(train_scaled)
    labels = kmeans.predict(all_scaled).astype("uint8") + 1

    classified_flat = np.zeros(rows * cols, dtype="uint8")
    classified_flat[valid_mask] = labels
    classified = classified_flat.reshape(rows, cols)

    # Remove very tiny isolated pixel regions so polygon output is manageable.
    if sieve_size and sieve_size > 1:
        classified_for_vectors = sieve(classified, size=sieve_size, connectivity=8)
    else:
        classified_for_vectors = classified

    out_tif = out_dir / "unsupervised_kmeans.tif"
    profile.update(count=1, dtype="uint8", nodata=0, compress="lzw")
    with rasterio.open(out_tif, "w", **profile) as dst:
        dst.write(classified, 1)

    # Polygonize the classified raster and dissolve by cluster id.
    polygon_records = []
    mask = classified_for_vectors > 0
    for geom, value in shapes(classified_for_vectors, mask=mask, transform=transform):
        cluster_id = int(value)
        if cluster_id <= 0:
            continue
        polygon_records.append({"cluster_id": cluster_id, "geometry": shape(geom)})

    if not polygon_records:
        raise ValueError("Could not polygonize classified raster. No cluster polygons produced.")

    gdf = gpd.GeoDataFrame(polygon_records, crs=crs)

    # Dissolve keeps the map lightweight: one MultiPolygon feature per cluster.
    cluster_gdf = gdf.dissolve(by="cluster_id", as_index=False)
    cluster_gdf["cluster_label"] = cluster_gdf["cluster_id"].apply(lambda x: f"Cluster {int(x)}")

    # Area works best in projected CRS. If CRS is geographic, this is degree-based.
    cluster_gdf["cluster_area"] = cluster_gdf.geometry.area.round(3)

    # IMPORTANT for the web map: GeoJSON/MapLibre expects WGS84 coordinates.
    # Save the display layer as EPSG:4326 so the browser can draw it correctly.
    if cluster_gdf.crs is None:
        raise ValueError(
            "Input raster has no CRS. Assign a CRS to the stacked GeoTIFF before running this model."
        )
    cluster_gdf_wgs84 = cluster_gdf.to_crs("EPSG:4326")

    out_gpkg = out_dir / "unsupervised_clusters.gpkg"
    out_geojson = out_dir / "unsupervised_clusters.geojson"
    cluster_gdf_wgs84.to_file(out_gpkg, driver="GPKG", layer="clusters")
    out_geojson.write_text(cluster_gdf_wgs84.to_json(), encoding="utf-8")

    unique, counts = np.unique(labels, return_counts=True)
    total_valid = int(counts.sum())
    cluster_counts = {f"cluster_{int(k)}_pixels": int(v) for k, v in zip(unique, counts)}
    cluster_percents = {
        f"cluster_{int(k)}_percent": round(float(v) * 100.0 / total_valid, 2)
        for k, v in zip(unique, counts)
    }

    dominant_cluster = int(unique[np.argmax(counts)]) if counts.size else None
    dominant_percent = round(float(counts.max()) * 100.0 / total_valid, 2) if counts.size else None

    stats = {
        "unsupervised_scene_clusters": int(n_clusters),
        "unsupervised_valid_pixels": total_valid,
        "unsupervised_bands_used": int(bands),
        "unsup_dominant_cluster": dominant_cluster,
        "unsup_dominant_percent": dominant_percent,
        "geotiff": str(out_tif),
        "cluster_gpkg": str(out_gpkg),
        "cluster_geojson": str(out_geojson),
        **cluster_counts,
        **cluster_percents,
    }

    logs = (
        f"Unsupervised K-Means complete. Input bands: {bands}; clusters: {n_clusters}; "
        f"valid pixels: {total_valid}; CRS: {crs_text}; raster output: {out_tif}; "
        f"polygon output: {out_gpkg}"
    )
    return {"stats": stats, "logs": logs}
