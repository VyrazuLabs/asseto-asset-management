import logging
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count
from django.db.models.functions import TruncDay, TruncHour, TruncMonth
from django.forms import BaseFormSet, formset_factory
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from iot.constants import DEVICE_PAIRING_TIMEOUT_MS
from iot.forms.device_forms import (
    DeviceAttachmentsForm,
    DeviceAttachmentsFormSet,
    DeviceForm,
)
from iot.models.device_models import Device, DeviceAttachments
from iot.utils.device_pairing_cache import (
    clear_device_state,
    mark_device_pairing,
    mark_device_unpaired,
    normalize_device_id,
)
from iot.utils.device_utils import (
    add_device_attachment,
    get_device_details,
    get_sesnors_list,
)

logger = logging.getLogger(__name__)


class BaseEditAttachmentFormSet(BaseFormSet):
    def __init__(self, *args, **kwargs):
        self.organization = kwargs.pop("organization", None)
        self.instances = kwargs.pop("instances", [])
        super().__init__(*args, **kwargs)

    def _construct_form(self, index, **kwargs):
        kwargs["organization"] = self.organization
        if index is not None and index < len(self.instances):
            kwargs["instance"] = self.instances[index]
        return super()._construct_form(index, **kwargs)


@login_required()
def add_device(request):
    organization = getattr(request.user, "organization", None)
    if request.method == "POST":
        device_form = DeviceForm(request.POST, organization=organization)
        attachments_formset = DeviceAttachmentsFormSet(
            request.POST, organization=organization
        )

        if device_form.is_valid() and attachments_formset.is_valid():
            device = device_form.save(commit=False)
            device.organization = organization
            device.save()

            add_device_attachment(organization, device, attachments_formset)

            messages.success(request, "Device added successfully")
            return redirect("iot:devices_list")
    else:
        device_form = DeviceForm(organization=organization)
        attachments_formset = DeviceAttachmentsFormSet(organization=organization)

    return render(
        request,
        "iot_devices/add-device.html",
        {
            "title": "Add device",
            "form": device_form,
            "attachments_formset": attachments_formset,
            "sidebar": "iot",
            "submenu": "devices",
        },
    )


@login_required()
def edit_device(request, id):
    device = get_object_or_404(Device, id=id, organization=request.user.organization)
    organization = getattr(request.user, "organization", None)

    existing_attachments = list(
        DeviceAttachments.objects.filter(device=device).order_by("created_at")
    )
    EditAttachmentFormSet = formset_factory(
        DeviceAttachmentsForm, formset=BaseEditAttachmentFormSet, extra=0
    )

    if request.method == "POST":
        device_form = DeviceForm(
            request.POST, instance=device, organization=organization
        )
        attachments_formset = EditAttachmentFormSet(
            request.POST, organization=organization, instances=existing_attachments
        )

        if device_form.is_valid() and attachments_formset.is_valid():
            device_form.save()

            kept_ids = []
            forms_data = list(
                zip(
                    range(len(existing_attachments)),
                    attachments_formset[: len(existing_attachments)],
                    strict=False,
                )
            )

            for idx, form in forms_data:
                if form in attachments_formset.deleted_forms:
                    continue
                if idx < len(existing_attachments):
                    att = existing_attachments[idx]
                    att.attahed_part = form.cleaned_data.get("attahed_part", "")
                    att.is_enable = form.cleaned_data.get("is_enable", False)
                    if form.cleaned_data.get("mqtt_topic"):
                        att.mqtt_topic = form.cleaned_data["mqtt_topic"]
                    att.save()
                    kept_ids.append(att.id)

            for form in attachments_formset[len(existing_attachments) :]:
                cleaned_data = getattr(form, "cleaned_data", None)
                if not cleaned_data or form in attachments_formset.deleted_forms:
                    continue
                new_att = DeviceAttachments.objects.create(
                    organization=organization,
                    device=device,
                    attahed_part=cleaned_data.get("attahed_part", ""),
                    mqtt_topic=cleaned_data.get("mqtt_topic"),
                    is_enable=cleaned_data.get("is_enable", False),
                )
                kept_ids.append(new_att.id)

            DeviceAttachments.objects.filter(device=device).exclude(
                id__in=kept_ids
            ).delete()

            messages.success(request, "Device updated successfully")
            return redirect("iot:devices_list")
        else:
            print("Device Form Errors:", device_form.errors)
            print("Attachments Formset Errors:", attachments_formset.errors)
            print("Non Form Errors:", attachments_formset.non_form_errors())
    else:
        device_form = DeviceForm(instance=device, organization=organization)

        initial_data = [
            {
                "attahed_part": att.attahed_part,
                "mqtt_topic": att.mqtt_topic,
                "is_enable": att.is_enable,
            }
            for att in existing_attachments
        ]

        attachments_formset = EditAttachmentFormSet(
            initial=initial_data,
            organization=organization,
            instances=existing_attachments,
        )

    return render(
        request,
        "iot_devices/edit-device.html",
        {
            "title": "Edit device",
            "device": device,
            "form": device_form,
            "attachments_formset": attachments_formset,
            "sidebar": "iot",
            "submenu": "devices",
        },
    )


