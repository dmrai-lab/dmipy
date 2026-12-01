# The DiSCo phantom in a virtual scanner

The DiSCo phantom turns slowly in a virtual scanner while the measurement stays where it is. On the left, the
phantom's fibre strands; on the right, the signal on three slices through its centre, one across the axis of rotation
and two along it. Choose the pulse (pulsed, oscillating, planar or spherical b-tensor, or b = 0) and the b-value, and
switch three effects of the simulation on or off: relaxation, wall contact and the myelin field. Watch the images
change with the angle, or, for the spherical b-tensor and b = 0 with the myelin field off, stay the same. A
difference view shows each combination minus diffusion only.

<iframe src="../disco.html" style="width:100%;height:1100px;border:1px solid #2a2f3a;border-radius:8px" title="The DiSCo phantom in a virtual scanner"></iframe>

<p style="margin:.8em 0"><a href="../disco.html" target="_blank" rel="noopener"><strong>Open full-screen ↗</strong></a> &nbsp;·&nbsp; runs in your browser.</p>

<div id="live" style="margin:1.2em 0;padding:.9em 1em;border:1px solid #2a2f3a;border-radius:8px">
<p style="margin:0 0 .6em"><strong>Run a protocol of your own, live.</strong> The frames above are stored. The DiSCo replay Space on
Hugging Face replays the same simulation for any acquisition you set, all the way to a tractogram. It runs on Hugging Face,
not here, and may take a few minutes to wake if nobody has used it recently.</p>
<p style="margin:0"><button id="liveBtn" type="button" style="padding:.45em .9em;border-radius:6px;border:1px solid #4a5263;background:#1b2130;color:#e6e9ef;cursor:pointer;font:inherit">Open the live Space here ↓</button>
&nbsp;·&nbsp; <a href="https://huggingface.co/spaces/rfick/disco-replay" target="_blank" rel="noopener">open it on Hugging Face ↗</a></p>
<div id="liveFrame"></div>
</div>
<script>
(function () {
  var btn = document.getElementById("liveBtn"), box = document.getElementById("liveFrame");
  if (!btn || !box) return;
  btn.addEventListener("click", function () {
    if (box.firstChild) return;
    var f = document.createElement("iframe");
    f.src = "https://rfick-disco-replay.hf.space"; f.title = "DiSCo replay Space (live)";
    f.setAttribute("allow", "clipboard-write"); f.loading = "eager";
    f.style.cssText = "width:100%;height:1400px;border:1px solid #2a2f3a;border-radius:8px;margin-top:.8em";
    box.appendChild(f); btn.textContent = "Live Space loaded below"; btn.disabled = true;
  });
})();
</script>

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
