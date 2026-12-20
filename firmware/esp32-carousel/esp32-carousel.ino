#include <ESP32Servo.h>
#include "driver/mcpwm_cap.h"
#include "esp_timer.h"
#include <Preferences.h>
#include "esp_attr.h"

#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_system.h>
#include <atomic>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>


// Historial en flash: solo escribe al arrancar o al borrar con C.
// Las etapas se marcan en RAM RTC, sin escrituras flash durante el movimiento.
struct DiagnosticBoot {
  uint32_t number;
  uint32_t reason;
  uint32_t previousStage;
  uint32_t previousCommand;
  uint32_t previousMillis;
};
struct DiagnosticHistory {
  uint32_t version;
  uint32_t total;
  uint32_t count;
  DiagnosticBoot entries[12];
};
struct DiagnosticRTC {
  uint32_t magic;
  uint32_t stage;
  uint32_t command;
  uint32_t timestamp;
};
RTC_NOINIT_ATTR DiagnosticRTC diagnosticRTC;
DiagnosticHistory diagnosticHistory = {};
Preferences diagnosticPreferences;
bool diagnosticAvailable = false;
const uint32_t DIAGNOSTIC_MAGIC = 0xD1A60001;

void markDiagnostic(uint32_t stage, uint32_t command = 0);
void markDiagnostic(uint32_t stage, uint32_t command) {
  diagnosticRTC.magic = DIAGNOSTIC_MAGIC;
  diagnosticRTC.stage = stage;
  if (command) diagnosticRTC.command = command;
  diagnosticRTC.timestamp = millis();
}

void printDiagnosticHistory() {
  Serial.println("=== HISTORIAL CONTROLADOR ===");
  Serial.println("Motivos: 1=encendido, 2=reset externo, 3=software, 4=panic, 5/6/7=watchdog, 9=brownout");
  Serial.println("Etapas: 0=no disponible, 1=arranque, 2=listo, 3=movimiento, 4=llegada, 5=servo90, 6=servo0, 7=fallo");
  for (uint32_t i=0; i<diagnosticHistory.count; ++i) {
    Serial.printf("BOOT %lu | motivo=%lu | etapa_anterior=%lu | orden=%lu | tiempo_anterior_ms=%lu\n",
      (unsigned long)diagnosticHistory.entries[i].number,
      (unsigned long)diagnosticHistory.entries[i].reason,
      (unsigned long)diagnosticHistory.entries[i].previousStage,
      (unsigned long)diagnosticHistory.entries[i].previousCommand,
      (unsigned long)diagnosticHistory.entries[i].previousMillis);
  }
  Serial.printf("ACTUAL | etapa=%lu | orden=%lu | tiempo_ms=%lu\n",
    (unsigned long)diagnosticRTC.stage, (unsigned long)diagnosticRTC.command,
    (unsigned long)diagnosticRTC.timestamp);
  Serial.println("=== FIN HISTORIAL ===");
}

void beginDiagnostics() {
  esp_reset_reason_t reason = esp_reset_reason();
  // Un encendido/reset externo puede perder RTC: no atribuirle una etapa vieja.
  bool retained = diagnosticRTC.magic == DIAGNOSTIC_MAGIC &&
      reason != ESP_RST_POWERON && reason != ESP_RST_EXT;
  DiagnosticBoot boot = {0, uint32_t(reason),
    retained ? diagnosticRTC.stage : 0,
    retained ? diagnosticRTC.command : 0,
    retained ? diagnosticRTC.timestamp : 0};
  diagnosticAvailable = diagnosticPreferences.begin("eco-diag", false);
  if (diagnosticAvailable) {
    if (diagnosticPreferences.getBytesLength("boots") == sizeof(diagnosticHistory))
      diagnosticPreferences.getBytes("boots", &diagnosticHistory, sizeof(diagnosticHistory));
    if (diagnosticHistory.version != 1 || diagnosticHistory.count > 12) {
      diagnosticHistory = {};
      diagnosticHistory.version = 1;
    }
    boot.number = ++diagnosticHistory.total;
    if (diagnosticHistory.count == 12) {
      memmove(&diagnosticHistory.entries[0], &diagnosticHistory.entries[1],
          11 * sizeof(DiagnosticBoot));
      diagnosticHistory.count = 11;
    }
    diagnosticHistory.entries[diagnosticHistory.count++] = boot;
    if (diagnosticPreferences.putBytes("boots", &diagnosticHistory, sizeof(diagnosticHistory)) != sizeof(diagnosticHistory))
      Serial.println("ERROR: historial no guardado en flash");
  } else Serial.println("ERROR: memoria de diagnostico no disponible");
  diagnosticRTC = {DIAGNOSTIC_MAGIC, 1, 0, millis()};
  printDiagnosticHistory();
  Serial.println("D muestra historial. C lo borra solo estando LISTO o en FALLO.");
}

