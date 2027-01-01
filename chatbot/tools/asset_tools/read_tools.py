"""
Read-only asset query tools/helpers for the chatbot.

These functions expose common "get" queries for assets and related asset data.
They are intentionally scoped to an organization and return JSON-serializable
dicts/lists so they can be reused by tool-calling or orchestration layers.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from django.db.models import Count, Q, Sum

from assets.models import Asset, AssetImage, AssetSpecification, AssetStatus, AssignAsset, MaintenanceRecord


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _org_filter(organization_id: Any) -> Q:
    """Build an organization scope filter."""
    return Q(organization_id=organization_id) if organization_id else Q(organization__isnull=True)


def _as_uuid(value: Any) -> UUID | None:
    """Return a UUID instance when value is a valid UUID, else None."""
    if value in (None, ""):
        return None
    try:
        return value if isinstance(value, UUID) else UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_bool(value: Any) -> bool | None:
    """Parse common boolean inputs; returns None when value is not recognized."""
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    return None


def _parse_date(value: Any) -> date | None:
    """Parse ISO date/datetime strings or pass through date objects."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        # Accept full ISO datetime or YYYY-MM-DD.
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
        except ValueError:
            try:
                return date.fromisoformat(text[:10])
            except ValueError:
                return None
    return None


def _asset_queryset(organization_id: Any):
    """Base queryset for organization-scoped, non-deleted assets."""
    return (
        Asset.undeleted_objects.filter(_org_filter(organization_id))
        .select_related(
            "product",
            "product__product_type",
            "product__product_sub_category",
            "vendor",
            "location",
            "asset_status",
            "client",
            "organization",
        )
        .order_by("-created_at")
    )


def _serialize_location(location: Any) -> dict | None:
    if not location:
        return None
    return {
        "id": str(location.id),
        "office_name": location.office_name,
        "address": getattr(location, "address", None),
    }


def _serialize_product(product: Any) -> dict | None:
    if not product:
        return None
    return {
        "id": str(product.id),
        "name": product.name,
        "manufacturer": getattr(product, "manufacturer", None),
        "model": getattr(product, "model", None),
        "product_type": (
            {"id": str(product.product_type.id), "name": product.product_type.name}
            if getattr(product, "product_type", None)
            else None
        ),
        "product_category": (
            {
                "id": str(product.product_sub_category.id),
                "name": product.product_sub_category.name,
            }
            if getattr(product, "product_sub_category", None)
            else None
        ),
    }


def _serialize_asset(asset: Asset, *, include_description: bool = False) -> dict:
    data = {
        "id": str(asset.id),
        "tag": asset.tag,
        "name": asset.name,
        "serial_no": asset.serial_no,
        "price": asset.price,
        "purchase_type": asset.purchase_type,
        "purchase_date": asset.purchase_date.isoformat() if asset.purchase_date else None,
        "warranty_expiry_date": (
            asset.warranty_expiry_date.isoformat() if asset.warranty_expiry_date else None
        ),
        "is_assigned": asset.is_assigned,
        "status_id": asset.status,
        "status_label": asset.get_status_display() if hasattr(asset, "get_status_display") else None,
        "asset_status": (
            {"id": str(asset.asset_status.id), "name": asset.asset_status.name}
            if asset.asset_status
            else None
        ),
        "product": _serialize_product(asset.product),
        "vendor": (
            {"id": str(asset.vendor.id), "name": asset.vendor.name}
            if asset.vendor
            else None
        ),
        "location": _serialize_location(asset.location),
        "client": (
            {"id": str(asset.client.id), "name": asset.client.name}
            if asset.client
            else None
        ),
        "organization_id": str(asset.organization_id) if asset.organization_id else None,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
        "updated_at": asset.updated_at.isoformat() if asset.updated_at else None,
    }
    if include_description:
        data["description"] = asset.description
    return data


