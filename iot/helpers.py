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
    detail = build_telemetry_sensor(key, value, device_id)
    slot = key
    existing = payload.get(slot)
    if existing is not None and existing["device_id"] != device_id:
        # Two devices reporting the same sensor type in one message must not
        # overwrite each other.
        slot = f"{key}:{device_id}"
    payload[slot] = detail
    return slot


def _add_sensor_list(payload, sensors, default_device=None):
    for sensor in sensors:
        if not isinstance(sensor, dict):
            continue
        key = sensor.get("type")
        sensor_id = _first_present(sensor, SENSOR_KEYS)
        device = _first_present(sensor, DEVICE_ID_KEYS, default_device)
        if device is None:
            device = sensor_id
        value = sensor.get(key) if key else None
        if value is None:
            value = _first_present(sensor, VALUE_KEYS)
        slot = _add_telemetry_sensor(payload, key, value, device)
        if slot and default_device is not None and sensor_id is not None:
            payload[slot]["sensor"] = sensor_id


def _add_device_keyed_readings(payload, mapping):
    for device, readings in mapping.items():
        if not isinstance(readings, dict):
            continue
        for key, value in readings.items():
            _add_telemetry_sensor(payload, key, value, device)


def transform_telemetry_payload(data):
    """Normalize the supported MQTT telemetry shapes into websocket details.

    Args:
        data: One payload dict or a list of them. Supported shapes are flat
            ``{"device_id": ..., "<type>": value}``, a ``sensors`` list or
            device-keyed dict, and a bare ``{device: {type: value}}`` mapping.

    Returns:
        Dict mapping a sensor type (namespaced as ``type:device`` when two
        devices report the same type) to ``{"sensor", "value", "unit",
        "device_id"}``.
    """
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
            _add_sensor_list(payload, legacy_sensors, device_id)
        elif isinstance(legacy_sensors, dict):
            _add_device_keyed_readings(payload, legacy_sensors)
        elif device_id is None:
            _add_device_keyed_readings(payload, entry)

    return payload
