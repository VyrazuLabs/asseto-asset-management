import json

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from iot.models.dashboard_models import IotDashboard, IotWidget
from iot.utils.dashboard_utils import (
    create_dashboard_for_user,
    get_alerts_for_widget,
    get_assets_for_org,
    get_devices_for_asset,
    get_preview_widgets,
    get_telemetry_keys_for_device,
    get_user_org,
    get_visible_dashboards,
    save_dashboard_layout,
    soft_delete_dashboard,
)


@login_required
@require_POST
def dashboard_create(request):
    dashboard = create_dashboard_for_user(request.user, request.POST.get("name"))
    return redirect("iot:dashboard_detail", id=dashboard.id)


@login_required
@require_GET
def dashboard_preview(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(
        IotDashboard, id=id, organization=org, is_deleted=False
    )
    widgets = get_preview_widgets(dashboard)
    return render(
        request,
        "iot_dashboard/dashboard-preview.html",
        {"dashboard": dashboard, "widgets": widgets},
    )


@login_required
@require_GET
def dashboard_detail(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(
        IotDashboard, id=id, organization=org, is_deleted=False
    )
    return render(
        request,
        "iot_dashboard/dashboard-builder.html",
        {"dashboard": dashboard, "widgets": dashboard.widgets.all()},
    )


@login_required
@require_POST
def dashboard_rename(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(
        IotDashboard, id=id, organization=org, is_deleted=False
    )
    new_name = request.POST.get("name", "").strip()
    if new_name:
        dashboard.name = new_name
        dashboard.save()
    return HttpResponse(dashboard.name)


@login_required
@require_POST
def dashboard_delete(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(
        IotDashboard, id=id, organization=org, is_deleted=False
    )
    first_dashboard = soft_delete_dashboard(dashboard, org)
    if first_dashboard:
        return redirect("iot:dashboard_detail", id=first_dashboard.id)
    return redirect("authentication:index")


@login_required
@require_GET
def dashboard_list_sidebar(request):
    org = get_user_org(request.user)
    current_id = request.GET.get("current") or None
    dashboards, current_uuid = get_visible_dashboards(org, current_id)
    layout = request.GET.get("layout")
    template_name = (
        "iot_dashboard/partials/dashboard_tabs_items.html"
        if layout == "tabs"
        else "iot_dashboard/partials/sidebar_dashboard_list.html"
    )
    return render(
        request,
        template_name,
        {"dashboards": dashboards, "current_dashboard_id": current_uuid},
    )


@login_required
@require_POST
def widget_delete(request, wid):
    org = get_user_org(request.user)
    widget = get_object_or_404(
        IotWidget, id=wid, dashboard__organization=org, dashboard__is_deleted=False
    )
    widget.delete()
    return HttpResponse("")


@login_required
@require_GET
def widget_alerts(request, wid):
    org = get_user_org(request.user)
    widget = get_object_or_404(
        IotWidget,
        id=wid,
        dashboard__organization=org,
        dashboard__is_deleted=False,
        widget_type=IotWidget.WidgetTypeChoice.ALERT_LIST,
    )
    return JsonResponse({"alerts": get_alerts_for_widget(widget)})


@login_required
@require_POST
def save_layout(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(
        IotDashboard, id=id, organization=org, is_deleted=False
    )
    try:
        payload = json.loads(request.body)
        id_map = save_dashboard_layout(dashboard, org, payload)
        return JsonResponse({"status": "success", "id_map": id_map})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@login_required
@require_GET
def assets_for_org(request):
    org = get_user_org(request.user)
    return JsonResponse({"assets": get_assets_for_org(org)})


@login_required
@require_GET
def devices_for_asset(request, uuid):
    org = get_user_org(request.user)
    return JsonResponse({"devices": get_devices_for_asset(uuid, org)})


@login_required
@require_GET
def telemetry_keys_for_device(request, uuid):
    org = get_user_org(request.user)
    return JsonResponse({"telemetry_keys": get_telemetry_keys_for_device(uuid, org)})
