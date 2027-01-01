"""Tests for the IoT Dashboard alert_list widget backend and preview rendering."""

import pytest
from django.http import Http404
from django.test import RequestFactory
from django.urls import reverse

from common.factories import OrganizationFactory, UserFactory
from iot.models.dashboard_models import IotDashboard, IotWidget
from iot.tests.factories import (
    DeviceTelemetryKeysFactory,
    SensorAlarmFactory,
    SensorThresholdFactory,
)
from iot.utils.dashboard_utils import get_alerts_for_widget, save_dashboard_layout
from iot.views.iot_dashboard_views import widget_alerts


@pytest.mark.django_db
def test_get_alerts_for_widget_filters_by_key_status_severity_and_limit():
    org = OrganizationFactory()
    user = UserFactory(organization=org)
    key = DeviceTelemetryKeysFactory(device__organization=org, key_name="temperature")
    other_key = DeviceTelemetryKeysFactory(device__organization=org, key_name="humidity")

    info_rule = SensorThresholdFactory(telemetry_key=key, severity="info", alert_type="Info Alert")
    warn_rule = SensorThresholdFactory(telemetry_key=key, severity="warning", alert_type="Warn Alert")
    crit_rule = SensorThresholdFactory(telemetry_key=key, severity="critical", alert_type="Crit Alert")
    other_rule = SensorThresholdFactory(telemetry_key=other_key, severity="critical", alert_type="Other Key")

    SensorAlarmFactory(rule=info_rule, status="active", triggered_value=20.0)
    SensorAlarmFactory(rule=warn_rule, status="acknowledged", triggered_value=50.0)
    SensorAlarmFactory(rule=crit_rule, status="active", triggered_value=95.0)
    SensorAlarmFactory(rule=crit_rule, status="resolved", triggered_value=99.0)
    SensorAlarmFactory(rule=other_rule, status="active", triggered_value=80.0)

    dashboard = IotDashboard.objects.create(
        organization=org, name="Main", created_by=user, is_published=True
    )
    widget = IotWidget.objects.create(
        dashboard=dashboard,
        widget_type=IotWidget.WidgetTypeChoice.ALERT_LIST,
        title="Temp Alerts",
        telemetry_key=key,
        config={"severity": "warning_critical", "max_alerts": "5"},
    )

    alerts = get_alerts_for_widget(widget)
    assert [a["alert_type"] for a in alerts] == ["Crit Alert", "Warn Alert"]

    # Critical-only filter
    widget.config = {"severity": "critical", "max_alerts": "5"}
    widget.save()
    assert [a["alert_type"] for a in get_alerts_for_widget(widget)] == ["Crit Alert"]

    # Max alerts limit
    SensorAlarmFactory(rule=crit_rule, status="active", triggered_value=97.0)
    widget.config = {"severity": "all", "max_alerts": "2"}
    widget.save()
    assert len(get_alerts_for_widget(widget)) == 2


@pytest.mark.django_db
def test_widget_alerts_endpoint_and_org_isolation(client):
    org = OrganizationFactory()
    other_org = OrganizationFactory()
    user = UserFactory(organization=org)
    other_user = UserFactory(organization=other_org)

    key = DeviceTelemetryKeysFactory(device__organization=org, key_name="pressure")
    rule = SensorThresholdFactory(
        telemetry_key=key, severity="critical", operator="gt", value=50.0, alert_type="High Pressure"
    )
    SensorAlarmFactory(rule=rule, status="active", triggered_value=62.5)

    dashboard = IotDashboard.objects.create(
        organization=org, name="Ops", created_by=user, is_published=True
    )
    widget = IotWidget.objects.create(
        dashboard=dashboard,
        widget_type=IotWidget.WidgetTypeChoice.ALERT_LIST,
        title="Pressure Alerts",
        telemetry_key=key,
        config={"severity": "all", "max_alerts": "5"},
    )

    url = reverse("iot:widget_alerts", kwargs={"wid": widget.id})

    client.force_login(user)
    resp = client.get(url)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["alert_type"] == "High Pressure"
    assert data["alerts"][0]["operator_symbol"] == ">"
    assert data["alerts"][0]["triggered_value"] == 62.5

    # Preview renders the alert in HTML
    preview_resp = client.get(reverse("iot:dashboard_preview", kwargs={"id": dashboard.id}))
    assert preview_resp.status_code == 200
    assert b"High Pressure" in preview_resp.content

    # Different org cannot access the widget alerts (raises Http404)
    rf = RequestFactory()
    other_req = rf.get(url)
    other_req.user = other_user
    with pytest.raises(Http404):
        widget_alerts(other_req, wid=widget.id)


@pytest.mark.django_db
def test_org_wide_alert_list_without_telemetry_key_and_save_layout():
    org = OrganizationFactory()
    other_org = OrganizationFactory()
    user = UserFactory(organization=org)

    key_a = DeviceTelemetryKeysFactory(device__organization=org, key_name="temp")
    key_b = DeviceTelemetryKeysFactory(device__organization=org, key_name="vibration")
    other_key = DeviceTelemetryKeysFactory(device__organization=other_org, key_name="temp")

    rule_a = SensorThresholdFactory(telemetry_key=key_a, severity="warning", alert_type="High Temp")
    rule_b = SensorThresholdFactory(telemetry_key=key_b, severity="critical", alert_type="High Vib")
    other_rule = SensorThresholdFactory(telemetry_key=other_key, severity="critical", alert_type="Other Org")

    SensorAlarmFactory(rule=rule_a, status="active", triggered_value=45.0)
    SensorAlarmFactory(rule=rule_b, status="active", triggered_value=9.2)
    SensorAlarmFactory(rule=other_rule, status="active", triggered_value=99.0)

    dashboard = IotDashboard.objects.create(
        organization=org, name="Org Alerts", created_by=user, is_published=True
    )

    # save_dashboard_layout allows telemetry_key=None for alert_list
    id_map = save_dashboard_layout(
        dashboard,
        org,
        [
            {
                "id": "tmp_1",
                "widget_type": "alert_list",
                "title": "All Org Alerts",
                "telemetry_key": None,
                "config": {"severity": "all", "max_alerts": "10"},
                "x": 0,
                "y": 0,
                "w": 4,
                "h": 4,
            }
        ],
    )
    widget = IotWidget.objects.get(id=id_map["tmp_1"])
    assert widget.telemetry_key is None

    alerts = get_alerts_for_widget(widget)
    assert [a["alert_type"] for a in alerts] == ["High Vib", "High Temp"]
    assert all(a["is_org_wide"] is True for a in alerts)
    assert alerts[0]["asset_name"] == key_b.device.asset.name
    assert alerts[0]["device_name"] == key_b.device.name

    # Other widget types still require a telemetry_key
    with pytest.raises(ValueError, match="require a telemetry key"):
        save_dashboard_layout(
            dashboard,
            org,
            [{"id": "tmp_2", "widget_type": "kpi_card", "title": "KPI", "telemetry_key": None}],
        )

