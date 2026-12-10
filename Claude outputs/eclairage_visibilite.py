"""
Exploration : un attribut « éclairage » plus réaliste à partir de la carte de pollution lumineuse
du Grand Genève (SITG, AGGLO_VISIBILITE_ECLAIRAGE, raster 1 m, EPSG:2056).

Valeur du raster = nombre de sources lumineuses artificielles visibles depuis chaque m², en tenant
compte du relief et des obstacles (donnée élaborée pour la faune, base de la « trame noire »).
Ce n'est pas un éclairement en lux : c'est un proxy de « je suis dans un environnement éclairé ».

Ce script :
  1. échantillonne le raster le long de chaque segment du réseau vélo (un point tous les STEP_M mètres),
     éventuellement en prenant le max dans un petit carré autour du point (FOCAL_RADIUS_M) ;
  2. calcule des indicateurs par segment :
       n_moy       nombre moyen de sources visibles
       n_p10       10e centile le long du segment (la partie la plus sombre)
       part_eclairee  part de la longueur avec au moins N_MIN sources visibles
       noir_max_m  plus long tronçon continu sans source visible (m)
  3. propose trois scores candidats dans [0, 1] :
       score_sat    = min(1, log(1 + n_moy) / log(1 + N_SAT))     saturation logarithmique
       score_part   = part_eclairee
       score_combine = score_sat × (1 − noir_max_m / longueur)    pénalise les trous noirs
  4. produit des figures de contrôle et exporte les indicateurs (parquet + gpkg) pour QGIS.

Usage : adapter les chemins ci-dessous, puis `python eclairage_visibilite.py`.
"""
from pathlib import Path
import time

import numpy as np
import pandas as pd
import geopandas as gpd
import shapely
import rasterio
from rasterio.windows import Window, from_bounds
from scipy.ndimage import maximum_filter
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm

# ----------------------------------------------------------------------------- paramètres
RASTER = Path("AGGLO_VISIBILITE_ECLAIRAGE.tif")
SEGMENTS = Path("Data/output/bike/GG/step-1/step1_all_segments.parquet")      # segment_id, highway, geometry
STEP2 = Path("Data/output/bike/GG/step-2/step2_features.parquet")             # optionnel : eclairage OSM (lit=yes)
OSM_LIT_COL = "eclairage_10"                                                  # length_ratio de lit=yes
OUT_DIR = Path("eclairage_visibilite_out")

STEP_M = 2.0            # pas d'échantillonnage le long des segments
FOCAL_RADIUS_M = 3      # max dans un carré de ±3 m autour de chaque point (0 = valeur du pixel seul)
N_MIN = 1               # « éclairé » = au moins N_MIN sources visibles
N_SAT = 10              # nombre de sources à partir duquel score_sat = 1
TILE = 4096             # taille des tuiles lues en mémoire (pixels)

ZOOMS = {               # zones de contrôle (xmin, ymin, xmax, ymax en EPSG:2056)
    "plainpalais": (2499600, 1116300, 2500900, 1117500),
    "campagne_soral": (2489500, 1110000, 2491500, 1111800),
}
HIGHWAY_ORDER = ["primary", "secondary", "tertiary", "residential", "unclassified",
                 "living_street", "pedestrian", "cycleway", "footway", "path", "track"]


# ----------------------------------------------------------------------------- 1. échantillonnage
def sample_points(segments, step):
    """Points régulièrement espacés le long de chaque segment (extrémités comprises)."""
    lengths = segments.length.to_numpy()
    n = np.maximum(np.ceil(lengths / step).astype(int), 1) + 1          # nb de points par segment
    seg_idx = np.repeat(np.arange(len(segments)), n)
    frac = np.concatenate([np.linspace(0, 1, k) for k in n])
    pts = shapely.line_interpolate_point(segments.geometry.values[seg_idx], frac, normalized=True)
    return seg_idx, frac, shapely.get_x(pts), shapely.get_y(pts)


