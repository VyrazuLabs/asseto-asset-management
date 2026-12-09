import logging
import re

import redis
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from iot.models.device_models import Device, DeviceTelemetryKeys
from iot.utils.device_pairing_cache import _get_redis_client

logger = logging.getLogger(__name__)

TELEMETRY_KEYS_KEY_PREFIX = "iot:device:telemetry_keys:"
KEY_NAME_MAX_LENGTH = 255
KEY_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.:\-/]+$")
MAX_TELEMETRY_KEYS_PER_DEVICE = 100


def _cache_key(device_id):
    return f"{TELEMETRY_KEYS_KEY_PREFIX}{device_id}"


def _is_cached(client, device_id, key_name):
    return bool(client.sismember(_cache_key(device_id), key_name))


def _is_valid_key_name(key_name):
    if not isinstance(key_name, str):
        return False
    if not key_name or len(key_name) > KEY_NAME_MAX_LENGTH:
        return False
    return bool(KEY_NAME_PATTERN.match(key_name))


def _store_in_db(device_id, key_name):
    """Ensure a telemetry key row exists for the device.

    Returns ``(row_present, created)``. ``row_present`` is True when the row
    already existed or was created, and False when the input was rejected
    (invalid key, unknown device, or the device hit its per-device key cap).
    """
    if not _is_valid_key_name(key_name):
        logger.warning(
            "[Telemetry Keys Cache] Rejecting invalid telemetry key %r for %s",
            key_name,
            device_id,
        )
        return False, False

    try:
        device = (
            Device.undeleted_objects.filter(id=device_id)
            .only("organization_id")
            .first()
        )
        if device is None:
            return False, False

        exists = DeviceTelemetryKeys.objects.filter(
            device_id=device_id, key_name=key_name
        ).exists()
        if not exists:
            key_count = DeviceTelemetryKeys.objects.filter(
                device_id=device_id
            ).count()
            if key_count >= MAX_TELEMETRY_KEYS_PER_DEVICE:
                logger.warning(
                    "[Telemetry Keys Cache] Device %s reached the %s key cap; "
                    "rejecting %r",
                    device_id,
                    MAX_TELEMETRY_KEYS_PER_DEVICE,
                    key_name,
                )
                return False, False

        _, created = DeviceTelemetryKeys.objects.get_or_create(
            device=device,
            key_name=key_name,
            defaults={"organization_id": device.organization_id},
        )
        return True, created
    except (ValidationError, ValueError):
        return False, False
    except IntegrityError:
        # Another writer created the row between our check and insert.
        return True, False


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

    row_present, created = _store_in_db(device_id, key_name)

    if client is not None and row_present:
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
    cached = None
    try:
        client = _get_redis_client()
        cached = client.smembers(_cache_key(device_id))
    except redis.RedisError as exc:
        logger.warning(
            "[Telemetry Keys Cache] Could not read keys for %s: %s", device_id, exc
        )

    if cached:
        return set(cached)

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
