/*
  SENTINEL — Single Relay Firmware (Final)
  ==========================================
  1 relay on D2 (S2) controls BOTH magnet + siren together

  State Table:
    Boot              → Relay ON  → Magnet holding, Siren silent
    Armed door closed → Relay ON  → Magnet holding, Siren silent
    Armed door opens  → Relay ON  → Magnet holding, Siren SOUNDS
    Disarmed/Unlocked → Relay OFF → Magnet released, Siren silent

  Microswitch (D4, INPUT_PULLUP):
    Normally PRESSED against frame = HIGH (door closed)
    Released = LOW = door opened → triggers siren IF armed
*/

#include <SPI.h>
#include <Ethernet.h>
#include <ArduinoJson.h>

// ─── NETWORK ─────────────────────────────────────────────────────────────────
byte mac[] = { 0xDE, 0xAD, 0xBE, 0xEF, 0xFE, 0xED };
IPAddress ip(192, 168, 18, 28);
EthernetServer server(8080);

// ─── PINS ────────────────────────────────────────────────────────────────────
const int PIN_RELAY = 2;   // D2/S2 — relay (magnet + siren, active LOW)
const int PIN_DOOR  = 4;   // D4/S4 — microswitch (INPUT_PULLUP)
const int PIN_VOLT  = A0;

const float VOLT_RATIO = 4.0;
const float VREF       = 5.0;

// ─── STATE ───────────────────────────────────────────────────────────────────
bool armed   = true;    // true = relay ON, magnet holds, siren ready
bool sirenOn = false;   // true = door opened while armed

// ─── HELPERS ─────────────────────────────────────────────────────────────────
float readVoltage() {
  return (analogRead(PIN_VOLT) / 1023.0) * VREF * VOLT_RATIO;
}

bool doorOpen() {
  return digitalRead(PIN_DOOR) == LOW;
}

void setArmed(bool state) {
  armed = state;
  sirenOn = false;
  // Relay ON when armed (magnet holds), OFF when disarmed (magnet releases)
  digitalWrite(PIN_RELAY, armed ? LOW : HIGH);
  Serial.println(armed ? "ARMED — Relay ON, magnet holding" : "DISARMED — Relay OFF, magnet released");
}

String buildState() {
  StaticJsonDocument<128> doc;
  doc["alarm"]   = sirenOn;
  doc["locked"]  = armed;
  doc["armed"]   = armed;
  doc["tamper"]  = doorOpen();
  doc["voltage"] = readVoltage();
  String out;
  serializeJson(doc, out);
  return out;
}

// ─── SETUP ───────────────────────────────────────────────────────────────────
void setup() {
  Serial.begin(9600);
  digitalWrite(PIN_RELAY, HIGH);   // HIGH first to prevent boot trigger
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(PIN_DOOR,  INPUT_PULLUP);

  setArmed(true);   // boot = armed, relay ON, magnet holds

  Ethernet.begin(mac, ip);
  delay(1000);
  server.begin();

  Serial.print("SENTINEL ready at ");
  Serial.println(Ethernet.localIP());
}

// ─── LOOP ────────────────────────────────────────────────────────────────────
void loop() {
  // Armed + door opens = sound siren
  if (armed && doorOpen() && !sirenOn) {
    sirenOn = true;
    Serial.println("DOOR OPENED — SIREN SOUNDING");
    // Note: relay stays ON (magnet still holds while siren sounds)
    // Wire siren to a separate output from the same relay if needed
  }

  // Door closes again = reset siren (ready for next trigger)
  if (armed && !doorOpen() && sirenOn) {
    sirenOn = false;
    Serial.println("DOOR CLOSED — SIREN RESET");
  }

  // Handle TCP commands
  EthernetClient client = server.available();
  if (!client) return;

  String cmd = "";
  unsigned long timeout = millis() + 2000;
  while (client.connected() && millis() < timeout) {
    if (client.available()) {
      char c = client.read();
      if (c == '\n' || c == '\r') break;
      cmd += c;
    }
  }
  cmd.trim();
  Serial.print("CMD: "); Serial.println(cmd);

  if (cmd == "STATUS") {
    // no change

  } else if (cmd == "ALARM_ON" || cmd == "LOCK") {
    // ARM + LOCK = relay ON, magnet holds, siren armed
    setArmed(true);

  } else if (cmd == "ALARM_OFF" || cmd == "UNLOCK") {
    // DISARM + UNLOCK = relay OFF, magnet releases, siren silent
    setArmed(false);

  } else if (cmd == "VOLTAGE") {
    StaticJsonDocument<64> vdoc;
    vdoc["voltage"] = readVoltage();
    String vout;
    serializeJson(vdoc, vout);
    client.println(vout);
    client.stop();
    return;
  }

  client.println(buildState());
  client.stop();
}
