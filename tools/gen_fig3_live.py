#!/usr/bin/env python3
"""Figure 3 of the lab's journal, alive: copy the stored reads of one simulated walk (three scans) into
docs/studio/fig3_data.json for docs/studio/fig3.html, which plays them back. Nothing is simulated in the browser.

Run: python tools/gen_fig3_live.py WAVES_JSON
Only the numbers the figure draws are copied: per scan the stored strengths and reads, the walk's own direct sum,
its sampling error, the closed form (sparse and dense) and the waveform at the strongest setting; the walk's
duration, its walker count and the cylinder's geometry. No versions, timings, paths or device strings."""
import json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "docs", "studio", "fig3_data.json")
KEYS = ["b_s_per_m2", "replay", "direct", "mc_se", "exact", "exact_dense", "b_dense", "waveform_dt_s", "waveform_G_Tpm", "G_peak_Tpm"]


def r(x, n=6):
    if isinstance(x, list):
        return [r(v, n) for v in x]
    if isinstance(x, float):
        return float(f"{x:.{n}g}")
    return x


def main(path):
    w = json.load(open(path))
    scans = {}
    for name in ("pulsed", "oscillating", "spherical"):
        s = w["scans"][name]
        scans[name] = {k: r(s[k]) for k in KEYS if s.get(k) is not None}
        b, rd = scans[name]["b_s_per_m2"], scans[name]["replay"]
        assert len(b) == len(rd) and all(0 <= v <= 1.0001 for v in rd), name
        assert all(math.isfinite(v) for v in rd), name
    sub = w["substrate"]
    out = {"what": "Stored reads from one simulated walk, played back; nothing is simulated in the browser.",
           "T_s": w["T_s"], "walkers": w["walkers"],
           "substrate": {k: sub[k] for k in ("shape", "radius_m", "D_m2s", "axis")},
           "scans": scans}
    txt = json.dumps(out, separators=(",", ":"))
    # The escaped pattern matches a provider name kept out of published text.
    for bad in ("guarantee", "T4", "NVIDIA", "/tmp/", "\x6b\x61\x67\x67\x6c\x65", "/home/"):
        assert bad.lower() not in txt.lower(), bad
    open(OUT, "w").write(txt)
    print("written", os.path.relpath(OUT), len(txt), "bytes")


if __name__ == "__main__":
    main(sys.argv[1])
