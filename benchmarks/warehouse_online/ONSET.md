# Moving cartons with model warm-up before acquisition

## Decision

Neither schedule delivered an ID. Hold the warm-up change pending a measurable comparison. The independent audit replayed 560 synchronized sets across 16 runs. Both schedules produced zero accepted full IDs on 204 ordinary presence frames each. No response reached speech, including in the four control runs. There is no onset estimate or new duplicate or replacement protection evidence. All command counts were zero.

The two schedules had identical crop diagnostic counts. For GV00 the dedicated digit templates abstained on all 91 ordinary box crops, while both prefix crops confidently matched on 90. For QO16 the templates recovered 16 on all 91 crops, while the two prefix crops never both confidently matched QO. At least one whole read confidently disagreed with the print on 20 GV00 crops and 16 QO16 crops per schedule. Keep the conflict veto. Investigate digit separation and letter recognition independently before repeating the timing test with new labels.

## Method

[Baseline receipts](onset_base-results.json) and [candidate receipts](onset-results.json) cover matched Gazebo configurations. The candidate waits for the synthetic Qwen query before the simulator handshake. It moves work into startup. Both runners use the same David +4 spelling, evidence expiry, duplicate guard, OCR, tracker and sensor configuration from the [angle trial](ANGLES.md). Simulations were acquired separately. Matching the fixture does not guarantee identical frames or scheduling.

GV00 and QO16 cross in both orders at −10°, +10° and head on. Angle, lighting and starting distance vary together. The six ordinary runs per runner provide twelve encounters, with repeated observations of only two new labels. Each has 35 sets of front RGB and depth, three auxiliary cameras and a scan. The two additional runs inject track splits and hold a response across replacement. Report a control as exercised only if it reaches the relevant gate.

The auditor replays tracking and OCR from raw files. It compares simulated poses against the declared trajectories. It checks speech blocks against evidence available at each write and requires a matching print and track through the next sample after serial completion. It checks the actual WAV against a fresh synthesis and scores the blind transcript. Latency from first presence uses the first sensor receipt bound on the host. Simulator stamps measure alignment. Silent encounters remain in the delivery denominator. The diagnostic scores on the ordinary panel crops overlap and do not establish which rejection fired first.

## Repeat

Use the [same private setup](ANGLES.md) with an empty output tree. Reserve the simulator and GPU. Use the same Windows and WSL dependencies and local model files. Prepare once and run one lane at a time from the benchmark directory. Reverse the lane order on alternate cases to reduce ordering bias.

```powershell
python -B prepare_angles.py
python -B prepare_onset.py
$cases = 'quadM04 quadM14 quadM24 quadM34 quadM44 quadM54 quadMsplit4 quadMhold4'.Split(' ')
$lanes = 'onset_base','onset'
foreach ($case in $cases) {
    foreach ($lane in $lanes) {
        python -B "$lane/run.py" $case
        if ($LASTEXITCODE) { throw "Capture failed" }
    }
    [array]::Reverse($lanes)
}
```

For saved captures, skip acquisition. In WSL use the Python environment with OpenCV and NumPy.

```bash
set -e
for lane in onset_base onset
do
    python3 -B onset_review.py track "$lane" > "$lane-track.json"
done
```

In Windows use the local Whisper Small checkpoint for file transcription. An empty JSON object suffices when no speech was emitted.

```powershell
foreach ($lane in 'onset_base','onset') {
    python -B "$lane/listen.py" $env:WHISPER_SMALL @cases | Set-Content -Encoding ascii "$lane-decode.json"
    python -B onset_review.py score $lane "$lane-track.json" "$lane-decode.json" | Set-Content -Encoding ascii "$lane-local.json"
}
```
