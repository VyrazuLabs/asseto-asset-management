import json
from uuid import UUID
from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse, HttpResponse
from django.db.models import Count, Q
from django.views.decorators.http import require_POST, require_GET
from django.contrib.auth.decorators import login_required
from iot.models.dashboard_models import IotDashboard, IotWidget
from iot.models.device_models import Device, DeviceTelemetryKeys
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
    # Purge this user's never-saved drafts so at most one draft row exists.
    draft_ids = list(
        IotDashboard.objects.filter(
            created_by=request.user,
            is_deleted=False,
            is_published=False,
        )
        .annotate(wc=Count("widgets"))
        .filter(wc=0)
        .values_list("id", flat=True)
    )
    if draft_ids:
        IotDashboard.objects.filter(id__in=draft_ids).delete()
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
    # Redirect to a visible (published) dashboard or home
    first_dashboard = IotDashboard.objects.filter(
        organization=org, is_deleted=False, is_published=True
    ).first()
    if first_dashboard:
        return redirect("iot:dashboard_detail", id=first_dashboard.id)
    return redirect("authentication:index")

@login_required
@require_GET
def dashboard_list_sidebar(request):
    org = get_user_org(request.user)
    # The dashboard currently open in the builder (drafts stay visible there).
    current_id = request.GET.get("current") or None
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
def widget_add(request, id):
    org = get_user_org(request.user)
    dashboard = get_object_or_404(IotDashboard, id=id, organization=org, is_deleted=False)
    
    telemetry_key_id = request.POST.get("telemetry_key")
    widget_type = request.POST.get("widget_type")
    title = request.POST.get("title", "New Widget")
    color = request.POST.get("color", "#6366f1")
    refresh_interval = request.POST.get("refresh_interval", "30")

    telemetry_key = get_object_or_404(
        DeviceTelemetryKeys, id=telemetry_key_id, device__organization=org
    )

    widget = IotWidget.objects.create(
        dashboard=dashboard,
        widget_type=widget_type,
        title=title,
        telemetry_key=telemetry_key,
        config={"color": color, "refresh_interval": refresh_interval},
        grid_x=0, grid_y=0, grid_w=4, grid_h=4
    )
    
    return render(request, "iot_dashboard/partials/widget_card.html", {"widget": widget})

@login_required
@require_POST
def widget_update(request, wid):
    org = get_user_org(request.user)
    widget = get_object_or_404(IotWidget, id=wid, dashboard__organization=org, dashboard__is_deleted=False)
    
    telemetry_key_id = request.POST.get("telemetry_key")
    if telemetry_key_id:
        widget.telemetry_key = get_object_or_404(
            DeviceTelemetryKeys, id=telemetry_key_id, device__organization=org
        )
    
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
            telemetry_key_id = item.get("telemetry_key") or None
            color        = item.get("color", "#6366f1")
            refresh      = str(item.get("refresh_interval", "30"))
            x = int(item.get("x", 0))
            y = int(item.get("y", 0))
            w = int(item.get("w", 4))
            h = int(item.get("h", 4))

            config = {"color": color, "refresh_interval": refresh}

            # Widget-specific options (unit, min/max, time range, etc.)
            extra_config = item.get("config") or {}
            if isinstance(extra_config, dict):
                for key in ("unit", "min", "max", "time_range",
                            "row_limit", "severity", "max_alerts"):
                    if key in extra_config and extra_config[key] not in (None, ""):
                        config[key] = str(extra_config[key])[:100]

            is_temp = client_id.startswith("tmp_")

            if is_temp:
                # Create new widget — telemetry key is required to save to DB
                if not telemetry_key_id:
                    # Get any telemetry key in org as placeholder (or skip)
                    fallback_key = DeviceTelemetryKeys.objects.filter(
                        device__organization=org
                    ).first()
                    if not fallback_key:
                        continue
                    telemetry_key_id = str(fallback_key.id)

                telemetry_key = get_object_or_404(
                    DeviceTelemetryKeys, id=telemetry_key_id, device__organization=org
                )
                widget = IotWidget.objects.create(
                    dashboard=dashboard,
                    widget_type=widget_type,
                    title=title,
                    telemetry_key=telemetry_key,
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
                if telemetry_key_id:
                    telemetry_key = DeviceTelemetryKeys.objects.filter(
                        id=telemetry_key_id, device__organization=org
                    ).first()
                    if telemetry_key:
                        update_kwargs["telemetry_key"] = telemetry_key

                IotWidget.objects.filter(id=client_id, dashboard=dashboard).update(**update_kwargs)

        # Delete widgets that were removed from the canvas (exist in DB but not in payload)
        IotWidget.objects.filter(dashboard=dashboard).exclude(id__in=canvas_real_ids).delete()

        # First successful save publishes the dashboard (visible in sidebar,
        # no longer eligible for draft purge).
        if canvas_real_ids and not dashboard.is_published:
            dashboard.is_published = True
            dashboard.save(update_fields=["is_published", "updated_at"])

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
def telemetry_keys_for_device(request, uuid):
    org = get_user_org(request.user)
    keys = DeviceTelemetryKeys.objects.filter(
        device_id=uuid, device__organization=org
    ).values("id", "key_name")

    return JsonResponse({"telemetry_keys": list(keys)})
