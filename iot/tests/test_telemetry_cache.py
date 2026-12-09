"""Tests for the Redis/DB telemetry key registration cache."""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
import redis
from django.db import IntegrityError

from iot.tests.factories import DeviceFactory
from iot.models.device_models import DeviceTelemetryKeys
from iot.utils import telemetry_keys_cache


def _redis_client(cached=False):
    client = MagicMock()
    client.sismember.return_value = cached
    return client


@pytest.mark.django_db
def test_register_telemetry_key_redis_down_stores_key_in_database():
    # Arrange
    device = DeviceFactory()

    # Act
    with patch.object(
        telemetry_keys_cache,
        "_get_redis_client",
        side_effect=redis.RedisError("redis down"),
    ):
        created = telemetry_keys_cache.register_telemetry_key(
            str(device.id), "temperature"
        )

    # Assert
    assert created is True
    assert DeviceTelemetryKeys.objects.filter(
        device=device, key_name="temperature"
    ).exists()


@pytest.mark.django_db
def test_register_telemetry_key_missing_device_skips_storage_and_cache():
    # Arrange
    missing_device_id = str(uuid4())
    client = _redis_client(cached=False)

    # Act
    with patch.object(telemetry_keys_cache, "_get_redis_client", return_value=client):
        created = telemetry_keys_cache.register_telemetry_key(
            missing_device_id, "temperature"
        )

    # Assert
    assert created is False
    assert DeviceTelemetryKeys.objects.filter(device_id=missing_device_id).count() == 0
    client.sadd.assert_not_called()


@pytest.mark.django_db
def test_register_telemetry_key_integrity_error_is_treated_as_existing():
    # Arrange
    device = DeviceFactory()
    client = _redis_client(cached=False)

    # Act
    with (
        patch.object(telemetry_keys_cache, "_get_redis_client", return_value=client),
        patch.object(
            DeviceTelemetryKeys.objects,
            "get_or_create",
            side_effect=IntegrityError("duplicate key"),
        ),
    ):
        created = telemetry_keys_cache.register_telemetry_key(
            str(device.id), "temperature"
        )

    # Assert
    assert created is False
    client.sadd.assert_called_once()


@pytest.mark.django_db
def test_register_telemetry_key_at_per_device_cap_rejects_new_key():
    # Arrange
    device = DeviceFactory()
    DeviceTelemetryKeys.objects.bulk_create(
        [
            DeviceTelemetryKeys(
                device=device,
                organization=device.organization,
                key_name=f"existing_{index}",
            )
            for index in range(telemetry_keys_cache.MAX_TELEMETRY_KEYS_PER_DEVICE)
        ]
    )
    client = _redis_client(cached=False)

    # Act
    with patch.object(telemetry_keys_cache, "_get_redis_client", return_value=client):
        created = telemetry_keys_cache.register_telemetry_key(
            str(device.id), "brand_new_key"
        )

    # Assert
    assert created is False
    assert not DeviceTelemetryKeys.objects.filter(
        device=device, key_name="brand_new_key"
    ).exists()
    client.sadd.assert_not_called()