def _serialize_assignment(assignment: AssignAsset) -> dict:
    user = assignment.user
    return {
        "id": str(assignment.id),
        "asset_id": str(assignment.asset_id) if assignment.asset_id else None,
        "asset_name": assignment.asset.name if assignment.asset else None,
        "asset_tag": assignment.asset.tag if assignment.asset else None,
        "user_id": str(assignment.user_id) if assignment.user_id else None,
        "user_name": getattr(user, "full_name", None) or (str(user) if user else None),
        "user_email": getattr(user, "email", None),
        "assigned_date": assignment.assigned_date.isoformat() if assignment.assigned_date else None,
        "issue_date": assignment.issue_date.isoformat() if assignment.issue_date else None,
        "notes": assignment.notes,
    }


def _serialize_maintenance(record: MaintenanceRecord) -> dict:
    return {
        "id": str(record.id),
        "asset_id": str(record.asset_id) if record.asset_id else None,
        "service_id": record.service_id,
        "date": record.date.isoformat() if record.date else None,
        "maintenance_type": record.maintenance_type,
        "cost": str(record.cost) if record.cost is not None else None,
        "technician": record.technician,
        "status": record.status,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


def _empty_result(*, message: str = "No assets found.", **extra: Any) -> dict:
    payload = {"count": 0, "results": [], "message": message}
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# Asset "get" queries
# ---------------------------------------------------------------------------

def get_asset_by_id(*, asset_id: str, organization_id: Any) -> dict:
    """Get a single asset by UUID (organization-scoped)."""
    uid = _as_uuid(asset_id)
    if not uid:
        return {"error": "Invalid asset_id. Expected a UUID."}

    asset = _asset_queryset(organization_id).filter(id=uid).first()
    if not asset:
        return {"error": "Asset not found.", "asset_id": str(uid)}
    return {"asset": _serialize_asset(asset, include_description=True)}


def get_asset_by_tag(*, tag: str, organization_id: Any) -> dict:
    """Get a single asset by exact tag (case-insensitive)."""
    clean_tag = (tag or "").strip()
    if not clean_tag:
        return {"error": "tag is required."}

    asset = _asset_queryset(organization_id).filter(tag__iexact=clean_tag).first()
    if not asset:
        return {"error": "Asset not found.", "tag": clean_tag}
    return {"asset": _serialize_asset(asset, include_description=True)}


def list_assets(
    *,
    organization_id: Any,
    search: str | None = None,
    status: str | None = None,
    asset_status_id: str | None = None,
    is_assigned: Any = None,
    product_id: str | None = None,
    product_type_id: str | None = None,
    category_id: str | None = None,
    vendor_id: str | None = None,
    location_id: str | None = None,
    client_id: str | None = None,
    user_id: str | None = None,
    department_id: str | None = None,
    purchase_type: str | None = None,
    purchase_date_from: Any = None,
    purchase_date_to: Any = None,
    warranty_expiry_from: Any = None,
    warranty_expiry_to: Any = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """
    List assets with common filters.

    All filters are optional and combined with AND semantics.
    `status` accepts either an asset-status UUID or a status name.
    """
    qs = _asset_queryset(organization_id)

    if search:
        s = search.strip()
        qs = qs.filter(
            Q(tag__icontains=s)
            | Q(name__icontains=s)
            | Q(serial_no__icontains=s)
            | Q(purchase_type__icontains=s)
            | Q(description__icontains=s)
            | Q(product__name__icontains=s)
            | Q(product__product_type__name__icontains=s)
            | Q(vendor__name__icontains=s)
            | Q(location__office_name__icontains=s)
            | Q(client__name__icontains=s)
            | Q(asset_status__name__icontains=s)
        )

    if status:
        status_uid = _as_uuid(status)
        if status_uid:
            qs = qs.filter(asset_status_id=status_uid)
        else:
            qs = qs.filter(asset_status__name__iexact=str(status).strip())

    if asset_status_id:
        status_uid = _as_uuid(asset_status_id)
        if status_uid:
            qs = qs.filter(asset_status_id=status_uid)
        else:
            return {"error": "Invalid asset_status_id. Expected a UUID."}

    assigned = _parse_bool(is_assigned)
    if assigned is not None:
        qs = qs.filter(is_assigned=assigned)

    if product_id:
        uid = _as_uuid(product_id)
        if not uid:
            return {"error": "Invalid product_id. Expected a UUID."}
        qs = qs.filter(product_id=uid)

    if product_type_id:
        uid = _as_uuid(product_type_id)
        if not uid:
            return {"error": "Invalid product_type_id. Expected a UUID."}
        qs = qs.filter(product__product_type_id=uid)

    if category_id:
        uid = _as_uuid(category_id)
        if not uid:
            return {"error": "Invalid category_id. Expected a UUID."}
        qs = qs.filter(product__product_sub_category_id=uid)

    if vendor_id:
        uid = _as_uuid(vendor_id)
        if not uid:
            return {"error": "Invalid vendor_id. Expected a UUID."}
        qs = qs.filter(vendor_id=uid)

    if location_id:
        uid = _as_uuid(location_id)
        if not uid:
            return {"error": "Invalid location_id. Expected a UUID."}
        qs = qs.filter(location_id=uid)

    if client_id:
        uid = _as_uuid(client_id)
        if not uid:
            return {"error": "Invalid client_id. Expected a UUID."}
        qs = qs.filter(client_id=uid)

    if user_id:
        uid = _as_uuid(user_id)
        if not uid:
            return {"error": "Invalid user_id. Expected a UUID."}
        qs = qs.filter(assignasset__user_id=uid).distinct()

    if department_id:
        uid = _as_uuid(department_id)
        if not uid:
            return {"error": "Invalid department_id. Expected a UUID."}
        qs = qs.filter(assignasset__user__department_id=uid).distinct()

    if purchase_type:
        qs = qs.filter(purchase_type__iexact=purchase_type.strip())

    pdf = _parse_date(purchase_date_from)
    pdt = _parse_date(purchase_date_to)
    if purchase_date_from and not pdf:
        return {"error": "Invalid purchase_date_from. Use YYYY-MM-DD."}
    if purchase_date_to and not pdt:
        return {"error": "Invalid purchase_date_to. Use YYYY-MM-DD."}
    if pdf:
        qs = qs.filter(purchase_date__gte=pdf)
    if pdt:
        qs = qs.filter(purchase_date__lte=pdt)

    wef = _parse_date(warranty_expiry_from)
    wet = _parse_date(warranty_expiry_to)
    if warranty_expiry_from and not wef:
        return {"error": "Invalid warranty_expiry_from. Use YYYY-MM-DD."}
    if warranty_expiry_to and not wet:
        return {"error": "Invalid warranty_expiry_to. Use YYYY-MM-DD."}
    if wef:
        qs = qs.filter(warranty_expiry_date__gte=wef)
    if wet:
        qs = qs.filter(warranty_expiry_date__lte=wet)

    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))

    total = qs.count()
    items = list(qs[offset : offset + limit])
    results = [_serialize_asset(a) for a in items]

    return {
        "count": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(results)) < total,
        "results": results,
    }


