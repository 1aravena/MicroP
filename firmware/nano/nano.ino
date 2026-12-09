// Nano 33 BLE: sensores digitales en D6 y D7, LED integrado, USB CDC.
#include <errno.h>
#include <stdlib.h>
#include <string.h>

constexpr uint8_t PIR = 6, RADAR = 7;
constexpr uint32_t PERIOD_MS = 250, WATCHDOG_MS = 60000, TTL_MAX_MS = 15000;
uint32_t lastSample, lastValid, offAt, sequence, lastOrder;
bool led = false, safe = true, discard = false;
char line[120];
constexpr uint8_t RECENT_IDS = 32;
char recentIds[RECENT_IDS][49];
uint8_t nextId;
size_t used = 0;

void setLed(bool on) {
  led = on;
  digitalWrite(LED_BUILTIN, on ? HIGH : LOW);
}

bool number(const char* raw, uint32_t& value) {
  if (!raw || !*raw || strspn(raw, "0123456789") != strlen(raw)) return false;
  errno = 0;
  unsigned long result = strtoul(raw, nullptr, 10);
  if (errno || result > UINT32_MAX) return false;
  value = uint32_t(result);
  return true;
}

bool validId(const char* id) {
  return id && *id && strlen(id) <= 48 &&
    strspn(id, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-") == strlen(id);
}

bool repeatedId(const char* id) {
  for (const auto& recent : recentIds) {
    if (!strcmp(id, recent)) return true;
  }
  return false;
}

bool fresh(uint32_t deadline, uint32_t now) {
  const int32_t left = int32_t(deadline - now);
  return left > 0 && left <= int32_t(TTL_MAX_MS);
}

void ack(const char* id, bool accepted) {
  if (!Serial) return;
  Serial.print("{\"orden\":\"");
  Serial.print(id);
  Serial.print("\",\"ok\":");
  Serial.print(accepted ? "true" : "false");
  Serial.println("}");
}

void receive(uint32_t now) {
  char* tail;
  const char* kind = strtok_r(line, " ", &tail);
  if (!kind) return;
  uint32_t deadline, ticket, duration, action;
  if (!strcmp(kind, "H")) {
    if (number(strtok_r(nullptr, " ", &tail), deadline) && fresh(deadline, now) &&
        !strtok_r(nullptr, " ", &tail)) {
      safe = false;
      lastValid = now;
    }
    return;
  }
  if (strcmp(kind, "C")) return;
  const char* id = strtok_r(nullptr, " ", &tail);
  if (!validId(id)) return;
  const bool valid =
    number(strtok_r(nullptr, " ", &tail), ticket) && ticket > lastOrder &&
    !repeatedId(id) &&
    number(strtok_r(nullptr, " ", &tail), deadline) && fresh(deadline, now) &&
    number(strtok_r(nullptr, " ", &tail), duration) && duration >= 1000 && duration <= 30000 &&
    number(strtok_r(nullptr, " ", &tail), action) && action <= 1 &&
    !strtok_r(nullptr, " ", &tail);
  if (valid) {
    lastOrder = ticket;
    strcpy(recentIds[nextId], id);
    nextId = (nextId + 1) % RECENT_IDS;
    lastValid = now;
    offAt = now + duration;
    safe = false;
    setLed(action == 1);
  }
  ack(id, valid);
}

void setup() {
  pinMode(PIR, INPUT);
  pinMode(RADAR, INPUT);
  pinMode(LED_BUILTIN, OUTPUT);
  setLed(false);
  Serial.begin(115200);
}

void loop() {
  const uint32_t now = millis();
  if (now - lastValid >= WATCHDOG_MS) {
    safe = true;
    setLed(false);
  }
  if (led && int32_t(now - offAt) >= 0) setLed(false);
  for (uint8_t i = 0; i < 48 && Serial.available(); ++i) {
    const char ch = char(Serial.read());
    if (ch == '\n') {
      if (!discard) {
        line[used] = '\0';
        receive(now);
      }
      discard = false;
      used = 0;
    } else if (!discard && ch != '\r') {
      if (used + 1 < sizeof(line) && ch >= 32 && ch <= 126) line[used++] = ch;
      else discard = true;
    }
  }
  if (Serial && now - lastSample >= PERIOD_MS) {
    lastSample = now;
    Serial.print("{\"seq\":");
    Serial.print(sequence++);
    Serial.print(",\"ms\":");
    Serial.print(now);
    Serial.print(",\"lecturas\":{\"pir\":");
    Serial.print(digitalRead(PIR) ? "true" : "false");
    Serial.print(",\"radar\":");
    Serial.print(digitalRead(RADAR) ? "true" : "false");
    Serial.print("},\"led\":");
    Serial.print(led ? "true" : "false");
    Serial.print(",\"seguro\":");
    Serial.print(safe ? "true" : "false");
    Serial.println("}");
  }
}
