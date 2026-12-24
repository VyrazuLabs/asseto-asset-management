from uuid import UUID

from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.utils import timezone

from assets.models import Asset
from iot.models.dashboard_models import IotDashboard, IotWidget
from iot.models.device_models import Device, DeviceTelemetryKeys
from iot.models.sensor_models import SensorAlarm

OPERATOR_SYMBOLS = {
    "gt": ">",
    "lt": "<",
    "eq": "=",
    "neq": "!=",
}

# Widget types whose render consumes config["color"] (mirrors usesColor in
# WIDGET_DEFS). table/alert_list never use it, so it's kept out of config.
COLOR_WIDGET_TYPES = {"line_chart", "bar_chart", "gauge", "kpi_card"}

# Config keys each widget type may persist (mirrors TYPE_SPECIFIC_KEYS in
# iot-dashboard.js) — widget payloads can carry unrelated defaults (e.g.
# min/max on an alert_list), so only the type's own keys are written.
WIDGET_CONFIG_KEYS = {
    "kpi_card": ("unit",),
    "gauge": ("unit", "min", "max"),
    "line_chart": ("unit", "time_range"),
    "bar_chart": ("unit", "time_range"),
    "table": ("row_limit",),
    "alert_list": ("severity", "max_alerts", "alert_scope"),
}


# Widget types that do not require a specific telemetry_key binding
OPTIONAL_KEY_WIDGET_TYPES = {IotWidget.WidgetTypeChoice.ALERT_LIST}

def get_user_org(user):
    """Return the organization attached to ``user``, or ``None``."""
    return getattr(user, "organization", None)


def get_alerts_for_widget(widget):
    """Return active/acknowledged SensorAlarm items matching an alert_list widget's config.

    When ``widget.telemetry_key_id`` is set, only alarms for that telemetry key
    are returned; otherwise, alarms across the entire organization are returned.
    """
    config = widget.config or {}
    severity = config.get("severity", "all")
    try:
        max_alerts = max(1, min(int(config.get("max_alerts", 5)), 20))
    except (TypeError, ValueError):
        max_alerts = 5

    qs = SensorAlarm.objects.filter(
        telemetry_key__device__organization=widget.dashboard.organization,
        status__in=["active", "acknowledged"],
    ).select_related(
        "rule",
        "telemetry_key",
        "telemetry_key__device",
        "telemetry_key__device__asset",
    )

    if widget.telemetry_key_id:
        qs = qs.filter(telemetry_key_id=widget.telemetry_key_id)

    if severity == "critical":
        qs = qs.filter(rule__severity="critical")
    elif severity == "warning_critical":
        qs = qs.filter(rule__severity__in=["warning", "critical"])

    alarms = qs.order_by("-created_at")[:max_alerts]
    is_org_wide = not bool(widget.telemetry_key_id)
    return [
        {
            "id": alarm.id,
            "alert_type": alarm.rule.alert_type,
            "severity": alarm.rule.severity,
            "operator": alarm.rule.operator,
            "operator_symbol": OPERATOR_SYMBOLS.get(alarm.rule.operator, alarm.rule.operator),
            "threshold_value": alarm.rule.value,
            "triggered_value": alarm.triggered_value,
            "status": alarm.status,
            "created_at": timezone.localtime(alarm.created_at).strftime("%Y-%m-%d %H:%M")
            if alarm.created_at
            else "",
            "key_name": alarm.telemetry_key.key_name if alarm.telemetry_key else "",
            "device_name": (
                alarm.telemetry_key.device.name
                if alarm.telemetry_key and alarm.telemetry_key.device
                else ""
            ),
            "asset_name": (
                alarm.telemetry_key.device.asset.name
                if alarm.telemetry_key
                and alarm.telemetry_key.device
                and alarm.telemetry_key.device.asset
                else ""
            ),
            "is_org_wide": is_org_wide,
        }
        for alarm in alarms
    ]


def create_dashboard_for_user(user, raw_name):
    """Purge never-saved drafts for ``user`` and create a new dashboard."""
    org = get_user_org(user)
    name = (raw_name or "").strip() or "New Dashboard"

    draft_ids = list(
        IotDashboard.objects.filter(
            created_by=user,
            is_deleted=False,
            is_published=False,
        )
        .annotate(wc=Count("widgets"))
        .filter(wc=0)
        .values_list("id", flat=True)
    )
    if draft_ids:
        IotDashboard.objects.filter(id__in=draft_ids).delete()

    return IotDashboard.objects.create(
        organization=org,
        name=name,
        created_by=user,
    )


def get_preview_widgets(dashboard):
    """Return dashboard widgets with ``alerts`` populated for ``alert_list`` widgets."""
    widgets = list(
        dashboard.widgets.select_related(
            "telemetry_key", "telemetry_key__device", "telemetry_key__device__asset"
        )
    )
    for widget in widgets:
        if widget.widget_type == IotWidget.WidgetTypeChoice.ALERT_LIST:
            widget.alerts = get_alerts_for_widget(widget)
    return widgets


def soft_delete_dashboard(dashboard, org):
    """Soft-delete ``dashboard`` and return the fallback published dashboard, if any."""
    dashboard.is_deleted = True
    dashboard.save()
    return IotDashboard.objects.filter(
        organization=org, is_deleted=False, is_published=True
    ).first()


