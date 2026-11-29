"""Build the DiSCo virtual-scanner page's data -- docs/studio/disco_data/.

The page (docs/studio/disco.html) shows the DiSCo phantom turning slowly about its z axis, its fibre strands drawn
in the browser, beside three central cross-sections of the diffusion-weighted signal at each angle. Nothing is
simulated in the browser: the frames were computed once, offline, and this script only cuts and packs them.

Inputs (neither is copied into the repository):
  frames.npz   rot/<acq>/b<b>          float32 (n_angles, 40, 40, 40)  S/S0, angle index a, phantom frame [z, y, x]
               fixed/spherical/b<b>    float32 (40, 40, 40)            S/S0, the same at every angle
               mask                    bool (40, 40, 40)               True where the voxel holds water
               and beside it manifest.json, whose provenance fields are carried into index.json.
               Frame a is the unrotated phantom read with the gradient turned back by the angle; the page turns the
               volume by +angle about z to show the scanner's (lab) view.
  strands.tck  DiSCo_Strands_Trajectories.tck, the phantom's published fibre strands (Rafael-Patino et al.,
               Data in Brief 38 (2021) 107429, CC BY 4.0), in units of the 25 um voxel of the 40^3 grid.

Outputs:
  index.json   layout of frames.bin and strands.bin, the quantisation, the manifest's provenance, the credits
  frames.bin   uint8 slices: per set, per angle, the three slices axial (z = 20: [y][x]), xz (y = 20: [z][x]),
               yz (x = 20: [z][y]), each 40 x 40 row-major; q = 0 outside water, else q = 1 + round(254 S/S0),
               S/S0 clipped to [0, 1]; so S/S0 = (q - 1) / 254
  strands.bin  a deterministic subsample of the strands, simplified (Ramer-Douglas-Peucker, tolerance in voxels):
               uint16 point counts, then uint16 x, y, z per point, coordinate = value / 1000 voxels
  check.json   a few voxels' S/S0 read straight from the npz, for tools/check_disco_viewer.js

Run: python tools/gen_disco_viewer.py <frames.npz> <strands.tck> [out_dir]     (numpy only; seconds)
The standard-error volume (fixed/se/...) is not drawn; the manifest's `se_meaning` is carried as provenance only.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "docs", "studio", "disco_data")

ACQS = ("pgse", "ogse", "planar")
BS = (1000, 1925, 3094)
N_STRANDS = 2000          # drawn strands, chosen with a fixed seed
RDP_TOL = 0.15            # voxels
COORD_SCALE = 1000        # uint16 per voxel
SLICES = ("axial", "xz", "yz")
TCK_SHA = "92176064b9170a2e"
# the manifest fields carried to the page; anything else (and any path) is dropped
PROVENANCE_KEYS = ("schema", "not_available", "split_half_floor_meaning", "stand_in", "stand_in_note", "grid", "rotation", "units", "envelope", "pack", "engine",
                   "limits", "outside_envelope", "se_meaning")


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


def main(frames_path, tck_path, out=OUT):
    os.makedirs(out, exist_ok=True)
    man = json.load(open(os.path.join(os.path.dirname(os.path.abspath(frames_path)), "manifest.json")))
    F = np.load(frames_path)
    mask = F["mask"].astype(bool)
    n = mask.shape[0]
    c = n // 2
    angles = [float(a) for a in man["rotation"]["angles_deg"]]

    # Which arrays exist: the manifest's entries, matched to the switch's shells. A setting may be absent from the
    # delivery (beyond the scanner's gradient): the manifest then lists it under `outside_envelope`, and the page
    # greys it out. The displayed b is each entry's own `b` (the true b of that acquisition, e.g. 3091 on one
    # class); the shell is only the switch's label.
    entries = {}
    for e in list(man.get("rotating", [])) + [e for e in man.get("fixed", []) if e.get("acquisition") == "spherical"]:
        if e.get("acquisition") not in ACQS + ("spherical",) or e.get("key") not in F.files:
            continue
        shell = min(BS, key=lambda s: abs(s - float(e.get("b", s))))
        entries[(e["acquisition"], shell)] = e
    outside = man.get("outside_envelope") or []

    def outside_for(acq, shell):
        for o in outside:
            if o.get("acquisition") == acq and min(BS, key=lambda s: abs(s - float(o.get("b", s)))) == shell:
                return {k: o[k] for k in ("acquisition", "b", "figure", "limit", "label") if k in o}
        return {"acquisition": acq, "b": shell}

    sets, absent, blobs, offset = [], [], [], 0
    for acq in ACQS + ("spherical",):
        for shell in BS:
            e = entries.get((acq, shell))
            if e is None:
                absent.append(dict(acq=acq, shell=shell, **{"outside_envelope": outside_for(acq, shell)}))
                continue
            key = e["key"]
            arr = F[key]
            vols = arr if arr.ndim == 4 else arr[None]
            assert vols.shape[1:] == mask.shape, (key, vols.shape)
            if arr.ndim == 4:
                assert len(vols) == len(angles), (key, len(vols))
            for v in vols:
                for sl, m in zip(cut(v, c), cut(mask, c)):
                    blobs.append(quantise(sl, m).tobytes())
            # the entry's own b is the displayed one. Falling back to the key's nominal shell is allowed for the
            # stand-in only (its entries carry the shell); a real delivery must state each acquisition's b.
            if "b" not in e:
                assert man.get("stand_in"), f"{key}: the manifest gives no b"
            b_true = float(e.get("b", shell))
            sets.append(dict(key=key, acq=acq, b=shell, b_true=b_true, n_angles=len(vols), offset=offset,
                             label=e.get("label")))
            offset += len(vols) * 3 * n * n
    frames = b"".join(blobs)
    open(os.path.join(out, "frames.bin"), "wb").write(frames)

    # strands
    assert sha256(tck_path).startswith(TCK_SHA), "not the published strand file"
    strands = read_tck(tck_path)
    pick = np.sort(np.random.default_rng(0).choice(len(strands), size=min(N_STRANDS, len(strands)), replace=False))
    simp = [rdp(strands[i], RDP_TOL) for i in pick]
    counts = np.array([len(s) for s in simp], dtype="<u2")
    pts = np.clip(np.rint(np.concatenate(simp) * COORD_SCALE), 0, 65535).astype("<u2")
    open(os.path.join(out, "strands.bin"), "wb").write(counts.tobytes() + pts.tobytes())

    prov = {k: man[k] for k in PROVENANCE_KEYS if k in man}
    if isinstance(prov.get("units"), dict):          # no standard-error volume is shown or shipped: drop its unit
        prov["units"] = {k: v for k, v in prov["units"].items() if k != "se"}
    index = dict(
        schema="disco-viewer-page/1",
        provenance=prov,
        stand_in=bool(man.get("stand_in", False)),
        limits=man.get("limits") or (man.get("envelope") or {}).get("card_text"),
        angles_deg=angles,
        grid=n, slice_index=c, slices=list(SLICES),
        slice_layout=dict(axial="z = slice_index; rows y, cols x", xz="y = slice_index; rows z, cols x",
                          yz="x = slice_index; rows z, cols y"),
        quant=dict(dtype="uint8", masked=0, scale=254, offset=1, meaning="S/S0 = (q - 1) / 254, clipped to [0, 1]; q = 0 outside water"),
        gradient_lab=man["rotation"].get("gradient_lab", "x"),
        sets=sets,
        absent=absent,
        frames=dict(file="frames.bin", bytes=len(frames), sha256=hashlib.sha256(frames).hexdigest(),
                    source_sha256=sha256(frames_path)),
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

    # check voxels: straight from the npz, no quantisation
    rng = np.random.default_rng(1)
    zz, yy, xx = np.nonzero(mask)
    checks = []
    for s in sets:
        for _ in range(3):
            a = int(rng.integers(s["n_angles"]))
            sl = int(rng.integers(3))
            arr = F[s["key"]]
            vol = arr[a] if arr.ndim == 4 else arr
            # a water voxel lying in the chosen slice
            on = [(zz == c), (yy == c), (xx == c)][sl]
            j = int(rng.choice(np.nonzero(on)[0]))
            z, y, x = int(zz[j]), int(yy[j]), int(xx[j])
            row, col = [(y, x), (z, x), (z, y)][sl]
            checks.append(dict(acq=s["acq"], b=s["b"], angle_index=a, slice=SLICES[sl], row=row, col=col,
                               voxel_zyx=[z, y, x], value=float(vol[z, y, x])))
    json.dump(dict(tol=0.5 / 254 + 1e-6, voxels=checks), open(os.path.join(out, "check.json"), "w"), indent=1)

    tot = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
    print(f"frames.bin {len(frames)} B, strands.bin {os.path.getsize(os.path.join(out, 'strands.bin'))} B "
          f"({len(simp)} strands, {len(pts)} points), total {tot} B, stand_in={index['stand_in']}")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
