# Vision unit (Raspberry Pi 4)

Runs the YOLO detector on the USB webcam feed, serves the web dashboard and sends
the chosen compartment to the ESP32 over Wi-Fi.

| File | What it does |
|---|---|
| `detector_v2.py` | Main program: camera loop, background subtraction inside the drop zone, YOLO inference (Ultralytics, NCNN export, 320 px), decision logic, dashboard commands |
| `visor_local.py` | Password-protected web dashboard (port 8765): live preview with boxes, status, zone selection, background capture, *Save sample*, *Move bin* |
| `motor_wifi.py` | HTTP client for the ESP32: finds it via mDNS (`ecotecnia-motor.local`), polls `/status`, sends `/move` with a shared key and a one-time nonce |
| `paper_reference.py` | Extra paper detector: matches SIFT features against saved paper samples; a match overrides the YOLO class |
| `requirements.txt` | Python dependencies |

> The code and the on-screen text are in Spanish (the project started as *EcotecnIA*).
> Names such as `ecotecnia-motor.local` are kept so this code matches what runs on the prototype.

## How a detection becomes a move

1. **Zone + background.** The user marks the drop zone and captures it empty. Only
   pixels that changed inside that zone are analysed, so the lid and shadows are ignored.
2. **Detect.** When something appears, the crop goes through YOLO. Boxes that are too
   small, too large or not backed by real change in the image are discarded.
   `paper_reference.py` also checks every frame for known paper samples (saved in
   `vision/pruebas_v2/`, which is not included in the repo, so this step is skipped on a fresh clone).
3. **Confirm.** A class is confirmed only after at least 3 detections over 1 s or more,
   with at least 75% of recent detections agreeing.
4. **Move.** The user presses *Move bin*. The class becomes a digit 1–4, sent once to
   the ESP32, which rotates the carousel and opens the trapdoor.
5. **Re-arm.** The zone has to be empty for 1.5 s before the next item is accepted.

## Security of the Wi-Fi link

Every request carries a shared key (`~/.config/ecotecnia/controller.key`, same value as
`WEB_KEY` in the firmware). Each `/move` must also include the latest nonce from
`/status`, and the ESP32 renews it after every request, so a repeated or late command
is rejected instead of moving the bin twice.

> **Note:** the firmware also has an ESP-NOW radio receiver, left over from an early
> two-board test. It accepts move commands 1–4 **without** the key or nonce, from any
> ESP32 in range that sends the right packet. It should be disabled before using the bin
> in a public space. The HTTP link above is the one the Pi uses.

Setup instructions: see the [main README](../README.md#how-to-run-it).
