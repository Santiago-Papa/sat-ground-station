// Librerías: RTClib (Adafruit, necesita Adafruit BusIO) y Servo (viene con el IDE)
#include <Wire.h>
#include <RTClib.h>
#include <Servo.h>

// --- Configuración ---
const int LDR_PIN = A0;
const int SUN_THRESHOLD = 500;
const unsigned long PHYSICS_MS = 1000;
const float SAFE_ENTER_BATTERY = 20.0;
const int SAFE_LED_PIN = LED_BUILTIN;
const float SAFE_EXIT_BATTERY = 40.0;   // histéresis: entra <20, sale >40
const int CMD_BUF_SIZE = 64;
const bool DEBUG_SERIAL = false;     // true: texto + hex (Monitor). false: binario (Python)

// Protocolo (docs/protocol.md v1.2)
const uint8_t PROTO_VER = 1;
const uint8_t TYPE_TELEMETRY = 0x01;
const uint8_t TYPE_ACK = 0x11;
const uint8_t TYPE_NAK = 0x12;
const uint8_t TELEMETRY_LEN = 16;
const int FRAME_MAX = 2 + 3 + CMD_BUF_SIZE + 2;   // entra el ACK del comando más largo

// NUEVO v1.2: bits del campo flags
const uint8_t FLAG_IN_SUN = 0x01;
const uint8_t FLAG_RTC_OK = 0x02;       // timestamp en UTC y temperatura válida
const uint8_t FLAG_PANEL_AUTO = 0x04;

// NUEVO: RTC DS3231 (I2C: SDA 20, SCL 21)
const uint8_t RTC_ADDRESS = 0x68;
const float SAFE_ENTER_TEMP = 45.0;     // histéresis: entra >=45, sale <40
const float SAFE_EXIT_TEMP = 40.0;

// NUEVO: LEDs de frecuencia (comparten una resistencia: nunca dos prendidos a la vez)
// Orden HIGH, MEDIUM, LOW: verde (7), amarillo (6), rojo (5). SAFE fuerza LOW: rojo
const int RATE_LED_PINS[] = { 7, 6, 5 };
const unsigned long LED_FLASH_MS = 200;    // cuánto dura cada destello

// NUEVO: panel solar (servo)
const int SERVO_PIN = 9;
const int PANEL_MIN = 10;               // lejos de los topes mecánicos (0 y 180)
const int PANEL_MAX = 170;
const int PANEL_SUN_ANGLE = 90;         // AUTO al sol: de frente
const int PANEL_STOWED_ANGLE = 10;      // AUTO en eclipse: plegado
const unsigned long PANEL_STEP_MS = 20; // 1 grado cada 20 ms

// Modelo de energía (en % por segundo)
const float SOLAR_CHARGE = 5.0;   // lo que carga el panel de frente al sol
const float BASE_DRAIN = 1.0;     // consumo fijo (la placa encendida)
const float TX_COST = 2.0;        // % que cuesta cada transmisión

// Niveles de frecuencia de envío
enum RateLevel { RATE_HIGH, RATE_MEDIUM, RATE_LOW };
const unsigned long RATE_PERIOD_MS[] = { 1000, 2000, 5000 };
const char* RATE_NAMES[] = { "HIGH", "MEDIUM", "LOW" };

// --- Estado ---
float battery = 80.0;
int light = 0;
bool inSun = false;
RateLevel rate = RATE_MEDIUM;
unsigned long lastPhysics = 0;
unsigned long lastReport = 0;
enum Mode { MODE_NOMINAL, MODE_SAFE };
Mode mode = MODE_NOMINAL;
char cmdBuf[CMD_BUF_SIZE];
int cmdLen = 0;
bool cmdOverflow = false;
uint16_t seq = 0;
RTC_DS3231 rtc;
bool rtcOk = false;
uint32_t timestamp = 0;                 // UTC si rtcOk; si no, segundos desde el arranque
float temperature = 0.0;
Servo panelServo;
bool panelAuto = true;
int panelAngle = PANEL_SUN_ANGLE;       // dónde está ahora
int panelTarget = PANEL_SUN_ANGLE;      // a dónde tiene que ir
unsigned long lastPanelStep = 0;
bool ledOn = false;
unsigned long ledOnSince = 0;

