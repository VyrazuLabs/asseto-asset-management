import json
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.views.decorators.http import require_POST, require_GET
from django.contrib.auth.decorators import login_required
from iot.models.dashboard_models import IotDashboard, IotWidget
from iot.models.sensor_models import Sensor
from iot.models.device_models import Device
from assets.models import Asset

def get_user_org(user):
    return getattr(user, "organization", None)

@login_required
@require_POST
def dashboard_create(request):
    org = get_user_org(request.user)
    name = request.POST.get("name", "New Dashboard").strip()
    if not name:
        name = "New Dashboard"
    dashboard = IotDashboard.objects.create(
        organization=org,
        name=name,
        created_by=request.user
    )
    return redirect("iot:dashboard_detail", id=dashboard.id)

@login_required
@require_GET
def dashboard_preview(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    widgets = dashboard.widgets.all()
    context = {
        "dashboard": dashboard,
        "widgets": widgets,
    }
    return render(request, "iot_dashboard/dashboard-preview.html", context)

@login_required
@require_GET
def dashboard_detail(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    widgets = dashboard.widgets.all()
    context = {
        "dashboard": dashboard,
        "widgets": widgets,
    }
    return render(request, "iot_dashboard/dashboard-builder.html", context)

@login_required
@require_POST
def dashboard_rename(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    new_name = request.POST.get("name", "").strip()
    if new_name:
        dashboard.name = new_name
        dashboard.save()
    return HttpResponse(dashboard.name)

@login_required
@require_POST
def dashboard_delete(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    dashboard.is_deleted = True
    dashboard.save()
    # Redirect to some dashboard or home
    first_dashboard = IotDashboard.objects.filter(organization=org, is_deleted=False).first()
    if first_dashboard:
        return redirect("iot:dashboard_detail", id=first_dashboard.id)
    return redirect("home") # or whatever is standard

@login_required
@require_GET
def dashboard_list_sidebar(request):
    org = get_user_org(request.user)
    dashboards = IotDashboard.objects.filter(organization=org, is_deleted=False).order_by("-created_at")
    return render(request, "iot_dashboard/partials/sidebar_dashboard_list.html", {"dashboards": dashboards})

@login_required
@require_POST
def widget_add(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    
    sensor_id = request.POST.get("sensor")
    widget_type = request.POST.get("widget_type")
    title = request.POST.get("title", "New Widget")
    color = request.POST.get("color", "#6366f1")
    refresh_interval = request.POST.get("refresh_interval", "30")

    sensor = get_object_or_404(Sensor, id=sensor_id, device__organization=org)

    widget = IotWidget.objects.create(
        dashboard=dashboard,
        widget_type=widget_type,
        title=title,
        sensor=sensor,
        config={"color": color, "refresh_interval": refresh_interval},
        grid_x=0, grid_y=0, grid_w=4, grid_h=4
    )
    
    return render(request, "iot_dashboard/partials/widget_card.html", {"widget": widget})

@login_required
@require_POST
def widget_update(request, wid):
    org = get_user_org(request.user)
    widget = get_object_or_404(IotWidget, id=wid, dashboard__organization=org, dashboard__is_deleted=False)
    
    sensor_id = request.POST.get("sensor")
    if sensor_id:
        widget.sensor = get_object_or_404(Sensor, id=sensor_id, device__organization=org)
    
    widget.title = request.POST.get("title", widget.title)
    widget.widget_type = request.POST.get("widget_type", widget.widget_type)
    
    color = request.POST.get("color")
    refresh_interval = request.POST.get("refresh_interval")
    if color or refresh_interval:
        config = widget.config or {}
        if color:
            config["color"] = color
        if refresh_interval:
            config["refresh_interval"] = refresh_interval
        widget.config = config
        
    widget.save()
    return render(request, "iot_dashboard/partials/widget_card.html", {"widget": widget})

@login_required
@require_POST
def widget_delete(request, wid):
    org = get_user_org(request.user)
    widget = get_object_or_404(IotWidget, id=wid, dashboard__organization=org, dashboard__is_deleted=False)
    widget.delete()
    return HttpResponse("")

@login_required
@require_POST
def save_layout(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    try:
        payload = json.loads(request.body)   # list of widget dicts
        id_map  = {}                          # {tmp_id: real_uuid_str}

        # Track which real UUIDs are in the current canvas
        canvas_real_ids = set()

        for item in payload:
            client_id    = item.get("id", "")
            widget_type  = item.get("widget_type", "kpi_card")
            title        = item.get("title", "Widget")[:150]
            sensor_id    = item.get("sensor") or None
            color        = item.get("color", "#6366f1")
            refresh      = str(item.get("refresh_interval", "30"))
            x = int(item.get("x", 0))
            y = int(item.get("y", 0))
            w = int(item.get("w", 4))
            h = int(item.get("h", 4))

            config = {"color": color, "refresh_interval": refresh}

            is_temp = client_id.startswith("tmp_")

            if is_temp:
                # Create new widget — sensor is required to save to DB
                if not sensor_id:
                    # Create a placeholder without sensor — skip if no sensor attached
                    # We still need to create it so the grid is persisted
                    # Get any sensor in org as placeholder (or skip)
                    fallback_sensor = Sensor.objects.filter(device__organization=org).first()
                    if not fallback_sensor:
                        continue
                    sensor_id = str(fallback_sensor.id)

                sensor = get_object_or_404(Sensor, id=sensor_id, device__organization=org)
                widget = IotWidget.objects.create(
                    dashboard=dashboard,
                    widget_type=widget_type,
                    title=title,
                    sensor=sensor,
                    config=config,
                    grid_x=x, grid_y=y, grid_w=w, grid_h=h,
                )
                id_map[client_id] = str(widget.id)
                canvas_real_ids.add(str(widget.id))
            else:
                # Update existing widget
                canvas_real_ids.add(client_id)
                update_kwargs = dict(
                    widget_type=widget_type,
                    title=title,
                    config=config,
                    grid_x=x, grid_y=y, grid_w=w, grid_h=h,
                )
                if sensor_id:
                    sensor = Sensor.objects.filter(id=sensor_id, device__organization=org).first()
                    if sensor:
                        update_kwargs["sensor"] = sensor

                IotWidget.objects.filter(id=client_id, dashboard=dashboard).update(**update_kwargs)

        # Delete widgets that were removed from the canvas (exist in DB but not in payload)
        IotWidget.objects.filter(dashboard=dashboard).exclude(id__in=canvas_real_ids).delete()

        return JsonResponse({"status": "success", "id_map": id_map})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)

@login_required
@require_GET
def assets_for_org(request):
    org = get_user_org(request.user)
    assets = Asset.objects.filter(organization=org, is_deleted=False).values("id", "name")
    return JsonResponse({"assets": list(assets)})

@login_required
@require_GET
def devices_for_asset(request, uuid):
    org = get_user_org(request.user)
    devices = Device.objects.filter(asset_id=uuid, organization=org, is_deleted=False).values("id", "name")
    return JsonResponse({"devices": list(devices)})

@login_required
@require_GET
def sensors_for_device(request, uuid):
    org = get_user_org(request.user)
    sensors = Sensor.objects.filter(device_id=uuid, device__organization=org).values("id", "name", "sensor_type")
    
    compat_matrix = {
        "temperature": {"best": "gauge", "allowed": ["gauge", "line_chart", "bar_chart", "kpi_card"]},
        "humidity": {"best": "gauge", "allowed": ["gauge", "line_chart", "bar_chart", "kpi_card"]},
        "vibration": {"best": "line_chart", "allowed": ["line_chart", "bar_chart", "kpi_card"]},
        "power": {"best": "line_chart", "allowed": ["line_chart", "bar_chart", "gauge", "kpi_card"]},
        "voltage": {"best": "line_chart", "allowed": ["line_chart", "gauge", "kpi_card"]},
        "current": {"best": "line_chart", "allowed": ["line_chart", "gauge", "kpi_card"]},
        "pressure": {"best": "gauge", "allowed": ["gauge", "line_chart", "kpi_card"]},
        "flow_rate": {"best": "line_chart", "allowed": ["line_chart", "bar_chart", "kpi_card"]},
        "runtime_hrs": {"best": "kpi_card", "allowed": ["kpi_card", "bar_chart"]},
        "gps_lat": {"best": "kpi_card", "allowed": ["kpi_card"]},
        "gps_lng": {"best": "kpi_card", "allowed": ["kpi_card"]},
    }
    
    result = []
    for s in sensors:
        stype = s["sensor_type"]
        s["compatibility"] = compat_matrix.get(stype, {"best": "kpi_card", "allowed": ["kpi_card", "line_chart", "bar_chart", "gauge", "table"]})
        result.append(s)
        
    return JsonResponse({"sensors": result})
