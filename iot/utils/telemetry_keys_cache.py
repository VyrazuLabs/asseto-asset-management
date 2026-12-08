import logging

import redis

from iot.utils.device_pairing_cache import _get_redis_client

logger = logging.getLogger(__name__)

TELEMETRY_KEYS_KEY_PREFIX = "iot:device:telemetry_keys:"


def _cache_key(device_id):
    return f"{TELEMETRY_KEYS_KEY_PREFIX}{device_id}"


def _is_cached(client, device_id, key_name):
    return bool(client.sismember(_cache_key(device_id), key_name))


def _store_in_db(device_id, key_name):
    from django.core.exceptions import ValidationError
    from django.db import IntegrityError

    from iot.models.device_models import Device, DeviceTelemetryKeys

    try:
        if DeviceTelemetryKeys.objects.filter(
            device_id=device_id, key_name=key_name
        ).exists():
            return False

        device = (
            Device.undeleted_objects.filter(id=device_id)
            .only("organization_id")
            .first()
        )
        if device is None:
            return False

        DeviceTelemetryKeys.objects.create(
            device=device,
            organization_id=device.organization_id,
            key_name=key_name,
        )
        return True
    except (ValidationError, ValueError):
        return False
    except IntegrityError:
        return False


def register_telemetry_key(device_id, key_name):
    """Persist a telemetry key for a device and cache it in Redis.

    Returns ``True`` when the key was newly stored in the database.
    """
    if not device_id or not key_name:
        return False

    device_id = str(device_id)
    key_name = str(key_name)

    client = None
    try:
        client = _get_redis_client()
        if _is_cached(client, device_id, key_name):
            return False
    except redis.RedisError as exc:
        logger.warning(
            "[Telemetry Keys Cache] Could not read %s/%s: %s",
            device_id,
            key_name,
            exc,
        )
        client = None

    created = _store_in_db(device_id, key_name)

    if client is not None:
        try:
            client.sadd(_cache_key(device_id), key_name)
        except redis.RedisError as exc:
            logger.warning(
                "[Telemetry Keys Cache] Could not cache %s/%s: %s",
                device_id,
                key_name,
                exc,
            )

    return created


def get_telemetry_keys(device_id):
    """Return the known telemetry keys for a device, preferring Redis."""
    if not device_id:
        return set()

    device_id = str(device_id)
    client = None
    try:
        client = _get_redis_client()
        cached = client.smembers(_cache_key(device_id))
    except redis.RedisError as exc:
        logger.warning(
            "[Telemetry Keys Cache] Could not read keys for %s: %s", device_id, exc
        )
        cached = None

    if cached:
        return set(cached)

    from django.core.exceptions import ValidationError

    from iot.models.device_models import DeviceTelemetryKeys

    try:
        keys = set(
            DeviceTelemetryKeys.objects.filter(device_id=device_id).values_list(
                "key_name", flat=True
            )
        )
    except (ValidationError, ValueError):
        return set()

    if client is not None and keys:
        try:
            client.sadd(_cache_key(device_id), *keys)
        except redis.RedisError as exc:
            logger.warning(
                "[Telemetry Keys Cache] Could not cache keys for %s: %s",
                device_id,
                exc,
            )

    return keys
