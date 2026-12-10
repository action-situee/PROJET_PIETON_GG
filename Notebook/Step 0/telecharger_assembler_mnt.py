"""
Télécharge toutes les dalles d'un MNT listées dans un CSV, puis les assemble en un seul GeoTIFF.

Pensé pour l'export CSV de swisstopo (swissALTI3D : une URL de dalle .tif par ligne), mais marche
avec n'importe quel CSV qui contient des URL : le script récupère toutes les URL trouvées dans le
fichier, quelle que soit la colonne.

Étapes :
  1. téléchargement en parallèle, avec reprise : une dalle déjà présente et complète n'est pas
     retéléchargée, une dalle en échec est retentée ;
  2. assemblage dans un raster virtuel (VRT), qui ne copie aucune donnée ;
  3. export en un seul GeoTIFF compressé et tuilé, optionnellement rééchantillonné (ex. 2 m) et
     découpé au périmètre (ex. partie suisse du Grand Genève).

Usage (depuis la racine du dépôt) :
    python "Notebook/Step 0/telecharger_assembler_mnt.py" chemin/vers/liens.csv

Dépendances : requests, rasterio, geopandas (déjà dans l'environnement du projet).
"""
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT

# ----------------------------------------------------------------------------- paramètres
CSV_PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("liens_swissalti3d.csv")
TILES_DIR = Path("Data/input/attributs/GG/topographie/dalles_mnt_swiss.csv")         # dalles téléchargées
OUT_TIF = Path("Data/input/attributs/GG/topographie/mnt_ge_vd_2m.tif")      # MNT assemblé
TARGET_RES_M = 2.0          # résolution de sortie (m) ; None = résolution des dalles
CLIP_TO = Path("Data/input/network_agreg/AGGLO_PERIMETRE_AVEC_LAC-SHP/AGGLO_PERIMETRE_AVEC_LAC.shp")
CLIP_BUFFER_M = 200         # marge autour du périmètre ; CLIP_TO = None pour ne pas découper
N_WORKERS = 8               # téléchargements en parallèle
RETRIES = 4
TIMEOUT_S = 120


# ----------------------------------------------------------------------------- 1. téléchargement
def read_urls(csv_path):
    text = Path(csv_path).read_text(encoding="utf-8", errors="ignore")
    urls = re.findall(r"https?://[^\s,;\"']+", text)
    urls = list(dict.fromkeys(u.strip() for u in urls))            # dédoublonne, garde l'ordre
    tifs = [u for u in urls if u.lower().split("?")[0].endswith((".tif", ".tiff"))]
    return tifs or urls


def download(url, dest_dir):
    name = url.split("?")[0].rstrip("/").split("/")[-1]
    dest = dest_dir / name
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, RETRIES + 1):
        try:
            with requests.get(url, stream=True, timeout=TIMEOUT_S) as r:
                r.raise_for_status()
                expected = int(r.headers.get("Content-Length", 0))
                if dest.exists() and expected and dest.stat().st_size == expected:
                    return dest, "déjà là"
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        f.write(chunk)
            if expected and tmp.stat().st_size != expected:
                raise IOError(f"taille {tmp.stat().st_size} au lieu de {expected}")
            tmp.replace(dest)
            return dest, "ok"
        except Exception as exc:                                    # réseau, HTTP, taille
            if attempt == RETRIES:
                return None, f"échec ({exc})"
            time.sleep(2 ** attempt)


def download_all(urls, dest_dir):
    dest_dir.mkdir(parents=True, exist_ok=True)
    done, failed = [], []
    with ThreadPoolExecutor(max_workers=N_WORKERS) as pool:
        futures = {pool.submit(download, u, dest_dir): u for u in urls}
        for i, fut in enumerate(as_completed(futures), start=1):
            path, status = fut.result()
            (done if path else failed).append(path or futures[fut])
            if i % 50 == 0 or i == len(urls):
                print(f"  {i:,}/{len(urls):,} dalles traitées ({len(failed)} échecs)")
    if failed:
        Path(dest_dir / "echecs.txt").write_text("\n".join(failed), encoding="utf-8")
        print(f"⚠️ {len(failed)} dalles en échec, listées dans {dest_dir / 'echecs.txt'} : relancer le script")
    return done


# ----------------------------------------------------------------------------- 2-3. assemblage
def build_vrt(tiles, vrt_path):
    """Raster virtuel des dalles (aucune copie de données)."""
    from osgeo import gdal                                           # GDAL Python, livré avec QGIS
    opts = gdal.BuildVRTOptions(resampleAlg="bilinear")
    gdal.BuildVRT(str(vrt_path), [str(t) for t in tiles], options=opts).FlushCache()
    return vrt_path


