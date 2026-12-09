// Arduino Uno R3: HC-SR04 D4/D5, sonido digital D6, UART / GPIO de la Pi.
constexpr uint8_t TRIG = 4, ECHO = 5, SOUND = 6;
constexpr uint16_t PERIOD_MS = 200;
constexpr uint32_t ECHO_TIMEOUT_US = 26000;
enum Phase { Idle, Trigger, Rise, Fall };
Phase phase = Idle;
uint32_t nextSample, edge, rising, sequence = 0;

void setup() {
  pinMode(TRIG, OUTPUT);
  digitalWrite(TRIG, LOW);
  pinMode(ECHO, INPUT);
  pinMode(SOUND, INPUT);
  Serial.begin(115200);
  nextSample = millis();
}

void sample(uint32_t width) {
  phase = Idle;
  const float cm = width * 0.01715f;
  Serial.print(F("{\"seq\":"));
  Serial.print(sequence++);
  Serial.print(F(",\"ms\":"));
  Serial.print(millis());
  Serial.print(F(",\"lecturas\":{\"distancia_cm\":"));
  if (cm >= 2 && cm <= 400) Serial.print(cm, 2);
  else Serial.print(F("null"));
  Serial.print(F(",\"sonido_digital\":"));
  if (digitalRead(SOUND)) Serial.println(F("true}}"));
  else Serial.println(F("false}}"));
}

void loop() {
  const uint32_t now = micros();
  switch (phase) {
    case Idle:
      if (int32_t(millis() - nextSample) >= 0) {
        nextSample = millis() + PERIOD_MS;
        digitalWrite(TRIG, HIGH);
        edge = micros();
        phase = Trigger;
      }
      break;
    case Trigger:
      if (now - edge >= 10) {
        digitalWrite(TRIG, LOW);
        phase = Rise;
      }
      break;
    case Rise:
      if (now - edge >= ECHO_TIMEOUT_US) sample(0);
      else if (digitalRead(ECHO)) {
        rising = now;
        phase = Fall;
      }
      break;
    case Fall:
      if (now - edge >= ECHO_TIMEOUT_US) sample(0);
      else if (!digitalRead(ECHO)) sample(now - rising);
      break;
  }
}