// NUEVO: lee hora y temperatura. Si el RTC no responde, el satélite sigue con millis()
void readRtc() {
  Wire.beginTransmission(RTC_ADDRESS);
  bool present = Wire.endTransmission() == 0;      // 0 = alguien contestó en 0x68
  rtcOk = present && !rtc.lostPower();
  if (rtcOk) {
    timestamp = rtc.now().unixtime();              // segundos desde 1970, UTC
    temperature = rtc.getTemperature();
  } else {
    timestamp = millis() / 1000;
    temperature = 0.0;
  }
}

// NUEVO: en AUTO decide el ángulo según haya sol o no
void updatePanelTarget() {
  if (panelAuto) {
    panelTarget = inSun ? PANEL_SUN_ANGLE : PANEL_STOWED_ANGLE;
  }
}

// NUEVO: acerca el panel 1 grado al objetivo, sin bloquear
void stepPanel() {
  if (panelAngle == panelTarget) return;
  panelAngle += (panelTarget > panelAngle) ? 1 : -1;
  panelServo.write(panelAngle);
}

void updatePhysics() {
  light = analogRead(LDR_PIN);
  inSun = light > SUN_THRESHOLD;
  // el consumo depende de cuánto transmitimos
  float txPerSecond = 1000.0 / RATE_PERIOD_MS[rate];
  float consumption = BASE_DRAIN + TX_COST * txPerSecond;
  // el panel rinde el 100 % de frente (90 grados) y casi nada plegado
  float solar = inSun ? SOLAR_CHARGE * sin(radians(panelAngle)) : 0.0;
  battery += solar - consumption;
  battery = constrain(battery, 0.0, 100.0);
}

// CRC-16/CCITT-FALSE (ver docs/protocol.md, sección 2)
uint16_t crc16(const uint8_t* data, int len) {
  uint16_t crc = 0xFFFF;
  for (int i = 0; i < len; i++) {
    crc ^= (uint16_t)data[i] << 8;
    for (int b = 0; b < 8; b++) {
      if (crc & 0x8000) crc = (crc << 1) ^ 0x1021;
      else              crc = crc << 1;
    }
  }
  return crc;
}

// Escribe un número en el buffer en little-endian y avanza i
void put8(uint8_t* buf, int& i, uint8_t v)   { buf[i++] = v; }
void put16(uint8_t* buf, int& i, uint16_t v) { buf[i++] = v & 0xFF; buf[i++] = v >> 8; }
void put32(uint8_t* buf, int& i, uint32_t v) {
  put16(buf, i, v & 0xFFFF);
  put16(buf, i, v >> 16);
}

// arma una trama de cualquier tipo (SYNC, VER, TYPE, LEN, payload, CRC)
int buildFrame(uint8_t* buf, uint8_t type, const uint8_t* payload, uint8_t len) {
  int i = 0;
  put8(buf, i, 0xAA);
  put8(buf, i, 0x55);
  put8(buf, i, PROTO_VER);
  put8(buf, i, type);
  put8(buf, i, len);
  for (int k = 0; k < len; k++) {
    put8(buf, i, payload[k]);
  }
  uint16_t crc = crc16(&buf[2], i - 2);               // desde VER, sin el SYNC
  put16(buf, i, crc);
  return i;                                           // largo total: 7 + len
}

void printHex(const uint8_t* buf, int len) {
  Serial.print("HEX");
  for (int i = 0; i < len; i++) {
    Serial.print(' ');
    if (buf[i] < 0x10) Serial.print('0');             // 0x5 -> "05"
    Serial.print(buf[i], HEX);
  }
  Serial.println();
}

// único lugar que manda bytes al enlace
void sendFrame(uint8_t type, const uint8_t* payload, uint8_t len) {
  uint8_t frame[FRAME_MAX];
  int n = buildFrame(frame, type, payload, len);
  if (DEBUG_SERIAL) {
    printHex(frame, n);
  } else {
    Serial.write(frame, n);                           // binario puro
  }
}

