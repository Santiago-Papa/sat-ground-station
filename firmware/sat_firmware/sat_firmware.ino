// --- Configuración ---
const int LDR_PIN = A0;
const int SUN_THRESHOLD = 500;          // entre tapado (~80) y luz (~980)
const float CHARGE_PER_TICK = 2.0;      // % por segundo al sol
const float DRAIN_PER_TICK = 3.0;       // % por segundo en eclipse
const unsigned long PHYSICS_MS = 1000;  // la física siempre cada 1 s

// --- Estado ---
float battery = 80.0;                    // %
int light = 0;
bool inSun = false;
unsigned long reportPeriodMs = 1000;     // después lo cambia SET_RATE
unsigned long lastPhysics = 0;
unsigned long lastReport = 0;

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
  Serial.print(" battery ");
  Serial.println(battery, 1);           // 1 decimal
}

void setup() {
  Serial.begin(115200);
  Serial.println("sat_firmware boot");
}

void loop() {
  unsigned long now = millis();
  if (now - lastPhysics >= PHYSICS_MS) {
    lastPhysics = now;
    updatePhysics();
  }
  if (now - lastReport >= reportPeriodMs) {
    lastReport = now;
    sendReport();
  }
}
