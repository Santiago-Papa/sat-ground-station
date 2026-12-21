// Prueba del RTC DS3231 (I2C, dirección 0x68)
// Conexiones: GND->GND, VCC->3.3V, SDA->20, SCL->21. SQW y 32K sin conectar.
#include <RTClib.h>

const int UTC_OFFSET_HOURS = 3;            // Argentina es UTC-3: UTC = hora local + 3
const unsigned long PRINT_MS = 1000;

RTC_DS3231 rtc;
unsigned long lastPrint = 0;

void setup() {
  Serial.begin(115200);

  if (!rtc.begin()) {                      // pregunta si alguien responde en 0x68
    Serial.println("RTC no encontrado: revisar SDA (20), SCL (21), VCC y GND");
    while (true) {}                        // solo aceptable en un sketch de prueba
  }

  // Hora en que se compiló el sketch, pasada a UTC
  DateTime buildUtc = DateTime(F(__DATE__), F(__TIME__)) + TimeSpan(0, UTC_OFFSET_HOURS, 0, 0);

  // Poner en hora solo si perdió la hora o si está atrasado
  if (rtc.lostPower() || rtc.now() < buildUtc) {
    rtc.adjust(buildUtc);
    Serial.println("RTC puesto en hora");
  }
}

void loop() {
  unsigned long now = millis();
  if (now - lastPrint >= PRINT_MS) {
    lastPrint = now;

    char text[] = "YYYY-MM-DD hh:mm:ss";   // plantilla que completa toString()
    Serial.print(rtc.now().toString(text));
    Serial.print(" UTC  temp ");
    Serial.print(rtc.getTemperature(), 2);
    Serial.println(" C");
  }
}
