"""mkdocs hook: the spin studio offers relaxation only where the installed dmipy-replay can check it.

The page ships with ``RELAX_PARITY = true``. After the build, on an install whose propagator cannot take the
per-piece occupancy (the released 0.2.x line), the built page is switched to ``false``: the control is hidden, the
page says so, and the page's relaxation is not offered unchecked. The probe is a capability test, not a version test.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spin_studio_relax import install_label, relax_parity_available  # noqa: E402

FLAG_ON, FLAG_OFF = "const RELAX_PARITY = true;", "const RELAX_PARITY = false;"


def on_post_build(config, **kwargs):
    page = os.path.join(config["site_dir"], "studio", "bloch_pedagogy.html")
    ok = relax_parity_available()
    print(f"spin studio: {install_label()}: relaxation {'offered' if ok else 'HIDDEN (unavailable on this install)'}")
    if ok:
        return
    html = open(page, encoding="utf-8").read()
    if FLAG_ON not in html:
        raise RuntimeError(f"{page}: the RELAX_PARITY flag is not where the hook expects it")
    open(page, "w", encoding="utf-8").write(html.replace(FLAG_ON, FLAG_OFF, 1))
