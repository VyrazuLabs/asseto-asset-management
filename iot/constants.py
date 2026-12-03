UNIT_BY_TYPE = {
    "temperature": "°C",
    "humidity": "%",
    "sound": "dB"
}

DEVICE_PAIRING_TIMEOUT_MS = 30000

# Existing unit mapper for conversion options
UNIT_MAPPER = {
    "temperature": [
        "Celsius",
        "Fahrenheit",
        "Kelvin",
    ],
    "humidity": [
        "%",
        "%RH",
    ],
    "vibration": [
        "mm/s",
        "m/s²",
        "g",
        "in/s",
    ],
    "power": [
        "W",
        "kW",
        "MW",
        "VA",
        "kVA",
        "VAR",
        "kVAR",
    ],
    "voltage": [
        "V",
        "mV",
        "kV",
    ],
    "current": [
        "A",
        "mA",
        "kA",
    ],
    "gps_lat": [
        "degrees",
        "degrees/minutes/seconds",
    ],
    "gps_lng": [
        "degrees",
        "degrees/minutes/seconds",
    ],
    "pressure": [
        "Pa",
        "kPa",
        "MPa",
        "bar",
        "psi",
        "atm",
        "mmHg",
    ],
    "flow_rate": [
        "L/min",
        "L/s",
        "m³/h",
        "m³/s",
        "GPM",
        "CFM",
    ],
    "runtime_hrs": [
        "hours",
        "seconds",
        "minutes",
    ],
    "sound":[
        "dB"
    ]
}
