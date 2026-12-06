"""Compare text-guided labels with projected returns and optional prompted masks."""

import argparse
import base64
from dataclasses import dataclass
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from check_obstruction_replay import FRONT_FRAME, FRONT_OFFSET
from grounded_labels import DETECTION_FLOOR, PARTIAL_PHRASES, PHRASES, choose_hint
from obstruction_tracks import ObstructionReplay, project


DINO_HASH = "1a2412ef99bd74bcd3c2a246fa1e48581f8889a1300c9051974741314fc042f3"
SAM_HASH = "48c14467e5cf9e51870511feb72c89688e82dd74523142c0538b663e193ac2a7"
STORE_CAPTURE = "RGB-D/Real_Scenes/store/dynamic/Capture_1"
STORE_TARGETS = (
    (30, "box", (.37, .72), (.19, .47, .55, 1)),
    (75, "person", (.73, .64), (.62, .27, .86, 1)),
    (90, "shelf", (.73, .48), (.11, .00, 1, 1)),
    (105, "person", (.26, .60), (.14, .42, .34, 1)),
    (195, "box", (.74, .76), (.55, .59, .88, 1)),
    (300, "box", (.88, .76), (.70, .43, 1, 1)),
)
PHOTO_TARGETS = (
    ("vendor-hyderabad.jpg", "cart", (.39, .58, .74, .84)),
    ("vendor-footpath.jpg", "cart", (.40, .41, .82, .76)),
    ("materials-bricks.jpg", "construction materials", (.05, .22, .97, .96)),
    ("materials-rubble.jpg", "construction materials", (.00, .00, 1, 1)),
    ("covered-camera.png", None, None),
)


@dataclass
class Case:
    name: str
    source: str
    image: Image.Image
    label: str | None
    reference_box: list | None
    key: tuple | None
    returns: list


def pixel_box(box, image):
    return (np.asarray(box) * [*image.size, *image.size]).tolist()


def store_cases(archive):
    for index, label, seed, bounds in STORE_TARGETS:
        path = f"{STORE_CAPTURE}/{{}}/frame-{index:06d}.{{}}.png"
        rgb = archive.read(path.format("RGB", "color"))
        image = Image.open(BytesIO(rgb)).convert("RGB")
        depth = np.asarray(Image.open(BytesIO(archive.read(path.format("Depth", "depth")))))
        if depth.shape != (image.height, image.width):
            raise ValueError("Store RGB and depth dimensions disagree")
        x, y = np.rint(np.asarray(seed) * image.size).astype(int)
        patch = depth[y - 4:y + 5, x - 4:x + 5]
        valid = patch[patch > 50]
        support = []
        if len(valid) >= 20:
            near = np.median(valid)
            grid_y, grid_x = np.mgrid[y - 35:y + 36:8, x - 35:x + 36:8]
            selected = depth[grid_y, grid_x]
            keep = (selected > 50) & (np.abs(selected - near) <= 150)
            support = np.column_stack((grid_x[keep], grid_y[keep])).tolist()
        key = (STORE_CAPTURE, "FRAME_INDEX", index, index, "rgb_optical", index, sha256(rgb).hexdigest())
        yield Case(f"store-{index}", "seeded_store_depth", image, label, pixel_box(bounds, image), key, support)


def doorway_cases(capture):
    data = json.loads((capture / "replay.json").read_text(encoding="utf-8"))
    truth = json.loads((capture / "fixture-truth.json").read_text(encoding="utf-8"))
    k = np.asarray(truth["cameraK"]).reshape(3, 3)
    observer = ObstructionReplay(k, FRONT_FRAME, FRONT_OFFSET)
    for index, frame in enumerate(data["frames"]):
        result = observer.observe(frame)
        if index not in (62, 65):
            continue
        camera = result["camera"]
        if camera["state"] != "projected":
            raise ValueError(f"Expected camera support for doorway frame {index}")
        raw = base64.b64decode(frame["camera"]["jpeg"])
        image = Image.open(BytesIO(raw)).convert("RGB")
        stamp = frame["stampMs"]
        pose = min(truth["poses"], key=lambda p: abs(p["stampMs"] - stamp))
        x, y = pose["crossing"]
        corners = np.asarray([[x - .16, y + dy, z] for dy in (-.22, .22) for z in (0, 1.75)])
        pixels, _ = project(corners, frame["pose"], k, FRONT_OFFSET)
        reference = [*np.maximum(pixels.min(axis=0), 0).tolist(),
                     *np.minimum(pixels.max(axis=0), image.size).tolist()]
        key = (frame["session"], frame["clock"], result["event_id"], result["track_ids"][0],
               camera["frame"], stamp, sha256(raw).hexdigest())
        yield Case(f"doorway-{index}", "tracked_gazebo", image, "person", reference, key, camera["pixels"])


def photo_cases(folder):
    manifest = Path(__file__).with_name("obstacle-advice-cases.json")
    hashes = {case["image"]: case["sha256"] for case in json.loads(manifest.read_text(encoding="utf-8-sig"))}
    for name, label, bounds in PHOTO_TARGETS:
        path = folder / name
        with path.open("rb") as raw:
            if file_digest(raw, "sha256").hexdigest() != hashes[name]:
                raise ValueError(f"Unexpected image content for {name}")
        with Image.open(path) as photo:
            image = ImageOps.exif_transpose(photo).convert("RGB")
        image.thumbnail((960, 960), Image.Resampling.LANCZOS)
        yield Case(name, "image_only", image, label, pixel_box(bounds, image) if bounds else None, None, [])


def verify_weights(folder, digest):
    with (folder / "model.safetensors").open("rb") as source:
        if file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError(f"Unexpected model checksum in {folder}")


