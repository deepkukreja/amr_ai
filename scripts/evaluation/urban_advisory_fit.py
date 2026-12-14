"""Independent city-night crop extension and frozen DINOv2-S classifier inputs."""

from collections import Counter
import json
from pathlib import Path

from scripts.evaluation.audit_advisory_fit import conflicts
from scripts.evaluation.evaluate_three_wheeler_promotion import SOURCE_REVISION, audit_splits, digest, read
from scripts.evaluation.natural_advisory_fit import checked_crop, negative_summary
from scripts.training.run_truck_confusion_pilot import classify

REVISION = "ed25f3a31f01632728cabb09d1542f84ab7b0056"
SNAPSHOT = Path.home() / ".cache/huggingface/hub/models--facebook--dinov2-small/snapshots" / REVISION
ENCODER = {"name": "facebook/dinov2-small", "revision": REVISION,
           "input": "RGB bicubic 224x224, ImageNet normalization", "output": "L2 normalized CLS"}
INTAKE = "538a421876d22e3088186ae9416d1090b1a8a9eba0a35060c14dc79445f47582"
REVIEWED = {39600: "autorickshaw", 10903: "car", 30907: "car"}


class FrozenEncoder:
    """Supply the same batched BGR crop interface as the previous embedder."""

    def __init__(self, device):
        from transformers import AutoModel

        self.device = "cuda:0" if device == "0" else "cpu"
        self.model = AutoModel.from_pretrained(SNAPSHOT, local_files_only=True, use_safetensors=True)
        self.model.eval().to(self.device)

    def embed(self, crops, **kwargs):
        import torch
        from PIL import Image

        tensors = []
        for crop in crops:
            rgb = Image.fromarray(crop[:, :, ::-1]).resize((224, 224), Image.Resampling.BICUBIC)
            pixels = torch.frombuffer(bytearray(rgb.tobytes()), dtype=torch.uint8).reshape(224, 224, 3)
            tensors.append(pixels.permute(2, 0, 1))
        batch = torch.stack(tensors).to(self.device).float() / 255
        mean = batch.new_tensor([.485, .456, .406])[:, None, None]
        std = batch.new_tensor([.229, .224, .225])[:, None, None]
        with torch.no_grad():
            return self.model(pixel_values=(batch - mean) / std).last_hidden_state[:, 0]


def check_new(row, others, gps):
    issues = conflicts(row, others, gps)
    if issues:
        raise ValueError(f"Urban training overlap or missing trace: {sorted(issues)}")


def extend_urban(groups, controls, root, gps_path, traces, extension):
    folder = root / "datasets/indian_advisory_urban_v3"
    intake = folder / "intake.json"
    if digest(intake) != INTAKE or read(intake)["source_revision"] != SOURCE_REVISION:
        raise ValueError("Urban intake changed")
    gps = read(gps_path)
    legacy = []
    for name, pin in extension["legacy_sha256"].items():
        base = root / "datasets" / name
        manifest = next(p for p in (base / "manifest.json", base / "intake.json")
                        if p.exists() and digest(p) == pin)
        legacy.extend(read(manifest)["frames"])
    rows = {r["number"]: r for r in read(intake)["frames"]}
    additions = []
    for number, label in REVIEWED.items():
        row = checked_crop(rows[number], folder, label)
        row["label"] = label
        if row["lighting"] != "night":
            raise ValueError("Expected night crop")
        check_new(row, groups["train"] + controls + additions, gps)
        if conflicts(row, legacy, gps) - {"unverified"}:
            raise ValueError("Known legacy overlap")
        traces[row["clip_id"]] = gps[row["clip_id"]]
        additions.append(row)
    if not any(r["label"] == "autorickshaw" for r in additions):
        raise ValueError("No verified new night positives")
    groups["train"].extend(additions)
    extension["urban"] = {
        "source_sha256": digest(Path(__file__)), "intake_sha256": INTAKE,
        "added_night": Counter(r["label"] for r in additions),
        "negative_split": audit_splits({**groups, "holdout": controls}, traces),
        "encoder_files": {name: digest(SNAPSHOT / name) for name in ("config.json", "model.safetensors")},
    }


def urban_negatives(model, head, controls, device, cutoff, root, output):
    prior = read(root / "results/research/20261213/advisory_natural_v2.json")
    old = root / "results/local/advisory_natural_v2/negative_scores.local.json"
    if digest(old) != prior["negative_check"]["scores_sha256"]:
        raise ValueError("Previous control scores changed")
    crops = [(r["path"], r["box"]) for r in controls]
    scores = {"previous": read(old)["current"], "current": classify(model, head, crops, device)}
    thresholds = {"previous": prior["settings"]["cutoff"], "current": cutoff}
    record = output / "negative_scores.local.json"
    record.write_text(json.dumps(scores, indent=2) + "\n")
    return {"thresholds": thresholds, "previous_head_sha256": prior["model_sha256"]["advisory_crop_head"],
            "scores_sha256": digest(record), "counts": negative_summary(controls, scores, thresholds)}
