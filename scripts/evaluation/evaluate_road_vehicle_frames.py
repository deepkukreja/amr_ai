"""Evaluate a reviewed Indian-road car and truck cohort with the Vision Lab model."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from scripts.evaluation.evaluate_road_reserve import frame_ids
from scripts.evaluation.score_indian_road_reserve import score_reserve
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles, validate_model_names


CLASSES = ("car", "truck")
MINIMUM_HEIGHT = .06


def read_review(directory):
    sources = {name: (directory / name).read_bytes() for name in ("manifest.json", "reviews.json")}
    inputs = {name: hashlib.sha256(raw).hexdigest() for name, raw in sources.items()}
    manifest = json.loads(sources["manifest.json"])
    reviews = json.loads(sources["reviews.json"])
    if set(frame_ids(manifest).values()) != reviews.keys():
        raise ValueError("Vehicle reviews must cover the whole manifest")
    for frame in manifest["frames"]:
        image = (directory / frame["image"]).resolve()
        if not image.is_relative_to(directory) or hashlib.sha256(image.read_bytes()).hexdigest() != frame["image_sha256"]:
            raise ValueError(f"Vehicle source changed: {image.name}")
    empty_predictions = {key: [] for key in reviews}
    score_reserve(manifest, reviews, empty_predictions, set(CLASSES), classes=CLASSES)
    for review in reviews.values():
        if any(box["box"][3] - box["box"][1] + 1e-9 < MINIMUM_HEIGHT for box in review["boxes"]):
            raise ValueError("Vehicle annotation is below the review protocol's height floor")
    return manifest, reviews, inputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    parser.add_argument("--imgsz", type=int, default=960, help="Detector input size, a multiple of 32")
    args = parser.parse_args()
    if args.imgsz <= 0 or args.imgsz % 32:
        parser.error("--imgsz must be a positive multiple of 32")
    directory = args.dataset.resolve()
    if args.output.exists():
        raise FileExistsError(args.output)
    manifest, reviews, inputs = read_review(directory)
    profile = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(profile)

    os.environ.pop("ULTRALYTICS_API_KEY", None)
    os.environ.update(YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", WANDB_MODE="disabled")
    import torch
    import ultralytics
    from ultralytics import YOLO
    from ultralytics.utils import SETTINGS

    dict.update(SETTINGS, {key: False for key in ("hub", "sync", "wandb", "mlflow", "comet", "clearml", "neptune")
                          if key in SETTINGS})
    dict.update(SETTINGS, {"api_key": ""})
    torch.set_num_threads(2)
    model = YOLO(str(profile.checkpoint))
    validate_model_names(profile, model.names)
    ids = [key for key, label in profile.names.items() if label in CLASSES]
    settings = {"imgsz": args.imgsz, "conf": .25, "iou": .7, "nms": True,
                "max_det": 300, "augment": False, "batch": 1}
    predictions = {}
    for frame in manifest["frames"]:
        key = frame["image_sha256"]
        if not reviews[key]["coverage"]:
            predictions[key] = []
            continue
        result = model.predict(str(directory / frame["image"]), classes=ids, device=args.device,
                               verbose=False, **settings)[0]
        boxes = result.boxes.cpu()
        predictions[key] = [
            {"label": model.names[int(cid)], "box": box, "confidence": conf}
            for cid, box, conf in zip(boxes.cls.tolist(), boxes.xyxyn.tolist(), boxes.conf.tolist(), strict=True)
        ]
    scores = score_reserve(manifest, reviews, predictions, set(CLASSES),
                           classes=CLASSES, minimum_prediction_height=MINIMUM_HEIGHT)
    report = {"scope": manifest["task"], "inputs_sha256": inputs, "checkpoint_sha256": profile.fingerprint,
              "settings": settings, "minimum_unmatched_box_height_fraction": MINIMUM_HEIGHT,
              "device": torch.cuda.get_device_name(0) if args.device == "0" else "CPU",
              "torch": str(torch.__version__), "ultralytics": ultralytics.__version__, **scores}
    args.output.mkdir(parents=True)
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    (args.output / "predictions.json").write_text(json.dumps(predictions, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
