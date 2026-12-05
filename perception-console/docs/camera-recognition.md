# Recorded camera recognition

Open **Cameras → Recognition test** and select **Start session**. Test organizers can choose a sequence in **Session settings**. Play the four clips and mark a hazard when it enters or blocks the route in view, then identify it. Let a clear clip finish. Once a hazard is marked the picture disappears so the answer cannot use further viewing.

## What the comparison measures

Both variants play at 640 × 360 and 15 displayed frames per second in the same player. The full encode targets 260 kb/s. The auxiliary encode targets 60 kb/s after sampling at 320 × 180 and 7.5 fps, then restores the output raster and cadence. The pilot used 197.1–227.7 kb/s for full video and 45.0–48.2 kb/s for auxiliary video. Preloading the encoded file keeps download and camera-link variation out of the recognition timing. See the [encoding experiment](camera-recorded-preview.md) for the frame alignment and codec settings.

| Clip | Source | Scoring cue |
| --- | --- | --- |
| Reverse dock | Rear view of the rendered dock approach | The barrier is present from display frame 0. |
| Doorway crossing | Front camera from the Gazebo doorway recording, 5 source frames/s | The person reaches the lane from the left at display frame 24. |
| Forecourt crossing | JAAD 0004, front road-vehicle viewpoint | A person walks out from beside the white car at display frame 28. |
| Clear view | Front view of the rendered dock approach | The center route stays clear. |

The clip cues were reviewed in the normalized reference, with zero-based frame numbers at 15 fps. The browser times each response from the expected display of the first presented frame at or after the cue. A mark before that point is recorded as early. A clip ending without a mark scores as missed if it has a hazard, or clear if it does not. A mark in a clear clip scores as a false alarm. Time summaries use correct identifications. A hidden tab, a playback interruption or a large presentation gap requires replaying the clip. [Video frame presentation callbacks](https://wicg.github.io/video-rvfc/) · [Doorway camera provenance](doorway-replay.md) · [JAAD dataset](https://data.nvision2.eecs.yorku.ca/JAAD_dataset/)

## Run a pilot

Assign sequences 1–8 before starting. Each sequence shows each clip once, two at each quality, and leaves the quality labels out of the playback screen. Sequences 1–4 rotate the order. Sequences 5–8 use the same orders with the quality assignments reversed. Across all eight, each clip occupies each position once at each quality.

Keep display size and viewing conditions consistent. Download one CSV per session before starting a new session or leaving the page. The export includes the recording-pack digest, sequence, clip source and view, quality, expected and selected answers, outcome, reaction time, player width in CSS pixels, and retries. Review retried exposures separately because the operator may have seen part of the clip. Compare outcomes for the same clip across sequences before aggregating. A four-clip pilot can verify the protocol and reveal failure cases. Deployment needs more clips and operator sessions, then measurements with live cameras and the intended network.

After completing all four clips, use **Review clips** to see the expected and selected answers with the same video encode used in the session. **Go to scoring cue** pauses on the authored hazard onset. The doorway clip also links to the synchronized replay when exploring that recording in the console. Have participants finish their scored exposures before reviewing answers or rewatching clips.

## Prepare local media

Use the two existing local inputs referenced above, Playwright with Edge or Chromium, and FFmpeg with libx264. The pack builder checks that the two recorded inputs match the reviewed files. It renders encodes via the existing recorded preview benchmark and checks that the frame counts agree. Keep the media and participant exports local.

```sh
node benchmarks/render-recognition-dock.mjs /path/to/dock-frames
node benchmarks/prepare-camera-recognition.mjs /path/to/dock-frames /path/to/replay.json /path/to/jaad-0004.mp4 /path/to/output
npm run build
node benchmarks/check-camera-recognition.mjs /path/to/output/pack
RBW_CAMERA_RECOGNITION_DIR=/path/to/output/pack npm start
```

The browser check completes two complementary sequences at desktop and phone widths with scripted answers. It checks timing and CSV fields, an early mark, a wrong answer, a miss, a clear clip, a retry, and post-session playback and cue seeking on each assigned encode. These checks exercise the tool. Recognition outcomes require participant sessions.

A replacement pack uses a `pack.json` with `version: 1` and four clips. Each clip has a unique slug `id`, a `view` of `front` or `rear`, a `source` of `fixture`, `gazebo`, or `dataset`, a source `reference`, a `frames` count, an `answer` of `person`, `vehicle`, `barrier`, or `null`, and a zero-based `onsetFrame` or `null` for clear clips. The two files for each clip are `<id>-full-260.mp4` and `<id>-preview-60.mp4`. Use matching 640 × 360 H.264 timelines at 15 fps. Recheck the cues on the common reference whenever source footage changes.
