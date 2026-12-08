from django.apps import AppConfig

from iot.streaming import start_device_heartbeat_stream, start_sensor_stream


class IotSensorsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "iot"
