const unsigned long PERIOD_MS = 1000;  // cada cuánto reportar
unsigned long lastSend = 0;            // última vez que mandamos
unsigned long counter = 0;             // cuántos mensajes van
const int LDR_PIN = A0;   // pin analógico de la LDR

void setup() {
  Serial.begin(115200);
  Serial.println("Hello from sat-mega!");
}

void loop() {
  unsigned long now = millis();
  if (now - lastSend >= PERIOD_MS) {
    lastSend = now;
    counter++;

    int light = analogRead(LDR_PIN);   // 0..1023
    Serial.print("light ");
    Serial.println(light);
    Serial.println(counter);
  }
}
