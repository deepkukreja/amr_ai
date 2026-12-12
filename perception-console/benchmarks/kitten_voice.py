"""Local Kitten Nano synthesis shared by the prerecorded and streaming speech benches."""


def load_kitten(model, threads):
    import sherpa_onnx

    config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        kitten=sherpa_onnx.OfflineTtsKittenModelConfig(
            model=str(model / "model.fp16.onnx"), voices=str(model / "voices.bin"),
            tokens=str(model / "tokens.txt"), data_dir=str(model / "espeak-ng-data"),
        ), num_threads=threads, provider="cpu",
    ))
    if not config.validate():
        raise ValueError("Invalid Kitten Nano voice package")
    return sherpa_onnx.OfflineTts(config)


def render_kitten(tts, text, voice_id, speed=0.92):
    import numpy as np

    audio = tts.generate(text=text, sid=voice_id, speed=speed)
    samples = np.asarray(audio.samples, dtype=np.float32)
    if samples.size == 0 or not np.isfinite(samples).all() or audio.sample_rate <= 0:
        raise RuntimeError("Kitten returned invalid audio")
    pcm = (np.clip(samples, -1, 32767 / 32768) * 32768).astype("<i2").tobytes()
    return pcm, audio.sample_rate
