#!/usr/bin/env python3
"""Fetch the Poly Haven CC0 assets used by the Tide & Palms scene."""
from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
UA = {"User-Agent": "tide-and-palms-scene/1.0"}

HDRI = ("qwantani_afternoon_puresky", "4k", "hdr")
MODELS = [
    ("island_tree_01", "2k"),
    ("island_tree_02", "2k"),
    ("tree_small_02", "2k"),
    ("anthurium_botany_01", "2k"),
    ("calathea_orbifolia_01", "2k"),
    ("fern_02", "2k"),
    ("grass_bermuda_01", "2k"),
    ("shrub_02", "2k"),
    ("shrub_04", "2k"),
    ("coastal_cliff_02", "2k"),
    ("coast_rocks_03", "2k"),
    ("sand_rocks_small_01", "2k"),
    ("lambis_shell", "2k"),
]
TEXTURES = [
    ("sand_01", "4k", ["Diffuse", "nor_gl", "arm", "Displacement"]),
    ("damp_beach_sand_02", "2k", ["Diffuse", "nor_gl", "arm"]),
    ("reed_roof_04", "2k", ["Diffuse", "nor_gl", "arm", "Displacement"]),
    ("bamboo_wall", "2k", ["Diffuse", "nor_gl", "arm"]),
    ("brown_planks_09", "2k", ["Diffuse", "nor_gl", "arm"]),
    ("palm_bark", "2k", ["Diffuse", "nor_gl", "arm"]),
]


def get_json(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            tmp.replace(dest)
            return
        except Exception as exc:  # noqa: BLE001
            if attempt == 3:
                raise
            print(f"  retry {dest.name}: {exc}", flush=True)
            time.sleep(2 + attempt * 2)


def main() -> None:
    jobs: list[tuple[str, Path]] = []
    manifest = {"source": "Poly Haven (polyhaven.com), CC0", "hdri": [], "models": [], "textures": []}
    cache: dict[str, dict] = {}

    def files(asset_id: str) -> dict:
        if asset_id not in cache:
            cache[asset_id] = get_json(f"https://api.polyhaven.com/files/{asset_id}")
        return cache[asset_id]

    def info(asset_id: str) -> dict:
        path = ASSETS / "metadata" / f"{asset_id}.json"
        if path.exists():
            return json.loads(path.read_text())
        data = get_json(f"https://api.polyhaven.com/info/{asset_id}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2))
        return data

    # HDRI
    asset_id, res, fmt = HDRI
    entry = files(asset_id)["hdri"][res][fmt]
    rel = Path("hdris") / entry["url"].split("/")[-1]
    jobs.append((entry["url"], ASSETS / rel))
    meta = info(asset_id)
    manifest["hdri"].append({"id": asset_id, "name": meta.get("name"), "resolution": res, "format": fmt, "path": str(rel)})

    # Models
    for asset_id, res in MODELS:
        g = files(asset_id)["gltf"][res]["gltf"]
        rel_dir = Path("models") / asset_id
        jobs.append((g["url"], ASSETS / rel_dir / g["url"].split("/")[-1]))
        for inc_rel, inc in g.get("include", {}).items():
            jobs.append((inc["url"], ASSETS / rel_dir / inc_rel))
        meta = info(asset_id)
        manifest["models"].append({"id": asset_id, "name": meta.get("name"), "resolution": res, "path": str(rel_dir / g["url"].split("/")[-1])})
        print(f"queued model {asset_id} ({res}) + {len(g.get('include', {}))} includes", flush=True)

    # Textures
    for asset_id, res, maps in TEXTURES:
        f = files(asset_id)
        rel_dir = Path("textures") / asset_id
        saved = {}
        for map_name in maps:
            fmt_data = f[map_name][res]
            fmt = "jpg" if "jpg" in fmt_data else next(k for k in fmt_data if k in ("png", "exr"))
            entry = fmt_data[fmt]
            rel = rel_dir / entry["url"].split("/")[-1]
            jobs.append((entry["url"], ASSETS / rel))
            saved[map_name] = str(rel)
        manifest["textures"].append({"id": asset_id, "resolution": res, "maps": saved})

    total = sum(1 for _, d in jobs if not (d.exists() and d.stat().st_size > 0))
    print(f"{len(jobs)} files queued, {total} to download", flush=True)
    failed = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = {pool.submit(download, url, dest): dest for url, dest in jobs}
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            dest = futs[fut]
            try:
                fut.result()
            except Exception as exc:  # noqa: BLE001
                failed.append((str(dest), str(exc)))
                print(f"FAILED {dest}: {exc}", flush=True)
            if i % 10 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)} done", flush=True)

    (ASSETS / "manifest.json").write_text(json.dumps(manifest, indent=2))
    if failed:
        print("Failures:", failed)
        sys.exit(1)
    print("All Poly Haven assets downloaded.")


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
