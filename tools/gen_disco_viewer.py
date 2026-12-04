"""Build the DiSCo virtual-scanner page's data -- docs/studio/disco_data/.

The page (docs/studio/disco.html) shows the DiSCo phantom turning slowly about its z axis, its fibre strands drawn
in the browser, beside three central cross-sections of the signal at each angle, under each of the eight
combinations of three effects (relaxation, wall contact, myelin field: each on or off). Nothing is simulated in the
browser: the frames were computed once, offline, and this script only cuts and packs them.

Inputs (neither is copied into the repository):
  frames_dir   one r{R}c{C}f{F}.npz per combination and manifest.json. Each combination's manifest entry lists its
               rotating_keys (float32 (n_angles, 40, 40, 40), angle index a) and fixed_keys (float32 (40, 40, 40),
               the same at every angle); which acquisition rotates is read from those lists, never from the key name.
               Signal S/M0 per voxel, phantom frame [z, y, x], NaN exactly outside `mask`; `roi_mask` is the
               published DiSCo mask. Frame a is the unrotated phantom read with the gradient (and, with the field on,
               B0) turned back by the angle; the page turns the volume by +angle about z to show the scanner's view.
  strands.tck  DiSCo_Strands_Trajectories.tck, the phantom's published fibre strands (Rafael-Patino et al.,
               Data in Brief 38 (2021) 107429, CC BY 4.0), in units of the 25 um voxel of the 40^3 grid.

Outputs:
  index.json   layout of frames.bin, roi.bin and strands.bin, the quantisation, the display windows, the manifest's
               description fields (an explicit list; nothing else of the manifest is copied), the credits
  frames.bin   uint8 slices: per combination, per set, per angle, the three slices axial (z = 20: [y][x]),
               xz (y = 20: [z][x]), yz (x = 20: [z][y]), each 40 x 40 row-major; q = 0 outside the walker mask,
               else q = 1 + round(254 S/M0), S/M0 clipped to [0, 1]; so S/M0 = (q - 1) / 254
  roi.bin      uint8, the same three slices of the published DiSCo mask (1 inside, 0 outside)
  strands.bin  a deterministic subsample of the strands, simplified (Ramer-Douglas-Peucker, tolerance in voxels):
               uint16 point counts, then uint16 x, y, z per point, coordinate = value / 1000 voxels
  check.json   36 voxels' S/M0 read straight from the npz files, for tools/check_disco_viewer.js

Run: python tools/gen_disco_viewer.py <frames_dir> <strands.tck> [out_dir]     (numpy only; under a minute)
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "docs", "studio", "disco_data")

ACQS = ("pgse", "ogse", "planar", "spherical", "s0")     # s0: b = 0, no gradient
BS = (1000, 1925, 3094)  # the switch's shells; each set carries its true b from the manifest
N_STRANDS = 2000          # drawn strands, chosen with a fixed seed
RDP_TOL = 0.15            # voxels
COORD_SCALE = 1000        # uint16 per voxel
SLICES = ("axial", "xz", "yz")
TCK_SHA = "92176064b9170a2e"
COMBOS = tuple(f"r{r}c{c}f{f}" for f in (0, 1) for c in (0, 1) for r in (0, 1))
REF = "r0c0f0"            # diffusion only: the reference of the difference view
WIN_PCT = 99.5            # display window: this percentile of a pulse x b set over every angle and combination
N_CHECK = 36
# the manifest fields carried to the page, and nothing else: no provenance of the run (machine, paths, numerics)
PROVENANCE_KEYS = ("schema", "stand_in", "grid", "rotation", "gradient", "b0", "angles_deg", "normalisation",
                   "tissue_wm", "acquisitions", "outside_envelope")
COMBO_KEYS = ("combo", "relaxation", "contact", "field", "rotating_keys", "fixed_keys")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def quantise(s, mask):
    s = np.asarray(s, dtype=np.float64)
    q = 1 + np.rint(np.clip(np.nan_to_num(s, nan=0.0), 0.0, 1.0) * 254)
    q[~mask | ~np.isfinite(s)] = 0
    return q.astype(np.uint8)


def cut(vol, c):
    """The three central slices of a [z, y, x] volume: axial [y][x], xz [z][x], yz [z][y]."""
    return vol[c, :, :], vol[:, c, :], vol[:, :, c]


def rdp(p, tol):
    keep = np.zeros(len(p), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = p[b] - p[a]
        L = np.linalg.norm(seg)
        rel = p[a + 1:b] - p[a]
        d = np.linalg.norm(rel - np.outer(rel @ seg / L ** 2, seg), axis=1) if L > 0 else np.linalg.norm(rel, axis=1)
        i = int(np.argmax(d))
        if d[i] > tol:
            m = a + 1 + i
            keep[m] = True
            stack += [(a, m), (m, b)]
    return p[keep]


def read_tck(path):
    raw = open(path, "rb").read()
    off = int(raw[:raw.index(b"END\n")].decode().split("file: .")[1].split()[0])
    P = np.frombuffer(raw[off:], dtype="<f4").reshape(-1, 3).astype(np.float64)
    brk = np.where(~np.isfinite(P[:, 0]))[0]
    return [P[a + 1:b] for a, b in zip(np.r_[-1, brk[:-1]], brk) if b - a > 2]


STATUS_STAND_IN = ("> **Stand-in data, for layout only.** The diffusion-weighted images on this page are synthetic test data, "
                   "not the DiSCo phantom's signal. The fibre strands are real. The phantom's own stored frames replace "
                   "the test data when they are delivered, and this notice then disappears.")
STATUS_REAL = ("**What is real here.** These views were computed once from the stored simulation of the DiSCo phantom; "
               "nothing here is simulated in your browser.")
MD = os.path.join(os.path.dirname(OUT.rstrip("/")), "disco.md")


def write_status(stand_in, md=None):
    """Write the status block of disco.md from the manifest's stand_in flag, so the notice cannot outlive the stand-in."""
    md = md or MD
    s = open(md).read()
    a, b = s.index("<!-- disco-status:begin"), s.index("<!-- disco-status:end -->")
    head = s[a:s.index("-->", a) + 3]
    s = s[:a] + head + "\n" + (STATUS_STAND_IN if stand_in else STATUS_REAL) + "\n" + s[b:]
    open(md, "w").write(s)


