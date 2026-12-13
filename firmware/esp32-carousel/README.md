# Control unit (ESP32)

1. Connects to Wi-Fi and waits for a category (1–4) from the vision unit.
2. Maps the category to a target carousel angle.
3. Drives the Mini CIM through the REV Spark MAX (PWM) and closes the loop on the
   REV Through Bore Encoder's absolute angle with a PID controller.
4. **Interlock:** opens the servo trapdoor only once the carousel has settled at the
   target angle, then closes it and reports `idle`.

Wiring: [`hardware/esp32-schematic.png`](../../hardware/esp32-schematic.png)
