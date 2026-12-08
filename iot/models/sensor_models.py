from django.conf import settings
from django.db import models

from dashboard.models import TimeStampModel
from iot.models.device_models import DeviceTelemetryKeys


class SensorThreshold(TimeStampModel):
    OPERATOR_CHOICES = [
        ("gt", "Greater Than"),
        ("lt", "Less Than"),
        ("eq", "Equal To"),
        ("neq", "Not Equal To"),
    ]
    SEVERITY_CHOICES = [
        ("info", "Info"),
        ("warning", "Warning"),
        ("critical", "Critical"),
    ]
    telemetry_key = models.ForeignKey(
        DeviceTelemetryKeys,
        on_delete=models.CASCADE,
        related_name="thresholds",
        null=True,
    )
    operator = models.CharField(max_length=10, choices=OPERATOR_CHOICES)
    value = models.FloatField()
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES)
    alert_type = models.CharField(max_length=255, default="General Alarm")

    class Meta:
        db_table = "sensor_threshold"


class SensorAlarm(TimeStampModel):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("acknowledged", "Acknowledged"),
        ("resolved", "Resolved"),
    ]
    rule = models.ForeignKey(
        SensorThreshold, on_delete=models.CASCADE, related_name="alarms"
    )
    telemetry_key = models.ForeignKey(
        DeviceTelemetryKeys,
        on_delete=models.CASCADE,
        related_name="telemetry_key_alarms",
        null=True,
    )
    triggered_value = models.FloatField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="acknowledged_alarms",
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_alarms",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    # Link to support ticket created for this alarm
    ticket = models.ForeignKey(
        "support.SupportTicket",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="alarms",
    )

    class Meta:
        db_table = "sensor_alarm"
        ordering = ["-created_at"]


class SesnorData(models.Model):
    id = models.AutoField(primary_key=True)
    sensor_id = models.CharField(max_length=255, null=False)
    value = models.FloatField(null=False)
    timestamp = models.DateTimeField(null=False)  # the actual numeric reading
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        db_table = "sensor_data"
        ordering = ["-timestamp"]


class SesnorAlarmNotifiction(TimeStampModel):
    id = models.AutoField(primary_key=True)
    heading = models.CharField(max_length=255, null=True)
    description = models.CharField(max_length=255, null=True)
    alarm_id = models.ForeignKey(
        SensorAlarm, on_delete=models.CASCADE, related_name="sesnor_alarm"
    )
    has_seen = models.BooleanField(default=False)