def main(frames_dir, tck_path, out=OUT):
    os.makedirs(out, exist_ok=True)
    man = json.load(open(os.path.join(frames_dir, "manifest.json")))
    angles = [float(a) for a in man["angles_deg"]]
    combos = {c["combo"]: c for c in man["combinations"]}
    assert set(combos) == set(COMBOS), sorted(combos)
    # each acquisition's true b and label, matched on the key without its rot/ or fixed/ prefix (the manifest's
    # acquisitions list names one combination's keys; whether a key rotates comes from each combination's own lists)
    acq_of = {e["key"].split("/", 1)[1]: e for e in man["acquisitions"]}
    outside = man.get("outside_envelope") or []

    def shell_of(e):
        return 0 if e["acquisition"] == "s0" else min(BS, key=lambda s: abs(s - float(e["b"])))

    def outside_for(acq, shell):
        for o in outside:
            if o.get("acquisition") == acq and min(BS, key=lambda s: abs(s - float(o.get("b", s)))) == shell:
                return {k: o[k] for k in ("acquisition", "b", "figure", "limit", "label") if k in o}
        return {"acquisition": acq, "b": shell}

    mask = roi = None
    sets, blobs, offset = [], [], 0
    present = set()
    for combo in COMBOS:
        cm = combos[combo]
        F = np.load(os.path.join(frames_dir, cm["npz"]))
        m = F["mask"].astype(bool)
        r = F["roi_mask"].astype(bool)
        if mask is None:
            mask, roi = m, r
        assert np.array_equal(m, mask) and np.array_equal(r, roi), combo
        n = mask.shape[0]
        c = n // 2
        kinds = [(k, True) for k in cm["rotating_keys"]] + [(k, False) for k in cm["fixed_keys"]]
        for key, rotating in kinds:
            e = acq_of[key.split("/", 1)[1]]
            acq = e["acquisition"]
            assert acq in ACQS, key
            arr = F[key]
            assert arr.ndim == (4 if rotating else 3), (combo, key, arr.shape)
            vols = arr if rotating else arr[None]
            assert vols.shape[1:] == mask.shape, (key, vols.shape)
            assert not rotating or len(vols) == len(angles), (key, len(vols))
            assert np.array_equal(np.isnan(vols), np.broadcast_to(~mask, vols.shape)), f"{combo} {key}: NaN not exactly outside the mask"
            for v in vols:
                for sl, mm in zip(cut(v, c), cut(mask, c)):
                    blobs.append(quantise(sl, mm).tobytes())
            shell = shell_of(e)
            present.add((acq, shell))
            sets.append(dict(combo=combo, key=key, acq=acq, b=shell, b_true=float(e["b"]), n_angles=len(vols),
                             offset=offset, label=e.get("label")))
            offset += len(vols) * 3 * n * n
    frames = b"".join(blobs)
    open(os.path.join(out, "frames.bin"), "wb").write(frames)
    roi_b = np.concatenate([sl.astype(np.uint8).ravel() for sl in cut(roi, c)]).tobytes()
    open(os.path.join(out, "roi.bin"), "wb").write(roi_b)
    absent = [dict(acq=a, shell=s, outside_envelope=outside_for(a, s))
              for a in ACQS if a != "s0" for s in BS if (a, s) not in present]

    # display windows: the image window is fixed per pulse x b over every angle and combination (so both the turn and
    # the effects stay visible); the difference window, symmetric about 0, is fixed per combination x pulse x b over
    # every angle (a field-only difference is a few percent, a relaxation one most of the signal)
    FR = np.frombuffer(frames, np.uint8)
    blk = lambda s: FR[s["offset"]:s["offset"] + s["n_angles"] * 3 * n * n].reshape(s["n_angles"], -1).astype(np.int16)
    windows, diff_windows = {}, {}
    for acq, shell in sorted(present):
        group = [s for s in sets if s["acq"] == acq and s["b"] == shell]
        q = np.concatenate([blk(s).ravel() for s in group])
        top = max(2, int(np.ceil(np.percentile(q[q > 0], WIN_PCT))))
        windows[f"{acq}|{shell}"] = dict(top_q=top, top=(top - 1) / 254, percentile=WIN_PCT)
        ref = blk(next(s for s in group if s["combo"] == REF))
        for s in group:
            x = blk(s)
            k = max(len(x), len(ref))          # a fixed set (one frame) stands for every angle
            x, r_ = np.broadcast_to(x, (k, x.shape[1])), np.broadcast_to(ref, (k, ref.shape[1]))
            d = np.abs(x - r_)[(x > 0) & (r_ > 0)]
            dq = max(1, int(np.ceil(np.percentile(d, WIN_PCT)))) if (d > 0).any() else 1
            diff_windows[f"{s['combo']}|{acq}|{shell}"] = dict(q=dq, value=dq / 254, percentile=WIN_PCT)

    # strands
    assert sha256(tck_path).startswith(TCK_SHA), "not the published strand file"
    strands = read_tck(tck_path)
    pick = np.sort(np.random.default_rng(0).choice(len(strands), size=min(N_STRANDS, len(strands)), replace=False))
    simp = [rdp(strands[i], RDP_TOL) for i in pick]
    counts = np.array([len(s) for s in simp], dtype="<u2")
    pts = np.clip(np.rint(np.concatenate(simp) * COORD_SCALE), 0, 65535).astype("<u2")
    open(os.path.join(out, "strands.bin"), "wb").write(counts.tobytes() + pts.tobytes())

    prov = {k: man[k] for k in PROVENANCE_KEYS if k in man}
    prov["combinations"] = [{k: cm[k] for k in COMBO_KEYS} for cm in man["combinations"]]
    prov["roi_mask"] = {"meaning": man["roi_mask"]["meaning"]}
    index = dict(
        schema="disco-viewer-page/2",
        provenance=prov,
        stand_in=bool(man.get("stand_in", False)),
        limits=man.get("limits") or (man.get("envelope") or {}).get("card_text"),
        angles_deg=angles,
        grid=n, slice_index=c, slices=list(SLICES),
        slice_layout=dict(axial="z = slice_index; rows y, cols x", xz="y = slice_index; rows z, cols x",
                          yz="x = slice_index; rows z, cols y"),
        quant=dict(dtype="uint8", masked=0, scale=254, offset=1,
                   meaning="S/M0 = (q - 1) / 254, S/M0 clipped to [0, 1]; q = 0 outside the walker mask"),
        gradient_lab=man["rotation"].get("gradient_lab", "x"),
        combos=[{k: combos[cb][k] for k in ("combo", "relaxation", "contact", "field")} for cb in COMBOS],
        reference=REF,
        sets=sets,
        absent=absent,
        windows=windows,
        diff_windows=diff_windows,
        frames=dict(file="frames.bin", bytes=len(frames), sha256=hashlib.sha256(frames).hexdigest(),
                    source_sha256={cb: sha256(os.path.join(frames_dir, combos[cb]["npz"])) for cb in COMBOS}),
        roi=dict(file="roi.bin", bytes=len(roi_b), meaning="1 inside the published DiSCo mask, 0 outside; "
                 "the three slices in the order of `slices`"),
        strands=dict(file="strands.bin", n=int(len(simp)), n_points=int(len(pts)), of=len(strands),
                     coord_scale=COORD_SCALE, rdp_tol_vox=RDP_TOL, seed=0, source_sha256=sha256(tck_path),
                     source="https://huggingface.co/datasets/SubstrateCommons/disco-replay/resolve/"
                            "8983a965504f99abbdb3d36382afea55cfd2350d/substrate/DiSCo_Strands_Trajectories.tck",
                     credit="Rafael-Patino et al., The Diffusion-Simulated Connectivity (DiSCo) dataset, "
                            "Data in Brief 38 (2021) 107429, CC BY 4.0"),
        space="https://huggingface.co/spaces/rfick/disco-replay",
    )
    json.dump(index, open(os.path.join(out, "index.json"), "w"), indent=1)
    write_status(index["stand_in"])

    # check voxels: straight from the npz files, no quantisation; spread over the combinations and the sets
    rng = np.random.default_rng(1)
    zz, yy, xx = np.nonzero(mask)
    checks, cache = [], {}
    for i in range(N_CHECK):
        pool = sets if i >= len(COMBOS) else [t for t in sets if t["combo"] == COMBOS[i]]   # every combination once
        s = pool[int(rng.integers(len(pool)))]
        if s["combo"] not in cache:
            cache[s["combo"]] = np.load(os.path.join(frames_dir, combos[s["combo"]]["npz"]))
        a = int(rng.integers(s["n_angles"]))
        sl = int(rng.integers(3))
        arr = cache[s["combo"]][s["key"]]
        vol = arr[a] if arr.ndim == 4 else arr
        on = [(zz == c), (yy == c), (xx == c)][sl]
        j = int(rng.choice(np.nonzero(on)[0]))
        z, y, x = int(zz[j]), int(yy[j]), int(xx[j])
        row, col = [(y, x), (z, x), (z, y)][sl]
        checks.append(dict(combo=s["combo"], acq=s["acq"], b=s["b"], angle_index=a, slice=SLICES[sl], row=row,
                           col=col, voxel_zyx=[z, y, x], value=float(vol[z, y, x])))
    json.dump(dict(tol=0.5 / 254 + 1e-6, voxels=checks), open(os.path.join(out, "check.json"), "w"), indent=1)

    tot = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
    print(f"frames.bin {len(frames)} B ({len(sets)} sets), roi.bin {len(roi_b)} B, strands.bin "
          f"{os.path.getsize(os.path.join(out, 'strands.bin'))} B ({len(simp)} strands, {len(pts)} points), "
          f"total {tot} B, stand_in={index['stand_in']}")
    assert tot < 25e6, "the page's data exceeds 25 MB"


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
