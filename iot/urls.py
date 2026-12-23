from django.urls import path

from iot.views.iot_device_views import (
    add_device,
    connection_guide,
    device_details,
    device_pairing_status,
    device_telemetry_history,
    devices_list,
    edit_device,
    paired_device_and_fetched_sesnors,
    search_devices,
    unpair_device,
)
from iot.views.iot_threshold_views import (
    ack_alarm,
    create_threshold_rule,
    delete_threshold_rule,
    resolve_alarm,
    telemetry_keys_by_device,
    threshold_alarm_management,
    update_threshold_rule,
)
from iot.views.iot_dashboard_views import (
    assets_for_org,
    dashboard_create,
    dashboard_delete,
    dashboard_detail,
    dashboard_list_sidebar,
    dashboard_preview,
    dashboard_rename,
    devices_for_asset,
    save_layout,
    telemetry_keys_for_device,
    widget_add,
    widget_delete,
    widget_update,
)

app_name = "iot"

urlpatterns = [
    # -------------------------- Device Urls----------------------------#
    path("add-device", add_device, name="add_device"),
    path("edit-device/<uuid:id>", edit_device, name="edit_device"),
    path("details/<uuid:id>", device_details, name="device_details"),
    path("devices-list", devices_list, name="devices_list"),
    path("connection-guide", connection_guide, name="connection_guide"),
    path(
        "devices/<str:device_id>/paired",
        paired_device_and_fetched_sesnors,
        name="pair_device",
    ),
    path(
        "devices/<str:device_id>/pairing-status",
        device_pairing_status,
        name="device_pairing_status",
    ),
    path(
        "devices/<str:device_id>/telemetry-history",
        device_telemetry_history,
        name="device_telemetry_history",
    ),
    path(
        "devices/<str:device_id>/unpaired",
        unpair_device,
        name="unpair_device",
    ),
    path("devices-search/<int:page>", search_devices, name="devices_search"),
    # -------------------------- Thresholds & Alarms Urls----------------------------#
    path("thresholds-alarms/", threshold_alarm_management, name="threshold_alarms"),
    path("thresholds/create/", create_threshold_rule, name="create_threshold"),
    path(
        "thresholds/<int:threshold_id>/update/",
        update_threshold_rule,
        name="update_threshold",
    ),
    path(
        "thresholds/<int:threshold_id>/delete/",
        delete_threshold_rule,
        name="delete_threshold",
    ),
    path("alarms/<int:alarm_id>/ack/", ack_alarm, name="ack_alarm"),
    path("alarms/<int:alarm_id>/resolve/", resolve_alarm, name="resolve_alarm"),
    path(
        "telemetry-keys-by-device/<uuid:device_id>/",
        telemetry_keys_by_device,
        name="telemetry_keys_by_device",
    ),
    # -------------------------- IoT Dashboards Urls----------------------------#
    path("dashboards/create/", dashboard_create, name="dashboard_create"),
    path("dashboards/list/", dashboard_list_sidebar, name="dashboard_list_sidebar"),
    path("dashboards/ajax/assets/", assets_for_org, name="assets_for_org"),
    path(
        "dashboards/ajax/devices/<uuid:uuid>/",
        devices_for_asset,
        name="devices_for_asset",
    ),
    path(
        "dashboards/ajax/telemetry-keys/<uuid:uuid>/",
        telemetry_keys_for_device,
        name="telemetry_keys_for_device",
    ),
    path(
        "dashboards/widget/<uuid:wid>/update/",
        widget_update,
        name="widget_update",
    ),
    path(
        "dashboards/widget/<uuid:wid>/delete/",
        widget_delete,
        name="widget_delete",
    ),
    path("dashboards/<uuid:id>/widgets/add/", widget_add, name="widget_add"),
    path("dashboards/<uuid:id>/save-layout/", save_layout, name="save_layout"),
    path("dashboards/<uuid:id>/rename/", dashboard_rename, name="dashboard_rename"),
    path("dashboards/<uuid:id>/delete/", dashboard_delete, name="dashboard_delete"),
    path("dashboards/<uuid:id>/preview/", dashboard_preview, name="dashboard_preview"),
    path("dashboards/<uuid:id>/", dashboard_detail, name="dashboard_detail"),
]
