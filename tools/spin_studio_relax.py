"""What the installed dmipy-replay can do for the spin studio's relaxation, and where it came from.

The vector-Bloch propagator of the git main takes per-compartment relaxation as an OCCUPANCY of every walker over
each piece of the walk (``comp_traj`` of shape ``(n_w, n_p, n_comp)``). The released 0.2.x line takes integer
compartment LABELS per step and cannot index with the occupancy. The studio page checks its relaxation against the
propagator, so it offers the relaxation control only where that check can run. The capability is PROBED (one
tiny replay), not read from a version string.
"""
from __future__ import annotations

import json


def relax_parity_available() -> bool:
    """True when the installed dmipy_replay accepts the per-piece occupancy form of ``comp_traj``."""
    import numpy as np
    from dmipy_replay import RFSchedule
    from dmipy_replay.replay.bloch import _bloch_timeline, replay_bloch

    r = np.zeros((2, 5, 3))
    rf = RFSchedule.from_dicts([dict(t_s=0.0, flip_deg=90.0, axis_deg=0.0, duration_s=0.0, offset_hz=0.0, label="x")])
    n_p = len(_bloch_timeline(rf, r.shape[1], 1e-3)[0]) - 1
    occ = np.ones((2, n_p, 1))
    try:
        replay_bloch(r, 1e-3, np.zeros((1, 5, 3)), 1e-3, rf, return_walker_signals=True,
                     comp_traj=occ, T2_per_comp=np.array([0.05]), T1_per_comp=np.array([1.0]))
    except IndexError:                                   # the released form: float occupancy used as an index
        return False
    return True


def install_label() -> str:
    """``dmipy-replay <version> (<source>)``: the version and where pip took it from (PyPI, or a git URL and commit)."""
    from importlib import metadata

    dist = metadata.distribution("dmipy-replay")
    source = "PyPI release"
    direct = dist.read_text("direct_url.json")
    if direct:
        d = json.loads(direct)
        vcs = d.get("vcs_info", {})
        source = f"{d.get('url', '?')}@{vcs.get('commit_id', vcs.get('requested_revision', '?'))[:10]}" \
            if vcs else d.get("url", "local")
    return f"dmipy-replay {dist.version} ({source})"
