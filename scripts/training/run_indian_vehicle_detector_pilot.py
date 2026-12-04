"""Fit the first offline Indian-road three-class vehicle detector."""

import argparse
import json
import os
from pathlib import Path

from scripts.data.build_vehicle_detector_pilot import CLASSES, sha
from scripts.laptop_demo import ROOT, check_checkpoint, make_profiles


FIT = {"epochs": 16, "imgsz": 960, "batch": 4, "optimizer": "AdamW", "lr0": .0007,
       "lrf": .1, "warmup_epochs": 1, "cos_lr": True, "freeze": 10, "amp": False,
       "workers": 0, "cache": False, "seed": 20261204, "deterministic": True, "mosaic": 0.,
       "mixup": 0., "copy_paste": 0., "translate": .04, "scale": .2, "erasing": 0.,
       "cls_remap": True, "plots": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--device", choices=("0", "cpu"), default="0")
    args = parser.parse_args()
    directory = args.dataset.resolve()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(output)
    source = make_profiles(ROOT)["traffic_animals"]
    check_checkpoint(source)
    manifest_bytes = (directory / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    config_path = directory / "data.yaml"
    config = json.loads(config_path.read_text())
    if config != {"path": directory.as_posix(), "train": "images/train", "val": "images/val", "names": list(CLASSES)}:
        raise ValueError("Dataset config differs from the verified class and split order")
    for row in manifest["frames"]:
        image = (directory / row["image"]).resolve()
        label = directory / "labels" / row["split"] / (image.stem + ".txt")
        if (not image.is_relative_to(directory) or sha(image.read_bytes()) != row["image_sha256"]
                or sha(label.read_bytes()) != row["label_sha256"]):
            raise ValueError("Exported image or label bytes changed")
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
    model = YOLO(str(source.checkpoint))
    model.train(data=str(config_path), device=args.device, project=str(output.parent), name=output.name,
                exist_ok=False, **FIT)
    weights = output / "weights" / "best.pt"
    candidate = YOLO(str(weights))
    if candidate.names != dict(enumerate(CLASSES)):
        raise ValueError("Fitted class IDs differ from the frozen vehicle taxonomy")
    summary = {"source_checkpoint_sha256": source.fingerprint, "candidate_sha256": sha(weights.read_bytes()),
               "dataset_manifest_sha256": sha(manifest_bytes), "training_settings": FIT,
               "ultralytics": ultralytics.__version__, "torch": str(torch.__version__), "device": args.device}
    (output / "pilot_provenance.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
