# Contributing to dmipy

This is the **umbrella** repo: the thin `dmipy` meta-package (installs dmipy-sim, dmipy-replay, dmipy-fit and
dmipy-design), the [dmipy.org](https://dmipy.org) documentation site, and the licensing templates. The code
that does the physics lives in the packages — contribute there:

- **dmipy-sim** (forward Monte-Carlo): https://github.com/dmrai-lab/dmipy-sim
- **dmipy-replay** (replay packs as a signal or an image): https://github.com/dmrai-lab/dmipy-replay
- **dmipy-fit** (analytical inverse): https://github.com/dmrai-lab/dmipy-fit
- **dmipy-design** (sequence design): https://github.com/dmrai-lab/dmipy-design
- **dmipy-tract** (tractography, the `tract` extra): https://github.com/dmrai-lab/dmipy-tract

## What belongs here

- Packaging / dependency changes to the umbrella `pyproject.toml`.
- Documentation on [dmipy.org](https://dmipy.org):

  ```bash
  pip install ".[docs]"
  mkdocs serve
  ```

- Licensing (`licensing/`, `LICENSING.md`).

Keep the umbrella thin — no importable `dmipy` package; it only pins and installs the packages.

## Rehearse a joint release

Commit the release versions, dependency bounds and full source commits in
[`rehearsal.toml`](rehearsal.toml). Run the workflow from the branch carrying that manifest.

```bash
gh workflow run rehearsal.yml --ref rehearsal/release
```

Use the optional `baseline` input with a previous rehearsal's commit to repeat
the tests for changed packages and their dependents. Pushes to `rehearsal/**`
compare the new manifest with the previous branch tip. Configure
`REHEARSAL_GITHUB_GPU_RUNNER` with the label of a GitHub-hosted larger GPU
runner to run the simulator's GPU tier. The workflow summary lists the test
coverage and the wheel hashes.

`newest.yml` checks the published index on a schedule, on this repository's
release event, and when it receives a `package-released` repository dispatch
from a sibling release.

## Contributor License Agreement

dmipy is **dual-licensed** (AGPL-3.0 OR commercial), so we need an explicit relicensing grant
from contributors — see the [CLA](licensing/CLA.md). For now, add this line to your first
pull request:

> I have read the CLA and I agree to it on behalf of myself (and my employer if applicable).
> Signed, [your name] <[your email]>

You keep the copyright to your work. Please open an issue before starting anything large.
