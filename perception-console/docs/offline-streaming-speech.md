# Offline streaming speech prototype

The Windows physical run pinned to `be50604` recorded one exact “Where are you going?” and a Storage reply from the nominal warehouse run. Detection required 480 ms of trailing quiet. The interval from the detected endpoint to the Windows playback call was 5,547 ms. Whisper reported 3,297 ms of decoding. The remaining 2,250 ms combines capture closure, conversion, reply selection, synthesis, output preparation and other host work. The receipt has insufficient instrumentation to attribute that remainder to individual stages.

The file-only prototype compares the existing Whisper Small runner with the English INT8 [streaming Zipformer 20M](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17). It runs both through the same hands-free conversation and pinned warehouse resolver on Windows CPU. The prototype does not replace the physical bench or its native playback route. Both models see the same saved PCM at real-time 20 ms pacing. The harness measures the last frame whose RMS meets the bench's threshold of 100, the recognizer's endpoint, transcript availability, the reply selected by the shared resolver and cached PCM availability. The endpoint clock and host timings are separate from the injected conversation clock. Silence and known speaker playback are filtered before either recognizer. The bystander phrase is played into the simulated mic path. The fragment is the tail of the original question beginning at 620 ms. There is no real room echo, microphone, speaker playback or target-board workload in this run.

