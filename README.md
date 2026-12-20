<div align="center">

# SortDrop

**Just drop it. SortDrop sorts it.**
A camera identifies each item and a rotating carousel drops it into the right compartment, so recyclables stay clean.

`Raspberry Pi 4` · `YOLO object detection` · `ESP32` · `PID position control` · `Wi-Fi`

*Arbiter Hacks V1 · Theme Track: Rethinking Waste*

| Plastic bottle | Paper | Metal can |
|:---:|:---:|:---:|
| <img src="docs/images/demo-plastic.gif" width="260" alt="SortDrop sorting a plastic bottle"> | <img src="docs/images/demo-paper.gif" width="260" alt="SortDrop sorting paper"> | <img src="docs/images/demo-metal.gif" width="260" alt="SortDrop sorting a metal can"> |

<sub>Clips from real tests of the prototype, sped up.</sub>

[Demo video](#demo) · [How it works](#how-it-works) · [Results](#results) · [Run it](#how-to-run-it) · [What's next](#whats-next)

</div>

---

## The problem

Sorting bins only work if people sort. At my university (CETYS Universidad, Mexicali campus), the campus already has around **60 Recicali recycling bins**, but they keep filling up with mixed trash:

<p align="center">
  <img src="docs/images/campus-recicali-bins.jpg" width="32%" alt="Labeled recycling bins on campus">
  <img src="docs/images/campus-bin-contamination-1.jpg" width="32%" alt="Recycling bin full of mixed waste">
  <img src="docs/images/campus-bin-contamination-2.jpg" width="32%" alt="Another recycling bin full of mixed waste">
</p>

I surveyed **100 students** who eat and drink on campus:

| | Students |
|---|---|
| Sort their waste correctly | **46%** |
| **Do not** sort their waste correctly | **54%** |

Of the 54 who don't, the #1 reason was **confusion about what goes where (33.3%)**. Lack of interest came next (24.1%), then bins that were too far away, full, or broken (22.2%), being in a hurry (14.8%), and the belief that "the truck mixes it all anyway" (5.6%). The full breakdown is in [`docs/problem.md`](docs/problem.md), and the original response sheets are here (names redacted): [sheet 1](docs/images/survey-responses-1.png) · [sheet 2](docs/images/survey-responses-2.png) · [sheet 3](docs/images/survey-responses-3.png).

One contaminated bag can get a whole batch rejected by the recycler, and the rest goes to landfill. Studies at other Mexican universities show the same pattern: at UABC Mexicali and UNAM, **over 65% of campus waste is recoverable but less than 15% actually gets recycled**, mostly because of mixing at the bin.

**The idea:** more signage and campaigns don't fix confusion and hurry. So **take the sorting decision away from the user** and let the bin make it.

## What it does

1. You place an item on the opening at the top of the bin.
2. A camera sees it, and a YOLO model running on a Raspberry Pi 4 classifies it as **paper, cardboard, metal or plastic**.
3. The category is sent over Wi-Fi to an ESP32. The ESP32 rotates a 4-compartment carousel under the lid and uses a closed-loop PID controller with an absolute encoder to stop at the right angle.
4. Only once the carousel is aligned does a servo open the trapdoor, and the item drops into its compartment.
5. The trapdoor closes and the bin is ready for the next item.

A web dashboard shows:
- the live camera feed with detection boxes and confidence,
- the ESP32 status (`connected` / `idle` / `moving`),
- background calibration,
- sample capture for growing the dataset,
- manual controls.

## How it works

| 1. Drop it | 2. The AI recognizes it | 3. It lands in the right compartment |
|:---:|:---:|:---:|
| <img src="docs/images/prototype-bottle-on-trapdoor.jpg" width="280" alt="A plastic bottle placed on the trapdoor under the camera"> | <img src="docs/images/dashboard-plastic-detection.jpg" width="280" alt="Dashboard detecting plastic with 85% confidence"> | <img src="docs/images/compartments-after-sorting.jpg" width="280" alt="The four compartments inside the bin after sorting"> |
| A plastic bottle sits on the trapdoor, right under the camera. | The dashboard shows what the camera sees. The AI draws a green box and labels the item **PLASTIC 85%**. | Inside the bin there are four compartments. Each item ended up in its own. |

**The system at a glance**


```mermaid
flowchart LR
    subgraph Vision["Vision unit · Raspberry Pi 4"]
        CAM["USB webcam"] -->|frames| YOLO["YOLO detector<br/>paper · cardboard · metal · plastic"]
        YOLO --> WEB["Web dashboard<br/>live preview · boxes · status<br/>background calibration"]
    end

    WEB -->|"category (1–4)<br/>over Wi-Fi"| ESP

    subgraph Control["Control unit · ESP32"]
        ESP["ESP32<br/>target angle + PID"] -->|PWM| SPARK["REV Spark MAX"]
        SPARK --> MOTOR["Mini CIM motor<br/>+ 20:1 gearbox"]
        MOTOR --> CAR["4-compartment<br/>carousel"]
        ENC["REV Through Bore<br/>Encoder (0–359°)"] -->|absolute angle| ESP
        CAR -.-> ENC
        ESP -->|"PWM (only when aligned)"| SERVO["Servo"] --> LID["Trapdoor"]
    end
```

**One cycle, step by step**

```mermaid
flowchart TD
    A["1 · You drop an item on the trapdoor"] --> B["2 · The camera takes a picture<br/>and the AI decides: plastic"]
    B --> C["3 · The Raspberry Pi tells the ESP32<br/>over Wi-Fi: go to plastic"]
    C --> D["4 · The carousel turns until the plastic<br/>compartment is under the trapdoor"]
    D --> E{"5 · Encoder check:<br/>are we exactly there?"}
    E -- "Not yet: correct the motor (PID)" --> D
    E -- "Yes" --> F["6 · The trapdoor opens<br/>and the item falls in"]
    F --> G["7 · The trapdoor closes.<br/>Ready for the next item"]
```

### Design decisions

| Decision | Why |
|---|---|
| **Rotate the bins, not the item.** One trapdoor and a carousel underneath it. | A single drop point is simpler and more reliable than chutes or sorting arms. Only one actuator touches the waste. |
| **Absolute encoder + PID** instead of timed rotation | The carousel's load changes as compartments fill up. Closed-loop control still lands at the right angle, and the absolute encoder knows where it is after a power cycle. |
| **Trapdoor interlock** | The servo only opens once the carousel reports it is aligned, so an item can never fall between compartments. |
| **Pi for vision, ESP32 for motion** | The neural network runs on hardware that can handle it. The real-time control loop runs on a microcontroller that never stalls on inference. |
| **Wi-Fi link instead of USB serial** | The first version used USB serial, but the old power supply browned out under motor load and kept dropping the link. A wireless link isolated the two units electrically. |
| **Background calibration** | The dashboard captures the empty opening so the model doesn't detect the lid or shadows as trash. |
| **Drawer-style removable lid** | The lid slides in and out on rails like a drawer, so the electronics are reachable in seconds for maintenance. |
| **Lift-out bin body** | The compartments come out easily, so changing the bags takes no tools. Cleaning staff can empty it like any other bin. |
| **Glass dropped from the class list** | Clear glass was too hard to detect reliably. Plastic bottles have a much more recognizable shape. |

### How it evolved

| | v1 | v2 (current) |
|---|---|---|
| Hardware | ESP32-CAM | Raspberry Pi 4 + USB webcam |
| Model | Edge Impulse classifier | YOLO object detector |
| Cycle time | ~30 s (very low frame rate on the ESP32-CAM) | 5–15 s |
| Accuracy | ~50% in tests (low camera quality) | 3 of 4 classes sorted correctly (see below) |

v1 proved the concept but was too slow and too inaccurate to use. Moving inference to a Pi 4 with a better camera was the biggest improvement in the project.

## Results

The physical prototype was tested end to end with real waste: detection, rotation, trapdoor and drop.

| Item | Detected as | Model confidence | Landed in correct bin? |
|---|---|---|---|
| Paper | Paper | 75% | ✅ |
| Plastic bottle | Plastic | 85–99% (across runs) | ✅ |
| Metal can | Metal | 81% | ✅ |
| Cardboard | Cardboard | ~30% | ❌ too low to trust |

- **Cycle time:** 5–15 s from detection to the item dropping. It depends on detection time and how fast the PID settles.
- **Main failure modes found:**
  - Cardboard is under-represented in the training data.
  - Strong direct sunlight makes paper show up as a white glare.

  Both are covered in [What's next](#whats-next).
- Confidence is the model's score for a single detection, not an accuracy rate. A proper accuracy benchmark is defined in [How success is measured](#how-success-is-measured).

These are early results from a small test, reported as measured.

## How success is measured

The goal is a cleaner recycling stream, not just a correct classification. Planned metrics for a campus pilot:

| Metric | How it's measured | Target |
|---|---|---|
| **Contamination rate** of the recyclable stream | Weekly waste audit: weigh what's in each compartment and what's in the wrong one. Compare with a regular Recicali bin in the same spot. | **≤ 15%** by weight |
| **Sorting accuracy** | 200-item benchmark: 50 per class, mixed lighting | **≥ 85%** |
| **Cycle time** | Detection → trapdoor closed | **< 5 s** |
| **Diverted material** | kg/week of clean paper, cardboard, metal and plastic delivered to the recycler | Tracked weekly |
| **Reliability** | Consecutive cycles without a fault | Tracked |

Baseline from the survey: **54%** of students don't sort correctly. A sorting bin removes the human decision from the loop entirely.

## Hardware

Full bill of materials: [`hardware/BOM.md`](hardware/BOM.md) · ESP32 wiring: [`hardware/esp32-schematic.png`](hardware/esp32-schematic.png)

| Part | Role |
|---|---|
| Raspberry Pi 4 | Runs the YOLO model and the web dashboard |
| Microsoft USB webcam | Looks down at the drop opening |
| ESP32 dev board | Carousel control loop, trapdoor, Wi-Fi endpoint |
| REV Spark MAX | Motor controller (PWM input from the ESP32) |
| Mini CIM + 20:1 reduction | Rotates the carousel. More torque and finer position control. |
| REV Through Bore Encoder | Absolute angle of the carousel (0–359°) |
| ~10 kg·cm servo | Opens and closes the trapdoor |
| Large plastic planter + wooden base | Body of the bin, with 4 compartments inside |

## Repository layout

```
SortDrop/
├── vision/              # Raspberry Pi: YOLO inference + web dashboard
├── firmware/
│   └── esp32-carousel/  # ESP32: Wi-Fi endpoint, PID carousel control, servo trapdoor
├── model/               # Trained YOLO weights (.pt) + class list
├── hardware/            # Bill of materials, schematic
└── docs/                # Problem research, survey data, images
```

## How to run it

Step-by-step setup to rebuild and run SortDrop from this repository.

> The `vision/` and `firmware/` source files are being added to this repository.

### 1. Vision unit (Raspberry Pi 4)

```bash
git clone https://github.com/PacoKas/SortDrop.git
cd SortDrop/vision
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Set the ESP32's IP address in the config, then start the dashboard:

```bash
python app.py
```

Open `http://<raspberry-pi-ip>:5000` from any device on the same network.

### 2. Control unit (ESP32)

1. Install the [Arduino IDE](https://www.arduino.cc/en/software) and the ESP32 board package.
2. Open `firmware/esp32-carousel/esp32-carousel.ino`.
3. Set your Wi-Fi SSID and password.
4. Flash the board.
5. Note the IP address it prints on the serial monitor and enter it in the vision config.

### 3. Calibrate

1. With the opening empty, press **Calibrate background** in the dashboard.
2. Check that each compartment's angle lines up under the trapdoor, and adjust the angles in the firmware if needed.
3. Place an item and press **Classify**.

> ⚠️ **Power:** give the motor/Spark MAX its own supply. Sharing one weak supply between the motor and the logic caused brownouts in testing.

## What's next

Planned improvements, in order of priority:

- [ ] **Fully automatic trigger.** Detect when an item is placed and has stayed still, instead of pressing *Classify*.
- [ ] **Better cardboard and lighting robustness.** More cardboard samples (the dashboard already captures them), brightness and glare augmentation, and an LED ring under a hood so sunlight stops mattering.
- [ ] **Cycle time under 5 s.** Retune the PID and pick the shortest rotation direction.
- [ ] **Single power design with a proper supply**, replacing the laptop-USB workaround.
- [ ] **Custom PCB** that combines the ESP32, servo and encoder headers, the motor-controller signal and power regulation on one board.
- [ ] **Fill-level and item logging** per compartment, so the contamination and diverted-kg metrics are collected automatically.
- [ ] **Campus pilot.** One unit in a high-traffic area (cafeteria) for two weeks, compared against a regular bin using the metrics above.

## Demo

🎥 **Demo video (2–3 min):** *coming soon*

### Raw test recordings

Unedited clips of the real prototype (no audio), recorded during testing. In these tests, classification is triggered manually from the dashboard so each step can be checked. GitHub can't preview video files this size, so the links download the MP4.

| Clip | What you'll see |
|---|---|
| ▶️ [**Metal + plastic test**](https://github.com/PacoKas/SortDrop/raw/main/docs/videos/test-metal-plastic.mp4) (1:12) | A can and a plastic bottle detected (*PLASTIC 85%* on the dashboard, 0:42), the carousel rotating (0:18), the trapdoor dropping each item, and the compartments opened at the end (1:01) |
| ▶️ [**Paper test**](https://github.com/PacoKas/SortDrop/raw/main/docs/videos/test-paper.mp4) (0:38) | Paper detected on the dashboard (0:05), dropped through the trapdoor (0:18), and shown inside its compartment (0:30) |

## License

[MIT](LICENSE)

---

<sub>Started as a first-year engineering design project at CETYS Universidad, Mexicali. Vision, classification, dashboard and Pi↔ESP32 communication by [@PacoKas](https://github.com/PacoKas).</sub>
