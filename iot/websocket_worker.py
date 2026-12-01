import json
import queue

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from iot.utils.device_pairing_cache import is_device_telemetry_allowed
from iot.utils.threshold_utils import alarm_engine


def sensor_websocket_worker(message_queue: queue.Queue):
    channel_layer = get_channel_layer()
    print("[WS worker] started")

    while True:
        payload = message_queue.get()

        try:
            data = json.loads(payload)

        except json.JSONDecodeError:
            data = payload

        print(f"[WS Worker] Recieved: {data}")

        from iot.helpers import transform_telemetry_payload

        transformed = transform_telemetry_payload(data)
        filtered = {
            key: sensor
            for key, sensor in transformed.items()
            if is_device_telemetry_allowed(sensor.get("device_id") or sensor.get("sensor"))
        }

        # Evaluate each sensor reading against all its thresholds, skipping missing values
        for key, sensor in filtered.items():
            try:
                # If the sensor value is None, skip alarm evaluation
                if sensor["value"] is None:
                    print(
                        f"[WS Worker] No value for sensor {key}, skipping alarm evaluation"
                    )
                    continue
                alarm_engine.evaluate(sensor["sensor"], sensor["value"])
            except Exception as exc:
                print(f"[WS Worker] AlarmEngine error for sensor {key}: {exc}")

        if not filtered:
            continue

        async_to_sync(channel_layer.group_send)(
            "sensor_data", {"type": "sensor_message", "data": filtered}
        )
