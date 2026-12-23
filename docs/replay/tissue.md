<!-- adapted from dmrai-lab/dmipy-sim@647d4e0851d7 docs/replay-guide -->
# The tissue

A `Tissue` is what the water is made of: the numbers a replay applies to the pack's channels. It is not a
substrate and not a pack; the pack is the structure, the tissue is the material on it.

```python
from dmipy_replay.spec.tissue import Tissue
wm = Tissue(T2={"intra": 0.05, "extra": 0.055}, T1={"intra": 1.2, "extra": 1.0}, rho2=1.16e-6, chi_iso=-1e-7, chi_aniso=-1e-7)
print(wm)
```

| field | unit | what it switches on | needs |
|---|---|---|---|
| `T2`, `T1` | s, per pool | the bulk relaxation tier: a weight per walker from its transverse and longitudinal exposure in each pool | the occupancy channel (C1) |
| `rho2` | m/s | the surface tier: a weight from the walker's gated wall contact, at the rate `rho2 / D` | the contact channel (C2), and `rho2 / D` within the pack's contact envelope |
| `D` | m²/s | the diffusivity the pack is READ at: the walk's own when None, else its view at `D / D_walk` with every permeability on the same line ([views](views.md)) | `D >= D_walk` |
| `chi_iso`, `chi_aniso` | dimensionless | the field tier: a phase from the field source's susceptibility, at the scanner's field | a pack whose field is present (C3) and a [scanner](scanner.md) |

Every field is optional and `None` switches its tier off. Per-pool values are one `{pool name: seconds}` mapping
over every pool of the pack's spec, `float("inf")` for a pool that does not decay; a pool left out, an unknown
name, one number for every pool or a list by pool id are refused rather than filled in. A closed form
(`FreeWater`) has one unnamed pool and takes one number.

A pack's contact tier is certified over the relaxivities its build envelope states (`rho2_list`, m/s; the library
default `[1e-5, 3e-5, 1e-4]` when the envelope states none), and the pack states the largest as
`replay_envelope.tissue.rho2_over_D_max`, over the walk's `D`. A `rho2` beyond it is refused rather than replayed
outside the certificate.

## The three ways to a tissue

```python
import numpy as np
import dmipy_sim as d
from dmipy_replay import Envelope, sequences

B0_max = 7.0                                  # T: the one maximum field strength a pack states
env = Envelope(name="guide", band_hz=400.0, G_max=50.0, B0_list=(B0_max,), chi_max=None, rho2_max=1e-4,
               max_refocusing_pulses=None)          # the guide's: a 400 Hz band, its short lobes' amplitude
walk = d.walk(d.Cylinder(2e-6, (0, 0, 1)), 300, T_max=0.01, envelope=env, diffusivity=2e-9, seed=0, require_gpu=False)
pack = d.build_replay_pack(walk, id="guide/cylinder", license="CC-BY-4.0", citation="the guide")
seq = sequences.pgse([[1, 0, 0]], 0.001, 0.003, bvalues=[0.0], TE=0.006, slew_rate=np.inf)   # a b = 0: the relaxation alone

S_bare = pack.replay(seq)                                     # 1. none: bare diffusion, the default
S_nom = pack.replay(seq, tissue=pack.nominal)                 # 2. the pack's own: the spec's values, as published
S_mine = pack.replay(seq, tissue=Tissue(T2={"extra": 0.05, "intra": 0.05}))   # 3. yours: a value for every pool of the spec
print(float(S_bare[0]), float(S_nom[0]) <= 1.0, float(S_mine[0]))
print(np.isclose(S_mine[0], np.exp(-0.006 / 0.05)))          # a b = 0 at TE with one T2 is exp(-TE / T2), to rounding
```

`pack.nominal` is the spec's material, and `.replace` changes one value of it while keeping the rest; a per-pool
mapping merges pool by pool, so one pool changes and the others stay:

```python
mine = Tissue(T2={"extra": 0.05, "intra": 0.05}, rho2=1e-6)
warmer = mine.replace(T2={"intra": 0.08})
print(warmer.T2, warmer.rho2 == mine.rho2)                       # {'extra': 0.05, 'intra': 0.08} True
print(pack.substrate.pools[0].name, pack.nominal.T2)          # a bare cylinder's spec declares no T2: nothing to merge onto
```

## The catalogue

`dmipy_sim.substrate.biophysical_constants` carries cited values by field strength; `canonical_white_matter(field_T)`
returns them as a dict, from which a tissue is one line. In a [study](replay.md) a tissue may be given as a
callable of the scanner, so "white matter at whatever field the scanner has" is stated once and resolved per pair.

```python
from dmipy_sim.substrate.biophysical_constants import canonical_white_matter
def white_matter(scanner):
    B = 3.0 if scanner is None else float(scanner)
    c = canonical_white_matter(field_T=B)
    return Tissue(T2={"intra": c["T2_intra"], "extra": c["T2_extra"]}, rho2=c["rho2"], chi_iso=c["chi_iso_myelin"], chi_aniso=c["delta_chi_a"])
print(white_matter(3.0).T2, white_matter(7.0).T2)
```

## What is refused

A tier asked for that the pack does not carry raises, and so does a susceptibility on a pack whose field is absent
(nothing in the substrate is magnetic) or a susceptibility with no scanner on one whose field is present (the
[scanner](scanner.md) page has the rule); the alternative in each case would be a plausible wrong number.

```python
from dmipy_replay.replay.study import StudyProtocol, Study
try:
    pack.study(Study(StudyProtocol([seq]), tissues=[Tissue(chi_iso=-1e-7)], scanners=[3.0]))   # chi on a substrate with nothing magnetic
except ValueError as e:
    print("refused:", str(e)[:60])
try:
    pack.replay(seq, tissue="white matter")                   # a string is not a tissue
except TypeError as e:
    print("refused:", str(e)[:40])
try:
    pack.replay(seq, tissue=Tissue(T2={"intra": 0.05}))       # a pool left out is refused, never read as "no decay"
except ValueError as e:
    print("refused:", str(e)[:60])
```