// ACK lleva el comando aceptado; NAK lleva el motivo (protocol.md sección 6)
void sendAck(const char* cmd) {
  if (DEBUG_SERIAL) {
    Serial.print("ACK ");
    Serial.println(cmd);
  }
  sendFrame(TYPE_ACK, (const uint8_t*)cmd, strlen(cmd));
}

void sendNak(const char* reason) {
  if (DEBUG_SERIAL) {
    Serial.print("NAK ");
    Serial.println(reason);
  }
  sendFrame(TYPE_NAK, (const uint8_t*)reason, strlen(reason));
}

// ahora solo arma los 16 bytes del payload; el encuadre lo hace buildFrame
int buildTelemetryPayload(uint8_t* p) {
  int i = 0;
  put16(p, i, seq);
  put32(p, i, timestamp);                             // UTC, o uptime si no hay RTC
  put16(p, i, light);
  put16(p, i, (uint16_t)(battery * 10 + 0.5));        // 72.5 % -> 725
  put16(p, i, (int16_t)round(temperature * 10));      // 30.75 -> 308
  put8(p, i, mode);
  put8(p, i, rate);
  put8(p, i, panelAngle);
  uint8_t flags = 0;
  if (inSun)     flags |= FLAG_IN_SUN;
  if (rtcOk)     flags |= FLAG_RTC_OK;
  if (panelAuto) flags |= FLAG_PANEL_AUTO;
  put8(p, i, flags);
  return i;                                           // 16
}

// NUEVO: un destello por cada telemetría enviada, con el color del nivel actual
void rateLedsOff() {
  for (int i = 0; i < 3; i++) digitalWrite(RATE_LED_PINS[i], LOW);
  ledOn = false;
}

void flashRateLed() {
  rateLedsOff();                                      // nunca dos prendidos: comparten resistencia
  digitalWrite(RATE_LED_PINS[rate], HIGH);
  ledOn = true;
  ledOnSince = millis();
}

void sendReport() {
  uint8_t payload[TELEMETRY_LEN];
  buildTelemetryPayload(payload);

  if (DEBUG_SERIAL) {
    Serial.print("bat=");
    Serial.print(battery, 1);
    Serial.print("% | mode=");
    Serial.print(mode == MODE_SAFE ? "SAFE" : "NOMINAL");
    Serial.print(" | rate=");
    Serial.print(RATE_NAMES[rate]);
    Serial.print(" | light=");
    Serial.print(light);
    Serial.print(inSun ? " SUN" : " ECLIPSE");
    Serial.print(" | temp=");
    Serial.print(temperature, 2);
    Serial.print(" | panel=");
    Serial.print(panelAngle);
    Serial.print(panelAuto ? " AUTO" : " MANUAL");
    Serial.print(rtcOk ? " | utc=" : " | uptime=");
    Serial.println(timestamp);
  }
  sendFrame(TYPE_TELEMETRY, payload, TELEMETRY_LEN);
  flashRateLed();
  seq++;
}

// Único lugar donde se cambia el rate
void setRate(RateLevel newRate) {
  if (newRate == rate) return;
  rate = newRate;
  if (DEBUG_SERIAL) {                    // en binario no se manda texto
    Serial.print("EVENT rate ");
    Serial.println(RATE_NAMES[rate]);
  }
}

void enterSafeMode(const char* reason) {
  if (mode == MODE_SAFE) return;
  mode = MODE_SAFE;
  digitalWrite(SAFE_LED_PIN, HIGH);
  setRate(RATE_LOW);
  panelAuto = true;                      // NUEVO: en SAFE manda el satélite, para poder cargar
  if (DEBUG_SERIAL) {                    // en binario no se manda texto
    Serial.print("EVENT enter SAFE: ");
    Serial.println(reason);
  }
}

void checkModes() {
  if (mode == MODE_NOMINAL && battery < SAFE_ENTER_BATTERY) {
    enterSafeMode("low battery");
  }
  if (mode == MODE_NOMINAL && rtcOk && temperature >= SAFE_ENTER_TEMP) {
    enterSafeMode("high temperature");
  }
}

