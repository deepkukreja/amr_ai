"""Run the first fixed checkpoint comparison on the reviewed Indian-road reserve."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from scripts.evaluation.score_indian_road_reserve import CLASSES, score_reserve
from scripts.laptop_demo import check_checkpoint, make_profiles, validate_model_names


ROOT = Path(__file__).resolve().parents[2]
SEALED = {
    "reviewed_reserve_manifest.json": "d87ea9a0237140634ab6cba34784eb464aa3ec864298837784313f6b87fa6f08",
    "reviewed_reserve_annotations.json": "282769f4a02056b41e75674a5d2a155b7bb03ba9706e404982f0476a2747276a",
    "pilot_manifest.json": "b4a3077591175665a68dfe2b300291e3a72c8594ed8f2dbca378468f7943432b",
}
BDD_HASH = "50243344680a1193d5a99f80a9fad23256f31ea8b904378a1fc01153f04c9b6b"
HUMAN_CLASSES = {"pedestrian", "rider"}
PREDICTION_ARGS = {"imgsz": 960, "conf": .25, "iou": .7, "nms": True,
                   "max_det": 300, "augment": False, "batch": 1}


def frame_ids(manifest):
    if manifest["scope"] != "evaluation reserve":
        raise ValueError("Expected an evaluation reserve")
    ids = {row["clip_id"]: row["image_sha256"] for row in manifest["frames"]}
    if len(ids) != len(manifest["frames"]) or len(set(ids.values())) != len(ids):
        raise ValueError("Reserve frame and clip IDs must be unique")
    return ids


def fresh_reserve(manifest, pilot):
    all_ids, prior_ids = frame_ids(manifest), frame_ids(pilot)
    if not prior_ids.items() <= all_ids.items():
        raise ValueError("Prior pilot must be an exact subset of the sealed reserve")
    return {**manifest, "frames": [row for row in manifest["frames"] if row["clip_id"] not in prior_ids]}


def score_predictions(manifest, reviews, predictions, supported):
    output = {}
    strict = supported.intersection(CLASSES)
    if strict:
        strict_predictions = {key: [row for row in rows if row["label"] in strict]
                              for key, rows in predictions.items()}
        output["strict"] = score_reserve(manifest, reviews, strict_predictions, strict)

    if "human" in supported or HUMAN_CLASSES <= supported:
        human_reviews = {
            key: {
                **review,
                "coverage": ["pedestrian"] if HUMAN_CLASSES <= set(review["coverage"]) else [],
                "boxes": [{**row, "label": "pedestrian"} for row in review["boxes"]
                          if row["label"] in HUMAN_CLASSES],
                "ignore_regions": [{**row, "labels": ["pedestrian"]} for row in review["ignore_regions"]
                                   if HUMAN_CLASSES.intersection(row["labels"])],
            }
            for key, review in reviews.items()
        }
        human_predictions = {
            key: [{**row, "label": "pedestrian"} for row in rows
                  if row["label"] in HUMAN_CLASSES or row["label"] == "human"]
            for key, rows in predictions.items()
        }
        human = score_reserve(manifest, human_reviews, human_predictions, {"pedestrian"})
        human["classes"] = {"human": human["classes"]["pedestrian"]}
        human["lighting"] = {light: {"human": values["pedestrian"]}
                             for light, values in human["lighting"].items()}
        output["human"] = human

    return output


def read_seal(directory):
    payloads = []
    for filename, expected in SEALED.items():
        data = (directory / filename).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Annotation seal differs: {filename}")
        payloads.append(json.loads(data))
    manifest, reviews, pilot = payloads
    if set(frame_ids(manifest).values()) != reviews.keys():
        raise ValueError("Sealed review keys differ from the manifest")
    selected = fresh_reserve(manifest, pilot)
    frames = selected["frames"]
    reviews = {row["image_sha256"]: reviews[row["image_sha256"]] for row in frames}
    for row in frames:
        path = directory / row["image"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != row["image_sha256"]:
            raise ValueError(f"Reserve image changed: {path.name}")
    return selected, reviews


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reserve", type=Path, default=ROOT / "datasets/indian_road_eval_reserve_v1")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    manifest, reviews = read_seal(args.reserve)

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
    profiles = make_profiles(ROOT)
    road = {"person": "pedestrian", "rider": "rider"}
    candidate = ROOT / "runs/experiments/bdd100k_rider_pilot_v1/train/weights/best.pt"
    models = {
        "general": (profiles["general"].checkpoint, profiles["general"].fingerprint,
                    {"person": "human", "bicycle": "bicycle", "motorcycle": "motorcycle"}),
        "reference": (profiles["reference"].checkpoint, profiles["reference"].fingerprint, road),
        "candidate": (profiles["candidate"].checkpoint, profiles["candidate"].fingerprint, road),
        "bdd100k_pilot": (candidate, BDD_HASH, dict(zip(CLASSES, CLASSES, strict=True))),
    }
    results = {
        "inputs_sha256": SEALED,
        "scope": "first model scores on the 41 reserve frames outside the original pilot",
        "prediction_settings": PREDICTION_ARGS,
        "available_coverage": sum(bool(review["coverage"]) for review in reviews.values()),
        "environment": {"torch": torch.__version__, "ultralytics": ultralytics.__version__,
                        "device": torch.cuda.get_device_name(0) if args.device == "0" else "CPU"},
        "models": {},
    }
    image_predictions = {}
    for name, (checkpoint, fingerprint, mapping) in models.items():
        if name in profiles:
            check_checkpoint(profiles[name])
        elif hashlib.sha256(checkpoint.read_bytes()).hexdigest() != fingerprint:
            raise ValueError(f"Unexpected checkpoint fingerprint: {name}")
        model = YOLO(str(checkpoint))
        if name in profiles:
            validate_model_names(profiles[name], model.names)
        ids = {i: mapping[label] for i, label in model.names.items() if label in mapping}
        if len(ids) != len(mapping):
            raise ValueError(f"Model class names differ from the protocol: {name}")
        predictions = {}
        for row in manifest["frames"]:
            key = row["image_sha256"]
            path = args.reserve / row["image"]
            boxes = model.predict(str(path), classes=list(ids), device=args.device,
                                  verbose=False, **PREDICTION_ARGS)[0].boxes.cpu()
            predictions[key] = [
                {"label": ids[int(cid)], "box": box, "confidence": conf}
                for cid, box, conf in zip(boxes.cls.tolist(), boxes.xyxyn.tolist(), boxes.conf.tolist(), strict=True)
            ]
        scores = score_predictions(manifest, reviews, predictions, set(ids.values()))
        results["models"][name] = {"checkpoint_sha256": fingerprint, **scores}
        image_predictions[name] = predictions
        print(f"{name}: scored {len(predictions)} clips with {results['available_coverage']} scorable", flush=True)
        del model
        if args.device == "0":
            torch.cuda.empty_cache()
    args.output.mkdir(parents=True)
    (args.output / "comparison.json").write_text(json.dumps(results, indent=2) + "\n")
    (args.output / "predictions.json").write_text(json.dumps(image_predictions, indent=2) + "\n")


if __name__ == "__main__":
    main()
