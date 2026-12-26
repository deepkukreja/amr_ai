# Speech cancellation during tracked observations

Scope is Windows file synthesis and paced null output during recorded Gazebo replay. No robot, speaker, microphone, live simulator or network transport was used. No motion requests. This does not change the robot supervisor or a deployed audio driver.

The earlier dispatch wrote the full PCM file under the observation lock. The online runner now opts into paced output. The worker keeps at most 20 ms in each write and releases the lock before waiting. A lost origin, class or session change, replaced object, invalid sample or gap ends that utterance. Source age must be at most 250 ms at every write. Duplicate prevention starts with the first successful write, including interrupted utterances. A new track can qualify independently. No model text is spoken directly. Historical unpaced file benchmarks remain available.

## Results

[Paired observations](guard-compare.json) replay the same 12 starts from trialA, trialFast and trialSwap at 76c5f0c. Original WAVs finished once. Short WAVs finished five times, lost tracking five times and expired twice. Independent Zira rendering and replay reproduced the same hashes and outcomes. The short test keeps original dispatch times fixed. One long trialFast failure at 862dd4c67861 is now marked track loss because the invalid frame broke continuity before the next write. The older simulator called it expiry. Both stopped. Completion counts include trailing WAV silence and do not measure intelligibility.

[Fresh paced run](guard-run.json) used raw sensor files, det/fast, Qwen 3.5 2B and freshly synthesized Zira. Of four starts, the box and crate completed. The crossing lost support after 860 ms of 1739 ms PCM had been sent. The last write preceded the logged no-support observation by 15 ms. The stop and observation shared a clock tick. This is a receipt-time check, not a zero-latency claim. The old HD47 answer was held through replacement and rejected before any write. The new MX82 track qualified, then expired at capture end. Those IDs come from scoring truth, never from speech. A separate model disagreement remained silent.

A sensor can change before perception reports it. The guard cannot retract previously submitted samples. A physical sink would need bounded buffering, flush support and independent listening or loopback tests. Keep that gate open.

## Reproduction

Use the sibling environments in README.md. Keep the original trial folders and sensor files in the working directory, with the original cutoff-results.json. Use new output names. In Windows PowerShell with WSL_PYTHON set run

```powershell
python -B -m unittest test_playback -v
python -B short_compare.py shortNew
python -B verify_short.py . shortNew guard-compare-local.json
python -B online.py . det/fast guardRun --delay-swap
python -B audit.py trialA trialFast trialSwap guardRun
```

The audit writes online-results.json locally. Read its guardRun entry. Check completed flags, sent PCM lengths, stop reasons and the two replacement IDs. Times and scheduling outcomes can vary. Use a disposable checkout to protect prior evidence. The deterministic tests include same-label replacement, clear followed immediately by reacquisition, frozen or invalid samples, class and session changes, silence, normal completion and duplicate suppression.
