"""Compare local camera models on the same offline obstacle stills."""

import argparse
import hashlib
import json
import math
import os
import platform
import resource
import statistics
import sys
from pathlib import Path
from time import perf_counter

LABELS = ("vendor_cart", "construction_materials", "pallet", "person", "unknown")
LABEL_PROMPT = (
    "Identify the main visible object in this image. "
    "Reply with exactly one of these labels: vendor_cart, construction_materials, pallet, person, unknown. "
    "Choose unknown if the image is unclear or none of the labels applies."
)
CAPTION_PROMPT = (
    "Describe the main visible object for a robot operator in one short sentence. "
    "Say 'Unsure' if unclear. Only describe what is visible."
)
IMAGE_EDGE = 640
DETECTOR_CONFIDENCE = 0.25


def parse_label(response):
    label = response.strip().casefold()
    return label if label in LABELS else None


def load_cases(manifest, images_dir):
    from PIL import Image, ImageOps

    cases = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Provide at least one case and use each case ID once")
    for case in cases:
        if case["expected"] not in LABELS:
            raise ValueError(f"Invalid expected label for {case['id']}")
        image_path = images_dir / case["image"]
        with image_path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != case["sha256"]:
            raise ValueError(f"Unexpected image contents for {case['id']}")
        with Image.open(image_path) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((IMAGE_EDGE, IMAGE_EDGE), Image.Resampling.LANCZOS)
        yield case, image


def load_vlm(model_path, caption_prompt=CAPTION_PROMPT):
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor

    processor = AutoProcessor.from_pretrained(model_path, local_files_only=True)
    model = AutoModelForImageTextToText.from_pretrained(
        model_path, local_files_only=True, dtype=torch.float32
    ).eval()
    prompts = {
        name: processor.apply_chat_template(
            [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt}]}],
            add_generation_prompt=True,
            tokenize=False,
        )
        for name, prompt in (("label", LABEL_PROMPT), ("caption", caption_prompt))
    }

    @torch.inference_mode()
    def infer(image, mode):
        inputs = processor(
            text=prompts[mode],
            images=[image],
            images_kwargs={"do_image_splitting": False},
            return_tensors="pt",
        )
        generation = model.generate(
            **inputs, max_new_tokens=12 if mode == "label" else 24, do_sample=False
        )
        output = generation[:, inputs.input_ids.shape[1]:]
        raw = processor.batch_decode(output, skip_special_tokens=True)[0].strip()
        if mode == "label":
            return {"raw": raw, "label": parse_label(raw)}
        return {"raw": raw}

    return infer


def load_detector(weights):
    from ultralytics import YOLO

    model = YOLO(str(weights))

    def infer(image, _mode):
        result = model.predict(
            source=image, device="cpu", imgsz=IMAGE_EDGE, conf=DETECTOR_CONFIDENCE, verbose=False
        )[0]
        detections = [
            {"class": result.names[int(class_id)], "confidence": round(confidence, 4)}
            for class_id, confidence in zip(result.boxes.cls.tolist(), result.boxes.conf.tolist())
        ]
        return {"detections": detections}

    return infer


def timed(infer, image, mode):
    start = perf_counter()
    output = infer(image, mode)
    return {"ms": round(1000 * (perf_counter() - start), 1), **output}


def latency(results, mode):
    times = sorted(result[mode]["ms"] for result in results)
    return {
        "p50_ms": round(statistics.median(times), 1),
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
    }


def cpu_name():
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.partition(":")[2].strip()
    return platform.machine()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=["vlm", "detector"])
    parser.add_argument("--model", type=Path, required=True, help="Local snapshot directory or .pt weights")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    options = parser.parse_args()
    if options.threads < 1:
        parser.error("--threads must be positive")
    weights = options.model / "model.safetensors" if options.engine == "vlm" else options.model
    if not weights.is_file():
        parser.error(f"Model file missing: {weights}")

    os.environ.update({
        "CUDA_VISIBLE_DEVICES": "",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "TOKENIZERS_PARALLELISM": "false",
        "YOLO_OFFLINE": "true",
    })
    import torch
    from PIL import Image

    torch.set_num_threads(options.threads)
    torch.set_num_interop_threads(1)
    load = load_vlm if options.engine == "vlm" else load_detector
    modes = ("label", "caption") if options.engine == "vlm" else ("detect",)
    with weights.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    start = perf_counter()
    infer = load(options.model.resolve())
    load_ms = round(1000 * (perf_counter() - start), 1)
    warmup = {mode: timed(infer, Image.new("RGB", (640, 480)), mode)["ms"] for mode in modes}
    print(f"Warm-up complete: {warmup}", file=sys.stderr, flush=True)
    results = []
    for case, image in load_cases(options.manifest, options.images):
        evidence = {mode: timed(infer, image, mode) for mode in modes}
        results.append({"id": case["id"], "expected": case["expected"], **evidence})
        print(f"{case['id']} " + json.dumps(evidence), file=sys.stderr, flush=True)
    report = {
        "engine": options.engine,
        "weights": {"name": weights.name, "bytes": weights.stat().st_size, "sha256": digest},
        "cpu": cpu_name(),
        "os": platform.release(),
        "threads": options.threads,
        "torch": torch.__version__,
        "model_api": sys.modules["transformers" if options.engine == "vlm" else "ultralytics"].__version__,
        "load_ms": load_ms,
        "warmup_ms": warmup,
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "latency": {mode: latency(results, mode) for mode in modes},
        "results": results,
    }
    options.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
