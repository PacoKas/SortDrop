# Vision unit (Raspberry Pi 4)

Runs the YOLO detector on the USB webcam feed and serves the web dashboard:

- Live camera preview with detection boxes and confidence
- ESP32 status: `connected` / `idle` / `moving`
- **Calibrate background**: captures the empty opening so the lid and shadows are ignored
- **Save sample**: stores the current frame to grow the dataset
- **Classify**: sends the detected category (1–4) to the ESP32 over Wi-Fi

| Category | Class |
|---|---|
| 1 | paper |
| 2 | cardboard |
| 3 | metal |
| 4 | plastic |

Setup instructions: see the [main README](../README.md#build-your-own).
