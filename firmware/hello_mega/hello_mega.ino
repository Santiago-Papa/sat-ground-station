const unsigned long PERIOD_MS = 1000;  // cada cuánto reportar
unsigned long lastSend = 0;            // última vez que mandamos
unsigned long counter = 0;             // cuántos mensajes van

void setup() {
  Serial.begin(115200);
  Serial.println("Hello from sat-mega!");
}

void loop() {
  unsigned long now = millis();
  if (now - lastSend >= PERIOD_MS) {
    lastSend = now;
    counter++;
    Serial.print("alive ");
    Serial.println(counter);
  }
}
