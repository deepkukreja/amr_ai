# Reading carton IDs during a moving crossing

## Decision

Keep the candidate for simulation only. [Eight moving runs](glyph-results.json) used two previously unseen labels. On the same 204 ordinary presence frames the previous recognizer read 120 correctly and the candidate read 160. Neither new wrong accepts nor losses of prior correct reads were observed. Of the 44 misses, 22 had no box crop. Across 91 box crops per label OD22 improved from 45 to 85 and IY00 stayed at 75. The double-zero problem remains open.

Five of 12 ordinary encounters started audio. Three were interrupted, including the only IY00 start after just one block. Its independent full-file synthesis differed in hash, and no interrupted clip received delivery credit. Two OD22 encounters finished with an exact Whisper Small transcript of “Oscar Delta 22”. Both used the same waveform. Times below are per encounter in host milliseconds.

| Run | First presence to first block | First presence to serial completion | Next matching observation after completion |
|---|---:|---:|---:|
| quadN04 |444.85|1538.22|32.21|
| quadN14 |644.82|1737.97|60.38|

In the separate split test OD22 sent 27 blocks before losing continuity. A second attempt 848 ms after the first start sent zero blocks. In the hold test IY00 stayed silent across replacement and OD22 finished at 1,508 ms with a matching observation 64 ms later. No duplicate starts or consumer motion requests were recorded. All eight simulators exited cleanly.

## Earlier timing comparison

These separate [baseline](onset_base_more-results.json) and [prewarmed](onset_more-results.json) runs predate the OCR change. They used KX00, FX28, CQ00 and UQ58, plus three known-label controls. Both read 177/204 ordinary presence frames. The stricter independent audit credited 1/12 and 2/12 encounters respectively. It excluded a completed FX28 waveform in each arm because identity was lost or the final evidence expired. The candidate quadN54 simulator exited with code −9 and receives no delivery credit. No speedup claim follows from these counts. Case names repeat across directories. Use the directory and receipt hash together.

## Recognition

The frozen reader separates adjacent glyphs that do not share pixels. It compares four independent ink components against a bank of letters and digits, checking stroke shape and aspect ratio. A visual fallback needs a valid full ID, support from two complete text reads, and no confident contradictory character. It cannot replace an O with a zero based on position. Template similarity of 0.95 and a runner-up margin of 0.025 are same-font heuristics, not calibrated OCR probabilities.

[Independent development replay](glyph-development.json) used the six ordinary onset runs. GV00 went from 0 to 7 correct reads on 91 box crops. QO16 went from 0 to 69 on 91. Neither produced an incorrect accept. Both are development labels. The simulator prints DejaVu Sans Bold, also used to build the template bank.

## Repeat

Follow [the private setup](ONSET.md). In a fresh copy run prepare_angles.py and prepare_onset.py before prepare_glyph.py. Run from warehouse_online on Windows with the original local OCR assets and Qwen 3.5 2B Q4_K_M. Reserve the simulator and GPU for one process. Never overwrite a run. Use the development step only with the original private onset captures. The manifest uses LF-normalized SHA256.

```powershell
python -B prepare_glyph.py
python -B glyph_review.py development glyph_blind
$cases = 'quadN04 quadN14 quadN24 quadN34 quadN44 quadN54 quadNsplit4 quadNhold4'.Split(' ')
python -B glyph_blind/run.py @cases
python -B glyph_blind/listen.py $env:WHISPER_SMALL @cases | Set-Content -Encoding ascii glyph-decode.json
```

From WSL, replay the original sensor bytes in a separate process.

```bash
python3 -B glyph_review.py track glyph_blind > glyph-track.json
```

Then score in Windows, with assertions enabled.

```powershell
python -B glyph_review.py score glyph_blind glyph-track.json glyph-decode.json > glyph-local.json
```

The first six runs swap two cartons across front and ±10° views. Angle, distance and light vary together. The remaining two runs inject a split and hold the first response across replacement. The audit verifies sensor hashes and geometry, reruns the tracker and both recognizers, and checks the recorded Qwen crop and prediction. It measures time from the first host sensor bound for the physical carton. A successful delivery requires a single start, all blocks, a matching fresh print and track through the first sample after serial completion, an exact blind transcript and a matching regenerated WAV. All output is paced to a null sink. The experiment cannot establish audible speaker quality, Jetson timing or a hardware reaction.

For the earlier comparison, run each of onset_more and onset_base_more with quadN04 quadN14 quadN44 quadNknown4 together, candidate first. Then run quadN24 quadN34 quadN54 quadNsplit4 quadNhold4 together, baseline first. Use each directory's listen.py with all nine names. Replace glyph_review.py with onset_review.py and glyph_blind with the appropriate directory in the track and score commands. Use distinct output paths per arm.
