# Three-wheeler promotion decision

6 December 2026

**Retain the current COCO YOLO26s traffic reference.** The candidate correctly labeled 11 of 19 three-wheelers and produced six three-wheeler false positives. It also lost one daytime car match. Truck and bus matches stayed level. This continues the [2701a19 night experiment](https://github.com/deepkukreja/amr_ai/commit/2701a19be65a032875884a3275442f2bcc84a367), where the night-trained detector found 3/6 three-wheelers and the earlier expanded fit found 4/6 on a different night sample. Those prior reviewed clips were kept outside this holdout.

## Frozen evaluation

Each cell shows **matched / labeled · counted false positives**. Both native PyTorch runtimes produced these counts.

| Condition | Class | COCO reference | Three-wheeler candidate |
| --- | --- | ---: | ---: |
| Overall | Car | 38/51 · 26 | 37/51 · 20 |
| Overall | Truck | 6/6 · 19 | 6/6 · 9 |
| Overall | Bus | 6/7 · 7 | 6/7 · 7 |
| Overall | Three-wheeler | Unsupported | 11/19 · 6 |
| 14 night clips | Car | 9/18 · 17 | 9/18 · 14 |
| 14 night clips | Truck | 2/2 · 10 | 2/2 · 5 |
| 14 night clips | Bus | 1/1 · 1 | 1/1 · 1 |
| 14 night clips | Three-wheeler | Unsupported | 5/9 · 3 |
| 8 daytime clips | Car | 29/33 · 9 | 28/33 · 6 |
| 8 daytime clips | Truck | 4/4 · 9 | 4/4 · 4 |
| 8 daytime clips | Bus | 5/6 · 6 | 5/6 · 6 |
| 8 daytime clips | Three-wheeler | Unsupported | 6/10 · 3 |

In the class-agnostic localization check, COCO car, truck and bus proposals reached 16/19 three-wheelers at IoU 0.50, including 6/9 at night and 10/10 by day. The crop classifier can recover some of those labels without replacing the detector. It cannot recover a missing proposal. The trial required at least five labeled objects per class, three target-positive clips, a target match with zero counted target false positives, and no loss of baseline matches or increase in baseline false positives within either lighting condition. The sample contained nine target-positive clips. Six false positives and the daytime car loss failed the gate.

The holdout contains Delhi NCR dashcam keyframes from urban streets and faster roads, including headlight glare, parked vehicles, overlap and truncation. It is a deliberately enriched sample. Its false-positive counts describe those reviewed frames. They are unsuitable for estimating a continuous-drive false-alarm rate. Night bus and truck support is only one and two confirmed instances, respectively. Rain, warehouse equipment, pedestrians, riders, two-wheelers, animals and other COCO classes were outside this review. Cargo three-wheelers with uncertain body type or wheel count were left in local ignore regions. The target covers recognizable passenger auto-rickshaws and e-rickshaws. Clearly visible scored vehicles were at least 6% of frame height. A prediction counted as a match at IoU 0.50. An unmatched prediction of a reviewed class counted if it met the height threshold and less than half its area was in an applicable ignore region.

## Data rights and independence

Source imagery and archive nominations came from **ThirdEye Labs' Indian Road Driving Dataset**, pinned to revision `f9e0a43dcb47c92afd1209de5a35cd5af19438f4`. The card and authenticated repository metadata agree on CC BY 4.0 and an automatic access gate. The pinned gate asks for intended use and lists commercial, academic and personal uses. CC BY 4.0 permits use and adaptation with attribution within the rights the licensor can grant. Other parties' rights and the model software and checkpoint terms are separate. The project evaluated locally and shared source and aggregates. Run artifacts, raw frames, review geometry and GPS traces remain local. Ultralytics' terms still apply to the COCO checkpoint and derivatives. A proprietary product deployment requires a suitable license basis. [ThirdEye Labs dataset](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset) · [CC BY 4.0 legal code](https://creativecommons.org/licenses/by/4.0/legalcode.en) · [Ultralytics licensing](https://www.ultralytics.com/license)

Five of the nine shortlisted night frame references passed the GPS and frame-time checks and entered the holdout. The four remaining references and the separately cached earlier nomination lacked usable GPS. Cached shards supplied 17 additional eligible clips, including controls for the baseline classes. Archive nominations guided sampling. One reviewer visually verified and corrected the targets and marked local uncertainty before either reference model or candidate was run on the new frames. Training and tuning reused previously reviewed crops that survived the new provenance filter.

| Split | Clips and frames | Independent evidence |
| --- | ---: | --- |
| Train | 18 | 4 auto-rickshaw, 7 car, 7 truck crops |
| Tuning | 13 | 4 auto-rickshaw, 4 car, 5 truck crops |
| Holdout | 22 | One reviewed full frame per clip |

Every contributing frame has a source filename, exact file hash, publisher clip ID and a frame timestamp tied to a GPS interval. All 916 cross-split clip pairs passed disjoint clip and file identity checks, a 150 m minimum separation between sampled route points, and a 120 s minimum interval gap. Closest train/tuning, train/holdout and tuning/holdout route points were 911.6 m, 320.3 m and 248.8 m apart. The respective minimum time gaps were 121 s, 366 s and 301 s. This uses recorded GPS intervals and sample points as route and sequence evidence. Publisher-wide trip or camera identities and the third-party pretrained model's route inventory were unavailable.

## Reproduce and hand off

The detector is the existing `traffic_animals` COCO checkpoint with the profile's selected class list, 960-pixel Ultralytics input sizing, confidence 0.25, IoU setting 0.70 and maximum 300 detections. The evaluation selects COCO IDs `2=car`, `7=truck` and `5=bus` for scoring. Frozen layer-9 crop embeddings feed one fitted linear head. Tuning at cutoff 0.60 accepted the four reviewed target crops and no car or truck crop. The candidate can replace a car or truck label with `three_wheeler` and leaves bus labels intact. It preserves source confidence and normalized original-image XYXY coordinates on each output and records the old class and separate classifier score on relabels. The head fingerprint in the aggregate identifies a research artifact.

Native FP32 CPU and CUDA on an RTX 4060 Laptop GPU produced identical scoring and retain decisions. Per pipeline, 135 box-and-class pairs matched at IoU 0.99. One prediction on each device lacked a counterpart at that threshold. The maximum matched normalized coordinate difference was 0.00037, and the maximum detector confidence difference was 0.00308. No candidate export or target-board parity run was applicable after the failed gate.

The detection fields are advisory. The ROS boundary uses stamped `vision_msgs/Detection2DArray` and `Detection3DArray` evidence. For the downstream world snapshot, class-free range points and occupancy remain available independently in `cloud` and `occupancy`. Keep sensor acquisition time, clock, frame and freshness with that geometry. A missing `objects` layer does not clear other registered evidence. The isolated ROS fixture exercised valid depth projection and rejection of an out-of-bounds detection. The read-only consumer fixture exercised missing or invalid ranged semantics while preserving registered geometry. This candidate remains offline and the fixture checks do not connect it to an active navigation graph. [Operator snapshot contract](https://github.com/deepkukreja/amr_ai/blob/be5b8d727d28e81b9264349f8f9816921e77361c/perception-console/docs/integration-contracts.md)

Reproduce with the local frozen bundle and a new output directory. The bundle binds the manifest, reviews, fit input and private provenance to hashes. The published aggregate records those hashes and the model fingerprints. Keep this sample fixed for regression and gather fresh route-disjoint hard negatives and bus and truck controls for any future promotion decision. [Shareable aggregate](../results/research/20261206/three_wheeler_promotion_v1.json)

```bash
.venv/bin/python -m scripts.evaluation.evaluate_three_wheeler_promotion \
  datasets/indian_three_wheeler_promotion_v1/freeze.json \
  results/local/three_wheeler_promotion_reproduction
```
