"""Tests for ``_AlarmEngine.evaluate`` using the (device_id, key_name, reading) signature."""

import pytest

from iot.tests.factories import DeviceTelemetryKeysFactory, SensorThresholdFactory
from iot.models.sensor_models import SensorAlarm
from iot.utils.threshold_utils import _AlarmEngine


@pytest.mark.django_db
def test_alarm_engine_evaluate_breaching_reading_creates_alarm():
    # Arrange
    telemetry_key = DeviceTelemetryKeysFactory(key_name="temperature")
    threshold = SensorThresholdFactory(
        telemetry_key=telemetry_key, operator="gt", value=10.0
    )
    engine = _AlarmEngine()

    # Act
    engine.evaluate(
        device_id=str(telemetry_key.device_id),
        key_name="temperature",
        reading=12.5,
    )

    # Assert
    alarm = SensorAlarm.objects.get(rule=threshold)
    assert alarm.telemetry_key_id == telemetry_key.id
    assert alarm.triggered_value == 12.5
    assert alarm.status == "active"


@pytest.mark.django_db
def test_alarm_engine_evaluate_non_breaching_reading_creates_no_alarm():
    # Arrange
    telemetry_key = DeviceTelemetryKeysFactory(key_name="temperature")
    SensorThresholdFactory(telemetry_key=telemetry_key, operator="gt", value=10.0)
    engine = _AlarmEngine()

    # Act
    engine.evaluate(str(telemetry_key.device_id), "temperature", 8.0)

    # Assert
    assert SensorAlarm.objects.count() == 0


@pytest.mark.django_db
def test_alarm_engine_evaluate_unknown_key_creates_no_alarm():
    # Arrange
    telemetry_key = DeviceTelemetryKeysFactory(key_name="temperature")
    SensorThresholdFactory(telemetry_key=telemetry_key, operator="gt", value=10.0)
    engine = _AlarmEngine()

    # Act
    engine.evaluate(str(telemetry_key.device_id), "humidity", 99.0)

    # Assert
    assert SensorAlarm.objects.count() == 0


@pytest.mark.django_db
def test_alarm_engine_evaluate_repeated_breach_within_cooldown_creates_one_alarm():
    # Arrange
    telemetry_key = DeviceTelemetryKeysFactory(key_name="temperature")
    SensorThresholdFactory(telemetry_key=telemetry_key, operator="gt", value=10.0)
    engine = _AlarmEngine()
    device_id = str(telemetry_key.device_id)

    # Act
    engine.evaluate(device_id, "temperature", 12.0)
    engine.evaluate(device_id, "temperature", 13.0)

    # Assert
    assert SensorAlarm.objects.count() == 1
