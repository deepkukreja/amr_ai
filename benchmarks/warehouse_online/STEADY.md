# Double-zero carton identification under motion

## Decision

Keep automatic spoken IDs on hold. The new pipeline improved continuous recognition. Two of twelve ordinary encounters passed every delivery check. Both were WQ00, so the experiment does not establish reliable speech for a range of labels.

[Matched replay and delivery records](steady-results.json) cover 280 sensor sets from eight new moving Gazebo runs. Six ordinary runs contributed 204 pose-positive samples, 102 per label. On exactly those inputs the previous pipeline read 174 IDs and the candidate read 186. Both labels reached 93 correct reads. The candidate lost one previously correct WQ00 frame, gained 13 correct reads and accepted no wrong ID. WQ00 interruptions between readable segments fell from four to zero. TP00 stayed at zero. Each encounter now had one continuous readable segment. At the edges of those segments the ID could still become unreadable before the audio finished.

Eleven ordinary announcements started, with median first block 581 ms after first presence. Four stopped midstream and one encounter never started. Seven streams drained. Six retained the same fresh print and track through the next sample. The first WQ00 on quadN14 lost identity at that check. Three TP00 completions failed exact transcript and file regeneration. The remaining excluded completion was WQ00 on quadN54, where the simulator required forced shutdown after capture. Measured times are host milliseconds from first presence. The last column is the delay from serial completion to the next matching sample.

| Accepted WQ00 | First block | Completion | Confirmation |
|---|---:|---:|---:|
| quadN24 |539.02|1630.83|29.68|
| quadN34 |594.92|1686.75|54.43|
| [Separate clean repeat of quadN54](steady-repeat.json) |436.37|1527.85|2.34|

Whisper Small transcribed the two distinct complete files as “Whiskey Quebec 00.” and “TangoPapa 00”. The frozen decoder requires separate words for the two letters. A separate file-only check found that David +4 produced a different TP00 sample hash immediately after “Ready.” than after WQ00 despite equal sample counts. Rendering WQ00 first reproduced the live TP00 file. The original sorted regeneration and transcript checks stand. There is no human listening result.

Both forced track splits interrupted the first stream and blocked a second start with zero additional blocks. The held WQ00 attempt sent nothing after TP00 arrived. Consumer motion requests were zero. The measured onset excludes a slow first model load. The model was Qwen 3.5 2B Q4_K_M. A paced null sink and WAVs do not establish physical playback.

## Scope and method

The [baseline](GLYPH.md) failed to sustain a complete spoken double-zero ID. For this trial the fixture owner drew two unseen double-zero labels without replacement after excluding 55 prior labels. The manifest and Gazebo partition were fixed before the two component changes were combined. The actors, camera profile, speech settings and timing gates are unchanged. WQ00 and TP00 cross in both orders in the six ordinary runs. The two additional scenes force a tracker split and hold a response until replacement. Front, −10° and +10° views also differ in lighting and range. There are only two distinct labels.

Robot Engineering extended face association on the current depth surface. Robot Intelligence's experimental recognizer selects a representation before decoding. When both suffix components have a single enclosed void it separates the four glyphs and runs two layouts through the same English PP-OCRv5 recognizer. It checks the mixed letter/digit shape bank and rejects confident conflicts. The reader does not use previous IDs. The 0.95 similarity and 0.025 margin are same-font heuristics. These Gazebo labels use DejaVu Sans Bold, also used to generate the shape templates.

The independent replay checks the original image, range and auxiliary sensor hashes and track sequence. It also processes the same inputs through the previous tracker and reader. A segment means consecutive correct reads for the same physical carton on one track. A new segment after a gap counts as an interruption. A never-read carton has zero segments, so interpret interruption counts alongside coverage. These counts describe sampled continuity. The separate delivery check additionally requires fresh observations on the host clock.

## OCR checks before the live test

Integration froze the OCR development candidate 965988dc after the owner session stopped, using the saved source and regression report. The [original](steady-control-old.json) and [candidate](steady-control-candidate.json) synthetic panels include six valid samples and 24 invalid or blank controls across three sizes. Five of the six valid samples were read correctly by both versions. The old reader accepted eight malformed combinations of O and 0 as GV00, and the candidate accepted none. These are synthetic formatting tests.

In [combined development replay](steady-regress.json), IY00 rose from 75 to 93 of 102 with ten interruptions reduced to one. GV00 reached 74/102 but still had twelve interruptions across six encounters. Continue testing loss of support near the edge of the crossing before enabling automatic readout.

[Fixed historical crops](steady-history.json) isolate the OCR change. Across 961 crops the candidate recovered 836 correct reads against 663 from the original recorded outputs. It made zero incorrect accepts but failed to reproduce 24 prior correct reads, one QP00, eight UI00, six NS00 and nine SS00. Historical recordings used different reader revisions. The paired fresh replay uses the same prior revision for every frame.

## Repeat procedure

Use a private copy with the [existing prerequisites](GLYPH.md). Run the earlier preparers through prepare_glyph.py, then prepare_steady.py. Reserve one GPU and simulator. In Windows PowerShell run the following from warehouse_online. Keep all captures, models and WAVs local.

```powershell
python -B prepare_steady.py
python -B steady_controls.py glyph_blind
python -B steady_controls.py steady_blind
python -B steady_controls.py steady_blind --historical
$cases = 'quadN04 quadN14 quadN24 quadN34 quadN44 quadN54 quadNsplit4 quadNhold4'.Split(' ')
python -B steady_blind/run.py @cases
python -B steady_blind/listen.py $env:WHISPER_SMALL @cases | Set-Content -Encoding ascii steady-decode.json
```

For existing private captures skip acquisition. Use the Linux environment with NumPy and OpenCV under WSL. Run the two trackers in separate processes. Development replay additionally requires the original onset and glyph_blind recordings.

```bash
set -e
for mode in track prior development
do
  python3 -B steady_review.py "$mode" steady_blind > "steady-$mode.json"
done
```

In Windows, independently score the original output against the blind transcript keyed by WAV hash. The controls are outside the ordinary denominator. No robot, audio device or remote operator participates.

```powershell
python -B steady_review.py score steady_blind steady-track.json steady-decode.json steady-prior.json
python -B steady_review.py regress steady_blind steady-development.json
```

For the separate rerun copy only the prepared source and configuration files from steady_blind to steady_repeat. Run and transcribe only quadN54. Use repeat-track and repeat-score modes with steady_repeat, separate tracker output and its own transcript JSON. The repeat is excluded from all ordinary totals.
