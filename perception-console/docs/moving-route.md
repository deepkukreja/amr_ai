# Receiving to Storage with a temporary obstruction

[Joined live evidence](evidence/live-route.json) from run c58f906ba4fb4b8a93dde69dd1577a91. The simulation producer is pinned in [Slam's report](https://github.com/deepkukreja/robot-buildworks-simulation/blob/8bb06fb3af568cad2822adb3d57dee8820599ac0/docs/evidence/warehouse_survey_rig/live3.json). No hardware, remote connection or microphone was involved.

The simulation fixture requested a supervisor stop from its forward scan at 2.862 s. The supervisor latched the stop and terminated the first goal. Standstill was confirmed at 3.440 s. The subscriber associated the calibrated front image with 3D LiDAR returns in the forward corridor using a geometric tracker. Unknown means no identity was assigned. There was no learned novelty classification. All four camera and calibration streams and the cloud had matching timestamps. The fixed forward corridor is a test assumption for this straight segment.

The Edge browser and Kitten Nano subscriber were running before Gazebo started. They received the same incident at sequence 19. Fleet reconnected at 21 with one card and cleared at 70. The voice consumer suppressed 50 repeats. One uncached ALSA null stream carried three chunks after renewed sensor checks at 21, 25 and 27. No commands came from either consumer.

The explicit help request and range matched the canonical Fleet text. Whisper Small inserted “or” after “help needed” so word matching failed. The 5446 ms of PCM started submission after 1607 ms. Serial playout could finish no earlier than 8223 ms with a possible 1169 ms pause. The live evidence window was 10200 ms in simulation time and 26342 ms on the subscriber monotonic clock. Use sequence joins for browser ordering. Browser receive time and physical playback were unmeasured. The stop recording hash field identifies the prelaunch mission manifest. The envelope separately pins the recorded bag and report.

Clearance at 14.000 s did not release motion. After explicit permission at 27.746 s, localization refreshed and the supervisor cleared its inhibit before the second admission at 27.844 s. The new goal reached Storage at 33.322 s with 0.118 m error, then released ownership. No automatic retries. This demonstrates a supervised simulation recovery only.

## Repeat from perception-console

Use the existing [host setup](jetson-fleet-prep.md) with the local source artifacts. For a new simulation reserve domain 101 with Slam and use its isolated fixture. Provide the fresh run_id and mission_id in mission3.json next to the new incident directory. Use new empty output paths and replace the run ID. The consumer writes replay_ready after successful subscription. The simulator owner reviews the stop, scan clearance and permission for a fresh goal separately. Never reuse another run's permission file.

The exact host consumer command for the archived run was

```powershell
wsl.exe --exec bash -lc 'source /opt/ros/jazzy/setup.bash; source ~/robot-buildworks-readme.f0cRm6/install/setup.bash; export ROS_DOMAIN_ID=101; tools=/mnt/c/Users/deepk/OneDrive/Documents/ChatGPT/amr/work/jetson-fleet-prep/tools; export PYTHONPATH="$tools/linux-deps:$PYTHONPATH" PATH="$tools/alsa/usr/bin:$PATH" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2; temp=$(mktemp -d); tar -xJf "$tools/node-v26.9.0-linux-x64.tar.xz" -C "$temp"; cp -r ../../../hands-free-audio-diagnosis/streaming-prototype/kitten-nano-en-v0_1-fp16 "$temp/voice"; python3 -m rlai_localization.loopback_udp -- python3 -B benchmarks/check_jetson_fleet.py ../../moving-voice/live3 ../../moving-voice/live3/delivery --route-live ~/route_rig_dec13/incident_3 c58f906ba4fb4b8a93dde69dd1577a91 --incremental --new-capture --kitten-model "$temp/voice" --playwright /mnt/c/Users/deepk/.codex/tools/playwright-mcp/node_modules/playwright --node "$temp/node-v26.9.0-linux-x64/bin/node" --browser-node "/mnt/e/Program Files/NodeJs/node.exe" --bridge-port 4311'
```

To recheck saved evidence without starting a simulation, use the saved mission3.json and capture directory in live3, plus the copied producer directory. Use a fresh audit directory, and skip transcription if jetson-fleet-verified.json is already present.

```powershell
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
& $py -B benchmarks/transcribe_obstruction_wav.py ../../moving-voice/live3/delivery --checkpoint ../../../offline-speech-replay/small.pt --ffmpeg $ffmpeg
wsl.exe --exec bash -lc 'source /opt/ros/jazzy/setup.bash; OPENBLAS_NUM_THREADS=1 python3 -B ros/route_observations.py ../../../../outputs/route_rig/incident_3 ../../moving-voice/audit3-repeat'
python -B benchmarks/verify_live_route.py ../../../../outputs/route_rig/incident_3 ../../moving-voice/audit3-repeat ../../moving-voice/live3 ../../moving-voice/live3/recheck.json
python -B -m unittest discover -s tests -p 'test_*.py'
npm test
```

## Separate controls

The earlier incident_2 replay recognized “a known object” in place of “unknown object”. The live template states the identification limit explicitly. Incident_1 held after clearance with both stale localization and missing authorization. The normal route and unrelated command timeout recorded no matching obstruction.

The [kinematic control](evidence/kinematic-route.json) uses the actual hash-checked supervisor core, synthetic geometry and an earlier speech template. In WSL run `python3 -B benchmarks/kinematic_route.py /home/deepk12341234/rbot-guarded/src/control/rlai_motion_supervisor/rlai_motion_supervisor/core.py ../../moving-voice/new-control`. Missing sensor evidence and missing authorization each prevent continuation. The control has no ROS connections.
