"""
Asset create tools/helpers for the chatbot.

These functions perform controlled, organization-scoped asset creation.
They are intended to be called by the tool executor after the LLM selects a
create tool.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import Q

from assets.models import Asset, AssetStatus
from chatbot.tools.asset_tools.read_tools import (
    _as_uuid,
    _parse_date,
    _serialize_asset,
)
from configurations.models import TagConfiguration
from configurations.utils import generate_asset_tag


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
            "error": f"{label} '{clean_name}' does not exist in this organization.",
            "field": field_name,
            "name": clean_name,
            "hint": f"Create/select an existing {label.lower()} first, or provide a valid {field_name}.",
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
        return None, None

    status_uid = _as_uuid(status)
    qs = AssetStatus.undeleted_objects.filter(
        Q(organization_id=organization_id) | Q(organization__isnull=True)
    )
    obj = qs.filter(id=status_uid).first() if status_uid else qs.filter(name__iexact=str(status).strip()).first()
    if not obj:
        return None, {"error": "Asset status not found.", "status": str(status)}
    return obj, None


def _default_asset_status(*, organization_id: Any) -> AssetStatus | None:
    """Return default Available status (org/global), if present."""
    qs = AssetStatus.undeleted_objects.filter(
        Q(organization_id=organization_id) | Q(organization__isnull=True)
    )
    return qs.filter(name__iexact="Available").first() or qs.order_by("name").first()


def _generate_unique_tag(*, organization_id: Any) -> str:
    """Generate a tag using org config, ensuring uniqueness."""
    tag_config = TagConfiguration.objects.filter(
        organization_id=organization_id,
        use_default_settings=True,
    ).first()
    if tag_config:
        prefix = tag_config.prefix or "VY"
        number_suffix = tag_config.number_suffix or "001"
    else:
        prefix = "VY"
        number_suffix = "001"

    # generate_asset_tag() looks at latest tag globally; still guard for collisions.
    candidate = generate_asset_tag(prefix=prefix, number_suffix=number_suffix)
    if not Asset.objects.filter(tag__iexact=candidate).exists():
        return candidate

    # Fallback: bump numeric suffix until unique.
    start_num = int(number_suffix) if str(number_suffix).isdigit() else 1
    width = len(str(number_suffix)) if str(number_suffix) else 3
    for n in range(start_num, start_num + 10000):
        candidate = f"{prefix}{str(n).zfill(width)}"
        if not Asset.objects.filter(tag__iexact=candidate).exists():
            return candidate
    raise ValueError("Could not generate a unique asset tag.")


@transaction.atomic
def create_asset(
    *,
    organization_id: Any,
    name: Any,
    product_id: Any = None,
    product_name: Any = None,
    tag: Any = None,
    serial_no: Any = None,
    price: Any = None,
    purchase_type: Any = None,
    purchase_date: Any = None,
    warranty_expiry_date: Any = None,
    description: Any = None,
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
    Create a new asset in the given organization.

    Required: name and product (product_id or product_name). Tag is auto-generated when omitted.
    """
    if not organization_id:
        return {"error": "organization_id is required to create an asset."}

    clean_name = str(name).strip() if name is not None else ""
    if not clean_name:
        return {"error": "name is required."}

    from products.models import Product
    from vendors.models import Vendor
    from dashboard.models import Location
    from clients.models import Client

    product, err = _resolve_related_model(
        model=Product,
        field_name="product_id",
        value=product_id,
        name_value=product_name,
        organization_id=organization_id,
        allow_null=False,
    )
    if err:
        return err

    vendor, err = _resolve_related_model(
        model=Vendor,
        field_name="vendor_id",
        value=vendor_id,
        name_value=vendor_name,
        organization_id=organization_id,
    )
    if err:
        return err

    location, err = _resolve_related_model(
        model=Location,
        field_name="location_id",
        value=location_id,
        name_value=location_name,
        name_field="office_name",
        organization_id=organization_id,
    )
    if err:
        return err

    client, err = _resolve_related_model(
        model=Client,
        field_name="client_id",
        value=client_id,
        name_value=client_name,
        organization_id=organization_id,
    )
    if err:
        return err

    status_obj, err = _resolve_asset_status(status=status, organization_id=organization_id)
    if err:
        err["hint"] = "Use get_asset_statuses to see valid statuses."
        return err
    if status_obj is None:
        status_obj = _default_asset_status(organization_id=organization_id)

    clean_tag = str(tag).strip() if tag not in (None, "") else ""
    if clean_tag:
        if Asset.objects.filter(tag__iexact=clean_tag).exists():
            return {"error": "An asset with this tag already exists.", "tag": clean_tag}
    else:
        clean_tag = _generate_unique_tag(organization_id=organization_id)

    price_value = None
    if price is not None and price != "":
        try:
            price_value = float(price)
        except (TypeError, ValueError):
            return {"error": "Invalid price. Expected a number."}
        if price_value < 0:
            return {"error": "price cannot be negative."}

    parsed_purchase_date = _parse_date(purchase_date)
    if purchase_date not in (None, "") and not parsed_purchase_date:
        return {"error": "Invalid purchase_date. Use YYYY-MM-DD."}

    parsed_warranty_expiry_date = _parse_date(warranty_expiry_date)
    if warranty_expiry_date not in (None, "") and not parsed_warranty_expiry_date:
        return {"error": "Invalid warranty_expiry_date. Use YYYY-MM-DD."}

    serial_value = str(serial_no).strip() if serial_no not in (None, "") else None
    purchase_type_value = str(purchase_type).strip() if purchase_type not in (None, "") else None
    description_value = str(description) if description is not None else None

    asset = Asset(
        organization_id=organization_id,
        name=clean_name,
        tag=clean_tag,
        product=product,
        serial_no=serial_value or None,
        price=price_value,
        purchase_type=purchase_type_value or None,
        purchase_date=parsed_purchase_date,
        warranty_expiry_date=parsed_warranty_expiry_date,
        description=description_value,
        vendor=vendor,
        location=location,
        client=client,
        asset_status=status_obj,
    )

    # Keep legacy integer status aligned for known names.
    if status_obj and status_obj.name:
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
        normalized = status_obj.name.strip().lower()
        if normalized in legacy_map:
            asset.status = legacy_map[normalized]

    asset.save()
    asset.refresh_from_db()

    return {
        "ok": True,
        "message": "Asset created successfully.",
        "asset": _serialize_asset(asset, include_description=True),
    }


# Convenience map for registry-style wiring later.
ASSET_CREATE_TOOL_FUNCTIONS = {
    "create_asset": create_asset,
}


def get_asset_create_tool_functions() -> dict:
    """Return the asset create tool name -> callable execution map."""
    return dict(ASSET_CREATE_TOOL_FUNCTIONS)
