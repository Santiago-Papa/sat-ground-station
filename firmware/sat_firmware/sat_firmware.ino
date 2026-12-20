// --- Configuración ---
const int LDR_PIN = A0;
const int SUN_THRESHOLD = 500;          // entre tapado (~80) y luz (~980)
const float CHARGE_PER_TICK = 2.0;      // % por segundo al sol
const float DRAIN_PER_TICK = 3.0;       // % por segundo en eclipse
const unsigned long PHYSICS_MS = 1000;  // la física siempre cada 1 siempre
const float SAFE_ENTER_BATTERY = 20.0;     // % para entrar en SEGURO
const unsigned long NOMINAL_REPORT_MS = 1000;
const unsigned long SAFE_REPORT_MS = 5000;
const int SAFE_LED_PIN = LED_BUILTIN;      // LED soldado en el pin 13

// --- Estado ---
float battery = 80.0;                    // %
int light = 0;
bool inSun = false;
unsigned long reportPeriodMs = 1000;     // después lo cambia SET_RATE
unsigned long lastPhysics = 0;
unsigned long lastReport = 0;
enum Mode { MODE_NOMINAL, MODE_SAFE };
Mode mode = MODE_NOMINAL;

void updatePhysics() {
  light = analogRead(LDR_PIN);
  inSun = light > SUN_THRESHOLD;
  if (inSun) {
    battery += CHARGE_PER_TICK;
  } else {
    battery -= DRAIN_PER_TICK;
  }
  battery = constrain(battery, 0.0, 100.0);
}

void sendReport() {
  Serial.print("light ");
  Serial.print(light);
  Serial.print(" sun ");
  Serial.print(inSun);
  Serial.print(" mode ");
  Serial.print(mode == MODE_SAFE ? "SAFE" : "NOMINAL");
  Serial.print(" battery ");
  Serial.println(battery, 1);           // 1 decimal
}

void enterSafeMode(const char* reason) {
  if (mode == MODE_SAFE) return;           // ya estábamos: no hacer nada
  mode = MODE_SAFE;
  digitalWrite(SAFE_LED_PIN, HIGH);
  reportPeriodMs = SAFE_REPORT_MS;
  Serial.print("EVENT enter SAFE: ");
  Serial.println(reason);
}

void checkModes() {
  if (mode == MODE_NOMINAL && battery < SAFE_ENTER_BATTERY) {
    enterSafeMode("low battery");
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(SAFE_LED_PIN, OUTPUT);   // <- agregar
  Serial.println("sat_firmware boot");
}

void loop() {
  unsigned long now = millis();
  if (now - lastPhysics >= PHYSICS_MS) {
    lastPhysics = now;
    updatePhysics();
    checkModes();                  // <- agregar
  }
  if (now - lastReport >= reportPeriodMs) {
    lastReport = now;
    sendReport();
  }
}
