// Banco de prueba del sketch Nano sin conectar una placa.
#include <cassert>
#include <cstdint>
#include <deque>
#include <sstream>
#include <string>

constexpr uint8_t LED_BUILTIN = 13;
constexpr uint8_t HIGH = 1, LOW = 0, INPUT = 0, OUTPUT = 1;
uint32_t testClock = 0;
int testLed = LOW;

uint32_t millis() { return testClock; }
void pinMode(int, int) {}
int digitalRead(int) { return LOW; }
void digitalWrite(int pin, int value) {
  if (pin == LED_BUILTIN) testLed = value;
}

struct SerialStub {
  std::deque<char> input;
  std::ostringstream output;

  explicit operator bool() const { return true; }
  void begin(int) {}
  bool available() const { return !input.empty(); }
  char read() {
    char ch = input.front();
    input.pop_front();
    return ch;
  }
  template <typename T> void print(T value) { output << value; }
  template <typename T> void println(T value) { output << value << '\n'; }
} Serial;

#include "../nano/nano.ino"

void send(const std::string& command) {
  Serial.output.str("");
  Serial.input.insert(Serial.input.end(), command.begin(), command.end());
  Serial.input.push_back('\n');
  while (Serial.available()) loop();
}

void checkAck(const std::string& id, bool expected) {
  assert(Serial.output.str().find("{\"orden\":\"" + id + "\",\"ok\":" + (expected ? "true" : "false") + "}") != std::string::npos);
}

int main() {
  setup();
  assert(testLed == LOW);
  testClock = 1000;
  send("C expired 1 1000 1000 1");
  checkAck("expired", false);
  assert(testLed == LOW);

  send("C first 1 6000 1000 1");
  checkAck("first", true);
  assert(testLed == HIGH);
  send("C off 2 6000 1000 0");
  checkAck("off", true);
  assert(testLed == LOW);
  send("C first 3 6000 1000 1");
  checkAck("first", false);
  send("C invalid-duration 3 6000 31000 1");
  checkAck("invalid-duration", false);
  assert(testLed == LOW);

  send("C pulse 3 6000 1000 1");
  checkAck("pulse", true);
  testClock = 1999;
  loop();
  assert(testLed == HIGH);
  testClock = 2000;
  loop();
  assert(testLed == LOW);

  testClock = 110000;
  Serial.output.str("");
  loop();
  assert(testLed == LOW);
  assert(Serial.output.str().find("\"seguro\":false") != std::string::npos);
  send("C resume 4 111000 1000 1");
  checkAck("resume", true);
  assert(testLed == HIGH);

  testClock = UINT32_MAX - 100;
  send("C wrap 5 1950 1000 1");
  checkAck("wrap", true);
  testClock = 899;
  loop();
  assert(testLed == LOW);
}
