"""
LLM-facing tool definitions for Asseto chatbot tools.

This module contains provider-agnostic JSON-schema style tool specs that tell
the LLM which tools exist, what they do, and what arguments they accept.

Execution is handled separately (e.g. `chatbot.tools.asset_tools`).
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------

def _obj(properties: dict, required: list[str] | None = None) -> dict:
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


_PAGINATION = {
    "limit": {
        "type": "integer",
        "description": "Maximum number of results to return (default 50, max 200).",
        "minimum": 1,
        "maximum": 200,
    },
    "offset": {
        "type": "integer",
        "description": "Number of results to skip for pagination (default 0).",
        "minimum": 0,
    },
}


# ---------------------------------------------------------------------------
# Asset read/get tool definitions
# ---------------------------------------------------------------------------
# Notes for orchestrators:
# - These definitions describe what the LLM can ask for.
# - `organization_id` is intentionally omitted from LLM-visible parameters;
#   inject it at execution time from the authenticated user's organization.
# - All tools are read-only "get" queries.

ASSET_TOOL_DEFINITIONS = [
    {
        "name": "get_asset_by_id",
        "description": "Get full details for a single asset by its asset UUID.",
        "parameters": _obj(
            {
                "asset_id": {
                    "type": "string",
                    "description": "The asset UUID.",
                }
            },
            required=["asset_id"],
        ),
    },
    {
        "name": "get_asset_by_tag",
        "description": "Get full details for a single asset by its exact asset tag (case-insensitive).",
        "parameters": _obj(
            {
                "tag": {
                    "type": "string",
                    "description": "The exact asset tag (e.g. AST-0001).",
                }
            },
            required=["tag"],
        ),
    },
    {
        "name": "list_assets",
        "description": (
            "List assets with optional filters. Use this for general asset lookups when the user "
            "specifies criteria like status, location, vendor, product, assignee, department, client, "
            "category/product type, purchase type, or date ranges. Returns paginated results."
        ),
        "parameters": _obj(
            {
                "search": {
                    "type": "string",
                    "description": "Free-text search across tag, name, serial no, description, product, vendor, location, client, and status.",
                },
                "status": {
                    "type": "string",
                    "description": "Asset status name or asset-status UUID (e.g. 'Available', 'Assigned').",
                },
                "asset_status_id": {
                    "type": "string",
                    "description": "Asset status UUID filter.",
                },
                "is_assigned": {
                    "type": "boolean",
                    "description": "Filter by assignment state. true=assigned, false=unassigned.",
                },
                "product_id": {"type": "string", "description": "Product UUID filter."},
                "product_type_id": {"type": "string", "description": "Product type UUID filter."},
                "category_id": {"type": "string", "description": "Product category (product_sub_category) UUID filter."},
                "vendor_id": {"type": "string", "description": "Vendor UUID filter."},
                "location_id": {"type": "string", "description": "Location UUID filter."},
                "client_id": {"type": "string", "description": "Client UUID filter."},
                "user_id": {"type": "string", "description": "Assigned user UUID filter."},
                "department_id": {"type": "string", "description": "Department UUID filter (assets assigned to users in this department)."},
                "purchase_type": {"type": "string", "description": "Purchase type filter (exact match, case-insensitive)."},
                "purchase_date_from": {"type": "string", "description": "Purchase date lower bound (YYYY-MM-DD)."},
                "purchase_date_to": {"type": "string", "description": "Purchase date upper bound (YYYY-MM-DD)."},
                "warranty_expiry_from": {"type": "string", "description": "Warranty expiry lower bound (YYYY-MM-DD)."},
                "warranty_expiry_to": {"type": "string", "description": "Warranty expiry upper bound (YYYY-MM-DD)."},
                **_PAGINATION,
            }
        ),
    },
    {
        "name": "search_assets",
        "description": "Search assets by free text (tag, name, serial no, description, product, vendor, location, client, status).",
        "parameters": _obj(
            {
                "query": {"type": "string", "description": "Search text."},
                **_PAGINATION,
            },
            required=["query"],
        ),
    },
    {
        "name": "get_assets_by_status",
        "description": "Get assets filtered by asset status name or asset-status UUID.",
        "parameters": _obj(
            {
                "status": {"type": "string", "description": "Asset status name or UUID."},
                **_PAGINATION,
            },
            required=["status"],
        ),
    },
    {
        "name": "get_assigned_assets",
        "description": "Get assets that are currently assigned to users.",
        "parameters": _obj({**_PAGINATION}),
    },
    {
        "name": "get_unassigned_assets",
        "description": "Get assets that are currently not assigned (available/unallocated).",
        "parameters": _obj({**_PAGINATION}),
    },
    {
        "name": "get_assets_by_user",
        "description": "Get assets currently assigned to a specific user.",
        "parameters": _obj(
            {"user_id": {"type": "string", "description": "User UUID."}, **_PAGINATION},
            required=["user_id"],
        ),
    },
    {
        "name": "get_assets_by_department",
        "description": "Get assets assigned to users belonging to a specific department.",
        "parameters": _obj(
            {"department_id": {"type": "string", "description": "Department UUID."}, **_PAGINATION},
            required=["department_id"],
        ),
    },
    {
        "name": "get_assets_by_location",
        "description": "Get assets located at a specific location/office.",
        "parameters": _obj(
            {"location_id": {"type": "string", "description": "Location UUID."}, **_PAGINATION},
            required=["location_id"],
        ),
    },
    {
        "name": "get_assets_by_vendor",
        "description": "Get assets supplied by a specific vendor.",
        "parameters": _obj(
            {"vendor_id": {"type": "string", "description": "Vendor UUID."}, **_PAGINATION},
            required=["vendor_id"],
        ),
    },
    {
        "name": "get_assets_by_product",
        "description": "Get assets for a specific product.",
        "parameters": _obj(
            {"product_id": {"type": "string", "description": "Product UUID."}, **_PAGINATION},
            required=["product_id"],
        ),
    },
    {
        "name": "get_assets_by_product_type",
        "description": "Get assets belonging to a specific product type.",
        "parameters": _obj(
            {"product_type_id": {"type": "string", "description": "Product type UUID."}, **_PAGINATION},
            required=["product_type_id"],
        ),
    },
    {
        "name": "get_assets_by_category",
        "description": "Get assets belonging to a specific product category (product sub-category).",
        "parameters": _obj(
            {"category_id": {"type": "string", "description": "Product category UUID."}, **_PAGINATION},
            required=["category_id"],
        ),
    },
    {
        "name": "get_assets_by_client",
        "description": "Get assets associated with a specific client.",
        "parameters": _obj(
            {"client_id": {"type": "string", "description": "Client UUID."}, **_PAGINATION},
            required=["client_id"],
        ),
    },
    {
        "name": "get_assets_purchased_between",
        "description": "Get assets purchased within an inclusive date range.",
        "parameters": _obj(
            {
                "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)."},
                "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)."},
                **_PAGINATION,
            },
            required=["start_date", "end_date"],
        ),
    },
    {
        "name": "get_assets_with_warranty_expiring_between",
        "description": "Get assets whose warranty expires within an inclusive date range.",
        "parameters": _obj(
            {
                "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)."},
                "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)."},
                **_PAGINATION,
            },
            required=["start_date", "end_date"],
        ),
    },
    {
        "name": "get_expired_warranty_assets",
        "description": "Get assets whose warranty has already expired (before the given date; defaults to today when omitted).",
        "parameters": _obj(
            {
                "as_of": {"type": "string", "description": "Optional cutoff date (YYYY-MM-DD). Defaults to today."},
                **_PAGINATION,
            }
        ),
    },
    {
        "name": "get_asset_summary",
        "description": "Get aggregate asset counts and total value for the current organization, including counts by status.",
        "parameters": _obj({}),
    },
    {
        "name": "get_asset_statuses",
        "description": "List available asset status options (including global statuses). Useful for mapping a user's status wording to a status name/UUID.",
        "parameters": _obj({}),
    },
    {
        "name": "get_asset_specifications",
        "description": "Get specification key/value fields for a specific asset.",
        "parameters": _obj(
            {"asset_id": {"type": "string", "description": "Asset UUID."}},
            required=["asset_id"],
        ),
    },
    {
        "name": "get_asset_images",
        "description": "Get image metadata/URLs for a specific asset.",
        "parameters": _obj(
            {"asset_id": {"type": "string", "description": "Asset UUID."}},
            required=["asset_id"],
        ),
    },
    {
        "name": "get_asset_assignments",
        "description": "Get assignment history for a specific asset (most recent first).",
        "parameters": _obj(
            {"asset_id": {"type": "string", "description": "Asset UUID."}},
            required=["asset_id"],
        ),
    },
    {
        "name": "get_current_asset_assignment",
        "description": "Get the current/latest assignment record for a specific asset.",
        "parameters": _obj(
            {"asset_id": {"type": "string", "description": "Asset UUID."}},
            required=["asset_id"],
        ),
    },
    {
        "name": "get_assets_assigned_to_user_history",
        "description": "Get assignment history records for a user (historical assignment rows, not only current assets).",
        "parameters": _obj(
            {
                "user_id": {"type": "string", "description": "User UUID."},
                "limit": {"type": "integer", "description": "Maximum records to return (default 100, max 500).", "minimum": 1, "maximum": 500},
            },
            required=["user_id"],
        ),
    },
    {
        "name": "get_asset_maintenance_records",
        "description": "Get maintenance/service records for a specific asset.",
        "parameters": _obj(
            {
                "asset_id": {"type": "string", "description": "Asset UUID."},
                "limit": {"type": "integer", "description": "Maximum records to return (default 100, max 500).", "minimum": 1, "maximum": 500},
            },
            required=["asset_id"],
        ),
    },
    {
        "name": "get_recent_assets",
        "description": "Get the most recently created assets.",
        "parameters": _obj(
            {
                "limit": {"type": "integer", "description": "Maximum number of assets to return (default 10, max 100).", "minimum": 1, "maximum": 100},
            }
        ),
    },
    {
        "name": "get_deleted_assets",
        "description": "Get soft-deleted (trash) assets for the current organization.",
        "parameters": _obj({**_PAGINATION}),
    },
]


def get_asset_tool_definitions() -> list[dict]:
    """Return LLM-facing tool definitions for asset read/get queries."""
    return list(ASSET_TOOL_DEFINITIONS)
