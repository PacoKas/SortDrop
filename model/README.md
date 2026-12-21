# Model

YOLOv8 nano object detector (Ultralytics 8.4), trained on a public, pre-labeled
waste image dataset for four classes. Input size 320 × 320, trained for 100 epochs.

| File | What it is |
|---|---|
| `best.pt` | Trained weights (PyTorch) |
| `best_ncnn_model/` | Same model exported to **NCNN**, used on the Raspberry Pi 4 for fast CPU inference (~120 ms per frame) |
| `evaluation.json` | Final metrics on the test split and NCNN validation |
| `training-results.csv` | Per-epoch losses and metrics from training |

## Classes and compartments

| Class id | Class | Compartment sent to the ESP32 | Carousel angle |
|---|---|---|---|
| 0 | `PAPER` | 1 | 0° |
| 1 | `CARDBOARD` | 2 | 90° |
| 2 | `METAL` | 3 | 180° |
| 3 | `PLASTIC` | 4 | 270° |

## Test-split metrics

| | Paper | Cardboard | Metal | Plastic | **All** |
|---|---|---|---|---|---|
| mAP@50 | 0.70 | 0.57 | 0.85 | 0.80 | **0.73** |

Precision 0.75 · Recall 0.65 · mAP@50-95 0.54

## How reliable is each class on the real bin?

| Class | In testing |
|---|---|
| **Metal** (soda cans) | Detected correctly in our tests on the bin |
| **Plastic** (plastic bottles) | Detected correctly in our tests on the bin (85–99% confidence) |
| **Paper** | Works in normal light (~75% confidence). Fails under strong direct sunlight, because the paper turns into a white glare |
| **Cardboard** | Not reliable yet (~30% confidence). It's under-represented in the training data |

In our observation, soda cans and plastic bottles are among the most common
recyclables thrown away on campus, and they're also the classes the model handles best.
These are results from a small number of tests, not a formal benchmark. On the NCNN
export that runs on the Pi, plastic scores lower on the validation split (mAP@50 0.55,
see `evaluation.json`).

## Next training round

Samples captured from the dashboard (especially cardboard, and paper in bright
light) will be added to the dataset, together with brightness and glare augmentation.

## License note

The weights were produced with [Ultralytics](https://github.com/ultralytics/ultralytics),
which is licensed under AGPL-3.0.
