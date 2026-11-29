# The DiSCo phantom in a virtual scanner

The DiSCo phantom turns slowly in a virtual scanner while the measurement stays where it is. On the left, the
phantom's fibre strands; on the right, the diffusion-weighted signal on three slices through its centre, one across
the axis of rotation and two along it. Choose the pulse (pulsed, oscillating, planar or spherical b-tensor) and the
b-value, and watch the images change with the angle, or, for the spherical b-tensor, stay the same.

<iframe src="../disco.html" style="width:100%;height:1100px;border:1px solid #2a2f3a;border-radius:8px" title="The DiSCo phantom in a virtual scanner"></iframe>

<p style="margin:.8em 0"><a href="../disco.html" target="_blank" rel="noopener"><strong>Open full-screen ↗</strong></a> &nbsp;·&nbsp; runs in your browser.</p>

<!-- disco-status:begin (written by tools/gen_disco_viewer.py from the manifest's stand_in flag; do not edit) -->
> **Stand-in data, for layout only.** The diffusion-weighted images on this page are synthetic test data, not the DiSCo phantom's signal. The fibre strands are real. The phantom's own stored frames replace the test data when they are delivered, and this notice then disappears.
<!-- disco-status:end -->

**How the page works.** Nothing here is simulated in your browser. The page reads stored frames, one every 10°, cut into three central slices and packed by
`tools/gen_disco_viewer.py`; CI checks that the page's images match the stored values and that the spherical
b-tensor's images do not change with the angle (`tools/check_disco_viewer.js`). To run other acquisitions on the
phantom, use the public [DiSCo replay Space](https://huggingface.co/spaces/rfick/disco-replay) on Hugging Face.

The strands are the phantom's published fibre trajectories (Rafael-Patino et al., *The Diffusion-Simulated
Connectivity (DiSCo) dataset*, Data in Brief 38 (2021) 107429, CC BY 4.0), a fixed random subset of them drawn in
the browser.
