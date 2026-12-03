import json
import logging
import queue

from iot.models.device_models import Device
from iot.utils.device_pairing_cache import (
    clear_device_state,
    is_device_paired_and_verified,
    mark_device_paired,
    normalize_device_id,
)

logger = logging.getLogger(__name__)


def parse_device_heartbeat(message):
    if isinstance(message, tuple) and len(message) == 2:
        topic, payload = message
    else:
        topic, payload = "", message

    parts = topic.split("/")
    device_type = parts[1] if len(parts) > 1 else None
    device_id = parts[2] if len(parts) > 2 else None

    try:
        data = json.loads(payload) if isinstance(payload, str) else payload
    except json.JSONDecodeError:
        data = {"raw": payload}

    return device_type, device_id, data


def complete_device_pairing(device_id) -> bool:
    """Move a device from PAIRING to PAIRED in the database and cache.

    Args:
        device_id: Device UUID (dashed or hex) taken from the MQTT topic.

    Returns:
        True if a device was transitioned, False otherwise.
    """
    key = normalize_device_id(device_id)
    if key is None:
        return False
    updated = Device.undeleted_objects.filter(
        id=key,
        is_paired=Device.PairingChoice.PAIRING,
    ).update(is_paired=Device.PairingChoice.PAIRED)
    if updated and not mark_device_paired(key):
        # A stale "pairing" cache entry would block telemetry for a PAIRED
        # device; dropping it makes reads fall back to the database.
        clear_device_state(key)
    return bool(updated)


def process_device_heartbeat(message) -> bool:
    """Handle one heartbeat: finish pairing for a pairing device.

    Args:
        message: ``(topic, payload)`` tuple or a bare payload.

    Returns:
        True if the heartbeat came from a pairing or paired device.
    """
    device_type, device_id, data = parse_device_heartbeat(message)

    if not is_device_paired_and_verified(device_id):
        logger.info(
            "[Device Heartbeat Worker] Ignoring unverified device %s", device_id
        )
        return False

    complete_device_pairing(device_id)
    logger.info(
        "[Device Heartbeat Worker] type=%s device_id=%s data=%s",
        device_type,
        device_id,
        data,
    )
    return True


def device_heartbeat_worker(message_queue: queue.Queue) -> None:
    from django.db import close_old_connections

    logger.info("[Device Heartbeat Worker] started")

    while True:
        try:
            message = message_queue.get()
            process_device_heartbeat(message)
        except Exception:
            logger.exception("[Device Heartbeat Worker] Error processing heartbeat")
        finally:
            close_old_connections()
