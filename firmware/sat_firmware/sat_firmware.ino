// --- Configuración ---
const int LDR_PIN = A0;
const int SUN_THRESHOLD = 500;
const unsigned long PHYSICS_MS = 1000;
const float SAFE_ENTER_BATTERY = 20.0;
const int SAFE_LED_PIN = LED_BUILTIN;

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
RateLevel rate = RATE_LOW;       // NUEVO: reemplaza a reportPeriodMs
unsigned long lastPhysics = 0;
unsigned long lastReport = 0;
enum Mode { MODE_NOMINAL, MODE_SAFE };
Mode mode = MODE_NOMINAL;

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

void setup() {
  Serial.begin(115200);
  pinMode(SAFE_LED_PIN, OUTPUT);
  Serial.println("sat_firmware boot");
}

void loop() {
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
