from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

import paho.mqtt.client as mqtt
import redis
from django.http import Http404
import redis
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase

from iot import mqtt_client
from iot.device_heartbeat_worker import parse_device_heartbeat, process_device_heartbeat
from iot.helpers import transform_telemetry_payload
from iot.models.device_models import Device
from iot.streaming import DEVICE_HEARTBEAT_TOPIC
from iot.device_heartbeat_worker import complete_device_pairing
from iot.utils import device_pairing_cache, device_utils, telemetry_keys_cache
from iot.views import iot_device_views

DEVICE_ID = "0123456789abcdef0123456789abcdef"


class DeviceHeartbeatQueueTests(SimpleTestCase):
    def setUp(self):
        self.original_listeners = mqtt_client._topic_listeners
        mqtt_client._topic_listeners = {}
        self.subscribe_patcher = patch.object(mqtt_client._mqtt_client, "subscribe")
        self.subscribe_patcher.start()
        self.addCleanup(self.subscribe_patcher.stop)

    def tearDown(self):
        mqtt_client._topic_listeners = self.original_listeners

    def test_topic_matches_all_device_heartbeats(self):
        self.assertTrue(
            mqtt.topic_matches_sub(
                DEVICE_HEARTBEAT_TOPIC, "device/device/device1/heartbeat"
            )
        )
        self.assertTrue(
            mqtt.topic_matches_sub(
                DEVICE_HEARTBEAT_TOPIC, f"device/sensor/{DEVICE_ID}/heartbeat"
            )
        )
        self.assertFalse(
            mqtt.topic_matches_sub(DEVICE_HEARTBEAT_TOPIC, "devices/device1/heartbeat")
        )

    def test_heartbeat_queue_receives_topic_and_payload(self):
        heartbeat_queue = mqtt_client.subscribe_and_listen(
            DEVICE_HEARTBEAT_TOPIC, include_topic=True
        )
        message = SimpleNamespace(
            topic="device/device/device1/heartbeat",
            payload=b'{"status":"alive"}',
        )

        mqtt_client.on_message(None, None, message)

        self.assertEqual(
            heartbeat_queue.get_nowait(),
            ("device/device/device1/heartbeat", '{"status":"alive"}'),
        )

    def test_existing_queues_still_receive_payload_only(self):
        sensor_queue = mqtt_client.subscribe_and_listen("sensor/+/heartbeat")
        heartbeat_queue = mqtt_client.subscribe_and_listen(
            DEVICE_HEARTBEAT_TOPIC, include_topic=True
        )
        message = SimpleNamespace(topic="sensor/sensor1/heartbeat", payload=b"alive")

        mqtt_client.on_message(None, None, message)

        self.assertEqual(sensor_queue.get_nowait(), "alive")
        self.assertTrue(heartbeat_queue.empty())

    def test_parse_device_heartbeat(self):
        self.assertEqual(
            parse_device_heartbeat(
                (f"device/temperature/{DEVICE_ID}/heartbeat", '{"status":"alive"}')
            ),
            ("temperature", DEVICE_ID, {"status": "alive"}),
        )


class DeviceHeartbeatPairingTests(SimpleTestCase):
    def test_worker_ignores_unverified_device(self):
        message = (f"device/device/{DEVICE_ID}/heartbeat", '{"status":"alive"}')

        with (
            patch(
                "iot.device_heartbeat_worker.is_device_paired_and_verified",
                return_value=False,
            ) as is_paired,
            patch("iot.device_heartbeat_worker.complete_device_pairing") as complete,
        ):
            result = process_device_heartbeat(message)

        self.assertFalse(result)
        is_paired.assert_called_once_with(DEVICE_ID)
        complete.assert_not_called()

    def test_worker_accepts_paired_device(self):
        message = (f"device/device/{DEVICE_ID}/heartbeat", '{"status":"alive"}')

        with (
            patch(
                "iot.device_heartbeat_worker.is_device_paired_and_verified",
                return_value=True,
            ) as is_paired,
            patch("iot.device_heartbeat_worker.complete_device_pairing") as complete,
        ):
            result = process_device_heartbeat(message)

        self.assertTrue(result)
        is_paired.assert_called_once_with(DEVICE_ID)
        complete.assert_called_once_with(DEVICE_ID)


