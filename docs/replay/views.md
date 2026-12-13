<!-- Adapted from the dmipy-sim replay guide. -->
# Views: the same walk at another diffusivity or another size

A pack is walked once, at one diffusivity, one permeability and one size. Diffusion has two similarities that let
that one walk be read as a walk of a different situation without decoding anything, in time (`pack.at_diffusivity`)
and in space (`pack.at_length_scale`). Both return an ordinary `ReplayPack` that
shares the walk's arrays, says what it realises (its diffusivity, permeability and embedded spec are the view's),
and records the pair in `provenance`. This page states what each view keeps, what it moves, and where it stops,
because the quantities are intertwined: a diffusivity, a permeability, a relaxivity and a size cannot be changed one
at a time.

## The invariant

A walk is the same walk when its dimensionless numbers are the same. With `L` the smallest feature, `dt` the step,
`T` the duration, `D` the diffusivity, `kappa` a permeability and `rho` a surface relaxivity (both m/s):

| number | what it decides |
|---|---|
| `sqrt(D dt) / L` | how finely the walk resolves the wall |
| `kappa L / D`, `rho L / D` | how often a wall encounter crosses or relaxes (`kappa sqrt(dt / D)` per encounter) |
| `D T / L^2` | how far the walk reaches across the structure |

Each view changes one dimensional quantity and moves the others so that these stay what the walk realised. That is
why a view is exact: it is not an approximation of another walk, it IS that walk, read from the same arrays.

| view | what you ask for | what moves with it | what stays | direction |
|---|---|---|---|---|
| `at_diffusivity(D)`, `a = D / D_walk` | the walked diffusivity or higher | the block and duration (`h / a`, `T / a`), the band in hertz and `G_max` (`x a`), every permeability and MT reactivity (`x a`) | positions, every wall, every length | `a >= 1` |
| `at_length_scale(s)` | another size | every length (`x s`: positions, walls, box, contact), the diffusivity (`x s^2`), every wall rate (`x s`), the certificate's battery (`b_max / s^2`, `rho2_over_D_max / s`) | the block, the duration, the band in hertz, the field values, T2 and T1 | both, bounded by the battery |

## In time: `at_diffusivity`

A path walked at `D` and read on a time axis divided by `a` (the block `h / a`, the window `T / a`) is a path walked at `a D`: the stored coefficients are
duration-agnostic. The same path crosses a permeable wall with the walked probability per encounter, which goes as
`kappa sqrt(dt / D)`, so the view is the walk at `(a D, a kappa)` and at no other pair.

```python
import numpy as np
import dmipy_sim as d
from dmipy_replay import Envelope, sequences
from dmipy_replay.spec.tissue import Tissue

B0_max = 7.0                                  # T: the one maximum field strength a pack states
env = Envelope(name="guide", band_hz=400.0, G_max=50.0, B0_list=(B0_max,), chi_max=None, rho2_max=1e-4,
               max_refocusing_pulses=None)          # the guide's: a 400 Hz band, its short lobes' amplitude
walk = d.walk(d.Cylinder(2e-6, (0, 0, 1), permeability=1e-5), 300, T_max=0.01, envelope=env, diffusivity=2e-9,
              seed=0, require_gpu=False)
pack = d.build_replay_pack(walk, id="guide/cylinder", license="CC-BY-4.0", citation="the guide")

fast = pack.at_diffusivity(4e-9)                                  # a = 2: the same walk, twice as fast
print(fast.diffusivity, fast.permeability, fast.dt, fast.n_t)    # 4e-9, 2e-5 (the pair), h / 2, the same blocks
print(fast.meta["provenance"]["diffusivity_scaled"]["a"])        # 2.0, with walked and replayed values beside it
print(pack.temporal_bandwidth_hz, fast.temporal_bandwidth_hz)    # the same bands over T / 2: twice the bandwidth
print(pack.envelope.G_max, fast.envelope.G_max)                  # twice the gradient amplitude limit
lobes = sequences.pgse([[1, 0, 0]], 0.0005, 0.0015, bvalues=[1e8], TE=0.0045, slew_rate=np.inf)
print(fast.replay(lobes))                                       # fits the faster view's 5 ms window
```