void clearDiagnostics() {
  diagnosticHistory = {};
  diagnosticHistory.version = 1;
  if (diagnosticAvailable && diagnosticPreferences.putBytes("boots", &diagnosticHistory, sizeof(diagnosticHistory)) == sizeof(diagnosticHistory))
    Serial.println("HISTORIAL BORRADO: listo para prueba sin USB");
  else Serial.println("ERROR al borrar historial");
}

// Prueba con dos placas: broadcast evita configurar direcciones MAC.
const uint8_t RADIO_CHANNEL = 1;
const uint8_t RADIO_BROADCAST[6] = {255,255,255,255,255,255};
struct __attribute__((packed)) RadioPacket {
  uint32_t magic;
  uint32_t session;
  uint32_t sequence;
  uint8_t type;    // 1: orden, 2: respuesta.
  uint8_t command; // 1..4.
  uint8_t status;  // 1: aceptada, 2: ocupado/fallo.
};
const uint32_t RADIO_MAGIC = 0x45434F31;
QueueHandle_t radioQueue = nullptr;
bool radioReady = false;
std::atomic<bool> radioAccepting{false};

void onRadioReceive(const esp_now_recv_info_t *, const uint8_t *data, int length) {
  if (!radioQueue || length != sizeof(RadioPacket)) return;
  RadioPacket packet;
  memcpy(&packet, data, sizeof(packet));
  if (packet.magic != RADIO_MAGIC || packet.command < 1 || packet.command > 4) return;
  if (packet.type == 1) packet.status = radioAccepting.load() ? 1 : 2;
  // La tarea WiFi solo deposita datos; el motor se controla desde loop().
  xQueueSend(radioQueue, &packet, 0);
}

bool startRadio() {
  radioQueue = xQueueCreate(8, sizeof(RadioPacket));
  if (!radioQueue || esp_now_init() != ESP_OK) return false;
  if (esp_now_register_recv_cb(onRadioReceive) != ESP_OK) return false;
  esp_now_peer_info_t peer = {};
  memcpy(peer.peer_addr, RADIO_BROADCAST, 6);
  peer.channel = 0; // Canal actual de la zona Wi-Fi.
  peer.ifidx = WIFI_IF_STA;
  peer.encrypt = false;
  return esp_now_add_peer(&peer) == ESP_OK;
}

#define ENCODER_PIN 27

// LECTURA DEL ENCODER: captura de flancos por hardware.
static mcpwm_cap_timer_handle_t encoderTimer;
static mcpwm_cap_channel_handle_t encoderRiseChannel, encoderFallChannel;
static uint32_t encoderHz = 0;
static portMUX_TYPE encoderMux = portMUX_INITIALIZER_UNLOCKED;
static volatile uint32_t encoderRiseTicks = 0, encoderPeriodTicks = 0;
static volatile uint32_t encoderHighTicks = 0, encoderSamplePeriod = 0;
static volatile bool encoderHasRise = false, encoderHasSample = false;
static volatile int64_t encoderSampleTime = 0;
static volatile uint32_t encoderRiseCount = 0, encoderFallCount = 0;
static volatile int32_t encoderLastWidth = 0;
static volatile int64_t encoderRiseTime = 0, encoderFallTime = 0;

static bool encoderCaptureEvent(mcpwm_cap_channel_handle_t channel,
    const mcpwm_capture_event_data_t *event, void *userData);

