# Model

YOLO object detector trained on a public, pre-labeled waste image dataset and
fine-tuned for four classes: `paper`, `cardboard`, `metal`, `plastic`.

## How reliable is each class?

| Class | In testing |
|---|---|
| **Metal** (soda cans) | Very reliable: detected correctly almost every time |
| **Plastic** (plastic bottles) | Very reliable: detected correctly almost every time (85–99% confidence) |
| **Paper** | Works in normal light (~75% confidence). Fails under strong direct sunlight, because the paper turns into a white glare |
| **Cardboard** | Not reliable yet (~30% confidence). It's under-represented in the training data |

Soda cans and plastic bottles are the most common recyclables thrown away on
campus, and they're also the classes the model handles best.

## Next training round

Samples captured from the dashboard (especially cardboard, and paper in bright
light) will be added to the dataset, together with brightness and glare augmentation.
