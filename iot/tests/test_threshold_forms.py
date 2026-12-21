"""Tests for ``SensorThresholdForm`` org scoping and validation."""

import pytest

from common.factories import OrganizationFactory
from iot.tests.factories import DeviceFactory, DeviceTelemetryKeysFactory
from iot.forms.threshold_forms import SensorThresholdForm


@pytest.mark.django_db
def test_sensor_threshold_form_no_organization_has_no_choices():
    # Arrange / Act
    form = SensorThresholdForm(organization=None)

    # Assert
    assert list(form.fields["device"].queryset) == []
    assert list(form.fields["telemetry_key"].queryset) == []


@pytest.mark.django_db
def test_sensor_threshold_form_bad_device_uuid_adds_form_error():
    # Arrange
    organization = OrganizationFactory()
    data = {
        "device": "not-a-uuid",
        "telemetry_key": "",
        "alert_type": "Overheat",
        "operator": "gt",
        "value": "10",
        "severity": "warning",
    }

    # Act
    form = SensorThresholdForm(data=data, organization=organization)
    is_valid = form.is_valid()

    # Assert
    assert is_valid is False
    assert "device" in form.errors


@pytest.mark.django_db
def test_sensor_threshold_form_cross_tenant_key_is_rejected():
    # Arrange
    organization = OrganizationFactory()
    device = DeviceFactory(organization=organization)
    other_tenant_key = DeviceTelemetryKeysFactory(key_name="temperature")
    data = {
        "device": str(device.id),
        "telemetry_key": str(other_tenant_key.id),
        "alert_type": "Overheat",
        "operator": "gt",
        "value": "10",
        "severity": "warning",
    }

    # Act
    form = SensorThresholdForm(data=data, organization=organization)
    is_valid = form.is_valid()

    # Assert
    assert is_valid is False
    assert "telemetry_key" in form.errors