With `t' = a t` the walk's clock, a waveform `G(t)` on the view corresponds to `G(t' / a) / a` on the walk.
The field scale `B0 chi` and surface relaxivity `rho2` on the view similarly correspond to `B0 chi / a` and
`rho2 / a` on the walk. A faster view supports a wider band and stronger gradients over a shorter window `T / a`,
so the acquisition must fit within that window. A pack that cannot re-certify a stretched grid refuses `a < 1`
because the longer blocks increase the in-step integration bias by `1 / a` beyond the walk's certified bound.
`Tissue(D=...)` on any replay route takes this view; `Tissue(kappa=...)` takes it by the permeability, and the two
stated together must sit on the walk's line `kappa / D`.

## In space: `at_length_scale`

Multiply every length by `s` at fixed times. The path `s x(t)` is a walk of the substrate at `s` times the size
only if the step `sqrt(2 D dt)` also scales by `s`, so the diffusivity becomes `s^2 D`, and the per-encounter
probabilities `kappa sqrt(dt / D)` stay, so every wall rate becomes `s kappa`. The position coefficients and the
contact channel's boundary local time are lengths, linear in the stored arrays, so the view multiplies those arrays
by `s` in float64 and shares everything else; the embedded spec is scaled the same way
(`SubstrateSpec.scaled`), and the dipole field at corresponding points is unchanged, a dipole field depending on
shape, not size.

```python
half = pack.at_length_scale(0.5)                                  # the 1 um cylinder at 0.5e-9, same 10 ms
print(half.substrate.walls[0].surface.radius, half.diffusivity, half.permeability)   # 1e-6, 5e-10, 5e-6
seq = sequences.pgse([[1, 0, 0]], 0.001, 0.003, bvalues=[1e9], TE=0.006, slew_rate=np.inf)
seq_s = sequences.pgse([[1, 0, 0]], 0.001, 0.003, bvalues=[0.25e9], TE=0.006, slew_rate=np.inf)   # b goes as G^2
print(np.allclose(half.replay(seq), pack.replay(seq_s), rtol=1e-12))       # the view at G IS the pack at s G
rho2 = 2e-6
print(np.allclose(half.replay(seq, tissue=Tissue(rho2=rho2)), pack.replay(seq_s, tissue=Tissue(rho2=rho2 / 0.5)), rtol=1e-12))
```

Each channel follows in its own space. The gradient phase `gamma G . s x` makes the view at `G` the pack at `s G`.
The surface term `rho2 ell / D` with `ell -> s ell` and `D -> s^2 D` makes the view at `rho2` the pack at `rho2 / s`.
The relaxation gates, the compartment labels and the field path channel are unchanged.

Where it stops: the battery. The codec error and the floor were measured over a battery of acquisitions up to
`replay_envelope.acquisition.b_max`, the pack's own, not a scanner's. The view at `b` reads the walk at `s^2 b`, so
the view serves `b <= b_max / s^2`: more than the pack for `s < 1`, less for `s > 1`, and a replay past it is
refused rather than returned uncertified. The contact tier's `rho2_over_D_max` moves to `rho2_over_D_max / s` for
the same reason.

```python
big = pack.at_length_scale(2.0)                                   # the 4 um cylinder at 8e-9
print(pack.replay_envelope["acquisition"]["b_max"], big.replay_envelope["acquisition"]["b_max"])   # b_max, b_max / 4
try:
    big.replay(seq)                                               # b = 1e9 was fine on the pack: it is beyond b_max / 4
except ValueError as e:
    print(str(e)[:40])                                            # "b = 1e+09 s/m^2 is beyond the 7.5e+08 .."
```

## Together: one walk per shape

A target `(L, D, T)` is reached from a walk `(L0, D0, T0)` by the size view `s = L / L0` and then the time view
`a = D / (s^2 D0)`, which requires `a >= 1` and `T <= T0 / a` and serves `a` times the walk's bandwidth.

```
D T / L^2  <=  D0 T0 / L0^2        band(L, D)  =  (D / L^2) / (D0 / L0^2)  x  band(L0, D0)
```

For each shape, choose the walk's `D0 / L0^2` at or below the smallest target `D / L^2`, so `a >= 1` at
every target. Choose `D0 T0 / L0^2` at or above the largest target `D T / L^2`, so the viewed walk covers
every acquisition. Use `pack.prefix` when the viewed walk is longer than needed.

```python
one_um_at_2e9 = pack.at_length_scale(0.5).at_diffusivity(2e-9)   # the 1 um cylinder at 2e-9, over 2.5 ms
print(one_um_at_2e9.diffusivity, one_um_at_2e9.permeability, one_um_at_2e9.dt, (one_um_at_2e9.n_t - 1) * one_um_at_2e9.dt)
```

## What a view does not do

* **It does not change the material.** T2, T1 and chi are not lengths and are not touched; a size view at the same
  tissue is the same water in a bigger structure. A permeability off the walk's line, or a wall made permeable, needs
  a walk: a crossing is a per-event draw and only its rate scales.
* **It does not re-certify.** Each view moves the envelope the walk was certified over and holds every replay to the
  moved one: the time view's band and `G_max` by `a`, the size view's battery by `s`; beyond either it refuses.
  The size view enforces its scaled `b_max` even when the unscaled pack accepts acquisitions beyond its own `b_max`.
* **It does not extend the walk.** The time view shortens it to `T / a`; the size view keeps it; neither reaches
  further across the structure than `D T / L^2` walked.
* **A saved view is a bigger file.** Its scaled arrays are float64, and it keeps the walk's `id`: a view you publish
  needs its own id, with `provenance.diffusivity_scaled` / `length_scaled` saying what it is.
* **A study takes the pack already viewed.** `Study` contracts the bands once on one grid, so a tissue at another
  diffusivity inside it is refused: `pack.at_diffusivity(D).study(...)`.