class DevicePairingCacheTests(SimpleTestCase):
    def test_mark_and_check_pairing_state(self):
        redis_client = Mock()
        redis_client.hget.return_value = device_pairing_cache.PAIRING

        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            device_pairing_cache.mark_device_pairing(DEVICE_ID)
            is_paired = device_pairing_cache.is_device_paired_and_verified(DEVICE_ID)

        redis_client.hset.assert_called_once_with(
            device_pairing_cache.DEVICE_PAIRING_HASH,
            DEVICE_ID,
            device_pairing_cache.PAIRING,
        )
        redis_client.hget.assert_called_once_with(
            device_pairing_cache.DEVICE_PAIRING_HASH, DEVICE_ID
        )
        self.assertTrue(is_paired)

    def test_mark_unpaired_disables_pairing_check(self):
        redis_client = Mock()
        redis_client.hget.return_value = device_pairing_cache.UNPAIRED

        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            device_pairing_cache.mark_device_unpaired(DEVICE_ID)
            is_paired = device_pairing_cache.is_device_paired_and_verified(DEVICE_ID)

        redis_client.hset.assert_called_once_with(
            device_pairing_cache.DEVICE_PAIRING_HASH,
            DEVICE_ID,
            device_pairing_cache.UNPAIRED,
        )
        self.assertFalse(is_paired)


class TelemetryKeysCacheTests(SimpleTestCase):
    def test_cached_key_skips_database_check(self):
        redis_client = Mock()
        redis_client.sismember.return_value = True

        with (
            patch.object(
                telemetry_keys_cache,
                "_get_redis_client",
                return_value=redis_client,
            ),
            patch.object(telemetry_keys_cache, "_store_in_db") as store_in_db,
        ):
            created = telemetry_keys_cache.register_telemetry_key(
                DEVICE_ID, "temperature"
            )

        self.assertFalse(created)
        store_in_db.assert_not_called()
        redis_client.sadd.assert_not_called()

    def test_new_key_is_stored_in_db_and_redis(self):
        redis_client = Mock()
        redis_client.sismember.return_value = False

        with (
            patch.object(
                telemetry_keys_cache,
                "_get_redis_client",
                return_value=redis_client,
            ),
            patch.object(
                telemetry_keys_cache, "_store_in_db", return_value=(True, True)
            ) as store_in_db,
        ):
            created = telemetry_keys_cache.register_telemetry_key(DEVICE_ID, "humidity")

        self.assertTrue(created)
        store_in_db.assert_called_once_with(DEVICE_ID, "humidity")
        redis_client.sadd.assert_called_once_with(
            f"{telemetry_keys_cache.TELEMETRY_KEYS_KEY_PREFIX}{DEVICE_ID}",
            "humidity",
        )

    def test_redis_failure_still_stores_key_in_db(self):
        redis_client = Mock()
        redis_client.sismember.side_effect = redis.RedisError("down")

        with (
            patch.object(
                telemetry_keys_cache,
                "_get_redis_client",
                return_value=redis_client,
            ),
            patch.object(
                telemetry_keys_cache, "_store_in_db", return_value=(True, True)
            ) as store_in_db,
        ):
            created = telemetry_keys_cache.register_telemetry_key(DEVICE_ID, "pressure")

        self.assertTrue(created)
        store_in_db.assert_called_once_with(DEVICE_ID, "pressure")


