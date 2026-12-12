# Jetson speech and remote Fleet delivery

The alert uses a single obstruction incident from the ROS world stream. The robot-side subscriber renders the incident text offline on CPU with English Kitten Nano v0.1 (voice 4 at 0.92 speed). Before submitting the archived mono PCM16 to ALSA, it requires the same active incident and session with advancing evidence from the last second. A clear, replacement, disconnect or expired pair suppresses playback and records the cause. An active, already delivered incident still appears once for the operator. The operator opens the Fleet world view through an authenticated SSH forward. The bridge binds to localhost and accepts only GET. Both subscribers are read-only.

## Device-free acceptance

The [receipt](evidence/jetson-fleet-loopback.json) checks the same incident from the [d7c11b7 Gazebo trial](live-obstruction-fleet.md) against the original Fleet receipt, the ALSA WAV and the browser payload. The browser subscribed through a loopback SSH server with a pinned ephemeral host key and one test operator key. The wrong key and a second destination were denied. Browser reload retained one card, then the card cleared with advancing evidence. Speech used `aplay -q -D null <wav>`, suppressed repeated frames and submitted one WAV while the object was still active. The harness publishes successive recorded pairs every 750 ms during the incident, allowing for host synthesis latency. The receipt includes the pair used at submission. Whisper Small decoded the exact WAV by SHA-256 and the receipt preserves the raw wording and exact-match flag. This test exercises simulated evidence through the normal Fleet interface, Linux file generation, the ALSA null plugin and SSH forwarding.

The browser first displayed the incident at stream sequence 62 and reconnected at 64. The ALSA submission used the still-active pair at sequence 68, with an estimated evidence age of 170.4 ms. The first clear frame was 83. The host spent 4.76 seconds rendering the English clip. Whisper decoded the observation and help request with an added “so,” which fails the exact text check.

Run `python -B -m unittest discover -s tests -p test_live_obstruction_voice.py -v` from the console to repeat the deterministic freshness controls. The mock render and subscriber coordinate so that each test proves the ordering. The checks cover a valid submission after reconnect, a clear during rendering, and frozen source stamps. The two suppression cases archive their WAVs and never call the device launcher. [Regression receipts](evidence/jetson-fleet-freshness-controls.json)

### Repeat

Use a new output directory and keep the original `work/live-obstruction/trial-1/capture/replay.json` and `fleet-receipt.json` together. The replay and original receipt SHA-256 values are in the new receipt. Copies of the model archive and recordings stay local.

