# Three-wheeler error audit and follow-up reserve

11 December 2026

**Retain COCO YOLO26s.** This follow-up diagnoses the existing candidate and prepares fresh evidence for another comparison. It starts from the [frozen promotion decision](three_wheeler_promotion_20261206.md).

## Frozen-score audit

The existing six counted target false positives consisted of one prediction over a verified daytime car, one duplicate of a matched daytime three-wheeler and four predictions without a reviewed match at IoU 0.50. That car relabel accounted for the sole loss of baseline coverage. The GPU and CPU audit partitions agreed.

A visual review of the unmatched boxes found two overlapping predictions on one night auto-rickshaw truncated at the image edge. The original rectangle had extra vertical space and insufficient overlap with both predictions. A post-hoc single-box sensitivity check with the visible extent changes the target score from 11/19 matches and six false positives to 12/19 and five. The confirmed car loss and the retain decision both hold. The original review, score and checkpoint remain the promotion record. The separate audit records its input fingerprints alongside both scores. [Aggregate audit](../results/research/20261211/three_wheeler_followup_v1.json)

The errors support reviewing vehicle lookalikes and checking same-object duplicate assignments independently. The related geometry should remain available regardless of which semantic label the advisory layer chooses.

## Follow-up reserve

The new bundle adds 9 reviewed fit crops, four cars, four trucks and one e-rickshaw. The cars include glare, tight traffic and an edge crop. The truck views include a compact cargo truck and narrow rear views. The fit now has 27 clips and tuning remains 13 clips. The 24 new holdout clips each contribute one visually reviewed full frame.

| Condition | Clips | Cars | Trucks | Buses | Three-wheelers |
| --- | ---: | ---: | ---: | ---: | ---: |
| Daytime | 14 | 33 | 9 | 6 | 5 |
| Night | 10 | 13 | 6 | 1 | 6 |

Across the fit, tuning and new holdout, 1,311 cross-split pairs passed independent source-file, clip and trace checks. The nearest sampled route points across the roles were 157.5 m apart, and the shortest interval gap was 121 s. The additional fit clips and the new holdout are also independent of the earlier holdout by those checks. All four scoped classes are reviewed. Other classes, heavily ambiguous objects and small instances remain outside the scoring scope. The night bus and truck counts remain sparse for a deployment claim. No model ran on the new holdout before it was frozen.

Public data came from ThirdEye Labs' gated Indian Road Driving Dataset at revision `f9e0a43dcb47c92afd1209de5a35cd5af19438f4`, licensed under CC BY 4.0. Its machine annotations nominate crops and frames. The frozen inputs use visual review for labels and ignore regions. Source files, individual review geometry and GPS traces stay local. [Dataset and publisher terms](https://huggingface.co/datasets/thirdeyelabs/indian-road-dataset)

The route audit compares sample points and capture intervals. Clip identity, exact image bytes and source-name checks provide separate protections. Original trip IDs are unavailable. The holdout is a targeted dashcam sample with local ignores for ambiguous visibility and out-of-scope objects. Its counts describe the reviewed frames. Preserve baseline car, truck and bus evaluation, and report three-wheeler recall, duplicates and false positives by condition on the new frozen set.

## Reproduce locally

Use the existing filmstrip review and frozen-input scoring conventions. Recompute the previous run's error categories from its originally frozen inputs and saved predictions.

```bash
python3 -m scripts.evaluation.diagnose_three_wheeler_errors \
  datasets/indian_three_wheeler_promotion_v1/freeze.json \
  results/local/three_wheeler_promotion_v1_reference/predictions.local.json \
  results/local/three_wheeler_error_audit_reproduction.json
```