@login_required()
def device_details(request, id):
    context = get_device_details(request, id)
    return render(request, "iot_devices/device-detail.html", context)


def _get_organization_device(request, device_id):
    """Return the undeleted device in the user's organization or raise 404."""
    key = normalize_device_id(device_id)
    if key is None:
        raise Http404("Invalid device id")
    return get_object_or_404(
        Device.undeleted_objects,
        id=key,
        organization=request.user.organization,
    )


@login_required()
def paired_device_and_fetched_sesnors(request, device_id):
    """Start pairing for a device; completion arrives via its heartbeat."""
    if request.method != "POST":
        return HttpResponse(status=405)

    device = _get_organization_device(request, device_id)
    device.is_paired = Device.PairingChoice.PAIRING
    device.save(update_fields=["is_paired", "updated_at"])

    if mark_device_pairing(device.id):
        messages.success(request, f"Device {device.name} is now pairing")
    else:
        device.is_paired = Device.PairingChoice.UNPAIRED
        device.save(update_fields=["is_paired", "updated_at"])
        messages.error(request, "Device pairing failed")
    return redirect("iot:devices_list")


@login_required()
def unpair_device(request, device_id):
    """Unpair a device and stop accepting its telemetry."""
    if request.method != "POST":
        return HttpResponse(status=405)

    device = _get_organization_device(request, device_id)
    device.is_paired = Device.PairingChoice.UNPAIRED
    device.save(update_fields=["is_paired", "updated_at"])
    if not mark_device_unpaired(device.id):
        # DB is already UNPAIRED; removing the stale entry stops a cached
        # "paired" state from letting telemetry through.
        clear_device_state(device.id)

    messages.success(request, f"Device {device.name} is now unpaired")
    return redirect("iot:devices_list")


@login_required()
def device_pairing_status(request, device_id):
    """Render the pairing badge fragment polled while a device is pairing."""
    device = _get_organization_device(request, device_id)
    return render(
        request,
        "iot_devices/device-pairing-status.html",
        {
            "device_id": device.id.hex,
            "is_paired": device.is_paired,
        },
    )