Whisper uses the bench capture settings with 100 ms greeting and 400 ms follow-up pre-roll and a 480 ms quiet endpoint. Zipformer streams the same input via its native endpoint detector, with 480 ms trailing silence after recognized speech, a 1.2 s no-speech timeout and an 8 s utterance limit. The harness records any finalization at file end and whether an endpoint cut off before the last threshold-crossing input frame. It uses greedy search and no hotwords. The default model profile follows the publisher's example with an INT8 encoder and joiner and an FP32 decoder. `--all-int8` repeats the initial test using the archive's optional INT8 decoder. This is a comparison on existing synthetic engineering fixtures, without model or endpoint tuning on a held-out speech set. Hindi and Hinglish acceptance needs a separate evaluation with actual speech. [Zipformer model and reference command](https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html#csukuangfj-sherpa-onnx-streaming-zipformer-en-20m-2023-02-17-english)

The preview model is [Kitten Nano 0.1](https://huggingface.co/KittenML/kitten-tts-nano-0.1), using synthetic `expr-voice-2-f` (1) and `expr-voice-4-m` (4) at a speaking rate of 0.92. Both voices render the same Storage reply and assistance announcement. Voice 1 also renders the acknowledgement, stale answer, guidance and repeat prompt. The harness generates and resamples the cache to 48 kHz mono PCM16 before the turn. Cached readiness does not include Windows stream startup or acoustic playback. Kitten and the Zipformer export are Apache-2.0. Voice samples and checkpoints stay local. [Voice IDs and example](https://k2-fsa.github.io/sherpa/onnx/tts/all/English/kitten-nano-en-v0_1.html)

## Windows CPU observations

Three isolated rerenders of the same Windows Zira reply reproduced the exact PCM from the physical receipt. The SAPI synthesis calls took 2.10–2.70 s. Resampling took 76–242 ms. These separate runs used no playback. They establish the cost of rendering the shipped reply on demand, while the earlier single physical receipt lacks component timing.

In the first comparison with the all-INT8 package on a Ryzen 7 7840HS, Whisper matched 13 of 13 expected case outcomes. Zipformer matched 5 of 13, all silent controls. It returned blank for “Hello” and “UING” for the destination, and did not open a follow-up or produce a grounded answer. The destination transcript arrived about 917 ms after the last above-threshold frame. That is a failed recognition latency. A full-input diagnostic without an early endpoint returned the same blank and “UING” and partly recognized the archive's bundled `0.wav` speech sample. The early cutoff on the synthetic bystander phrase remains visible in the receipt.

The publisher's INT8 configuration with the FP32 decoder also matched 5 of 13 outcomes. Its native endpoint finalized the active destination attempt about 41 ms **before** the last above-threshold frame with a blank transcript. Both Zipformer profiles failed every active dialogue case on this fixture set. The publisher's files used for inference total 45.20 MB, versus 483.62 MB for Whisper Small. Observed initialization took 1.73 s for Zipformer and 8.70 s for Whisper, including the checkpoint hash check on the Whisper path.

| Case | Whisper Small | Zipformer with FP32 decoder | Zipformer with INT8 decoder |
| --- | --- | --- | --- |
| Hello | “Hello.” → acknowledgement | Empty → no acknowledgement | Empty → no acknowledgement |
| Destination, fresh | “Where are you going?” → “I'm headed to Storage.” | Empty → silent | “UING” → silent |
| Destination, stale | “Where are you going?” → “My destination is unknown.” | Empty → silent | “UING” → silent |
| Fragment | “Going” → guidance | Empty → silent | Empty → silent |
| Movement | “Go to storage” → guidance | “'S TO ORIGIN” → silent | “'S TO ORIGIN” → silent |
| Bystander | “I said hello to me yesterday.” → silent | Empty → silent, early endpoint | Empty → silent, early endpoint |

In the publisher-profile run Whisper took 481 ms from the final above-threshold frame to endpoint, 3,831 ms from endpoint to transcript and 0.58 ms in the state resolver for the fresh destination. From the final above-threshold frame to a resolved reply and cached PCM took 4.312 s. The stale answer's PCM was ready in 4.204 s. The acknowledgement PCM was ready in 4.082 s. The lookup itself was under 0.01 ms. Both engines issued one cached assistance announcement and one matching local operator event per benchmark run, and repeated or historical delivery stayed silent. They issued zero motion requests. Zipformer had no final destination intent or audio readiness time to score.

Device-free Whisper transcription of voice 4 matched the Storage reply. Its alert preserved the clauses and rendered LiDAR as a spelled-sounding ending in the transcript. Voice 1 acquired extra words in both loopback transcriptions. These are synthetic previews. A listener still needs to judge intelligibility and tone. In the first run, the voice 1 and voice 4 destination files lasted 2.55 and 2.00 s, and the help lines lasted 11.20 and 8.93 s respectively. The generated file hashes varied on repeat. Use each run's receipt to verify its own files.

## Repeat on the Windows bench

Use the same Python 3.11 Whisper environment as the physical bench. Download and extract these two official archives inside the local prototype folder. Keep the checkpoint, extracted weights, synthetic audio and run receipts outside the source tree.

| Archive | SHA-256 |
| --- | --- |
| [Zipformer 20M](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17.tar.bz2) | `9c559283e8498d3fe95913c79ca1cb454bb26281ac2b102b41306c7d752765d9` |
| [Kitten Nano](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kitten-nano-en-v0_1-fp16.tar.bz2) | `f35dac93754fe2ac97c66e1f468311d0d2130f7f0f5a89bfa1197e09a0cbdec5` |

From `perception-console/` run the following. Only dependency preparation uses the network.

```powershell
$amr = 'C:/Users/deepk/OneDrive/Documents/ChatGPT/amr'
$local = "$amr/work/hands-free-audio-diagnosis/streaming-prototype"
$py = "$env:LOCALAPPDATA/Programs/Python/Python311/python.exe"
$evidence = "$amr/outputs/milestone_integration/publish/docs/evidence/indoor_milestone"
$ffmpeg = (Get-ChildItem "$env:LOCALAPPDATA/Microsoft/WinGet/Packages" -Filter ffmpeg.exe -Recurse | Select-Object -First 1).FullName
uv --cache-dir "$local/uv-cache" pip install --python $py --target "$local/deps" 'sherpa-onnx==1.13.8'
$env:PYTHONPATH = "$local/deps"
$env:OMP_NUM_THREADS = '4'
$env:MKL_NUM_THREADS = '4'
$output = "$local/repeat-$(Get-Date -Format yyyyMMdd-HHmmss)"
& $py -B benchmarks/compare_streaming_speech.py "$evidence/quiet-nominal/integration.json" "$evidence/quiet-timing-baseline/integration.json" "$amr/work/offline-speech-replay/small.pt" "$local/sherpa-onnx-streaming-zipformer-en-20M-2023-02-17" "$local/kitten-nano-en-v0_1-fp16" "$amr/work/hands-free-bench/fixtures" $output --ffmpeg $ffmpeg
```

`streaming-receipt.json` records exact transcripts, matched dispositions and text, voice file hashes, model and fixture hashes, source provenance and host timings. Each engine gets one assistance trial with no speech input. The harness checks that historical delivery and repetition stay silent and that the one alert matches the operator event.
