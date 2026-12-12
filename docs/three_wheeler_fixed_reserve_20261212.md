# Fixed three-wheeler comparison on the December 11 reserve

12 December 2026

**Retain COCO YOLO26s.** The previously tuned crop head matched eight of eleven three-wheelers on the independent reserve and produced five target false positives. It lost two confirmed daytime car matches. Truck and bus matches held steady. The candidate failed the existing gate on daytime car coverage and target false positives. [Previous promotion gate and candidate fit](three_wheeler_promotion_20261206.md)

## Results

Each model cell is **matches / misses / counted false positives**. Each of the 24 clips contributes one reviewed frame. The sealed holdout contains eight clips with a labeled three-wheeler. COCO has no three-wheeler class.

| Condition | Class | Labeled instances | COCO | Tuned candidate |
| --- | --- | ---: | ---: | ---: |
| Day, 14 clips | Car | 33 | 30 / 3 / 18 | 28 / 5 / 16 |
| Day, 14 clips | Truck | 9 | 7 / 2 / 7 | 7 / 2 / 3 |
| Day, 14 clips | Bus | 6 | 6 / 0 / 1 | 6 / 0 / 1 |
| Day, 14 clips | Three-wheeler | 5 | Unsupported | 4 / 1 / 4 |
| Night, 10 clips | Car | 13 | 7 / 6 / 6 | 7 / 6 / 5 |
| Night, 10 clips | Truck | 6 | 2 / 4 / 5 | 2 / 4 / 1 |
| Night, 10 clips | Bus | 1 | 0 / 1 / 6 | 0 / 1 / 6 |
| Night, 10 clips | Three-wheeler | 6 | Unsupported | 4 / 2 / 1 |

Class-free comparison against the reviewed 2D boxes found a COCO car, truck or bus proposal for all eleven labeled three-wheelers at IoU 0.50. The candidate's five target false positives include two overlaps with reviewed non-target classes, one repeat of a matched target and two boxes without a reviewed match. One labeled bus at night provides limited support, and both methods missed it. Results apply to these targeted dashcam frames, one-to-one matching at IoU 0.50, the existing 6% minimum-height rule for unmatched predictions and class-specific ignore regions. Other classes were outside the review. [Review and data attribution](three_wheeler_followup_20261211.md)

## Reproducibility

The evaluator verified the published December 11 seal and the original December 6 fit hashes before starting inference. The artifact was previously fit on 18 reviewed crop clips and tuned on 13 other clips. There were 744 pairwise checks between those inputs and the 24 held-out clips, with no shared clip IDs, exact images or source names. The nearest sampled points across the holdout and fit were 157.5 m apart with a shortest interval gap of 121 s. Across the holdout and tuning the corresponding minima were 245.7 m and 302 s. This comparison reuses the original cutoff of 0.60. The nine added fit examples remain reserved for a future fit.

One detector pass processed each frame with the deployment profile's selected COCO classes, 960-pixel input size, confidence floor 0.25, IoU setting 0.70, maximum 300 detections and full precision. The advisory pass used the same proposal boxes, the fixed layer-9 crop embeddings and the existing crop head. All proposal geometry was preserved. This run did not change deployment configuration. Semantic evidence remains advisory and downstream range and occupancy remain independently available.

The run used NVIDIA RTX 4060 Laptop GPU, driver 616.92, Python 3.12.3, PyTorch 2.11.0+cu128 and Ultralytics 8.4.156. Median detector inference time after the first frame was 24.54 ms. Decoding and detection took 6.97 s across the 24 frames including first-call initialization, and the advisory pass added 2.45 s. CPU and exported runtime parity were outside this single-device comparison.

| Pin | SHA-256 |
| --- | --- |
| COCO YOLO26s | 646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b |
| December 6 tuned crop head | 57614c4f862b8b7460b2a20e2305713270ef33bd5fe74afbc352f01776879bdd |
| December 11 holdout seal | 37f2c30ecbb961fc375e49b9b67d5999b188e02f7f6ed93982c6be4690acc7c9 |

[Aggregate and individual input hashes](../results/research/20261212/three_wheeler_fixed_reserve_v1.json)

```bash
.venv/bin/python -m scripts.evaluation.evaluate_frozen_three_wheeler \
  datasets/indian_three_wheeler_promotion_v1/freeze.json \
  datasets/indian_three_wheeler_followup_freeze_v1/freeze.json \
  results/local/three_wheeler_promotion_v1_reference/crop_head.pt \
  results/local/three_wheeler_fixed_reserve_reproduction --device 0
```
