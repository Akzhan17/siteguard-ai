# Construction-PPE validation

Ultralytics Construction-PPE, November 2026, contains 1,000 images, 14,863 boxes and 12 labels. The archive includes 800 training images and 200 validation images. The release includes generated and human-collected images and has no separate test split. Images and annotations are © Ultralytics team, released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Dataset and attribution](https://docs.ultralytics.com/datasets/detect/construction-ppe/)

The script maps dataset ID 0 to Helmet, 2 to Safety vest and 5 to Person, then resolves these names to checkpoint IDs. It excludes other labels, including negative PPE labels. Temporary labels use the detector's class indices. The original archive and model remain intact. The saved JSON includes ground-truth totals, checkpoint digest and validation input digest.

## Reproduce

The following download is approximately 618 MiB. Run from the existing project on Python 3.11 with its pinned requirements. Choose a fresh output directory on repeat runs.

```sh
curl -fL -o /tmp/qorgan-construction-ppe.zip https://github.com/ultralytics/assets/releases/download/v0.0.0/construction-ppe.zip
shasum -a 256 /tmp/qorgan-construction-ppe.zip
unzip -q /tmp/qorgan-construction-ppe.zip -d /tmp/qorgan-evaluation
python -m scripts.fetch_model
python -m scripts.evaluate /tmp/qorgan-evaluation/construction-ppe evaluation-run/metrics.json
```

Verify archive SHA-256 `e5817aa9c73f33e525d76ca6bc6af4e4eac9dcea9bcfef1cfd1a71c09fbc1232`. Add `--persist` to register the measured run in the explicitly configured operator database. The checked-in result appears directly on the Dataset & Model Evaluation page and survives deployment restarts. The app does not download the dataset.

[Measured result](../assets/evaluation/metrics.json) covers 1,115 mapped boxes. Precision, recall and F1 are Ultralytics class means at the validator's selected F1 operating point. F1 is averaged per class. mAP50 uses IoU 0.50; mAP50–95 averages ten IoU thresholds. The initial candidate confidence is 0.001 and NMS IoU is 0.7. The operational dashboard uses its own user-selected confidence. These metrics evaluate positive object detection. PPE association, proposed risk accuracy, and generalization to Kyzylorda sites require separate ground truth.

## Recovered CPU run

The complete existing archive matched the published-input digest recorded above and was reused. The checked-in [metrics](../assets/evaluation/metrics.json) and [settings](../assets/evaluation/evaluation_metadata.json) came from a CPU rerun using the pinned model. Seed 2026 is recorded. Since the published validation split contains exactly 200 images, the seeded sample includes all of it. This is a 200-image subset of the 1,000-image release.

| Class | Boxes | Precision | Recall | F1 | mAP50 | mAP50–95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Person | 481 | 92.7% | 84.0% | 88.1% | 88.0% | 55.6% |
| Helmet | 294 | 78.6% | 62.2% | 69.5% | 68.6% | 38.6% |
| Safety vest | 340 | 97.1% | 58.2% | 72.8% | 78.6% | 55.3% |
| Macro average | 1,115 | 89.4% | 68.1% | 76.8% | 78.4% | 49.9% |

Mean CPU inference was approximately 63.0 ms per image before the separate pre- and postprocessing stages. This measurement describes the ARM64 validation host. Actual web frame latency includes decoding, annotation, proxying and network access.

The [confusion matrix](../assets/evaluation/confusion_matrix.png) uses confidence 0.25 and a matching IoU threshold of 0.45. Background rows and columns represent unmatched ground truth and detections. Detection candidates outside the mapped classes are filtered before matrix accumulation. See the [per-class chart](../assets/evaluation/per_class_performance.png).

BuildVision's model card names five training corpora and does not list the November 2026 Ultralytics release. The validation collection includes some human-collected images. Individual training image hashes and a complete validation image provenance manifest were unavailable for a direct overlap check, so training-data independence is unestablished. [BuildVision model card](https://huggingface.co/constructelligence/construction-site-safety-hazards#training) · [Ultralytics dataset provenance](https://docs.ultralytics.com/datasets/detect/construction-ppe/)