@login_required()
def device_telemetry_history(request, device_id):
    """Return persisted telemetry readings for a device for charting.

    Supports range-based analysis used by the UI: 1D, 1W, 1M, 1Y.
    For longer ranges data is aggregated (avg) to keep payloads small.
    Optional `key` limits the response to a single telemetry key (for per-chart analysis).
    """
    device = _get_organization_device(request, device_id)

    range_key = str(request.GET.get("range", "")).upper().strip()
    range_config = {
        "1D": {"delta": timedelta(days=1), "bucket": None, "limit": 500},
        "1W": {"delta": timedelta(days=7), "bucket": "hour", "limit": 500},
        "1M": {"delta": timedelta(days=30), "bucket": "hour", "limit": 800},
        "1Y": {"delta": timedelta(days=365), "bucket": "day", "limit": 400},
    }

    if range_key in range_config:
        config = range_config[range_key]
        since = timezone.now() - config["delta"]
        bucket = config["bucket"]
        default_limit = config["limit"]
    else:
        # Backward-compatible minutes param.
        try:
            minutes = int(request.GET.get("minutes", 60))
        except (TypeError, ValueError):
            minutes = 60
        minutes = max(1, min(minutes, 24 * 60))
        since = timezone.now() - timedelta(minutes=minutes)
        bucket = None
        default_limit = 120
        range_key = "CUSTOM"

    try:
        limit_per_key = int(request.GET.get("limit", default_limit))
    except (TypeError, ValueError):
        limit_per_key = default_limit
    limit_per_key = max(10, min(limit_per_key, 1000))

    telemetry_key_name = str(request.GET.get("key", "")).strip()

    from iot.models.sensor_models import SesnorData

    base_qs = SesnorData.objects.filter(device=device, timestamp__gte=since)
    if telemetry_key_name:
        base_qs = base_qs.filter(telemetry_key__key_name=telemetry_key_name)
    series = {}

    if bucket == "hour":
        rows = (
            base_qs.annotate(bucket=TruncHour("timestamp"))
            .values("telemetry_key__key_name", "bucket")
            .annotate(avg_value=Avg("value"))
            .order_by("telemetry_key__key_name", "bucket")
        )
        for row in rows:
            key_name = row.get("telemetry_key__key_name") or "unknown"
            ts = row.get("bucket")
            value = row.get("avg_value")
            if ts is None or value is None:
                continue
            series.setdefault(key_name, []).append(
                {"x": int(ts.timestamp() * 1000), "y": float(value)}
            )
    elif bucket == "day":
        rows = (
            base_qs.annotate(bucket=TruncDay("timestamp"))
            .values("telemetry_key__key_name", "bucket")
            .annotate(avg_value=Avg("value"))
            .order_by("telemetry_key__key_name", "bucket")
        )
        for row in rows:
            key_name = row.get("telemetry_key__key_name") or "unknown"
            ts = row.get("bucket")
            value = row.get("avg_value")
            if ts is None or value is None:
                continue
            series.setdefault(key_name, []).append(
                {"x": int(ts.timestamp() * 1000), "y": float(value)}
            )
    else:
        rows = (
            base_qs.select_related("telemetry_key")
            .order_by("telemetry_key__key_name", "timestamp")
            .values("telemetry_key__key_name", "timestamp", "value")
        )
        for row in rows:
            key_name = row.get("telemetry_key__key_name") or "unknown"
            ts = row.get("timestamp")
            value = row.get("value")
            if ts is None or value is None:
                continue
            series.setdefault(key_name, []).append(
                {"x": int(ts.timestamp() * 1000), "y": float(value)}
            )

    # Keep the most recent points per key to bound payload size.
    for key_name, points in list(series.items()):
        if len(points) > limit_per_key:
            series[key_name] = points[-limit_per_key:]

    return JsonResponse(
        {
            "device_id": device.id.hex,
            "range": range_key,
            "series": [
                {
                    "key": key_name,
                    "name": key_name,
                    "unit": "",
                    "points": points,
                }
                for key_name, points in series.items()
            ],
        }
    )


@login_required()
def devices_list(request):
    try:
        context: dict = get_sesnors_list(request)
        context["title"] = "Device list"
        context["sidebar"] = "iot"
        context["submenu"] = "devices"
        context["pairing_timeout_ms"] = DEVICE_PAIRING_TIMEOUT_MS
        return render(request, "iot_devices/devices-list.html", context=context)
    except Exception:
        logger.exception("Failed to build device list")
        return render(
            request, "iot_devices/devices-list.html", context={"page_object": []}
        )


@login_required()
def search_devices(request, page):
    """AJAX endpoint returning a paginated device table rows."""
    try:
        context = get_sesnors_list(request)
    except Exception:
        return HttpResponse(status=500)
    return render(request, "iot_devices/devices-data.html", context)


@login_required()
def connection_guide(request):
    return render(
        request,
        "iot_devices/connection-guide.html",
        {
            "title": "Connection Guide",
            "sidebar": "iot",
            "submenu": "connection_guide",
        },
    )