def read_values(raster_path, xs, ys, focal_radius_px):
    """Valeur du raster (ou max focal) sous chaque point, lue tuile par tuile."""
    vals = np.zeros(len(xs), dtype=np.uint16)
    with rasterio.open(raster_path) as src:
        inv = ~src.transform
        cols, rows = inv * (xs, ys)
        cols, rows = np.floor(cols).astype(np.int64), np.floor(rows).astype(np.int64)
        inside = (cols >= 0) & (cols < src.width) & (rows >= 0) & (rows < src.height)
        tile_id = (rows // TILE) * ((src.width // TILE) + 1) + (cols // TILE)
        order = np.argsort(np.where(inside, tile_id, -1), kind="stable")
        tid_sorted = np.where(inside, tile_id, -1)[order]
        starts = np.flatnonzero(np.r_[True, tid_sorted[1:] != tid_sorted[:-1]])
        ends = np.r_[starts[1:], len(order)]
        m = focal_radius_px
        for a, b in zip(starts, ends):
            if tid_sorted[a] < 0:
                continue
            idx = order[a:b]
            r0 = (rows[idx[0]] // TILE) * TILE
            c0 = (cols[idx[0]] // TILE) * TILE
            win = Window(c0 - m, r0 - m, TILE + 2 * m, TILE + 2 * m).intersection(
                Window(0, 0, src.width, src.height))
            arr = src.read(1, window=win)
            if m > 0:
                arr = maximum_filter(arr, size=2 * m + 1, mode="nearest")
            vals[idx] = arr[rows[idx] - int(win.row_off), cols[idx] - int(win.col_off)]
    return vals


# ----------------------------------------------------------------------------- 2. indicateurs
def longest_dark_run(lit_bool):
    """Plus longue suite de False (en nombre de pas)."""
    if lit_bool.all():
        return 0
    x = np.r_[1, lit_bool.astype(int), 1]
    d = np.diff(x)
    starts, ends = np.flatnonzero(d == -1), np.flatnonzero(d == 1)
    return int((ends - starts).max())


def segment_metrics(seg_idx, vals, lengths, n_seg):
    df = pd.DataFrame({"seg": seg_idx, "n": vals.astype(float)})
    g = df.groupby("seg")["n"]
    out = pd.DataFrame({
        "n_moy": g.mean(),
        "n_p10": g.quantile(0.10),
        "n_max": g.max(),
        "part_eclairee": df.assign(l=df["n"] >= N_MIN).groupby("seg")["l"].mean(),
    }).reindex(range(n_seg))
    # plus long trou noir : en pas d'échantillonnage, converti en mètres
    runs = df.assign(l=df["n"] >= N_MIN).groupby("seg")["l"].apply(lambda s: longest_dark_run(s.to_numpy()))
    npts = g.size()
    step_eff = lengths / np.maximum(npts.reindex(range(n_seg)).to_numpy() - 1, 1)
    out["noir_max_m"] = runs.reindex(range(n_seg)).to_numpy() * step_eff
    out["noir_max_m"] = np.minimum(out["noir_max_m"], lengths)
    # scores candidats
    out["score_sat"] = np.minimum(1.0, np.log1p(out["n_moy"]) / np.log1p(N_SAT))
    out["score_part"] = out["part_eclairee"]
    out["score_combine"] = out["score_sat"] * (1 - out["noir_max_m"] / np.maximum(lengths, 1e-6))
    return out


# ----------------------------------------------------------------------------- 3. figures
def fig_overview(raster_path, segments_bounds, path):
    with rasterio.open(raster_path) as src:
        f = 64
        ov = src.read(1, out_shape=(src.height // f, src.width // f))
        ext = (src.bounds.left, src.bounds.right, src.bounds.bottom, src.bounds.top)
    fig, ax = plt.subplots(figsize=(10, 10))
    im = ax.imshow(np.where(ov > 0, ov, np.nan), extent=ext, cmap="magma", norm=LogNorm(1, max(ov.max(), 2)))
    ax.set_facecolor("black")
    for name, (x0, y0, x1, y1) in ZOOMS.items():
        ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec="cyan", lw=1.5))
        ax.text(x0, y1 + 300, name, color="cyan", fontsize=9)
    plt.colorbar(im, ax=ax, shrink=0.7, label="sources lumineuses visibles (échelle log)")
    ax.set_title("Carte de pollution lumineuse — vue d'ensemble (1 pixel sur 64)")
    fig.savefig(path, dpi=150, bbox_inches="tight"); plt.close(fig)


def fig_zoom(raster_path, segs, name, bounds, path):
    x0, y0, x1, y1 = bounds
    with rasterio.open(raster_path) as src:
        arr = src.read(1, window=from_bounds(x0, y0, x1, y1, src.transform))
    sub = segs.cx[x0:x1, y0:y1]
    fig, axes = plt.subplots(1, 3, figsize=(21, 7))
    axes[0].imshow(np.where(arr > 0, arr, np.nan), extent=(x0, x1, y0, y1), cmap="magma",
                   norm=LogNorm(1, max(arr.max(), 2)))
    axes[0].set_facecolor("black"); axes[0].set_title(f"{name} — raster brut (1 m)")
    for ax, col, title in [(axes[1], "score_combine", "score_combine (visibilité)"),
                           (axes[2], OSM_LIT_COL, "OSM lit=yes (part de longueur)")]:
        ax.set_facecolor("#222")
        if col in sub.columns:
            sub.plot(ax=ax, column=col, cmap="viridis", vmin=0, vmax=1, linewidth=1.6, legend=True,
                     legend_kwds={"shrink": 0.7})
        ax.set_title(f"{name} — {title}")
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)
    for ax in axes:
        ax.set_xticks([]); ax.set_yticks([])
    fig.savefig(path, dpi=130, bbox_inches="tight"); plt.close(fig)


def fig_distributions(segs, path):
    L = segs.length
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    ax = axes[0, 0]
    ax.hist(np.log1p(segs["n_moy"]), bins=60, weights=L / 1000, color="#f39c12")
    ax.set_xlabel("log(1 + nombre moyen de sources visibles)"); ax.set_ylabel("km de réseau")
    ax.set_title(f"n_moy — {(segs['n_moy'] < N_MIN).mul(L).sum() / L.sum():.0%} du réseau sous N_MIN={N_MIN}")
    ax = axes[0, 1]
    for c, lab in [("score_sat", "score_sat"), ("score_part", "score_part"), ("score_combine", "score_combine")]:
        ax.hist(segs[c], bins=40, weights=L / 1000, histtype="step", lw=2, label=lab)
    ax.set_xlabel("score"); ax.set_ylabel("km"); ax.legend(); ax.set_title("Trois scores candidats")
    ax = axes[1, 0]
    order = [h for h in HIGHWAY_ORDER if h in set(segs["highway"])]
    data = [segs.loc[segs["highway"] == h, "score_combine"].dropna() for h in order]
    ax.boxplot(data, showfliers=False)
    ax.set_xticks(range(1, len(order) + 1), order)
    ax.tick_params(axis="x", rotation=45); ax.set_ylabel("score_combine"); ax.set_title("score_combine par type de voie")
    ax = axes[1, 1]
    n = np.linspace(0, 40, 200)
    for ns in (5, 10, 20):
        ax.plot(n, np.minimum(1, np.log1p(n) / np.log1p(ns)), label=f"N_SAT = {ns}")
    ax.set_xlabel("nombre moyen de sources visibles"); ax.set_ylabel("score_sat"); ax.legend()
    ax.set_title("Choix de la saturation")
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


def fig_osm_comparison(segs, path):
    if OSM_LIT_COL not in segs.columns:
        return None
    L = segs.length / 1000
    osm = np.where(segs[OSM_LIT_COL] >= 0.5, "OSM lit=yes", "OSM non tagué / non")
    vis = np.where(segs["part_eclairee"] >= 0.5, "visible ≥ 50 %", "visible < 50 %")
    tab = pd.crosstab(pd.Series(osm, name="OSM"), pd.Series(vis, name="raster"), values=L, aggfunc="sum").round(0)
    fig, ax = plt.subplots(figsize=(9, 6))
    for lab, c in [("OSM lit=yes", "#27ae60"), ("OSM non tagué / non", "#7f8c8d")]:
        m = osm == lab
        ax.hist(segs.loc[m, "score_combine"], bins=40, weights=L[m], alpha=0.6, color=c, label=lab)
    ax.set_xlabel("score_combine"); ax.set_ylabel("km"); ax.legend()
    ax.set_title("Score raster selon le tag OSM lit")
    fig.savefig(path, dpi=130, bbox_inches="tight"); plt.close(fig)
    return tab


# ----------------------------------------------------------------------------- main
def main():
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    segs = gpd.read_parquet(SEGMENTS)[["segment_id", "highway", "geometry"]].to_crs(2056).reset_index(drop=True)
    if STEP2.exists():
        s2 = pd.read_parquet(STEP2)
        if OSM_LIT_COL in s2.columns:
            segs = segs.merge(s2[["segment_id", OSM_LIT_COL]], on="segment_id", how="left")
    print(f"{len(segs):,} segments")

    seg_idx, frac, xs, ys = sample_points(segs, STEP_M)
    print(f"{len(xs):,} points d'échantillonnage (pas {STEP_M} m) — {time.time() - t0:.0f} s")
    with rasterio.open(RASTER) as src:
        res = src.res[0]
    vals = read_values(RASTER, xs, ys, int(round(FOCAL_RADIUS_M / res)))
    print(f"valeurs lues — {time.time() - t0:.0f} s")

    m = segment_metrics(seg_idx, vals, segs.length.to_numpy(), len(segs))
    segs = pd.concat([segs, m], axis=1)
    segs = gpd.GeoDataFrame(segs, geometry="geometry", crs=2056)

    cols = ["segment_id", "highway", "n_moy", "n_p10", "n_max", "part_eclairee", "noir_max_m",
            "score_sat", "score_part", "score_combine"] + ([OSM_LIT_COL] if OSM_LIT_COL in segs else [])
    segs[cols].round(3).to_parquet(OUT_DIR / "eclairage_visibilite_segments.parquet", index=False)
    segs[cols + ["geometry"]].round(3).to_file(OUT_DIR / "eclairage_visibilite_segments.gpkg", driver="GPKG")

    fig_overview(RASTER, segs.total_bounds, OUT_DIR / "01_vue_ensemble.png")
    for i, (name, b) in enumerate(ZOOMS.items(), start=2):
        fig_zoom(RASTER, segs, name, b, OUT_DIR / f"0{i}_zoom_{name}.png")
    fig_distributions(segs, OUT_DIR / "04_distributions.png")
    tab = fig_osm_comparison(segs, OUT_DIR / "05_comparaison_osm.png")

    L = segs.length / 1000
    print("\nRésumé (km de réseau) :")
    print(f"  éclairé (part_eclairee >= 0.5) : {L[segs['part_eclairee'] >= 0.5].sum():,.0f} km "
          f"sur {L.sum():,.0f} ({(L[segs['part_eclairee'] >= 0.5].sum() / L.sum()):.0%})")
    print("  médiane par type de voie (score_combine) :")
    print(segs.groupby("highway")["score_combine"].median().reindex(HIGHWAY_ORDER).dropna().round(2).to_string())
    if tab is not None:
        print("\nOSM lit (lignes) × raster (colonnes), en km :")
        print(tab.to_string())
    print(f"\nTerminé en {time.time() - t0:.0f} s — sorties dans {OUT_DIR}/")


if __name__ == "__main__":
    main()
