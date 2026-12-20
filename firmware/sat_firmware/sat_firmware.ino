// --- Configuración ---
const int LDR_PIN = A0;
const int SUN_THRESHOLD = 500;
const unsigned long PHYSICS_MS = 1000;
const float SAFE_ENTER_BATTERY = 20.0;
const int SAFE_LED_PIN = LED_BUILTIN;
const float SAFE_EXIT_BATTERY = 40.0;   // histéresis: entra <20, sale >40
const int CMD_BUF_SIZE = 64;

// NUEVO: modelo de energía (en % por segundo)
const float SOLAR_CHARGE = 5.0;   // lo que carga el panel al sol
const float BASE_DRAIN = 1.0;     // consumo fijo (la placa encendida)
const float TX_COST = 2.0;        // % que cuesta cada transmisión

// NUEVO: niveles de frecuencia de envío
enum RateLevel { RATE_HIGH, RATE_MEDIUM, RATE_LOW };
const unsigned long RATE_PERIOD_MS[] = { 1000, 2000, 5000 };
const char* RATE_NAMES[] = { "HIGH", "MEDIUM", "LOW" };

// --- Estado ---
float battery = 80.0;
int light = 0;
bool inSun = false;
RateLevel rate = RATE_MEDIUM;       // NUEVO: reemplaza a reportPeriodMs
unsigned long lastPhysics = 0;
unsigned long lastReport = 0;
enum Mode { MODE_NOMINAL, MODE_SAFE };
Mode mode = MODE_NOMINAL;
char cmdBuf[CMD_BUF_SIZE];
int cmdLen = 0;
bool cmdOverflow = false;

void updatePhysics() {
  light = analogRead(LDR_PIN);
  inSun = light > SUN_THRESHOLD;
  // NUEVO: el consumo depende de cuánto transmitimos
  float txPerSecond = 1000.0 / RATE_PERIOD_MS[rate];
  float consumption = BASE_DRAIN + TX_COST * txPerSecond;
  float solar = inSun ? SOLAR_CHARGE : 0.0;
  battery += solar - consumption;
  battery = constrain(battery, 0.0, 100.0);
}

void sendReport() {
  Serial.print("light ");
  Serial.print(light);
  Serial.print(" sun ");
  Serial.print(inSun);
  Serial.print(" mode ");
  Serial.print(mode == MODE_SAFE ? "SAFE" : "NOMINAL");
  Serial.print(" rate ");                // NUEVO
  Serial.print(RATE_NAMES[rate]);        // NUEVO
  Serial.print(" battery ");
  Serial.println(battery, 1);
}

// NUEVO: único lugar donde se cambia el rate
void setRate(RateLevel newRate) {
  if (newRate == rate) return;
  rate = newRate;
  Serial.print("EVENT rate ");
  Serial.println(RATE_NAMES[rate]);
}

void enterSafeMode(const char* reason) {
  if (mode == MODE_SAFE) return;
  mode = MODE_SAFE;
  digitalWrite(SAFE_LED_PIN, HIGH);
  setRate(RATE_LOW);                     // NUEVO: antes era reportPeriodMs = 5000
  Serial.print("EVENT enter SAFE: ");
  Serial.println(reason);
}

void checkModes() {
  if (mode == MODE_NOMINAL && battery < SAFE_ENTER_BATTERY) {
    enterSafeMode("low battery");
  }
}

void handleClearSafe() {
  if (mode != MODE_SAFE) {
    Serial.println("NAK CLEAR_SAFE not_in_safe");
  } else if (battery <= SAFE_EXIT_BATTERY) {
    Serial.println("NAK CLEAR_SAFE battery_low");
  } else {
    mode = MODE_NOMINAL;
    digitalWrite(SAFE_LED_PIN, LOW);
    Serial.println("ACK CLEAR_SAFE");     // el rate queda en LOW
  }
}

void handleSetRate(const char* arg) {
  int found = -1;
  for (int i = 0; i < 3; i++) {
    if (strcmp(arg, RATE_NAMES[i]) == 0) found = i;
  }
  if (found < 0) {
    Serial.println("NAK SET_RATE bad_value");
  } else if (mode == MODE_SAFE && found != RATE_LOW) {
    Serial.println("NAK SET_RATE safe_mode");
  } else {
    setRate((RateLevel)found);
    Serial.println("ACK SET_RATE");
  }
}

void handleCommand(const char* cmd) {
  if (strcmp(cmd, "PING") == 0) {
    Serial.println("ACK PING");
  } else if (strcmp(cmd, "FORCE_SAFE") == 0) {
    enterSafeMode("command");
    Serial.println("ACK FORCE_SAFE");
  } else if (strcmp(cmd, "CLEAR_SAFE") == 0) {
    handleClearSafe();
  } else if (strncmp(cmd, "SET_RATE ", 9) == 0) {
    handleSetRate(cmd + 9);               // lo que viene después de "SET_RATE "
  } else {
    Serial.println("NAK ? unknown_command");
  }
}

void readCommands() {
  while (Serial.available() > 0) {
    char c = Serial.read();
    if (c == '\r') continue;              // Windows a veces manda \r\n
    if (c == '\n') {
      cmdBuf[cmdLen] = '\0';              // cerrar el string
      if (cmdOverflow) {
        Serial.println("NAK ? too_long");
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
  Serial.println("sat_firmware boot");
}

void loop() {
  readCommands();
  unsigned long now = millis();
  if (now - lastPhysics >= PHYSICS_MS) {
    lastPhysics = now;
    updatePhysics();
    checkModes();
  }
  if (now - lastReport >= RATE_PERIOD_MS[rate]) {   // NUEVO
    lastReport = now;
    sendReport();
  }
}
