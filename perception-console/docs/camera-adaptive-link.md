# Camera quality changes on a variable link

The camera bench uses separate browser sessions for the front and rear feeds. This test compares two fixed full-rate encoders with a policy that changes only the secondary encoder. It uses the existing [standalone encoders, gateway and UDP relay](camera-shared-link.md). The operator chooses one focused feed per run. Each camera is focused in a separate adaptive run.

## What the bench reviews

| Boundary | Evidence and follow-up |
| --- | --- |
| Camera to encoder | Generated feeds exercise two independent encoders. The physical driver, mount, camera timestamps and layout coverage need the first camera bench. |
| Media link | Both browser sessions select the measured shared relay. The test caps video alone and deducts a 120 kb/s allowance from the supplied total. Mixed video and actual telemetry traffic need a separate test. |
| Video presentation | The panel declares reception when frames reach the compositor and clears a stalled feed. Presentation gaps can be measured without synchronized device clocks. Measuring the age of the captured scene requires acquisition timestamps or a visible timing target. |
| Changing encoder quality | The runner replaces the auxiliary FFmpeg publisher and checks the first new frame at the requested resolution. That restart can interrupt coverage in the secondary view. The bench measures the cost before selecting an encoder that can change quality in place. |
| Motion and access | The prototype runs on loopback. The browser keeps its read-only camera and replay functions. Field access and motion authority belong to the existing authenticated operator and local supervisor design. |

## Policy and test

The full encoder uses 640 × 360 at 15 fps and 260 kb/s. The reduced encoder uses 320 × 180 at 7 fps and 60 kb/s. The test subtracts the 120 kb/s allowance before allocating video. It provides the controller with a new estimate about every 250 ms.

The secondary starts reduced and steps down when available video bandwidth falls below 600 kb/s, the estimate is missing, or budget updates arrive more than 750 ms apart. It restores full quality after the video budget stays at or above 650 kb/s for three seconds. The gap between the thresholds avoids repeated switches around one value. The focused encoder stays at full quality throughout this experiment. A link below the combined demand of that encoder and the reduced feed would need a further quality step or a pause of the auxiliary video.

After both feeds connect, the test applies 700 kb/s, drops to 420 kb/s, briefly returns to 700 kb/s, drops again, and finally restores 700 kb/s. The short recovery lasts 1.75 seconds. Each direction has 65 ms of added propagation delay. A scripted bandwidth value drives both the test relay and the controller. A field system will need an independent usable-bandwidth estimate. The test preserves the order of packets already reserved when the rate changes, counts those bytes at the boundary, and includes reconnect time in the observed camera gaps.

## Results and decision

Two complete passes on Windows used FFmpeg 8.1.2, MediaMTX 1.21.3 and Edge 158. Each pass tested two fixed full-rate feeds, adaptive front focus and adaptive rear focus. Both cameras traversed the same UDP relay.

| Focused view | Fixed full-rate pair | Adaptive auxiliary, either direction |
| --- | ---: | ---: |
| Presented fps during the first 420 kb/s drop | 4.0–4.3 | 13.7–14.1 |
| Presented fps during the second 420 kb/s drop | 1.3–3.1 | 11.5–15.5 |
| Longest focused gap within a measured phase | 3.50–3.86 s | 267–300 ms |
| Distinct focused streams per run | 2–3 | 1 |

The secondary stayed reduced through each brief recovery. Upshifts started about 3.1 seconds into sustained headroom. The focused view showed zero interruption alerts across the four adaptive runs. The auxiliary publisher changed twelve times. The first frame at the requested new resolution arrived 2.724–2.826 seconds after each restart was requested. The secondary showed an interruption on each encoder change.

Keep the policy at the bench stage. The data supports protecting the focused feed and waiting for sustained headroom before increasing the auxiliary rate. An operator-ready version needs an encoder that can change quality while streaming, a usable-bandwidth estimate independent of the fixture, and mixed-traffic tests with telemetry. Use a timing target or calibrated acquisition timestamps to qualify end-to-end latency before any remote-assistance trial.

The [in-place bitrate experiment](camera-inplace-bitrate.md) tests the same policy with a mutable H.264 encoder and continuous publisher and receiver sessions.

Run `node benchmarks/camera-shared-link.mjs --adaptive` from `perception-console` with the [shared link test prerequisites](camera-shared-link.md#reproduce). The runner prints frame cadence, longest presentation gaps, interruptions, distinct presented focused-stream IDs and verified auxiliary resolution changes. It runs on isolated loopback ports and quits after measurement.
