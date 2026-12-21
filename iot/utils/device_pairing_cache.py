import logging
from uuid import UUID

import redis
from django.conf import settings

logger = logging.getLogger(__name__)

DEVICE_PAIRING_HASH = "iot:devices:pairing"
UNPAIRED = "unpaired"
PAIRING = "pairing"
PAIRED = "paired"
VERIFIED = "verified"
PAIRING_STATES = {PAIRING, PAIRED, VERIFIED}
TELEMETRY_ALLOWED_STATES = {PAIRED, VERIFIED}

_client = None


def _get_redis_client():
    global _client
    if _client is None:
        _client = redis.Redis.from_url(
            getattr(settings, "REDIS_URL", "redis://127.0.0.1:6379/0"),
            decode_responses=True,
            socket_connect_timeout=1,
        )
    return _client


def normalize_device_id(device_id):
    """Return the canonical 32-char hex form of a device UUID.

    Args:
        device_id: UUID instance or string, dashed or hex.

    Returns:
        Hex string, or None when the value is empty or not a valid UUID.
    """
    if not device_id:
        return None
    try:
        return UUID(str(device_id)).hex
    except ValueError:
        return None


def _set_state(device_id, state) -> bool:
    key = normalize_device_id(device_id)
    if key is None:
        return False
    try:
        _get_redis_client().hset(DEVICE_PAIRING_HASH, key, state)
    except redis.RedisError as exc:
        logger.warning("[Pairing Cache] Could not set %s to %s: %s", key, state, exc)
        return False
    return True


def mark_device_pairing(device_id) -> bool:
    """Cache the device as pairing. Returns False if the cache write failed."""
    return _set_state(device_id, PAIRING)


def mark_device_paired(device_id) -> bool:
    """Cache the device as paired. Returns False if the cache write failed."""
    return _set_state(device_id, PAIRED)


def mark_device_unpaired(device_id) -> bool:
    """Cache the device as unpaired. Returns False if the cache write failed."""
    return _set_state(device_id, UNPAIRED)


def clear_device_state(device_id) -> bool:
    """Drop the cached state so reads fall back to the database.

    Used when a cache write failed after the database was already updated,
    so a stale entry cannot contradict the database.
    """
    key = normalize_device_id(device_id)
    if key is None:
        return False
    try:
        _get_redis_client().hdel(DEVICE_PAIRING_HASH, key)
    except redis.RedisError as exc:
        logger.warning("[Pairing Cache] Could not clear %s: %s", key, exc)
        return False
    return True


def _db_has_state(key, states) -> bool:
    from iot.models.device_models import Device

    return Device.undeleted_objects.filter(id=key, is_paired__in=states).exists()


def _is_state_allowed(device_id, cache_states, db_states) -> bool:
    key = normalize_device_id(device_id)
    if key is None:
        return False
    try:
        state = _get_redis_client().hget(DEVICE_PAIRING_HASH, key)
    except redis.RedisError as exc:
        logger.warning("[Pairing Cache] Could not read %s: %s", key, exc)
        return _db_has_state(key, db_states)
    if state is None:
        return _db_has_state(key, db_states)
    return state in cache_states


def is_device_paired_and_verified(device_id) -> bool:
    """Whether the device is pairing or paired, per cache with DB fallback."""
    from iot.models.device_models import Device

    return _is_state_allowed(
        device_id,
        PAIRING_STATES,
        [Device.PairingChoice.PAIRING, Device.PairingChoice.PAIRED],
    )


def is_device_telemetry_allowed(device_id) -> bool:
    """Whether telemetry may be accepted, per cache with DB fallback."""
    from iot.models.device_models import Device

    return _is_state_allowed(
        device_id, TELEMETRY_ALLOWED_STATES, [Device.PairingChoice.PAIRED]
    )
