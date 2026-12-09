"""Tests for the ``telemetry_keys_by_device`` JSON view."""

import pytest
from django.urls import Resolver404, resolve, reverse

from common.factories import UserFactory
from iot.tests.factories import DeviceFactory, DeviceTelemetryKeysFactory


@pytest.mark.django_db
def test_telemetry_keys_by_device_same_org_device_returns_keys(client):
    # Arrange
    user = UserFactory()
    device = DeviceFactory(organization=user.organization)
    DeviceTelemetryKeysFactory(device=device, key_name="temperature")
    url = reverse("iot:telemetry_keys_by_device", kwargs={"device_id": device.id})
    client.force_login(user)

    # Act
    response = client.get(url)

    # Assert
    assert response.status_code == 200
    assert [key["key_name"] for key in response.json()["telemetry_keys"]] == [
        "temperature"
    ]


@pytest.mark.django_db
def test_telemetry_keys_by_device_other_org_device_returns_empty(client):
    # Arrange
    user = UserFactory()
    other_org_device = DeviceFactory()
    DeviceTelemetryKeysFactory(device=other_org_device, key_name="temperature")
    url = reverse(
        "iot:telemetry_keys_by_device", kwargs={"device_id": other_org_device.id}
    )
    client.force_login(user)

    # Act
    response = client.get(url)

    # Assert
    assert response.status_code == 200
    assert response.json()["telemetry_keys"] == []


def test_telemetry_keys_by_device_bad_uuid_does_not_match_route():
    # Arrange
    url = "/iot/telemetry-keys-by-device/not-a-uuid/"

    # Act / Assert
    with pytest.raises(Resolver404):
        resolve(url)


@pytest.mark.django_db
def test_telemetry_keys_by_device_anonymous_user_redirected_to_login(client):
    # Arrange
    device = DeviceFactory()
    url = reverse("iot:telemetry_keys_by_device", kwargs={"device_id": device.id})

    # Act
    response = client.get(url)

    # Assert
    assert response.status_code == 302
    assert response.url.startswith(reverse("authentication:login"))
