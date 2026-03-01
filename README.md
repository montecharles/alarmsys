# SENTINEL — Arduino Alarm Web Dashboard

## Project Structure
```
alarm-system/
├── app.py                          # Flask backend
├── requirements.txt
├── templates/
│   ├── login.html                  # Login page
│   └── dashboard.html              # Main dashboard
└── sentinel_arduino/
    └── sentinel_arduino.ino        # Arduino firmware
```

---

## Quick Start

### 1. Install Python dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure your Arduino IP
Edit `app.py` lines:
```python
ARDUINO_IP   = "192.168.1.100"   # ← Your W5500 IP
ARDUINO_PORT = 8080
```

### 3. Run the server
```bash
python app.py
```
Open `http://localhost:5000` in your browser.

Default credentials:
- admin / admin123
- user1 / pass1234

---

## Arduino Setup

### Required Libraries (Arduino IDE)
- `Ethernet` (built-in or install W5500 library)
- `ArduinoJson` v6+ (install via Library Manager)

### Pin Wiring
| Arduino Pin | Connected To         |
|-------------|----------------------|
| D7          | Relay → Siren/Horn   |
| D6          | Relay → EM Lock      |
| D4          | Microswitch (tamper) |
| A0          | Voltage divider      |

### Voltage Divider (for 12V supply monitoring)
```
12V ─── R1(30kΩ) ─── A0 ─── R2(10kΩ) ─── GND
```
This scales 12V → ~3V for the Arduino ADC.
Adjust `VOLT_RATIO` in the sketch if using different resistor values.

### Set Arduino IP
Edit `sentinel_arduino.ino`:
```cpp
IPAddress ip(192, 168, 1, 100);   // ← Match your LAN subnet
```

---

## TCP Protocol
The web server communicates with the Arduino over plain TCP (W5500 Ethernet).

| Command    | Description                        |
|------------|------------------------------------|
| `STATUS`   | Returns full JSON state            |
| `ALARM_ON` | Arms the alarm (siren relay ON)    |
| `ALARM_OFF`| Disarms the alarm                  |
| `LOCK`     | Activates EM lock relay            |
| `UNLOCK`   | Deactivates EM lock relay          |
| `VOLTAGE`  | Returns voltage reading only       |

Response JSON:
```json
{"alarm": false, "locked": true, "voltage": 12.3, "tamper": false}
```

---

## Features
- **Login/Logout** with session management
- **Real-time status** polling every 4 seconds
- **Alarm control**: Arm / Disarm
- **Lock control**: Lock / Unlock
- **Voltage monitor** with color-coded bar (green/yellow/red)
- **Tamper detection** from microswitch
- **Event history** with user, action, result, timestamp
- **Simulate mode** for offline testing without Arduino
- **Alarm flash** — page flashes red when alarm is active

---

## Changing Passwords
Edit `USERS` dict in `app.py`:
```python
import hashlib
hashlib.sha256("yournewpassword".encode()).hexdigest()
```
