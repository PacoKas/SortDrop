# Model

YOLO object detector trained on a public, pre-labeled waste image dataset and
fine-tuned for four classes: `paper`, `cardboard`, `metal`, `plastic`.

Known gaps: cardboard is under-represented (low confidence), and paper fails under
strong direct sunlight (glare). Samples captured from the dashboard will be added to the next training round.
