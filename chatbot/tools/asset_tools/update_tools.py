"""
Asset update tools/helpers for the chatbot.

These functions perform controlled, organization-scoped updates to existing
assets. They are intended to be called by the tool executor after the LLM
selects an update tool.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import Q

from assets.models import Asset, AssetStatus
from chatbot.tools.asset_tools.read_tools import (
    _as_uuid,
    _org_filter,
    _parse_date,
    _serialize_asset,
)


def _resolve_asset(*, organization_id: Any, asset_id: Any = None, tag: Any = None) -> tuple[Asset | None, dict | None]:
    """Resolve an organization-scoped asset by id or tag."""
    qs = Asset.undeleted_objects.select_related(
        "product",
        "product__product_type",
        "product__product_sub_category",
        "vendor",
        "location",
        "asset_status",
        "client",
        "organization",
    ).filter(_org_filter(organization_id))

    if asset_id not in (None, ""):
        uid = _as_uuid(asset_id)
        if not uid:
            return None, {"error": "Invalid asset_id. Expected a UUID."}
        asset = qs.filter(id=uid).first()
        if not asset:
            return None, {"error": "Asset not found.", "asset_id": str(uid)}
        return asset, None

    clean_tag = str(tag).strip() if tag not in (None, "") else ""
    if clean_tag:
        asset = qs.filter(tag__iexact=clean_tag).first()
        if not asset:
            return None, {"error": "Asset not found.", "tag": clean_tag}
        return asset, None

    return None, {"error": "Provide asset_id or tag to identify the asset."}


def _resolve_related_model(
    *,
    model,
    field_name: str,
    value: Any,
    organization_id: Any,
    allow_null: bool = True,
    name_field: str = "name",
    name_value: Any = None,
):
    """Resolve an FK target by UUID or exact name within org/global scope."""
    if value in (None, "") and name_value in (None, ""):
        return None, None if allow_null else {"error": f"{field_name} is required."}

    base_qs = model.undeleted_objects if hasattr(model, "undeleted_objects") else model.objects
    qs = base_qs.all()
    if hasattr(model, "organization_id"):
        qs = qs.filter(Q(organization_id=organization_id) | Q(organization__isnull=True))

    if value not in (None, ""):
        uid = _as_uuid(value)
        if not uid:
            return None, {"error": f"Invalid {field_name}. Expected a UUID."}
        obj = qs.filter(id=uid).first()
        if not obj:
            label = field_name.replace('_id', '').replace('_', ' ').title()
            return None, {
                "error": f"{label} does not exist.",
                "field": field_name,
                field_name: str(uid),
            }
        return obj, None

    clean_name = str(name_value).strip()
    if not clean_name:
        return None, None if allow_null else {"error": f"{field_name} is required."}

    matches = list(qs.filter(**{f"{name_field}__iexact": clean_name})[:2])
    if not matches:
        label = field_name.replace('_id', '').replace('_', ' ').title()
        return None, {
            "error": f"{label} '{clean_name}' does not exist.",
            "field": field_name,
            "name": clean_name,
        }
    if len(matches) > 1:
        label = field_name.replace('_id', '').replace('_', ' ').title()
        return None, {
            "error": f"Multiple {label.lower()} records matched '{clean_name}'. Please use the ID.",
            "field": field_name,
            "name": clean_name,
        }
    return matches[0], None


def _resolve_asset_status(*, status: Any, organization_id: Any) -> tuple[AssetStatus | None, dict | None]:
    """Resolve an asset status by UUID or name."""
    if status in (None, ""):
        return None, {"error": "status is required."}

    status_uid = _as_uuid(status)
    qs = AssetStatus.undeleted_objects.filter(
        Q(organization_id=organization_id) | Q(organization__isnull=True)
    )
    if status_uid:
        obj = qs.filter(id=status_uid).first()
    else:
        obj = qs.filter(name__iexact=str(status).strip()).first()

    if not obj:
        return None, {"error": "Asset status not found.", "status": str(status)}
    return obj, None


@transaction.atomic
def update_asset(
    *,
    organization_id: Any,
    asset_id: Any = None,
    tag: Any = None,
    new_tag: Any = None,
    name: Any = None,
    serial_no: Any = None,
    price: Any = None,
    purchase_type: Any = None,
    purchase_date: Any = None,
    warranty_expiry_date: Any = None,
    description: Any = None,
    product_id: Any = None,
    product_name: Any = None,
    vendor_id: Any = None,
    vendor_name: Any = None,
    location_id: Any = None,
    location_name: Any = None,
    client_id: Any = None,
    client_name: Any = None,
    status: Any = None,
    **_: Any,
) -> dict:
    """
    Update an existing asset (organization-scoped).

    Only fields explicitly provided are changed.
    """
    asset, error = _resolve_asset(organization_id=organization_id, asset_id=asset_id, tag=tag)
    if error:
        return error

    changes: dict[str, Any] = {}

    if new_tag not in (None, ""):
        clean_tag = str(new_tag).strip()
        if not clean_tag:
            return {"error": "new_tag cannot be empty."}
        conflict = Asset.undeleted_objects.filter(tag__iexact=clean_tag).exclude(pk=asset.pk).exists()
        if conflict:
            return {"error": "Another asset with this tag already exists.", "tag": clean_tag}
        if asset.tag != clean_tag:
            asset.tag = clean_tag
            changes["tag"] = clean_tag

    if name is not None:
        clean_name = str(name).strip()
        if not clean_name:
            return {"error": "name cannot be empty."}
        if asset.name != clean_name:
            asset.name = clean_name
            changes["name"] = clean_name

    if serial_no is not None:
        value = str(serial_no).strip() or None
        if asset.serial_no != value:
            asset.serial_no = value
            changes["serial_no"] = value

    if price is not None:
        try:
            price_value = float(price)
        except (TypeError, ValueError):
            return {"error": "Invalid price. Expected a number."}
        if price_value < 0:
            return {"error": "price cannot be negative."}
        if asset.price != price_value:
            asset.price = price_value
            changes["price"] = price_value

    if purchase_type is not None:
        value = str(purchase_type).strip() or None
        if asset.purchase_type != value:
            asset.purchase_type = value
            changes["purchase_type"] = value

    if purchase_date is not None:
        parsed = _parse_date(purchase_date)
        if purchase_date not in ("", None) and not parsed:
            return {"error": "Invalid purchase_date. Use YYYY-MM-DD."}
        if asset.purchase_date != parsed:
            asset.purchase_date = parsed
            changes["purchase_date"] = parsed.isoformat() if parsed else None

    if warranty_expiry_date is not None:
        parsed = _parse_date(warranty_expiry_date)
        if warranty_expiry_date not in ("", None) and not parsed:
            return {"error": "Invalid warranty_expiry_date. Use YYYY-MM-DD."}
        if asset.warranty_expiry_date != parsed:
            asset.warranty_expiry_date = parsed
            changes["warranty_expiry_date"] = parsed.isoformat() if parsed else None

    if description is not None:
        value = str(description)
        if asset.description != value:
            asset.description = value
            changes["description"] = value

    # Related fields
    from products.models import Product
    from vendors.models import Vendor
    from dashboard.models import Location
    from clients.models import Client

    if product_id is not None or product_name is not None:
        obj, err = _resolve_related_model(
            model=Product,
            field_name="product_id",
            value=product_id,
            name_value=product_name,
            organization_id=organization_id,
        )
        if err:
            return err
        if asset.product_id != (obj.id if obj else None):
            asset.product = obj
            changes["product_id"] = str(obj.id) if obj else None

    if vendor_id is not None or vendor_name is not None:
        obj, err = _resolve_related_model(
            model=Vendor,
            field_name="vendor_id",
            value=vendor_id,
            name_value=vendor_name,
            organization_id=organization_id,
        )
        if err:
            return err
        if asset.vendor_id != (obj.id if obj else None):
            asset.vendor = obj
            changes["vendor_id"] = str(obj.id) if obj else None

    if location_id is not None or location_name is not None:
        obj, err = _resolve_related_model(
            model=Location,
            field_name="location_id",
            value=location_id,
            name_value=location_name,
            name_field="office_name",
            organization_id=organization_id,
        )
        if err:
            return err
        if asset.location_id != (obj.id if obj else None):
            asset.location = obj
            changes["location_id"] = str(obj.id) if obj else None

    if client_id is not None or client_name is not None:
        obj, err = _resolve_related_model(
            model=Client,
            field_name="client_id",
            value=client_id,
            name_value=client_name,
            organization_id=organization_id,
        )
        if err:
            return err
        if asset.client_id != (obj.id if obj else None):
            asset.client = obj
            changes["client_id"] = str(obj.id) if obj else None

    if status is not None:
        status_obj, err = _resolve_asset_status(status=status, organization_id=organization_id)
        if err:
            return err
        if asset.asset_status_id != status_obj.id:
            asset.asset_status = status_obj
            # Keep legacy integer status in sync for known names.
            name = (status_obj.name or "").strip().lower()
            legacy_map = {
                "assigned": 0,
                "available": 1,
                "repair required": 2,
                "lost/stolen": 3,
                "lost / stolen": 3,
                "broken": 4,
                "ready to deploy": 5,
                "out for repair": 6,
            }
            if name in legacy_map:
                asset.status = legacy_map[name]
            changes["asset_status"] = {"id": str(status_obj.id), "name": status_obj.name}

    if not changes:
        return {
            "ok": True,
            "message": "No changes provided.",
            "asset": _serialize_asset(asset, include_description=True),
        }

    asset.save()
    asset.refresh_from_db()
    return {
        "ok": True,
        "message": "Asset updated successfully.",
        "changed_fields": changes,
        "asset": _serialize_asset(asset, include_description=True),
    }


@transaction.atomic
def update_asset_status(
    *,
    organization_id: Any,
    status: Any,
    asset_id: Any = None,
    tag: Any = None,
    **_: Any,
) -> dict:
    """Update only the asset status (organization-scoped)."""
    return update_asset(
        organization_id=organization_id,
        asset_id=asset_id,
        tag=tag,
        status=status,
    )


# Convenience map for registry-style wiring later.
ASSET_UPDATE_TOOL_FUNCTIONS = {
    "update_asset": update_asset,
    "update_asset_status": update_asset_status,
}


def get_asset_update_tool_functions() -> dict:
    """Return the asset update tool name -> callable execution map."""
    return dict(ASSET_UPDATE_TOOL_FUNCTIONS)