static bool encoderCaptureEvent(mcpwm_cap_channel_handle_t channel,
  const mcpwm_capture_event_data_t *event, void *) {
  portENTER_CRITICAL_ISR(&encoderMux);
  if (channel == encoderRiseChannel) {
    ++encoderRiseCount;
    encoderRiseTime = esp_timer_get_time();
    if (encoderHasRise) encoderPeriodTicks = event->cap_value - encoderRiseTicks;
    encoderRiseTicks = event->cap_value;
    encoderHasRise = true;
  }
  else {
    ++encoderFallCount;
    encoderFallTime = esp_timer_get_time();
    if (encoderHasRise && encoderPeriodTicks != 0) {
      int32_t width = int32_t(event->cap_value - encoderRiseTicks);
      if (width < 0) width += encoderPeriodTicks;
      encoderLastWidth = width;
      uint32_t period = encoderPeriodTicks;
      if (uint64_t(period) * 1000000 >= uint64_t(encoderHz) * 950 &&
        uint64_t(period) * 1000000 <= uint64_t(encoderHz) * 1100 &&
        width > 0 && uint32_t(width) < period) {
        encoderHighTicks = width;
        encoderSamplePeriod = period;
        encoderSampleTime = esp_timer_get_time();
        encoderHasSample = true;
      }
    }
  }
  portEXIT_CRITICAL_ISR(&encoderMux);
  return false;
}

static void printEncoderDiagnostics() {
  portENTER_CRITICAL(&encoderMux);
  uint32_t rises = encoderRiseCount, falls = encoderFallCount;
  uint32_t period = encoderPeriodTicks;
  int32_t width = encoderLastWidth;
  int64_t riseTime = encoderRiseTime, fallTime = encoderFallTime;
  int64_t sampleTime = encoderSampleTime;
  portEXIT_CRITICAL(&encoderMux);
  int64_t now = esp_timer_get_time();
  Serial.printf("ENC HW | nivel=%d | subidas=%lu | bajadas=%lu | periodo_us=%.3f | alto_us=%.3f | edad_subida_ms=%lld | edad_bajada_ms=%lld | edad_valida_ms=%lld\n",
    digitalRead(ENCODER_PIN), (unsigned long)rises, (unsigned long)falls,
    double(period) * 1000000.0 / encoderHz,
    double(width) * 1000000.0 / encoderHz,
    (long long)((now-riseTime)/1000), (long long)((now-fallTime)/1000),
    (long long)((now-sampleTime)/1000));
}

static bool initEncoderCapture(int pin) {
  mcpwm_capture_timer_config_t timer = {};
  timer.group_id = 0;
  timer.clk_src = MCPWM_CAPTURE_CLK_SRC_DEFAULT;
  if (mcpwm_new_capture_timer(&timer, &encoderTimer) != ESP_OK) return false;
  if (mcpwm_capture_timer_get_resolution(encoderTimer, &encoderHz) != ESP_OK) return false;
  mcpwm_capture_channel_config_t config = {};
  config.gpio_num = pin;
  config.prescale = 1;
  config.intr_priority = 3;
  config.flags.pos_edge = true;
  if (mcpwm_new_capture_channel(encoderTimer, &config, &encoderRiseChannel) != ESP_OK) return false;
  config.flags.pos_edge = false;
  config.flags.neg_edge = true;
  if (mcpwm_new_capture_channel(encoderTimer, &config, &encoderFallChannel) != ESP_OK) return false;
  mcpwm_capture_event_callbacks_t callbacks = {};
  callbacks.on_cap = encoderCaptureEvent;
  if (mcpwm_capture_channel_register_event_callbacks(encoderRiseChannel, &callbacks, nullptr) != ESP_OK ||
    mcpwm_capture_channel_register_event_callbacks(encoderFallChannel, &callbacks, nullptr) != ESP_OK ||
    mcpwm_capture_channel_enable(encoderRiseChannel) != ESP_OK ||
    mcpwm_capture_channel_enable(encoderFallChannel) != ESP_OK ||
    mcpwm_capture_timer_enable(encoderTimer) != ESP_OK ||
    mcpwm_capture_timer_start(encoderTimer) != ESP_OK) return false;
  return true;
}

static float readCapturedEncoder() {
  portENTER_CRITICAL(&encoderMux);
  bool valid = encoderHasSample;
  uint32_t high = encoderHighTicks, period = encoderSamplePeriod;
  int64_t timestamp = encoderSampleTime;
  portEXIT_CRITICAL(&encoderMux);
  if (!valid || !period || esp_timer_get_time() - timestamp > 20000) return -1;
  float normalizedHigh = float(high) * 1025.0f / float(period);
  if (normalizedHigh < 0.3f || normalizedHigh > 1024.7f) return -1;
  return constrain((normalizedHigh - 1.0f) * 360.0f / 1023.0f, 0.0f, 359.999f);
}
#define SPARK_PIN   26

