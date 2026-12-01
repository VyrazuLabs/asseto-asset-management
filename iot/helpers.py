"""Utility helper functions for the iot package."""

from iot.constants import UNIT_BY_TYPE

DEVICE_ID_KEYS = ("device_id",)
SENSOR_KEYS = ("sensor", "sensor_id", "sensor_name", "name", "id")
UNIT_KEYS = ("unit", "sensor_unit")
VALUE_KEYS = ("value", "sensor_value", "reading", "reading_value", "measurement")
META_KEYS = DEVICE_ID_KEYS + SENSOR_KEYS + UNIT_KEYS + ("timestamp", "sensors")


def _first_present(mapping, keys, default=None):
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return value
    return default


def build_telemetry_sensor(key, value, device_id=None):
    """Build one websocket sensor detail from a raw MQTT key/value pair."""
    if isinstance(value, dict):
        sensor = _first_present(value, SENSOR_KEYS, device_id)
        reading = _first_present(value, VALUE_KEYS)
        if reading is None:
            reading = value.get(key)
        unit = _first_present(value, UNIT_KEYS, UNIT_BY_TYPE.get(key, ""))
    else:
        sensor = device_id
        reading = value
        unit = UNIT_BY_TYPE.get(key, "")

    return {"sensor": sensor, "value": reading, "unit": unit, "device_id": device_id}


def _add_telemetry_sensor(payload, key, value, device_id=None):
    if not key or key in META_KEYS:
        return
    payload[key] = build_telemetry_sensor(key, value, device_id)


def transform_telemetry_payload(data):
    entries = data if isinstance(data, list) else [data]
    payload = {}

    for entry in entries:
        if not isinstance(entry, dict):
            continue

        device_id = _first_present(entry, DEVICE_ID_KEYS)

        if device_id is not None:
            for key, value in entry.items():
                _add_telemetry_sensor(payload, key, value, device_id)

            legacy_sensors = entry.get("sensors")
            if isinstance(legacy_sensors, (list, tuple)):
                for sensor in legacy_sensors:
                    if not isinstance(sensor, dict):
                        continue
                    key = sensor.get("type")
                    device = _first_present(sensor, DEVICE_ID_KEYS, device_id)
                    sensor_id = _first_present(sensor, SENSOR_KEYS)
                    value = sensor.get(key) if key else None
                    if value is None:
                        value = _first_present(sensor, VALUE_KEYS)
                    _add_telemetry_sensor(payload, key, value, device)
                    if key and sensor_id is not None and key in payload:
                        payload[key]["sensor"] = sensor_id
            elif isinstance(legacy_sensors, dict):
                for device, readings in legacy_sensors.items():
                    if isinstance(readings, dict):
                        for key, value in readings.items():
                            _add_telemetry_sensor(payload, key, value, device)
            continue

        legacy_sensors = entry.get("sensors")
        if isinstance(legacy_sensors, (list, tuple)):
            for sensor in legacy_sensors:
                if not isinstance(sensor, dict):
                    continue
                key = sensor.get("type")
                device = _first_present(sensor, DEVICE_ID_KEYS + SENSOR_KEYS)
                value = sensor.get(key) if key else None
                if value is None:
                    value = _first_present(sensor, VALUE_KEYS)
                _add_telemetry_sensor(payload, key, value, device)
            continue

        if isinstance(legacy_sensors, dict):
            for device, readings in legacy_sensors.items():
                if isinstance(readings, dict):
                    for key, value in readings.items():
                        _add_telemetry_sensor(payload, key, value, device)
            continue

        for device, readings in entry.items():
            if isinstance(readings, dict):
                for key, value in readings.items():
                    _add_telemetry_sensor(payload, key, value, device)

    return payload
