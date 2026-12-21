"""factory_boy factories for the IoT models used in tests."""

import factory
from factory.django import DjangoModelFactory

from assets.models import Asset
from common.factories import OrganizationFactory
from iot.models.device_models import Device, DeviceTelemetryKeys
from iot.models.sensor_models import SensorAlarm, SensorThreshold


class AssetFactory(DjangoModelFactory):
    """Create a minimal ``Asset`` scoped to an organization."""

    class Meta:
        model = Asset

    tag = factory.Sequence(lambda n: f"ASSET-{n:05d}")
    name = factory.Sequence(lambda n: f"Asset {n}")
    organization = factory.SubFactory(OrganizationFactory)


class DeviceFactory(DjangoModelFactory):
    """Create an ``Asset``-backed ``Device`` in an organization."""

    class Meta:
        model = Device

    organization = factory.SubFactory(OrganizationFactory)
    name = factory.Sequence(lambda n: f"Device {n}")
    asset = factory.SubFactory(
        AssetFactory, organization=factory.SelfAttribute("..organization")
    )


class DeviceTelemetryKeysFactory(DjangoModelFactory):
    """Create a telemetry key belonging to a device (and its organization)."""

    class Meta:
        model = DeviceTelemetryKeys

    device = factory.SubFactory(DeviceFactory)
    organization = factory.SelfAttribute("device.organization")
    key_name = factory.Sequence(lambda n: f"telemetry_key_{n}")


class SensorThresholdFactory(DjangoModelFactory):
    """Create a ``SensorThreshold`` bound to a telemetry key."""

    class Meta:
        model = SensorThreshold

    telemetry_key = factory.SubFactory(DeviceTelemetryKeysFactory)
    operator = "gt"
    value = 10.0
    severity = "warning"
    alert_type = "Overheating Detected"


class SensorAlarmFactory(DjangoModelFactory):
    """Create a ``SensorAlarm`` for a threshold and its telemetry key."""

    class Meta:
        model = SensorAlarm

    rule = factory.SubFactory(SensorThresholdFactory)
    telemetry_key = factory.SelfAttribute("rule.telemetry_key")
    triggered_value = 11.0
    status = "active"