Build from `perception-console/` with `npm ci` and `npm run build`. The verification used Node 26.9.0 on WSL and Windows, installed Edge and the local Playwright package. In a Python 3.12 Linux environment install `sherpa-onnx==1.13.8`, `numpy==1.26.4` and `asyncssh==2.24.2`. Install `aplay` (ALSA utils 1.2.9 for the verified run). Extract the [Kitten Nano package](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kitten-nano-en-v0_1-fp16.tar.bz2) on the Linux filesystem. The archive SHA-256 is `f35dac93754fe2ac97c66e1f468311d0d2130f7f0f5a89bfa1197e09a0cbdec5`, and its `model.fp16.onnx` SHA-256 is `6b42d25df767db408d95738b464f02168a9cfb76367c1b2b9e90095485981407`. The model card lists Apache 2.0. [Kitten Nano v0.1 model card](https://huggingface.co/KittenML/kitten-tts-nano-0.1)

Run this in WSL with that environment on PATH. The harness owns its loopback listeners and starts both subscribers before replaying the first event. Use the built Linux Node on PATH or supply it via `--node`.

```bash
base='/mnt/c/Users/deepk/OneDrive/Documents/ChatGPT/amr/work'
console="$base/jetson-fleet-prep/source/perception-console"
model='/path/on/linux/kitten-nano-en-v0_1-fp16'
python3 -B "$console/benchmarks/check_jetson_fleet.py" \
  "$base/live-obstruction/trial-1" "$base/jetson-fleet-prep/repeat" \
  --kitten-model "$model" --bridge-port 4296 \
  --playwright /mnt/c/Users/deepk/.codex/tools/playwright-mcp/node_modules/playwright \
  --browser-node '/mnt/e/Program Files/NodeJs/node.exe'
```

From Windows PowerShell, run the exact-file transcription with the existing CPU Whisper and FFmpeg environment. Its output `jetson-fleet-verified.json` combines the browser, Linux audio and transcript evidence. Each run has its own WAV digest.

```powershell
$amr = 'C:/Users/deepk/OneDrive/Documents/ChatGPT/amr'
$console = "$amr/work/jetson-fleet-prep/source/perception-console"
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
& $py -B "$console/benchmarks/transcribe_obstruction_wav.py" `
  "$amr/work/jetson-fleet-prep/repeat" --checkpoint "$amr/work/offline-speech-replay/small.pt" --ffmpeg $ffmpeg
```

## Stationary Jetson Orin NX 16 GB acceptance

1. Record the installed JetPack/Python, power and cooling profile, the four camera model/topic/intrinsics/frame tuples, the LiDAR topic/frame and TF. Verify all four cameras and LiDAR advance throughout the same trial. Record fitted rates, age, drops and the RGB–LiDAR acquisition stamps. The existing `ros/stream_ros.py` takes one configured image topic and its CameraInfo and has no real obstruction publisher. Integration must connect a calibrated real obstruction producer. The bridge requires the current image and cloud to have the same acquisition time in milliseconds, to pass freshness checks and to agree with the observation. Keep raw stamps and capture the paired camera separately even when all four cameras are running.
2. Build the console for the host and install the pinned ARM64 speech runtime and local model. PyPI lists Linux ARM64 wheels for CPython 3.10 and 3.12. Use the installed Python's ABI and the verified wheelhouse with `python -m pip install --no-index --find-links "$wheelhouse" sherpa-onnx==1.13.8 sherpa-onnx-core==1.13.8 numpy==1.26.4`. Confirm `import sherpa_onnx`, `aplay -L` and the fitted speaker route. First check the archived file with ALSA `null`. Then use the same runner and an explicit real ALSA device for the stationary listener test. It accepts `ROS_MONITOR` / `LIVE` / `ROS_SYSTEM` with matching incident provenance in robot mode. The acceptance runner observes one newly raised incident and its eventual clearing inside the specified window. [Runtime wheel listings](https://pypi.org/project/sherpa-onnx/1.13.8/#files) [Runtime core wheel listings](https://pypi.org/project/sherpa-onnx-core/1.13.8/#files)

The CPython 3.10 ARM64 wheels are available locally in `work/jetson-fleet-prep/tools/jetson-cp310-wheels`. Use `sha256sum -c SHA256SUMS.txt` from the wheel directory after copying it to the board.

```bash
# From the built perception-console/ on the Jetson.
export RBW_PORT=4296 RBW_ROS_WORLD_FILE="$robot_world_snapshot"
node server/index.mjs
```

```bash
python3 -B benchmarks/play_live_obstruction.py "$new_trial_dir/voice" \
  --source robot --port 4296 --seconds 120 --kitten-model "$kitten_model" --alsa-device "$speaker_pcm"
```

3. Use the approved operator network and an operator account restricted to opening this local port. Provision the expected Jetson host public key in the operator's known-hosts file ahead of time. Run this on the actual operator workstation and open `http://127.0.0.1:4297/?source=ros-world`. The test-only AsyncSSH server belongs to the replay harness. The field path uses the deployed SSH service. [OpenSSH forwarding and host configuration](https://man.openbsd.org/ssh.1) [OpenSSH forwarding restrictions](https://man.openbsd.org/sshd.8)

```bash
ssh -NT -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:4297:127.0.0.1:4296 "$approved_operator_account@$jetson_host"
```

4. With both consumers subscribed and the robot stationary, observe one unfamiliar object. Record the accepted time, first sensor pair, incident ID and text, range, what the nearby listener heard, and the remote operator's actual receipt. Reconnect Fleet while the incident is active and verify one card with the same identity. Check that stale/removed evidence clears the card, that repeated frames produce one announcement, and that neither path issues a motion request. Record time to audible playback and board load with the four camera pipelines and LiDAR running. The host null-route timings in the bench receipt measure synthesis and command completion. The physical speaker, Orin workload and authorized remote operator connection are pending field checks.