// MOTOR Y COMPUERTA
Servo spark;
Servo gateServo;
const int SERVO_PIN = 4;
// 1 grado cada 20 ms: unos 1.8 s por recorrido completo.
const int SERVO_STEP_DEG = 1;
const unsigned long SERVO_STEP_MS = 20;
int gateAngle = 0;
unsigned long gateStepSince = 0;

bool stepGateToward(int destination, unsigned long now) {
  if (gateAngle == destination) return true;
  if (now - gateStepSince < SERVO_STEP_MS) return false;
  gateStepSince = now;
  gateAngle += destination > gateAngle ? SERVO_STEP_DEG : -SERVO_STEP_DEG;
  gateAngle = destination > gateAngle ? min(gateAngle, destination) : max(gateAngle, destination);
  gateServo.write(gateAngle);
  return gateAngle == destination;
}

// AJUSTES DEL CONTROL (conservados del programa probado).
float Kp = 0.025;
float Ki = 0.01;
float Kd = 0.0015;
const float VELOCITY_FILTER_SECONDS = 0.08f;
const float INTEGRAL_ZONE_DEG = 8.0f;
const float MAX_INTEGRAL_OUTPUT = 0.08f;
const float MIN_APPROACH_OUTPUT = 0.12f;
const float MIN_START_OUTPUT = 0.18f;
float filteredVelocity = 0;
float controlDt = 0.01f;
float stalledHelp = 0;
float stalledSeconds = 0;
int stalledDirection = 0;
const float STALLED_HELP_MAX = 0.30f;
const float STALLED_HELP_RISE = 0.10f;
float motionPreviousError = 0;
bool motionVelocityReady = false;
float target = 0.0;
float integral = 0.0;
const float tolerance = 1.0;
const float MAX_OUTPUT = 0.35;
const float POWER_RISE_PER_SECOND = 2.00;
const unsigned long REVERSE_NEUTRAL_MS = 40;
float appliedOutput = 0.0;
int lastDirection = 0;
unsigned long lastOutputTime = 0;
unsigned long reverseStart = 0;
bool waitingReverse = false;
bool outputLimited = false;
unsigned long previousTime = 0;
float readEncoder() {
  return readCapturedEncoder();
}

// Error circular: selecciona el trayecto corto entre angulos.
float calculateError(float targetAngle,
  float currentAngle) {
  float e = targetAngle - currentAngle;
  if (e > 180.0)
    e -= 360.0;
  if (e < -180.0)
    e += 360.0;
  return e;
}

// Mando limitado, subida gradual y pausa antes de invertir.
void setMotor(float output) {
  output = constrain(output,
    -MAX_OUTPUT,
    MAX_OUTPUT);
  unsigned long now = micros();
  float dtOutput = lastOutputTime == 0 ? 0.0f :
  constrain((now - lastOutputTime) / 1000000.0f, 0.0f, 0.020f);
  lastOutputTime = now;
  outputLimited = false;
  if (output == 0.0f) {
    appliedOutput = 0;
    spark.writeMicroseconds(1500);
    return;
  }
  int direction = output > 0 ? 1 : -1;
  if (lastDirection != 0 && direction != lastDirection) {
    appliedOutput = 0;
    reverseStart = millis();
    waitingReverse = true;
  }
  lastDirection = direction;
  if (waitingReverse && millis() - reverseStart < REVERSE_NEUTRAL_MS) {
    outputLimited = true;
    spark.writeMicroseconds(1500);
    return;
  }
  waitingReverse = false;
  float magnitude = abs(output);
  float nextMagnitude = magnitude;
  if (magnitude > abs(appliedOutput)) {
    nextMagnitude = min(magnitude, abs(appliedOutput) + POWER_RISE_PER_SECOND * dtOutput);
  }
  appliedOutput = direction * nextMagnitude;
  outputLimited = nextMagnitude + 0.0001f < magnitude;
  output = appliedOutput;
  int pulse =
  1500 + (output * 500.0);
  spark.writeMicroseconds(pulse);
}

// ESTADOS Y TIEMPOS DE LA SECUENCIA
enum class State { STARTUP_WAIT, STARTUP_TURN, IDLE, POSITIONING,
  SERVO_DELAY, SERVO_RAMP_OPEN, SERVO_OPEN, SERVO_RAMP_CLOSE, FAULT };
