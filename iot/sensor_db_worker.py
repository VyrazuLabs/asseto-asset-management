from datetime import datetime, timezone
import json
import logging
import queue
import threading
import time

from iot.utils.device_pairing_cache import (
    is_device_telemetry_allowed,
    normalize_device_id,
)

logger = logging.getLogger(__name__)

BATCH_SIZE: int = 500  # flush early when this many records queue up
FLUSH_INTERVAL: float = 0.3  # seconds between periodic flushes

VALUE_KEYS = ("value", "reading", "reading_value", "measurement")
LEGACY_TYPE_KEYS = ("temperature", "humidity", "sound")
TELEMETRY_KEY_NAME_KEYS = ("type", "key", "name", "sensor_name", "id", "sensor_id")
META_KEYS = {
    "device_id",
    "device",
    "timestamp",
    "sensors",
    "sensor",
    "sensor_id",
    "id",
    "unit",
    "type",
}


def _coerce_float(raw):
    if raw is None or isinstance(raw, bool):
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _extract_value(sensor: dict):
    if not isinstance(sensor, dict):
        return _coerce_float(sensor)

    sensor_type = sensor.get("type")
    keys = []
    if isinstance(sensor_type, str) and sensor_type:
        keys.append(sensor_type)
    keys.extend(VALUE_KEYS)
    keys.extend(key for key in LEGACY_TYPE_KEYS if key not in keys)

    for key in keys:
        raw = sensor.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        value = _coerce_float(raw)
        if value is not None:
            return value
    return None


def _extract_telemetry_key_name(sensor: dict, fallback=None):
    if isinstance(sensor, dict):
        for key in TELEMETRY_KEY_NAME_KEYS:
            value = sensor.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if value is not None and not isinstance(value, (dict, list, bool)):
                value = str(value).strip()
                if value:
                    return value
    if isinstance(fallback, str) and fallback.strip():
        return fallback.strip()
    return None


def _iter_readings(entry: dict):
    """Yield (device_id, telemetry_key_name, value) readings from a payload.

    Supports:
    - flat payloads: {"device_id": ..., "timestamp": ..., "sound": {"reading": 1}}
    - sensors-list payloads: {"device_id": ..., "timestamp": ..., "sensors": [{...}]}
    - device-keyed sensor maps: {"timestamp": ..., "sensors": {"<device>": {...}}}
    """
    if not isinstance(entry, dict):
        return

    entry_device_id = normalize_device_id(entry.get("device_id"))
    sensors = entry.get("sensors")

    # Shape: {"sensors": [{"type": "temp", "value": 1, ...}, ...]}
    if isinstance(sensors, (list, tuple)):
        for sensor in sensors:
            if not isinstance(sensor, dict):
                continue
            device_id = (
                normalize_device_id(sensor.get("device_id") or sensor.get("device"))
                or entry_device_id
            )
            key_name = _extract_telemetry_key_name(sensor)
            value = _extract_value(sensor)
            if device_id and key_name and value is not None:
                yield device_id, key_name, value
        return

    # Shape: {"sensors": {"<device_id>": {"temp": 1, ...}}}
    if isinstance(sensors, dict):
        for sensor_device, readings in sensors.items():
            device_id = normalize_device_id(sensor_device) or entry_device_id
            if not isinstance(readings, dict):
                continue
            for key_name, raw_value in readings.items():
                if key_name in META_KEYS:
                    continue
                if isinstance(raw_value, dict):
                    reading_device = (
                        normalize_device_id(
                            raw_value.get("device_id") or raw_value.get("device")
                        )
                        or device_id
                    )
                    nested_key = _extract_telemetry_key_name(
                        raw_value, fallback=key_name
                    )
                    value = _extract_value(raw_value)
                else:
                    reading_device = device_id
                    nested_key = key_name
                    value = _coerce_float(raw_value)
                if reading_device and nested_key and value is not None:
                    yield reading_device, nested_key, value
        return

    # Shape: flat payload with telemetry keys at top level.
    if entry_device_id is None:
        # Shape: {"<device_id>": {"temp": 1}}
        for device_key, readings in entry.items():
            device_id = normalize_device_id(device_key)
            if device_id is None or not isinstance(readings, dict):
                continue
            for key_name, raw_value in readings.items():
                if key_name in META_KEYS:
                    continue
                if isinstance(raw_value, dict):
                    nested_key = _extract_telemetry_key_name(
                        raw_value, fallback=key_name
                    )
                    value = _extract_value(raw_value)
                else:
                    nested_key = key_name
                    value = _coerce_float(raw_value)
                if nested_key and value is not None:
                    yield device_id, nested_key, value
        return

    for key_name, raw_value in entry.items():
        if key_name in META_KEYS:
            continue
        if isinstance(raw_value, dict):
            nested_key = _extract_telemetry_key_name(raw_value, fallback=key_name)
            value = _extract_value(raw_value)
        else:
            nested_key = key_name
            value = _coerce_float(raw_value)
        if nested_key and value is not None:
            yield entry_device_id, nested_key, value


