# Control unit (ESP32)

| File | What it does |
|---|---|
| `esp32-carousel.ino` | Carousel control: encoder capture, PID, state machine, trapdoor servo, fault handling |
| `motor_web.h` | Wi-Fi + HTTP server (`/status`, `/move`) with shared key and one-time nonce, mDNS name `ecotecnia-motor` |
| `wifi_local.h` | Loads the private credentials from `wifi_privado.h` |
| `wifi_privado.example.h` | Template: copy it to `wifi_privado.h` (git-ignored) and fill in your values |

## How it works

1. **Startup.** The carousel does one full checked turn, goes to 0° (compartment 1) and enters `IDLE` (dashboard: *LISTO*).
2. **Command.** A move request with a valid key and nonce sets the target angle:
   compartment 1–4 → **0°, 90°, 180°, 270°**.
3. **PID.** The REV Through Bore Encoder's absolute (duty-cycle) signal is timed by the
   ESP32's MCPWM capture hardware. A PID loop (Kp 0.025, Ki 0.01, Kd 0.0015, output
   limited to 35%, ±1° tolerance) drives the Mini CIM through the Spark MAX.
4. **Interlock.** The servo opens the trapdoor only after the carousel has settled at
   the target, then closes it and returns to `IDLE`.
5. **Faults.** No encoder signal for 1.5 s or a move longer than 45 s stops the motor and
   closes the trapdoor (`FALLA`). The last stages are kept in RTC memory to diagnose resets.

Pins: servo **GPIO4**, Spark MAX PWM **GPIO26**, encoder **GPIO27**.
Wiring: [`hardware/esp32-schematic.png`](../../hardware/esp32-schematic.png)

The firmware also accepts `1`–`4` over the USB serial monitor (115200 baud), useful for testing without the Pi.

**ESP-NOW (test leftover):** the firmware also starts an ESP-NOW broadcast receiver from an
early two-board test. It accepts moves 1–4 without the key or nonce, so it should be
disabled before the bin is used in a public space.

## Build

1. Arduino IDE with the **esp32** board package (Espressif) and the **ESP32Servo** library.
2. Copy `wifi_privado.example.h` to `wifi_privado.h` and set your Wi-Fi and `WEB_KEY`.
3. Open `esp32-carousel.ino`, select your ESP32 board and upload.
