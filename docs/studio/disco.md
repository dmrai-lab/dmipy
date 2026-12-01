# The DiSCo phantom in a virtual scanner

The DiSCo phantom turns slowly in a virtual scanner while the measurement stays where it is. On the left, the
phantom's fibre strands; on the right, the signal on three slices through its centre, one across the axis of rotation
and two along it. Choose the pulse (pulsed, oscillating, planar or spherical b-tensor, or b = 0) and the b-value, and
switch three effects of the simulation on or off: relaxation, wall contact and the myelin field. Watch the images
change with the angle, or, for the spherical b-tensor and b = 0 with the myelin field off, stay the same. A
difference view shows each combination minus diffusion only.

<iframe src="../disco.html" style="width:100%;height:1100px;border:1px solid #2a2f3a;border-radius:8px" title="The DiSCo phantom in a virtual scanner"></iframe>

<p style="margin:.8em 0"><a href="../disco.html" target="_blank" rel="noopener"><strong>Open full-screen ↗</strong></a> &nbsp;·&nbsp; runs in your browser.</p>

<!-- disco-status:begin (written by tools/gen_disco_viewer.py from the manifest's stand_in flag; do not edit) -->
**What is real here.** These views were computed once from the stored simulation of the DiSCo phantom; nothing here is simulated in your browser.
<!-- disco-status:end -->

**How the page works.** Nothing here is simulated in your browser. The page reads stored frames, one every 10°, cut into three central slices and packed by
`tools/gen_disco_viewer.py`; CI checks that the page's images match the stored values and that, with the myelin
field off, the spherical b-tensor's and the b = 0 images do not change with the angle (`tools/check_disco_viewer.js`). To run other acquisitions on the
phantom, use the public [DiSCo replay Space](https://huggingface.co/spaces/rfick/disco-replay) on Hugging Face.

The strands are the phantom's published fibre trajectories (Rafael-Patino et al., *The Diffusion-Simulated
Connectivity (DiSCo) dataset*, Data in Brief 38 (2021) 107429, CC BY 4.0), a fixed random subset of them drawn in
the browser.