def get_assets_by_status(*, status: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets by asset-status name or UUID."""
    return list_assets(
        organization_id=organization_id,
        status=status,
        limit=limit,
        offset=offset,
    )


def get_assigned_assets(*, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets currently marked as assigned."""
    return list_assets(organization_id=organization_id, is_assigned=True, limit=limit, offset=offset)


def get_unassigned_assets(*, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets currently marked as not assigned."""
    return list_assets(organization_id=organization_id, is_assigned=False, limit=limit, offset=offset)


def get_assets_by_user(*, user_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets assigned to a specific user."""
    return list_assets(organization_id=organization_id, user_id=user_id, limit=limit, offset=offset)


def get_assets_by_department(*, department_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets assigned to users in a department."""
    return list_assets(organization_id=organization_id, department_id=department_id, limit=limit, offset=offset)


def get_assets_by_location(*, location_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets at a specific location."""
    return list_assets(organization_id=organization_id, location_id=location_id, limit=limit, offset=offset)


def get_assets_by_vendor(*, vendor_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets for a specific vendor."""
    return list_assets(organization_id=organization_id, vendor_id=vendor_id, limit=limit, offset=offset)


def get_assets_by_product(*, product_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets for a specific product."""
    return list_assets(organization_id=organization_id, product_id=product_id, limit=limit, offset=offset)


def get_assets_by_product_type(*, product_type_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets for a specific product type."""
    return list_assets(organization_id=organization_id, product_type_id=product_type_id, limit=limit, offset=offset)


def get_assets_by_category(*, category_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets for a specific product category (product_sub_category)."""
    return list_assets(organization_id=organization_id, category_id=category_id, limit=limit, offset=offset)


def get_assets_by_client(*, client_id: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get assets associated with a specific client."""
    return list_assets(organization_id=organization_id, client_id=client_id, limit=limit, offset=offset)


def get_assets_purchased_between(
    *,
    organization_id: Any,
    start_date: Any,
    end_date: Any,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Get assets whose purchase_date falls within the inclusive date range."""
    return list_assets(
        organization_id=organization_id,
        purchase_date_from=start_date,
        purchase_date_to=end_date,
        limit=limit,
        offset=offset,
    )


def get_assets_with_warranty_expiring_between(
    *,
    organization_id: Any,
    start_date: Any,
    end_date: Any,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Get assets whose warranty_expiry_date falls within the inclusive date range."""
    return list_assets(
        organization_id=organization_id,
        warranty_expiry_from=start_date,
        warranty_expiry_to=end_date,
        limit=limit,
        offset=offset,
    )


def get_expired_warranty_assets(*, organization_id: Any, as_of: Any = None, limit: int = 50, offset: int = 0) -> dict:
    """Get assets whose warranty has expired on/before `as_of` (default: today)."""
    cutoff = _parse_date(as_of) or date.today()
    qs = _asset_queryset(organization_id).filter(
        warranty_expiry_date__isnull=False,
        warranty_expiry_date__lt=cutoff,
    )
    total = qs.count()
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    items = list(qs[offset : offset + limit])
    return {
        "count": total,
        "limit": limit,
        "offset": offset,
        "as_of": cutoff.isoformat(),
        "has_more": (offset + len(items)) < total,
        "results": [_serialize_asset(a) for a in items],
    }


def search_assets(*, query: str, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """
    Free-text search across common asset fields.

    Searches tag, name, serial number, description, purchase type, product name/type,
    vendor, location, client, and asset status name.
    """
    if not (query or "").strip():
        return {"error": "query is required."}
    return list_assets(organization_id=organization_id, search=query, limit=limit, offset=offset)


def get_asset_summary(*, organization_id: Any) -> dict:
    """Get aggregate counts/value for assets in an organization."""
    qs = Asset.undeleted_objects.filter(_org_filter(organization_id))
    agg = qs.aggregate(
        total_assets=Count("id"),
        assigned_assets=Count("id", filter=Q(is_assigned=True)),
        unassigned_assets=Count("id", filter=Q(is_assigned=False)),
        total_value=Sum("price"),
    )
    by_status = (
        qs.values("asset_status__id", "asset_status__name")
        .annotate(count=Count("id"))
        .order_by("asset_status__name")
    )
    return {
        "total_assets": agg["total_assets"] or 0,
        "assigned_assets": agg["assigned_assets"] or 0,
        "unassigned_assets": agg["unassigned_assets"] or 0,
        "total_value": agg["total_value"] or 0,
        "by_status": [
            {
                "asset_status_id": str(row["asset_status__id"]) if row["asset_status__id"] else None,
                "asset_status_name": row["asset_status__name"] or "Unspecified",
                "count": row["count"],
            }
            for row in by_status
        ],
    }


def get_asset_statuses(*, organization_id: Any) -> dict:
    """List available asset statuses for an organization (including global ones)."""
    statuses = AssetStatus.undeleted_objects.filter(
        Q(organization_id=organization_id) | Q(organization__isnull=True)
    ).order_by("name")
    return {
        "count": statuses.count(),
        "results": [
            {
                "id": str(s.id),
                "name": s.name,
                "can_modify": s.can_modify,
                "organization_id": str(s.organization_id) if s.organization_id else None,
            }
            for s in statuses
        ],
    }


def get_asset_specifications(*, asset_id: str, organization_id: Any) -> dict:
    """Get specification key/value rows for an asset."""
    uid = _as_uuid(asset_id)
    if not uid:
        return {"error": "Invalid asset_id. Expected a UUID."}

    exists = Asset.undeleted_objects.filter(_org_filter(organization_id), id=uid).exists()
    if not exists:
        return {"error": "Asset not found.", "asset_id": str(uid)}

    specs = AssetSpecification.objects.filter(asset_id=uid).order_by("-created_at", "name")
    return {
        "asset_id": str(uid),
        "count": specs.count(),
        "results": [
            {
                "id": str(spec.id),
                "name": spec.name,
                "value": spec.value,
                "created_at": spec.created_at.isoformat() if spec.created_at else None,
            }
            for spec in specs
        ],
    }


def get_asset_images(*, asset_id: str, organization_id: Any) -> dict:
    """Get images for an asset (metadata; URLs depend on storage/media config)."""
    uid = _as_uuid(asset_id)
    if not uid:
        return {"error": "Invalid asset_id. Expected a UUID."}

    exists = Asset.undeleted_objects.filter(_org_filter(organization_id), id=uid).exists()
    if not exists:
        return {"error": "Asset not found.", "asset_id": str(uid)}

    images = AssetImage.objects.filter(asset_id=uid).order_by("-uploaded_at")
    return {
        "asset_id": str(uid),
        "count": images.count(),
        "results": [
            {
                "id": img.id,
                "image": img.image.name if getattr(img, "image", None) else None,
                "image_url": img.image.url if getattr(img, "image", None) and img.image.name else None,
                "uploaded_at": img.uploaded_at.isoformat() if img.uploaded_at else None,
            }
            for img in images
        ],
    }


def get_asset_assignments(*, asset_id: str, organization_id: Any) -> dict:
    """Get assignment history for an asset (most recent first)."""
    uid = _as_uuid(asset_id)
    if not uid:
        return {"error": "Invalid asset_id. Expected a UUID."}

    exists = Asset.undeleted_objects.filter(_org_filter(organization_id), id=uid).exists()
    if not exists:
        return {"error": "Asset not found.", "asset_id": str(uid)}

    assignments = (
        AssignAsset.objects.filter(asset_id=uid, asset___is_deleted=False)
        .select_related("user", "asset")
        .order_by("-assigned_date", "-issue_date")
    )
    # Fallback for non-standard manager naming; keep safe if relation filter differs.
    try:
        _ = list(assignments[:1])
    except Exception:
        assignments = (
            AssignAsset.objects.filter(asset_id=uid)
            .select_related("user", "asset")
            .order_by("-assigned_date", "-issue_date")
        )

    return {
        "asset_id": str(uid),
        "count": assignments.count(),
        "results": [_serialize_assignment(a) for a in assignments],
    }


def get_current_asset_assignment(*, asset_id: str, organization_id: Any) -> dict:
    """Get the most recent assignment record for an asset."""
    result = get_asset_assignments(asset_id=asset_id, organization_id=organization_id)
    if "error" in result:
        return result
    results = result.get("results", [])
    return {
        "asset_id": result["asset_id"],
        "assignment": results[0] if results else None,
        "message": None if results else "No assignment found for this asset.",
    }


def get_assets_assigned_to_user_history(*, user_id: str, organization_id: Any, limit: int = 100) -> dict:
    """Get assignment records for a user (includes historical assignment rows)."""
    uid = _as_uuid(user_id)
    if not uid:
        return {"error": "Invalid user_id. Expected a UUID."}

    qs = (
        AssignAsset.objects.filter(user_id=uid, asset__organization_id=organization_id)
        .select_related("asset", "user")
        .order_by("-assigned_date", "-issue_date")
    )
    limit = max(1, min(int(limit or 100), 500))
    rows = list(qs[:limit])
    return {
        "user_id": str(uid),
        "count": qs.count(),
        "limit": limit,
        "results": [_serialize_assignment(a) for a in rows],
    }


def get_asset_maintenance_records(*, asset_id: str, organization_id: Any, limit: int = 100) -> dict:
    """Get maintenance/service records for an asset."""
    uid = _as_uuid(asset_id)
    if not uid:
        return {"error": "Invalid asset_id. Expected a UUID."}

    exists = Asset.undeleted_objects.filter(_org_filter(organization_id), id=uid).exists()
    if not exists:
        return {"error": "Asset not found.", "asset_id": str(uid)}

    qs = MaintenanceRecord.objects.filter(asset_id=uid).order_by("-date", "-created_at")
    limit = max(1, min(int(limit or 100), 500))
    rows = list(qs[:limit])
    return {
        "asset_id": str(uid),
        "count": qs.count(),
        "limit": limit,
        "results": [_serialize_maintenance(r) for r in rows],
    }


def get_recent_assets(*, organization_id: Any, limit: int = 10) -> dict:
    """Get most recently created assets."""
    limit = max(1, min(int(limit or 10), 100))
    qs = _asset_queryset(organization_id)[:limit]
    return {
        "count": len(list(qs)),
        "results": [_serialize_asset(a) for a in _asset_queryset(organization_id)[:limit]],
    }


def get_deleted_assets(*, organization_id: Any, limit: int = 50, offset: int = 0) -> dict:
    """Get soft-deleted assets (trash) for an organization."""
    qs = (
        Asset.deleted_objects.filter(organization_id=organization_id)
        .select_related("product", "vendor", "location", "asset_status", "client")
        .order_by("-updated_at")
    )
    total = qs.count()
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    items = list(qs[offset : offset + limit])
    return {
        "count": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
        "results": [_serialize_asset(a) for a in items],
    }

# ---------------------------------------------------------------------------
# Tool registry (execution)
# ---------------------------------------------------------------------------
# LLM-facing schemas live in `chatbot.tools.defination`.

from chatbot.tools.definations.asset.read_definations import get_asset_tool_definitions  # noqa: E402


# Convenience map for registry-style wiring later.
ASSET_TOOL_FUNCTIONS = {
    "get_asset_by_id": get_asset_by_id,
    "get_asset_by_tag": get_asset_by_tag,
    "list_assets": list_assets,
    "search_assets": search_assets,
    "get_assets_by_status": get_assets_by_status,
    "get_assigned_assets": get_assigned_assets,
    "get_unassigned_assets": get_unassigned_assets,
    "get_assets_by_user": get_assets_by_user,
    "get_assets_by_department": get_assets_by_department,
    "get_assets_by_location": get_assets_by_location,
    "get_assets_by_vendor": get_assets_by_vendor,
    "get_assets_by_product": get_assets_by_product,
    "get_assets_by_product_type": get_assets_by_product_type,
    "get_assets_by_category": get_assets_by_category,
    "get_assets_by_client": get_assets_by_client,
    "get_assets_purchased_between": get_assets_purchased_between,
    "get_assets_with_warranty_expiring_between": get_assets_with_warranty_expiring_between,
    "get_expired_warranty_assets": get_expired_warranty_assets,
    "get_asset_summary": get_asset_summary,
    "get_asset_statuses": get_asset_statuses,
    "get_asset_specifications": get_asset_specifications,
    "get_asset_images": get_asset_images,
    "get_asset_assignments": get_asset_assignments,
    "get_current_asset_assignment": get_current_asset_assignment,
    "get_assets_assigned_to_user_history": get_assets_assigned_to_user_history,
    "get_asset_maintenance_records": get_asset_maintenance_records,
    "get_recent_assets": get_recent_assets,
    "get_deleted_assets": get_deleted_assets,
}


def get_asset_tool_functions() -> dict:
    """Return the asset tool name -> callable execution map."""
    return dict(ASSET_TOOL_FUNCTIONS)