def get_visible_dashboards(org, current_id=None):
    """Return ``(dashboards_qs, current_uuid)`` visible in the sidebar/tabbar."""
    try:
        current_uuid = UUID(current_id) if current_id else None
    except (ValueError, AttributeError, TypeError):
        current_uuid = None

    visible = Q(is_published=True)
    if current_uuid:
        visible |= Q(id=current_uuid)

    dashboards = (
        IotDashboard.objects.filter(organization=org, is_deleted=False)
        .filter(visible)
        .order_by("-created_at")
    )
    return dashboards, current_uuid


def save_dashboard_layout(dashboard, org, payload):
    """Validate and persist a full dashboard widget layout, returning ``id_map``."""
    if not isinstance(payload, list):
        raise ValueError("Payload must be a list.")

    valid_types = set(IotWidget.WidgetTypeChoice.values)
    resolved_keys = {}

    for item in payload:
        client_id = item.get("id", "")
        item_type = item.get("widget_type", "kpi_card")
        if item_type not in valid_types:
            raise ValueError(f"Invalid widget_type: {item_type}")

        is_new = str(client_id).startswith("tmp_")
        if not is_new:
            try:
                UUID(str(client_id))
            except (ValueError, TypeError, AttributeError):
                raise ValueError(f"Invalid widget id: {client_id}")

        tk_id = item.get("telemetry_key") or None
        if tk_id:
            try:
                resolved_keys[client_id] = DeviceTelemetryKeys.objects.get(
                    id=tk_id, device__organization=org
                )
            except (DeviceTelemetryKeys.DoesNotExist, ValueError, ValidationError):
                raise ValueError("Invalid telemetry key.")
        else:
            extra_cfg = item.get("config") or {}
            alert_scope = extra_cfg.get("alert_scope", "all") if isinstance(extra_cfg, dict) else "all"
            if item_type in OPTIONAL_KEY_WIDGET_TYPES and alert_scope != "key":
                resolved_keys[client_id] = None
            else:
                if is_new:
                    raise ValueError(f"'{item_type}' widgets require a telemetry key.")
                existing = IotWidget.objects.filter(
                    id=client_id, dashboard=dashboard
                ).first()
                if existing is None or existing.telemetry_key_id is None:
                    raise ValueError(f"'{item_type}' widgets require a telemetry key.")
                resolved_keys[client_id] = None

    id_map = {}
    canvas_real_ids = set()

    for item in payload:
        client_id = item.get("id", "")
        widget_type = item.get("widget_type", "kpi_card")
        title = item.get("title", "Widget")[:150]
        telemetry_key = resolved_keys.get(client_id)
        refresh = str(item.get("refresh_interval", "30"))
        x = int(item.get("x", 0))
        y = int(item.get("y", 0))
        w = int(item.get("w", 4))
        h = int(item.get("h", 4))

        config = {"refresh_interval": refresh}
        if widget_type in COLOR_WIDGET_TYPES:
            config["color"] = item.get("color", "#6366f1")

        extra_config = item.get("config") or {}
        if isinstance(extra_config, dict):
            for key in WIDGET_CONFIG_KEYS.get(widget_type, ()):
                if key in extra_config and extra_config[key] not in (None, ""):
                    config[key] = str(extra_config[key])[:100]

        if str(client_id).startswith("tmp_"):
            widget = IotWidget.objects.create(
                dashboard=dashboard,
                widget_type=widget_type,
                title=title,
                telemetry_key=telemetry_key,
                config=config,
                grid_x=x,
                grid_y=y,
                grid_w=w,
                grid_h=h,
            )
            id_map[client_id] = str(widget.id)
            canvas_real_ids.add(str(widget.id))
        else:
            canvas_real_ids.add(client_id)
            update_kwargs = dict(
                widget_type=widget_type,
                title=title,
                config=config,
                grid_x=x,
                grid_y=y,
                grid_w=w,
                grid_h=h,
            )
            if telemetry_key is not None:
                update_kwargs["telemetry_key"] = telemetry_key
            elif widget_type in OPTIONAL_KEY_WIDGET_TYPES and not item.get("telemetry_key"):
                update_kwargs["telemetry_key"] = None

            IotWidget.objects.filter(id=client_id, dashboard=dashboard).update(
                **update_kwargs
            )

    IotWidget.objects.filter(dashboard=dashboard).exclude(
        id__in=canvas_real_ids
    ).delete()

    if canvas_real_ids and not dashboard.is_published:
        dashboard.is_published = True
        dashboard.save(update_fields=["is_published", "updated_at"])

    return id_map


def get_assets_for_org(org):
    """Return active asset dicts (id, name) for ``org``."""
    return list(
        Asset.objects.filter(organization=org, is_deleted=False).values("id", "name")
    )


def get_devices_for_asset(asset_id, org):
    """Return active device dicts (id, name) for ``asset_id`` scoped to ``org``."""
    return list(
        Device.objects.filter(
            asset_id=asset_id, organization=org, is_deleted=False
        ).values("id", "name")
    )


def get_telemetry_keys_for_device(device_id, org):
    """Return telemetry key dicts (id, key_name) for ``device_id`` scoped to ``org``."""
    return list(
        DeviceTelemetryKeys.objects.filter(
            device_id=device_id, device__organization=org
        ).values("id", "key_name")
    )