class PairDeviceViewTests(SimpleTestCase):
    def test_pair_device_marks_device_as_pairing(self):
        device = SimpleNamespace(
            id=DEVICE_ID,
            name="Test Device",
            is_paired=Device.PairingChoice.UNPAIRED,
            save=Mock(),
        )
        request = RequestFactory().post("/")
        request.user = SimpleNamespace(organization=object(), is_authenticated=True)
        view = iot_device_views.paired_device_and_fetched_sesnors.__wrapped__

        with (
            patch.object(
                iot_device_views, "get_object_or_404", return_value=device
            ) as get_device,
            patch.object(iot_device_views, "mark_device_pairing") as mark_pairing,
            patch.object(iot_device_views.messages, "success"),
            patch.object(
                iot_device_views, "redirect", return_value="redirected"
            ) as redirect_mock,
        ):
            response = view(request, DEVICE_ID)

        self.assertEqual(response, "redirected")
        self.assertEqual(device.is_paired, Device.PairingChoice.PAIRING)
        device.save.assert_called_once_with(update_fields=["is_paired", "updated_at"])
        mark_pairing.assert_called_once_with(DEVICE_ID)
        get_device.assert_called_once()
        redirect_mock.assert_called_once_with("iot:devices_list")

    def test_pair_device_rejects_get(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(organization=object(), is_authenticated=True)
        view = iot_device_views.paired_device_and_fetched_sesnors.__wrapped__

        response = view(request, DEVICE_ID)

        self.assertEqual(response.status_code, 405)

    def test_unpair_device_marks_device_as_unpaired(self):
        device = SimpleNamespace(
            id=DEVICE_ID,
            name="Test Device",
            is_paired=Device.PairingChoice.PAIRED,
            save=Mock(),
        )
        request = RequestFactory().post("/")
        request.user = SimpleNamespace(organization=object(), is_authenticated=True)
        view = iot_device_views.unpair_device.__wrapped__

        with (
            patch.object(
                iot_device_views, "get_object_or_404", return_value=device
            ) as get_device,
            patch.object(iot_device_views, "mark_device_unpaired") as mark_unpaired,
            patch.object(iot_device_views.messages, "success"),
            patch.object(
                iot_device_views, "redirect", return_value="redirected"
            ) as redirect_mock,
        ):
            response = view(request, DEVICE_ID)

        self.assertEqual(response, "redirected")
        self.assertEqual(device.is_paired, Device.PairingChoice.UNPAIRED)
        device.save.assert_called_once_with(update_fields=["is_paired", "updated_at"])
        mark_unpaired.assert_called_once_with(DEVICE_ID)
        get_device.assert_called_once()
        redirect_mock.assert_called_once_with("iot:devices_list")


class PairingStatusViewTests(SimpleTestCase):
    def test_pairing_status_renders_current_state(self):
        device = SimpleNamespace(id=UUID(DEVICE_ID), is_paired=1)
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(organization=object(), is_authenticated=True)
        view = iot_device_views.device_pairing_status.__wrapped__

        with (
            patch.object(
                iot_device_views, "get_object_or_404", return_value=device
            ) as get_device,
            patch.object(
                iot_device_views, "render", return_value="status"
            ) as render_mock,
        ):
            response = view(request, DEVICE_ID)

        self.assertEqual(response, "status")
        get_device.assert_called_once()
        render_mock.assert_called_once_with(
            request,
            "iot_devices/device-pairing-status.html",
            {"device_id": DEVICE_ID, "is_paired": 1},
        )


class PairingStatusTemplateTests(SimpleTestCase):
    def test_pairing_badge_exposes_poll_target_while_pairing(self):
        html = render_to_string(
            "iot_devices/device-pairing-status.html",
            {"device_id": DEVICE_ID, "is_paired": 1},
        )

        self.assertIn('data-pairing-active="true"', html)
        self.assertIn(f"/iot/devices/{DEVICE_ID}/pairing-status", html)
        self.assertIn("spinner-border", html)


class TelemetryPayloadTransformTests(SimpleTestCase):
    def test_flat_payload_becomes_keyed_sensor_details(self):
        payload = {
            "device_id": "machine_001",
            "timestamp": 1795591800000,
            "temperature": 29.5,
            "humidity": 65,
            "sound_level": 42,
            "pressure": 1013.25,
        }

        self.assertEqual(
            transform_telemetry_payload(payload),
            {
                "temperature": {
                    "sensor": "machine_001",
                    "value": 29.5,
                    "unit": "°C",
                    "device_id": "machine_001",
                },
                "humidity": {
                    "sensor": "machine_001",
                    "value": 65,
                    "unit": "%",
                    "device_id": "machine_001",
                },
                "sound_level": {
                    "sensor": "machine_001",
                    "value": 42,
                    "unit": "",
                    "device_id": "machine_001",
                },
                "pressure": {
                    "sensor": "machine_001",
                    "value": 1013.25,
                    "unit": "",
                    "device_id": "machine_001",
                },
            },
        )

    def test_nested_sensor_details_are_preserved(self):
        payload = {
            "device_id": "machine_001",
            "temperature": {
                "sensor": "temp_probe_1",
                "sensor_value": 29.5,
                "sensor_unit": "Celsius",
            },
        }

        self.assertEqual(
            transform_telemetry_payload(payload),
            {
                "temperature": {
                    "sensor": "temp_probe_1",
                    "value": 29.5,
                    "unit": "Celsius",
                    "device_id": "machine_001",
                }
            },
        )

    def test_device_keyed_dynamic_values_become_keyed_sensor_details(self):
        payload = {
            DEVICE_ID: {"temperature": 28, "sound_level": 51},
            "DEV-456": {"vibration": 1.2},
        }

        self.assertEqual(
            transform_telemetry_payload(payload),
            {
                "temperature": {
                    "sensor": DEVICE_ID,
                    "value": 28,
                    "unit": "°C",
                    "device_id": DEVICE_ID,
                },
                "sound_level": {
                    "sensor": DEVICE_ID,
                    "value": 51,
                    "unit": "",
                    "device_id": DEVICE_ID,
                },
                "vibration": {
                    "sensor": "DEV-456",
                    "value": 1.2,
                    "unit": "",
                    "device_id": "DEV-456",
                },
            },
        )

    def test_legacy_sensors_payload_is_still_supported(self):
        payload = {
            "sensors": [
                {"device_id": DEVICE_ID, "type": "temperature", "temperature": 26}
            ]
        }

        self.assertEqual(
            transform_telemetry_payload(payload),
            {
                "temperature": {
                    "sensor": DEVICE_ID,
                    "value": 26,
                    "unit": "°C",
                    "device_id": DEVICE_ID,
                }
            },
        )


DASHED_DEVICE_ID = str(UUID(DEVICE_ID))


class NormalizeDeviceIdTests(SimpleTestCase):
    def test_normalize_device_id_with_dashed_uuid_returns_hex(self):
        # Arrange / Act
        result = device_pairing_cache.normalize_device_id(DASHED_DEVICE_ID)

        # Assert
        self.assertEqual(result, DEVICE_ID)

    def test_normalize_device_id_with_invalid_value_returns_none(self):
        self.assertIsNone(device_pairing_cache.normalize_device_id("device1"))
        self.assertIsNone(device_pairing_cache.normalize_device_id(None))

    def test_mark_device_pairing_with_dashed_id_stores_hex_key(self):
        # Arrange
        redis_client = Mock()

        # Act
        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            result = device_pairing_cache.mark_device_pairing(DASHED_DEVICE_ID)

        # Assert
        self.assertTrue(result)
        redis_client.hset.assert_called_once_with(
            device_pairing_cache.DEVICE_PAIRING_HASH,
            DEVICE_ID,
            device_pairing_cache.PAIRING,
        )

    def test_mark_device_pairing_with_invalid_id_skips_cache(self):
        redis_client = Mock()

        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            result = device_pairing_cache.mark_device_pairing("device1")

        self.assertFalse(result)
        redis_client.hset.assert_not_called()


class PairingCacheFallbackTests(SimpleTestCase):
    def test_telemetry_allowed_when_redis_down_falls_back_to_database(self):
        # Arrange
        redis_client = Mock()
        redis_client.hget.side_effect = redis.RedisError("down")

        # Act
        with (
            patch.object(
                device_pairing_cache, "_get_redis_client", return_value=redis_client
            ),
            patch.object(
                device_pairing_cache, "_db_has_state", return_value=True
            ) as db_check,
        ):
            allowed = device_pairing_cache.is_device_telemetry_allowed(DEVICE_ID)

        # Assert
        self.assertTrue(allowed)
        db_check.assert_called_once_with(DEVICE_ID, [Device.PairingChoice.PAIRED])

    def test_telemetry_allowed_with_pairing_cache_state_is_rejected(self):
        redis_client = Mock()
        redis_client.hget.return_value = device_pairing_cache.PAIRING

        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            allowed = device_pairing_cache.is_device_telemetry_allowed(DEVICE_ID)

        self.assertFalse(allowed)

    def test_clear_device_state_deletes_hash_field(self):
        redis_client = Mock()

        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            result = device_pairing_cache.clear_device_state(DASHED_DEVICE_ID)

        self.assertTrue(result)
        redis_client.hdel.assert_called_once_with(
            device_pairing_cache.DEVICE_PAIRING_HASH, DEVICE_ID
        )

    def test_clear_device_state_when_redis_down_returns_false(self):
        redis_client = Mock()
        redis_client.hdel.side_effect = redis.RedisError("down")

        with patch.object(
            device_pairing_cache, "_get_redis_client", return_value=redis_client
        ):
            result = device_pairing_cache.clear_device_state(DEVICE_ID)

        self.assertFalse(result)


class CompleteDevicePairingTests(SimpleTestCase):
    def test_complete_pairing_when_cache_write_fails_clears_stale_state(self):
        # Arrange
        queryset = Mock()
        queryset.update.return_value = 1

        # Act
        with (
            patch(
                "iot.device_heartbeat_worker.Device.undeleted_objects.filter",
                return_value=queryset,
            ),
            patch(
                "iot.device_heartbeat_worker.mark_device_paired", return_value=False
            ),
            patch("iot.device_heartbeat_worker.clear_device_state") as clear,
        ):
            result = complete_device_pairing(DEVICE_ID)

        # Assert
        self.assertTrue(result)
        clear.assert_called_once_with(DEVICE_ID)

    def test_complete_pairing_with_invalid_id_returns_false(self):
        self.assertFalse(complete_device_pairing("device1"))


class DeviceViewOrganizationScopeTests(SimpleTestCase):
    def test_get_organization_device_with_invalid_id_raises_404(self):
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(organization=object())

        with self.assertRaises(Http404):
            iot_device_views._get_organization_device(request, "not-a-uuid")

    def test_get_organization_device_scopes_lookup_to_user_organization(self):
        organization = object()
        request = RequestFactory().get("/")
        request.user = SimpleNamespace(organization=organization)

        with patch.object(
            iot_device_views, "get_object_or_404", return_value="device"
        ) as get_device:
            result = iot_device_views._get_organization_device(
                request, DASHED_DEVICE_ID
            )

        self.assertEqual(result, "device")
        get_device.assert_called_once_with(
            Device.undeleted_objects, id=DEVICE_ID, organization=organization
        )

    def test_unpair_device_when_cache_write_fails_clears_stale_state(self):
        device = SimpleNamespace(
            id=DEVICE_ID,
            name="Test Device",
            is_paired=Device.PairingChoice.PAIRED,
            save=Mock(),
        )
        request = RequestFactory().post("/")
        request.user = SimpleNamespace(organization=object(), is_authenticated=True)
        view = iot_device_views.unpair_device.__wrapped__

        with (
            patch.object(
                iot_device_views, "_get_organization_device", return_value=device
            ),
            patch.object(iot_device_views, "mark_device_unpaired", return_value=False),
            patch.object(iot_device_views, "clear_device_state") as clear,
            patch.object(iot_device_views.messages, "success"),
            patch.object(iot_device_views, "redirect", return_value="redirected"),
        ):
            view(request, DEVICE_ID)

        clear.assert_called_once_with(DEVICE_ID)

    def test_pair_device_when_cache_write_fails_rolls_back_to_unpaired(self):
        device = SimpleNamespace(
            id=DEVICE_ID,
            name="Test Device",
            is_paired=Device.PairingChoice.UNPAIRED,
            save=Mock(),
        )
        request = RequestFactory().post("/")
        request.user = SimpleNamespace(organization=object(), is_authenticated=True)
        view = iot_device_views.paired_device_and_fetched_sesnors.__wrapped__

        with (
            patch.object(
                iot_device_views, "_get_organization_device", return_value=device
            ),
            patch.object(iot_device_views, "mark_device_pairing", return_value=False),
            patch.object(iot_device_views.messages, "error") as error,
            patch.object(iot_device_views, "redirect", return_value="redirected"),
        ):
            view(request, DEVICE_ID)

        self.assertEqual(device.is_paired, Device.PairingChoice.UNPAIRED)
        error.assert_called_once()


class ExpireStalePairingTests(SimpleTestCase):
    def test_expire_stale_pairing_resets_stale_devices_and_cache(self):
        # Arrange
        stale_ids = [UUID(DEVICE_ID)]
        queryset = Mock()
        queryset.values_list.return_value = stale_ids
        manager = Mock()
        manager.filter.return_value = queryset

        # Act
        with (
            patch.object(device_utils.Device, "undeleted_objects", manager),
            patch.object(
                device_utils, "mark_device_unpaired", return_value=True
            ) as mark_unpaired,
        ):
            count = device_utils.expire_stale_pairing(object())

        # Assert
        self.assertEqual(count, 1)
        mark_unpaired.assert_called_once_with(stale_ids[0])

    def test_expire_stale_pairing_without_stale_devices_returns_zero(self):
        queryset = Mock()
        queryset.values_list.return_value = []
        manager = Mock()
        manager.filter.return_value = queryset

        with patch.object(device_utils.Device, "undeleted_objects", manager):
            count = device_utils.expire_stale_pairing(object())

        self.assertEqual(count, 0)
        manager.filter.assert_called_once()

    def test_expire_stale_pairing_when_cache_write_fails_clears_state(self):
        queryset = Mock()
        queryset.values_list.return_value = [UUID(DEVICE_ID)]
        manager = Mock()
        manager.filter.return_value = queryset

        with (
            patch.object(device_utils.Device, "undeleted_objects", manager),
            patch.object(device_utils, "mark_device_unpaired", return_value=False),
            patch.object(device_utils, "clear_device_state") as clear,
        ):
            device_utils.expire_stale_pairing(object())

        clear.assert_called_once_with(UUID(DEVICE_ID))


class TelemetryCollisionTests(SimpleTestCase):
    def test_same_sensor_type_from_two_devices_is_not_overwritten(self):
        # Arrange
        payload = [
            {"device_id": "dev-a", "temperature": 20},
            {"device_id": "dev-b", "temperature": 30},
        ]

        # Act
        result = transform_telemetry_payload(payload)

        # Assert
        self.assertEqual(result["temperature"]["value"], 20)
        self.assertEqual(result["temperature:dev-b"]["value"], 30)
        self.assertEqual(result["temperature:dev-b"]["device_id"], "dev-b")

    def test_non_dict_entries_and_sensors_are_skipped(self):
        payload = ["junk", {"device_id": "dev-a", "sensors": ["junk"]}]

        self.assertEqual(transform_telemetry_payload(payload), {})
