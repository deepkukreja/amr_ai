# Recorded camera preview at 60 kb/s

This comparison checks how much scene detail survives the fixed-format auxiliary preview. The [shared-link benchmark](camera-preview-priority.md) established session continuity with generated video. This experiment measures what recorded people and objects look like after encoding and decoding. It uses the same raster, nominal cadence and x264 constraints as the live bench, with equivalent sampling implemented offline in FFmpeg. There is no network shaper in this run.

## Recordings and timing

- **Indoor** uses source RGB frames 30–149 and 178–297 of THUD++ Store Capture 2. The frame files have archive indices. The benchmark assigns them a 15 fps playback clock. [THUD++ dataset paper](https://arxiv.org/abs/2412.08096)
- **Outdoor** uses `video_0001.mp4` and `video_0004.mp4` from the JAAD archive, with a moving vehicle camera in parking areas under different lighting. The benchmark uses the supplied video presentation timestamps. The viewpoint is higher than a typical mobile robot camera. [JAAD dataset and license](https://data.nvision2.eecs.yorku.ca/JAAD_dataset/)

The normalized reference fits the original image into 640 × 360 without stretching and resamples the source timeline to 15 fps. Every encoded profile decodes at that same size and cadence. The spatial-only profile shrinks to 320 × 180 and scales back before encoding. The smaller, slower profile also holds each even-indexed source sample for two display slots. The runner records and checks the input frame index, source time and display time. These clocks describe the recordings and encodes. Camera acquisition-to-display latency requires a synchronized capture clock and transport measurement.

The comparison scores every display slot with SSIM against its time-matched reference. It also reports even slots alone to show the image match on fresh updates. SSIM measures image similarity across the frame. Visual review of people and obstacles is a separate check because small hazards may cover little of the image.

## Results

The four excerpts contributed 630 display slots per profile. The table gives mean SSIM across every display slot in each clip. Rates are video payload averages across the individual clips.

| Source profile and target | Actual video rate | Indoor aisle | Indoor turn | Outdoor 0001 | Outdoor 0004 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 640 × 360 at 15 fps, 260 kb/s | 210.1–238.5 kb/s | 0.680 | 0.695 | 0.964 | 0.909 |
| 640 × 360 at 15 fps, 150 kb/s | 121.4–136.2 kb/s | 0.576 | 0.599 | 0.945 | 0.879 |
| 640 × 360 at 15 fps, 60 kb/s | 45.0–49.4 kb/s | 0.462 | 0.501 | 0.896 | 0.780 |
| 320 × 180 at 15 fps, 60 kb/s | 43.9–50.4 kb/s | 0.462 | 0.501 | 0.894 | 0.781 |
| 320 × 180 at 7.5 fps, 60 kb/s | 41.0–49.0 kb/s | 0.436 | 0.487 | 0.891 | 0.781 |

The half-cadence path used exactly one source sample per two display slots. It scored lower across all slots in three clips. In the outdoor 0004 clip, its even-slot mean rose to 0.789 while its fifth-percentile all-slot score fell from 0.762 to 0.744. Reducing spatial detail alone barely changed mean SSIM at this bitrate.

In spot checks at 1.40 s in the indoor aisle and 3.00 s in outdoor 0004, strong compression obscured the outlines of people visible in the source. The 150 kb/s encode preserved more of the outlines and scene detail, with visible artifacts indoors. Use 60 kb/s as a bench-only candidate for an auxiliary overview. Keep the active operator view at full cadence and use 150 kb/s as the next candidate to test under a shared link. The acceptance check is correct recognition of a person or obstacle under motion and link loss. Four recorded clips and visual spot checks do not establish an operating threshold or an operator recognition rate.

The [recorded shared-link test](camera-recorded-link.md) replays these files through the actual WebRTC panel and verifies cadence, held source samples and recovery under bandwidth drops.

## Reproduce

Use Node and FFmpeg with `libx264`, FFV1 and `-stats_enc_pre` support. The local run used FFmpeg 8.1.2. For the indoor inputs, extract the numbered `RGB/frame-*.color.png` files under `RGB-D/Real_Scenes/store/dynamic/Capture_2/` and encode each group into a lossless 15 fps file. Substitute `178` for `30` to prepare the turn. [FFmpeg encoding statistics options](https://ffmpeg.org/ffmpeg.html#vstats-file-format)

```sh
ffmpeg -framerate 15 -start_number 30 -i 'frame-%06d.color.png' -frames:v 120 -c:v ffv1 thud-aisle.mkv
node benchmarks/camera-recorded-preview.mjs thud-aisle.mkv /path/to/local/aisle-results
node benchmarks/camera-recorded-preview.mjs video_0004.mp4 /path/to/local/outdoor-results
```

Use a separate output directory per clip. Each run writes the aligned lossless reference, five H.264 variants, timing maps, and `report.json` with actual encoded video rates and per-profile scores. Source recordings and derived media stay local. The JAAD source SHA-256 values are `4f0318731e2e46213fcb384794ebacbe87f84a688324821f3d3bc84d5c3da6e6` for `video_0001.mp4` and `cd0a93a1fc015fde80ceef014633f7b0a0c43ac4d842f5de28aca209e778ea30` for `video_0004.mp4`.