def _resolve_telemetry_key_id(device_id: str, key_name: str, cache: dict):
    """Return DeviceTelemetryKeys.id for (device, key_name), creating if needed."""
    cache_key = (device_id, key_name)
    if cache_key in cache:
        return cache[cache_key]

    from iot.models.device_models import Device, DeviceTelemetryKeys

    telemetry_key = (
        DeviceTelemetryKeys.objects.filter(device_id=device_id, key_name=key_name)
        .values("id")
        .first()
    )
    if telemetry_key:
        cache[cache_key] = telemetry_key["id"]
        return cache[cache_key]

    device = (
        Device.undeleted_objects.filter(id=device_id)
        .only("id", "organization_id")
        .first()
    )
    if device is None:
        cache[cache_key] = None
        return None

    obj, _ = DeviceTelemetryKeys.objects.get_or_create(
        device=device,
        key_name=key_name,
        defaults={"organization_id": device.organization_id},
    )
    cache[cache_key] = obj.id
    return obj.id


def _bulk_insert(batch: list) -> None:
    """Import models here to avoid AppRegistryNotReady at module load time."""

    """Late import, Django ORM must not be touched at module level because
    this module is imported before Django's app registry is ready."""

    from iot.models.sensor_models import SesnorData

    objects = []
    telemetry_key_cache = {}
    pairing_cache = {}
    for entry in batch:

        # skip the data if timestamp is missing
        if not isinstance(entry, dict) or entry.get("timestamp") is None:
            continue

        # Timestamp from MQTT broker is in milliseconds — convert to seconds
        raw_ts = entry.get("timestamp")
        try:
            timestamp = datetime.fromtimestamp(float(raw_ts) / 1000, tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            logger.warning(
                "[DB Worker] Skipping record with invalid timestamp: %s", entry
            )
            continue

        try:
            for device_id, key_name, value in _iter_readings(entry):
                if device_id not in pairing_cache:
                    pairing_cache[device_id] = is_device_telemetry_allowed(device_id)
                # Only persist telemetry for paired/allowed devices.
                if not pairing_cache[device_id]:
                    continue

                telemetry_key_id = _resolve_telemetry_key_id(
                    device_id, key_name, telemetry_key_cache
                )
                if telemetry_key_id is None:
                    continue

                objects.append(
                    SesnorData(
                        device_id=device_id,
                        telemetry_key_id=telemetry_key_id,
                        value=value,
                        timestamp=timestamp,
                    )
                )
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("[DB Worker] Skipping malformed record %s — %s", entry, exc)

    if objects:
        try:
            SesnorData.objects.bulk_create(objects, ignore_conflicts=True)
            logger.debug("[DB Worker] Inserted %d records", len(objects))
        except Exception as exc:
            logger.error("[DB Worker] bulk_create failed: %s", exc)


def sensor_db_worker(message_queue: queue.Queue) -> None:
    """
    Long-running thread target.

    Reads JSON payloads from *message_queue*, buffers them, and flushes
    to the DB either when the batch is full or on the periodic timer.

    """

    buffer: list = []
    lock = threading.Lock()
    last_flush = time.monotonic()

    def flush() -> None:
        nonlocal buffer, last_flush
        with lock:
            if not buffer:
                last_flush = time.monotonic()
                return
            batch, buffer = buffer, []
        # DB I/O outside the lock so other threads can keep appending.
        _bulk_insert(batch)
        last_flush = time.monotonic()

    logger.info(
        "[DB Worker] started — batch=%d interval=%.1fs", BATCH_SIZE, FLUSH_INTERVAL
    )

    while True:
        # Block for at most FLUSH_INTERVAL before doing a periodic flush.
        timeout = max(0.0, FLUSH_INTERVAL - (time.monotonic() - last_flush))
        try:
            payload = message_queue.get(timeout=timeout)
        except queue.Empty:
            # Periodic flush... nothing new arrived in time.
            flush()
            continue

        # Parse the incoming payload.
        try:
            data = json.loads(payload) if isinstance(payload, str) else payload
        except json.JSONDecodeError:
            logger.warning("[DB Worker] Non-JSON payload dropped: %s", payload)
            continue

        with lock:
            buffer.append(data)
            should_flush = len(buffer) >= BATCH_SIZE

        if should_flush:
            flush()
