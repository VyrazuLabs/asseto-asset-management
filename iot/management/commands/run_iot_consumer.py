import logging
import signal
import threading

from django.core.management.base import BaseCommand

logger=logging.getLogger(__name__)

class Command(BaseCommand):
    def handle(self, *args, **options):
        from iot.mqtt_client import start_mqtt
        from iot.streaming import start_device_heartbeat_stream, start_sensor_stream

        start_mqtt()
        start_sensor_stream()
        start_device_heartbeat_stream()

        stop= threading.Event()

        def _shutdown(signum, frame):
            logger.info("[IOT Consumer] received signal %s, shutting down", signum)
            stop.set()

        signal.signal(signal.SIGINT, _shutdown)
        signal.signal(signal.SIGTERM, _shutdown)

        logger.info("[IOT Consumer] running (pid=%s)", __import__("os").getpid())
        stop.wait()

        from iot.mqtt_client import get_mqtt_client

        try:
            get_mqtt_client().loop_stop()
            get_mqtt_client().disconnect()
        except Exception:
            pass



