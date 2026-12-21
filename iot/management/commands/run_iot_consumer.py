import logging
import os
import signal
import threading

from django.core.management.base import BaseCommand

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    """Run the long-lived MQTT consumer for IoT telemetry and heartbeats."""

    help = "Run the IoT MQTT consumer (sensor and heartbeat streams)."

    def handle(self, *args, **options):
        from iot.mqtt_client import get_mqtt_client, start_mqtt
        from iot.streaming import start_device_heartbeat_stream, start_sensor_stream

        start_mqtt()
        start_sensor_stream()
        start_device_heartbeat_stream()

        stop = threading.Event()

        def _shutdown(signum, frame):
            logger.info("[IOT Consumer] received signal %s, shutting down", signum)
            stop.set()

        signal.signal(signal.SIGINT, _shutdown)
        signal.signal(signal.SIGTERM, _shutdown)

        logger.info("[IOT Consumer] running (pid=%s)", os.getpid())
        stop.wait()

        try:
            get_mqtt_client().loop_stop()
            get_mqtt_client().disconnect()
        except Exception as exc:
            logger.warning("[IOT Consumer] Error during shutdown: %s", exc)
