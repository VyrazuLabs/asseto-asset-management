import json
import logging
import queue

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from iot.utils.device_pairing_cache import is_device_telemetry_allowed
from iot.utils.telemetry_keys_cache import register_telemetry_key
from iot.utils.threshold_utils import alarm_engine

logger = logging.getLogger(__name__)


def sensor_websocket_worker(message_queue: queue.Queue):
    channel_layer = get_channel_layer()
    logger.info("[WS worker] started")

    while True:
        payload = message_queue.get()

        try:
            data = json.loads(payload)
            print(data)
        except json.JSONDecodeError:
            data = payload

        logger.info("[WS Worker] Received: %s", data)

        from iot.helpers import transform_telemetry_payload

        transformed = transform_telemetry_payload(data)

        filtered = {}
        for key, sensor in transformed.items():
            device_id = sensor.get("device_id")
            if not device_id:
                logger.warning(
                    "[WS Worker] Skipping sensor %s: missing device_id", key
                )
                continue
            if not is_device_telemetry_allowed(device_id):
                continue
            sensor["device_id"] = device_id
            filtered[key] = sensor

        # Evaluate each sensor reading against all its thresholds, skipping missing values
        for key, sensor in filtered.items():
            device_id = sensor["device_id"]
            try:
                register_telemetry_key(device_id, key)
            except Exception as exc:
                logger.error(
                    "[WS Worker] Telemetry key cache error for %s: %s", key, exc
                )

            try:
                # If the sensor value is None, skip alarm evaluation
                if sensor["value"] is None:
                    logger.info(
                        "[WS Worker] No value for sensor %s, skipping alarm evaluation",
                        key,
                    )
                    continue
                alarm_engine.evaluate(device_id, key, sensor["value"])
            except Exception as exc:
                logger.error("[WS Worker] AlarmEngine error for sensor %s: %s", key, exc)

        if not filtered:
            continue

        async_to_sync(channel_layer.group_send)(
            "sensor_data", {"type": "sensor_message", "data": filtered}
        )
