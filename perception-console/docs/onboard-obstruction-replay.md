# Unidentified obstruction through speech and operator replay

The saved Gazebo run `2846bd02567845dc80eb271d322db83a` placed a previously unlabelled solid obstacle at the Storage goal. The `/global_costmap/costmap` probe measured value 100 in the Storage goal cell at 3.918 s ROS simulation source time. The accepted goal later aborted with `INITIAL_NAV2_VELOCITY_TIMEOUT` (`60003`), observed at 5.833 s by the fixture. The action's source timestamp and separate supervisor health reason are unavailable. After clearance the previous goal stayed interrupted. The original fresh-map report documents the producer, probe and separate explicitly successful retry. [Producer revision and saved map](https://github.com/deepkukreja/robot-buildworks-simulation/tree/65ce4d1d4250e324559f68df17c5669c86282265/docs/evidence/saved_map_handoff) · [Existing blocked-run replay](https://github.com/deepkukreja/amr_ai/commit/2c84a8d)

The bridge attaches one `operator_assistance_requested` payload to the interruption. It preserves its own incident ID, acquisition and observed clocks, the measured cell location, original probe and integration digests, and the independent action result. The object name, track identity and current occupancy at alert time remain unknown. The obstacle's fixture definition is test ground truth and is kept outside the assistant's inputs. The app uses the same payload in the read-only Operator status view and in the spoken delivery.

> An unidentified obstruction was recorded at Storage. My mission was interrupted. I need operator assistance.

## Reproduce

Use the original local `outputs/fresh_map_faults/blocked-1/` files. The capture SHA-256 is `46f46b46218e720744c3a12abc760009cdeff7c43484cc19e749702b4a0cd6be`. The raw probe SHA-256 is `2b64f671d0b1eef538929c0588d5718d2e2ba2cc7e2145d2d9509846e33c2a70`. From `perception-console/` in one shell, build and start the isolated operator replay:

```powershell
$amr = 'C:/Users/deepk/OneDrive/Documents/ChatGPT/amr'
$faults = "$amr/outputs/fresh_map_faults"
$env:RBW_WAREHOUSE_BLOCKED = "$faults/blocked-1/integration.json"
$env:RBW_PORT = '4286'
npm run build
node server/index.mjs
```

The `/behavior-replay` page shows the acquisition under **First confirmed obstruction** and the single notification under **Recorded outcome**. From a second shell with the same path variables, use the installed Windows Python 3.11 and local FFmpeg:

```powershell
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
$output = "$amr/work/onboard-obstruction/repeat-$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py -B benchmarks/play_obstruction_incident.py "$faults/blocked-1/integration.json" "$faults/blocked-1/probe.json" $output --port 4286 --ffmpeg $ffmpeg
```

The runner checks the probe/catalog digests and reads the same operator event over one loopback GET. It renders one English WAV and records an operator event and announcement receipt. The optional `--windows-native-playback` flag plays the WAV once on the Windows default speaker. In both modes the microphone stays closed. The simulated live event is the only accepted delivery in the historical/live/repeat sequence.

For desktop and mobile browser verification, use Playwright with Microsoft Edge. Obtain the nominal file at `65ce4d1:docs/evidence/saved_map_handoff/integration.json` in the simulation repository. Its SHA-256 is `67b8b84559ca8a4a5f2dc31869561f2420523d354242d17f1db591daab731cc7`. Set `RBW_PLAYWRIGHT_MODULE` to the installed module path if it is outside normal Node resolution.

```powershell
node benchmarks/check-warehouse-behavior.mjs $nominal "$faults/frozen-1/integration.json" "$faults/blocked-1/integration.json"
```

## Verified scope

- The native Windows bench completed one synchronous speaker call using the exact submitted 48 kHz WAV. Local Whisper decoded all of the intended words from that file. The WAV SHA-256 was `2604887e84748e8b0bd36b43fca8fbf7182b87b44df50ba50c163f82f92c2e42`. This verification measures the submitted audio and host call. Independent listening is separate.
- The existing operator replay showed exactly one matching incident and the same explanation in Edge at 1440 and 390 px. The full browser event matched the speech runner's operator payload. Browser traffic was GET only. Late-order and unstamped obstruction inputs fail validation. Clearing and resetting the replay produced no second assistance delivery. The integrated rehearsal sent zero motion requests.
- The source is a simulated, measured obstruction with no matching camera footage in that run. This closes the read-only replay-to-bench path for an explicitly unknown object. Camera identification, live remote delivery and the full Jetson workload still need their own evidence.