State state = State::STARTUP_WAIT;
unsigned long stateSince = 0;
unsigned long movementSince = 0;
unsigned long lastValidSince = 0;
unsigned long lastDiagnostic = 0;
bool servoInTolerance = false;
unsigned long servoToleranceSince = 0;
float lastStartupAngle = 0;
float startupPosition = 0;
float startupInitial = 0;
float startupDestination = 0;
const unsigned long ENCODER_TIMEOUT_MS = 1500;
const unsigned long MOVEMENT_TIMEOUT_MS = 45000;

// Reinicia integral y ayuda; conserva el filtro de velocidad.
void resetPID() {
  stalledHelp = 0;
  stalledSeconds = 0;
  stalledDirection = 0;
  integral = 0;
  previousTime = micros();
}

void stopWithFault(const char *reason) {
  markDiagnostic(7);
  setMotor(0);
  gateServo.write(0); gateAngle = 0;
  resetPID();
  state = State::FAULT; radioAccepting.store(false);
  Serial.print("DETENIDO: "); Serial.println(reason);
  Serial.println("Revisa el mecanismo. R reinicia la prueba de arranque.");
}

void beginStartup() {
  markDiagnostic(1);
  setMotor(0);
  gateServo.write(0); gateAngle = 0;
  resetPID();
  motionVelocityReady = false;
  state = State::STARTUP_WAIT; radioAccepting.store(false);
  stateSince = millis();
  lastValidSince = millis();
  Serial.println("ARRANQUE: esperando encoder para vuelta completa hasta 0 grados");
}

// Velocidad estimada y filtrada a partir del encoder.
void updateMotionVelocity(float e) {
  unsigned long now = micros();
  float dt = (now - previousTime) / 1000000.0f;
  previousTime = now;
  if (!motionVelocityReady || dt <= 0 || dt > 0.10f) {
    filteredVelocity = 0;
    motionVelocityReady = true;
    controlDt = 0.01f;
  } else {
    float velocity = -calculateError(e, motionPreviousError) / dt;
    float alpha = dt / (VELOCITY_FILTER_SECONDS + dt);
    filteredVelocity += alpha * (velocity - filteredVelocity);
    controlDt = dt;
  }
  motionPreviousError = e;
}

// PID con frenado en neutro y ayuda progresiva si esta detenido.
void applyPID(float e) {
  float dt = controlDt;
  if (e * integral < 0 || abs(e) > INTEGRAL_ZONE_DEG) integral = 0;
  float integralBeforeStep = integral;
  float candidate = constrain(integral + e * dt,
    -MAX_INTEGRAL_OUTPUT / Ki, MAX_INTEGRAL_OUTPUT / Ki);
  float desired = Kp * e + Ki * candidate - Kd * filteredVelocity;
  int direction = e > 0 ? 1 : -1;
  if (desired * direction <= 0) desired = 0;
  if (direction != stalledDirection) {
    stalledHelp = 0;
    stalledSeconds = 0;
    stalledDirection = direction;
  }
  if (abs(filteredVelocity) < 2.0f) {
    stalledSeconds += dt;
    if (stalledSeconds > 0.20f)
      stalledHelp = min(STALLED_HELP_MAX,
      max(stalledHelp, MIN_START_OUTPUT) + STALLED_HELP_RISE * dt);
  } else {
    stalledSeconds = 0;
    stalledHelp = 0;
  }
  if (abs(filteredVelocity) < 6.0f && desired * direction > 0) {
    float floor = abs(e) > 3.0f && abs(filteredVelocity) < 2.0f
    ? MIN_START_OUTPUT : MIN_APPROACH_OUTPUT;
    desired = direction * max(abs(desired), max(floor, stalledHelp));
  }
  float output = constrain(desired, -MAX_OUTPUT, MAX_OUTPUT);
  setMotor(output);
  if (!outputLimited && abs(desired) < MAX_OUTPUT && abs(e) <= INTEGRAL_ZONE_DEG)
    integral = candidate;
  else integral = integralBeforeStep;
}

// 1..4: destinos; S: parada; R: reinicio desde fallo.
bool acceptPositionCommand(uint8_t command) {
  if (command < 1 || command > 4 || state != State::IDLE) return false;
    markDiagnostic(3, command);
    target = (command - 1) * 90.0f;
    servoInTolerance = false;
    resetPID();
    movementSince = millis();
    lastValidSince = millis();
    motionVelocityReady = false;
    state = State::POSITIONING; radioAccepting.store(false);
    Serial.printf("TARGET -> %.0f grados\n", target);
  return true;
}