def build_vrt_without_gdal(tiles, vrt_path):
    """Repli si le module osgeo n'est pas installé : même VRT, écrit à la main."""
    with rasterio.open(tiles[0]) as s0:
        crs, dtype, res, nodata = s0.crs, s0.dtypes[0], s0.res, s0.nodata
    bounds = []
    for t in tiles:
        with rasterio.open(t) as s:
            bounds.append((t, s.bounds, s.width, s.height))
    xmin = min(b.left for _, b, _, _ in bounds); xmax = max(b.right for _, b, _, _ in bounds)
    ymin = min(b.bottom for _, b, _, _ in bounds); ymax = max(b.top for _, b, _, _ in bounds)
    W, H = round((xmax - xmin) / res[0]), round((ymax - ymin) / res[1])
    gdal_type = {"float32": "Float32", "float64": "Float64", "int16": "Int16", "uint16": "UInt16"}[dtype]
    srcs = []
    for t, b, w, h in bounds:
        xo, yo = round((b.left - xmin) / res[0]), round((ymax - b.top) / res[1])
        srcs.append(f'<SimpleSource><SourceFilename relativeToVRT="0">{Path(t).resolve()}</SourceFilename>'
                    f'<SourceBand>1</SourceBand><SrcRect xOff="0" yOff="0" xSize="{w}" ySize="{h}"/>'
                    f'<DstRect xOff="{xo}" yOff="{yo}" xSize="{w}" ySize="{h}"/></SimpleSource>')
    nd = f"<NoDataValue>{nodata}</NoDataValue>" if nodata is not None else ""
    vrt_path.write_text(
        f'<VRTDataset rasterXSize="{W}" rasterYSize="{H}"><SRS>{crs.to_wkt()}</SRS>'
        f"<GeoTransform>{xmin}, {res[0]}, 0, {ymax}, 0, {-res[1]}</GeoTransform>"
        f'<VRTRasterBand dataType="{gdal_type}" band="1">{nd}{"".join(srcs)}</VRTRasterBand></VRTDataset>',
        encoding="utf-8")
    return vrt_path


def export_tif(vrt_path, out_tif):
    """VRT -> un GeoTIFF, écrit bloc par bloc (jamais tout en mémoire) :
    rééchantillonnage par moyenne, emprise réduite au périmètre et pixels hors périmètre en nodata."""
    from rasterio.features import geometry_mask
    from rasterio.windows import transform as window_transform
    with rasterio.open(vrt_path) as src:
        res = TARGET_RES_M or src.res[0]
        left, bottom, right, top = src.bounds
        clip_geom = None
        if CLIP_TO and Path(CLIP_TO).exists():
            import geopandas as gpd
            clip_geom = gpd.read_file(CLIP_TO).to_crs(src.crs).buffer(CLIP_BUFFER_M).union_all()
            cl, cb, cr, ct = clip_geom.bounds
            left, bottom, right, top = max(left, cl), max(bottom, cb), min(right, cr), min(top, ct)
        left, top = res * (left // res), res * -(-top // res)            # calage sur la grille de sortie
        width, height = int(-(-(right - left) // res)), int(-(-(top - bottom) // res))
        transform = rasterio.transform.from_origin(left, top, res, res)
        nodata = src.nodata if src.nodata is not None else -9999.0
        profile = dict(driver="GTiff", width=width, height=height, count=1, dtype="float32",
                       crs=src.crs, transform=transform, nodata=nodata,
                       compress="deflate", predictor=3, tiled=True, blockxsize=512, blockysize=512,
                       BIGTIFF="IF_SAFER")
        with WarpedVRT(src, crs=src.crs, transform=transform, width=width, height=height,
                       resampling=Resampling.average, nodata=nodata) as vrt, \
             rasterio.open(out_tif, "w", **profile) as dst:
            for _, win in dst.block_windows(1):
                block = vrt.read(1, window=win).astype("float32")
                if clip_geom is not None:
                    outside = geometry_mask([clip_geom], out_shape=block.shape,
                                            transform=window_transform(win, transform))
                    block[outside] = nodata
                dst.write(block, 1, window=win)
    with rasterio.open(out_tif) as s:
        print(f"✔ {out_tif} : {s.width:,} x {s.height:,} px de {s.res[0]:g} m, {s.crs}, "
              f"{out_tif.stat().st_size / 1e6:,.0f} Mo")


# ----------------------------------------------------------------------------- main
if __name__ == "__main__":
    urls = read_urls(CSV_PATH)
    print(f"{len(urls):,} dalles listées dans {CSV_PATH}")
    tiles = sorted(p for p in download_all(urls, TILES_DIR) if p)
    print(f"{len(tiles):,} dalles disponibles dans {TILES_DIR}")
    vrt = TILES_DIR / "mosaique.vrt"
    try:
        build_vrt(tiles, vrt)
    except ImportError:
        build_vrt_without_gdal(tiles, vrt)
    print(f"VRT : {vrt}")
    OUT_TIF.parent.mkdir(parents=True, exist_ok=True)
    export_tif(vrt, OUT_TIF)