void handleClearSafe(const char* cmd) {
  if (mode != MODE_SAFE) {
    sendNak("not_in_safe");
  } else if (battery <= SAFE_EXIT_BATTERY) {
    sendNak("battery_low");
  } else if (rtcOk && temperature >= SAFE_EXIT_TEMP) {
    sendNak("too_hot");
  } else {
    mode = MODE_NOMINAL;
    digitalWrite(SAFE_LED_PIN, LOW);
    sendAck(cmd);                        // el rate queda en LOW
  }
}

// recibe el comando entero para poder devolverlo en el ACK
void handleSetRate(const char* cmd) {
  const char* arg = cmd + 9;             // lo que viene después de "SET_RATE "
  int found = -1;
  for (int i = 0; i < 3; i++) {
    if (strcmp(arg, RATE_NAMES[i]) == 0) found = i;
  }
  if (found < 0) {
    sendNak("bad_value");
  } else if (mode == MODE_SAFE && found != RATE_LOW) {
    sendNak("safe_mode");
  } else {
    setRate((RateLevel)found);
    sendAck(cmd);
  }
}

// NUEVO: SET_PANEL_ANGLE x, con x entre PANEL_MIN y PANEL_MAX
void handleSetPanelAngle(const char* cmd) {
  const char* arg = cmd + 16;            // lo que viene después de "SET_PANEL_ANGLE "
  char* end;
  long angle = strtol(arg, &end, 10);    // end queda donde dejó de haber números
  bool isNumber = isdigit(arg[0]) && *end == '\0';
  if (!isNumber || angle < PANEL_MIN || angle > PANEL_MAX) {
    sendNak("bad_value");
  } else if (mode == MODE_SAFE) {
    sendNak("safe_mode");
  } else {
    panelAuto = false;
    panelTarget = angle;
    sendAck(cmd);
  }
}

void handleCommand(const char* cmd) {
  if (strcmp(cmd, "PING") == 0) {
    sendAck(cmd);
  } else if (strcmp(cmd, "FORCE_SAFE") == 0) {
    enterSafeMode("command");
    sendAck(cmd);
  } else if (strcmp(cmd, "CLEAR_SAFE") == 0) {
    handleClearSafe(cmd);
  } else if (strncmp(cmd, "SET_RATE ", 9) == 0) {
    handleSetRate(cmd);
  } else if (strcmp(cmd, "SET_PANEL AUTO") == 0) {
    panelAuto = true;
    updatePanelTarget();
    sendAck(cmd);
  } else if (strncmp(cmd, "SET_PANEL_ANGLE ", 16) == 0) {
    handleSetPanelAngle(cmd);
  } else {
    sendNak("unknown_command");
  }
}

void readCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c == '\r') continue;              // Windows a veces manda \r\n
    if (c == '\n') {
      cmdBuf[cmdLen] = '\0';              // cerrar el string
      if (cmdOverflow) {
        sendNak("too_long");
      } else if (cmdLen > 0) {
        handleCommand(cmdBuf);
      }
      cmdLen = 0;
      cmdOverflow = false;
    } else if (cmdLen < CMD_BUF_SIZE - 1) {
      cmdBuf[cmdLen++] = c;               // guardar y avanzar
    } else {
      cmdOverflow = true;                 // no entra: descartar
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(SAFE_LED_PIN, OUTPUT);
  for (int i = 0; i < 3; i++) pinMode(RATE_LED_PINS[i], OUTPUT);
  panelServo.write(panelAngle);
  panelServo.attach(SERVO_PIN);
  rtc.begin();
  Wire.setWireTimeout(3000, true);        // si el bus I2C se traba, seguir en 3 ms en vez de colgarse
  readRtc();
  if (DEBUG_SERIAL) {                     // en binario no se manda texto
    Serial.println("sat_firmware boot");
  }
}

void loop() {
  readCommands();
  unsigned long now = millis();
  if (now - lastPhysics >= PHYSICS_MS) {
    lastPhysics = now;
    readRtc();
    updatePhysics();
    checkModes();
    updatePanelTarget();
  }
  if (ledOn && now - ledOnSince >= LED_FLASH_MS) {
    rateLedsOff();
  }
  if (now - lastPanelStep >= PANEL_STEP_MS) {
    lastPanelStep = now;
    stepPanel();
  }
  if (now - lastReport >= RATE_PERIOD_MS[rate]) {
    lastReport = now;
    sendReport();
  }
}