#include "motor_web.h"

uint32_t lastRadioSession = 0, lastRadioSequence = 0;
bool lastRadioAccepted = false, haveRadioCommand = false;
void handleRadioCommands() {
  RadioPacket packet;
  while (radioQueue && xQueueReceive(radioQueue, &packet, 0) == pdTRUE) {
    if (packet.type != 1) continue;
    bool duplicate = haveRadioCommand && packet.session == lastRadioSession && packet.sequence == lastRadioSequence;
    bool accepted = duplicate ? lastRadioAccepted : (packet.status == 1 && acceptPositionCommand(packet.command));
    if (!duplicate) {
      lastRadioSession = packet.session;
      lastRadioSequence = packet.sequence;
      lastRadioAccepted = accepted;
      haveRadioCommand = true;
    }
    Serial.printf("ESP-NOW recibido %u: %s\n", packet.command, accepted ? "ACEPTADO" : "OCUPADO O EN FALLO: ignorado");
    packet.type = 2;
    packet.status = accepted ? 1 : 2;
    esp_now_send(RADIO_BROADCAST, reinterpret_cast<const uint8_t *>(&packet), sizeof(packet));
  }
}

void handleCommands() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r' || c == '\n' || c == ' ') continue;
    if (c == 'd' || c == 'D') { printDiagnosticHistory(); continue; }
    if (c == 'c' || c == 'C') {
      if (state == State::IDLE || state == State::FAULT) clearDiagnostics();
      else Serial.println("Espera LISTO para borrar historial");
      continue;
    }
    if (c == 's' || c == 'S') {
      stopWithFault("parada manual"); continue;
    }
    if ((c == 'r' || c == 'R') && state == State::FAULT) {
      beginStartup(); continue;
    }
    if (c < '1' || c > '4') continue;
    if (state != State::IDLE) {
      Serial.println("OCUPADO: orden ignorada; espera LISTO"); continue;
    }
    acceptPositionCommand(c - '0');
  }
}

// Inicializa hardware y comienza el recorrido hasta cero.
void setup() {
  Serial.begin(115200);
  Serial.printf("ARRANQUE CONTROLADOR | motivo_reset=%d\n", int(esp_reset_reason()));
  pinMode(ENCODER_PIN, INPUT);
  spark.setPeriodHertz(50);
  spark.attach(SPARK_PIN, 1000, 2000);
  setMotor(0);
  gateServo.setPeriodHertz(50);
  gateServo.attach(SERVO_PIN);
  gateServo.write(0); gateAngle = 0;
  beginDiagnostics();
  delay(1000);
  if (!initEncoderCapture(ENCODER_PIN)) {
    stopWithFault("no se pudo iniciar captura hardware del encoder");
    return;
  }
  Serial.println("CONTROL PASO 2: ayuda progresiva v2");
  Serial.println("1=0 | 2=90 | 3=180 | 4=270 | S=parada");
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  esp_err_t channelResult = esp_wifi_set_channel(RADIO_CHANNEL, WIFI_SECOND_CHAN_NONE);
  radioReady = channelResult == ESP_OK && startRadio();
  Serial.println(radioReady ? "ESP-NOW listo en el canal Wi-Fi actual" : "ERROR al iniciar ESP-NOW; serial sigue disponible");
  startWebMotor();
  beginStartup();
}