def detect_cases(cases, folder, torch, phrases=PHRASES):
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

    verify_weights(folder, DINO_HASH)
    processor = AutoProcessor.from_pretrained(folder, local_files_only=True)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(folder, local_files_only=True).eval()
    prompt = ". ".join(phrases) + "."
    labels = PARTIAL_PHRASES | phrases
    for case in cases:
        start = perf_counter()
        inputs = processor(
            images=case.image, text=prompt, size={"shortest_edge": 480, "longest_edge": 800}, return_tensors="pt"
        )
        with torch.inference_mode():
            output = model(**inputs)
        result = processor.post_process_grounded_object_detection(
            output, inputs.input_ids, threshold=DETECTION_FLOOR, text_threshold=0.25,
            target_sizes=[(case.image.height, case.image.width)],
        )[0]
        detections = [
            {"label": labels.get(text, "unmapped"), "phrase": text, "score": float(score), "box": box.tolist()}
            for text, score, box in zip(result["text_labels"], result["scores"], result["boxes"])
        ]
        yield {"key": case.key, "detections": detections, "ms": round(1000 * (perf_counter() - start), 1)}


def mask_cases(cases, folder, torch):
    from transformers import Sam2Model, Sam2Processor

    verify_weights(folder, SAM_HASH)
    processor = Sam2Processor.from_pretrained(folder, local_files_only=True)
    model = Sam2Model.from_pretrained(folder, local_files_only=True).eval()
    for case in cases:
        if len(case.returns) < 3:
            yield None, None
            continue
        points = sorted(case.returns)
        seeds = [points[i] for i in np.linspace(0, len(points) - 1, min(len(points), 5), dtype=int)]
        start = perf_counter()
        inputs = processor(images=case.image, input_points=[[seeds]], input_labels=[[[1] * len(seeds)]],
                           return_tensors="pt")
        with torch.inference_mode():
            result = model(**inputs)
        masks = processor.post_process_masks(result.pred_masks.cpu(), inputs["original_sizes"])[0]
        best = int(result.iou_scores[0, 0].argmax())
        yield masks[0, best].numpy().astype(bool), round(1000 * (perf_counter() - start), 1)


def target_overlap(first, second):
    a, b = np.asarray(first), np.asarray(second)
    intersection = np.maximum(np.minimum(a[2:], b[2:]) - np.maximum(a[:2], b[:2]), 0).prod()
    union = np.maximum(a[2:] - a[:2], 0).prod() + np.maximum(b[2:] - b[:2], 0).prod() - intersection
    return union > 0 and intersection / union >= 0.20


def hit(case, candidate):
    return bool(candidate and case.reference_box and candidate.get("label") == case.label
                and target_overlap(candidate["box"], case.reference_box))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Doorway pass 3 replay directory")
    parser.add_argument("archive", type=Path, help="THUD++ RGB-D ZIP")
    parser.add_argument("photos", type=Path, help="Original images from the previous offline pilot")
    parser.add_argument("dino", type=Path, help="Pinned Grounding DINO-T snapshot")
    parser.add_argument("output", type=Path)
    parser.add_argument("--sam", type=Path, help="Pinned SAM 2.1 Tiny snapshot for the mask comparison")
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    os.environ.update(CUDA_VISIBLE_DEVICES="", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      TOKENIZERS_PARALLELISM="false")
    import torch

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    with ZipFile(options.archive) as archive:
        cases = [*doorway_cases(options.capture), *store_cases(archive), *photo_cases(options.photos)]
    packets = list(detect_cases(cases, options.dino, torch))
    (options.output / "dino-detections.json").write_text(
        json.dumps({case.name: packet["detections"] for case, packet in zip(cases, packets, strict=True)}, indent=2)
        + "\n", encoding="utf-8",
    )
    masks = mask_cases(cases, options.sam, torch) if options.sam else [(None, None)] * len(cases)
    report = []
    for case, packet, (mask, mask_ms) in zip(cases, packets, masks, strict=True):
        top = max(packet["detections"], key=lambda detection: detection["score"], default=None)
        associated = choose_hint(case.key, packet, case.returns, case.image.size)
        row = {
            "case": case.name, "source": case.source, "reference": case.label,
            "projected_support": len(case.returns), "dino_ms": packet["ms"],
            "top_detection": top, "top_detection_hit": hit(case, top),
            "any_target_proposal": any(hit(case, candidate) for candidate in packet["detections"]),
            "projected_hint": associated, "projected_hit": hit(case, associated),
            "detections": packet["detections"],
        }
        if mask is not None:
            with_mask = choose_hint(case.key, packet, case.returns, case.image.size, mask)
            row.update(mask_hint=with_mask, mask_hit=hit(case, with_mask), sam_ms=mask_ms)
        if case.key is not None:
            stale = {**packet, "key": (*case.key[:5], case.key[5] - 1, case.key[6])}
            swapped = {**packet, "key": (*case.key[:3], -1, *case.key[4:])}
            assert choose_hint(case.key, stale, case.returns, case.image.size)["state"] == "unavailable"
            assert choose_hint(case.key, swapped, case.returns, case.image.size)["state"] == "unavailable"
            overlay = case.image.copy()
            draw = ImageDraw.Draw(overlay)
            for x, y in case.returns:
                draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#00ffee")
            if associated["state"] == "suggested":
                draw.rectangle(associated["box"], outline="#00ffee", width=3)
                draw.rectangle((7, 7, 205, 31), fill="#142026")
                draw.text((14, 13), f"Possible {associated['label']}", fill="#ffffff")
            overlay.save(options.output / f"{case.name}-review.jpg", quality=88)
        report.append(row)
    (options.output / "grounded-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for row in report:
        print(row["case"], row["projected_hint"]["state"], row.get("mask_hint", {}).get("state", "no mask"))


if __name__ == "__main__":
    main()