// Coordina movimiento, confirmacion de llegada y compuerta.
void loop() {
  handleCommands();
  handleRadioCommands();
  handleWebMotor();
  unsigned long now = millis();
  if (state == State::IDLE || state == State::FAULT) {
    setMotor(0);
    delay(10); return;
  }
  if (state == State::SERVO_DELAY || state == State::SERVO_RAMP_OPEN ||
      state == State::SERVO_OPEN || state == State::SERVO_RAMP_CLOSE) {
    // Motor del bote en neutro durante toda la compuerta. Sigue ocupado.
    setMotor(0);
    if (state == State::SERVO_DELAY && now - stateSince >= 500) {
      markDiagnostic(5);
      gateStepSince = now;
      state = State::SERVO_RAMP_OPEN; radioAccepting.store(false);
      Serial.println("SERVO -> abriendo suavemente");
    }
    else if (state == State::SERVO_RAMP_OPEN && stepGateToward(90, now)) {
      state = State::SERVO_OPEN; stateSince = now;
      Serial.println("SERVO -> 90 grados; espera de 2 segundos");
    }
    else if (state == State::SERVO_OPEN && now - stateSince >= 2000) {
      markDiagnostic(6);
      gateStepSince = now;
      state = State::SERVO_RAMP_CLOSE; radioAccepting.store(false);
      Serial.println("SERVO -> cerrando suavemente");
    }
    else if (state == State::SERVO_RAMP_CLOSE && stepGateToward(0, now)) {
      state = State::IDLE; radioAccepting.store(true);
      Serial.println("SERVO -> 0 grados | LISTO: esperando siguiente orden");
    }
    delay(10); return;
  }
  if (state == State::STARTUP_WAIT && now - stateSince >= ENCODER_TIMEOUT_MS) {
    stopWithFault("sin lectura inicial de encoder"); return;
  }
  if ((state == State::POSITIONING || state == State::STARTUP_TURN) &&
    now - movementSince >= MOVEMENT_TIMEOUT_MS) {
    stopWithFault("tiempo de movimiento agotado"); return;
  }
  float angle = readEncoder();
  if (angle < 0) {
    motionVelocityReady = false;
    if (state == State::POSITIONING) servoInTolerance = false;
    setMotor(0);
    resetPID();
    if (now - lastDiagnostic >= 1000) {
      Serial.println("ENCODER: lectura temporal ausente, motor en neutro");
      printEncoderDiagnostics();
      lastDiagnostic = now;
    }
    if (state != State::STARTUP_WAIT && now - lastValidSince >= ENCODER_TIMEOUT_MS)
      stopWithFault("encoder ausente durante 1.5 segundos");
    delay(10); return;
  }
  lastValidSince = now;
  if (state == State::STARTUP_WAIT) {
    lastStartupAngle = angle;
    startupPosition = angle;
    startupInitial = angle;
    float distanceToZero = angle <= 0.0001f ? 0 : 360.0f - angle;
    startupDestination = angle + 360.0f + distanceToZero;
    movementSince = now;
    state = State::STARTUP_TURN; radioAccepting.store(false);
    resetPID();
    Serial.printf("ARRANQUE: desde %.2f, recorrido previsto %.2f grados\n",
      angle, startupDestination - startupPosition);
  }
  float e;
  if (state == State::STARTUP_TURN) {
    float delta = calculateError(angle, lastStartupAngle);
    startupPosition += delta;
    lastStartupAngle = angle;
    if (abs(delta) > 60) {
      stopWithFault("salto anormal de encoder en arranque"); return;
    }
    e = startupDestination - startupPosition;
    if (startupPosition < startupInitial - 10) {
      stopWithFault("sentido inesperado en arranque"); return;
    }
  }
  else e = calculateError(target, angle);
  updateMotionVelocity(e);
  if (abs(e) <= tolerance) {
    setMotor(0);
    resetPID();
    if (state == State::STARTUP_TURN) {
      state = State::IDLE; radioAccepting.store(true); target = 0;
      markDiagnostic(2);
      Serial.println("ARRANQUE COMPLETO -> 0 grados | LISTO");
    }
    else {
      if (!servoInTolerance) {
        servoInTolerance = true;
        servoToleranceSince = millis();
      }
      if (millis() - servoToleranceSince < 1000) {
        delay(10); return;
      }
      servoInTolerance = false;
      markDiagnostic(4);
      state = State::SERVO_DELAY; radioAccepting.store(false); stateSince = now;
      Serial.printf("OBJETIVO ALCANZADO: %.2f grados; motor en neutro\n", angle);
    }
    delay(10); return;
  }
  if (state == State::POSITIONING) servoInTolerance = false;
  applyPID(e);
  if (now - lastDiagnostic >= 100) {
    Serial.printf("%s | Angulo: %.2f | Error: %.2f | Aplicada: %.3f | Vel: %.1f | I: %.3f | Ayuda: %.3f\n",
      state == State::STARTUP_TURN ? "ARRANQUE" : "POSICION", angle, e, appliedOutput, filteredVelocity, Ki * integral, stalledHelp);
    lastDiagnostic = now;
  }
  delay(10);
}
