"""
LLM-facing tool definitions for asset create operations.
"""

from __future__ import annotations


def _obj(properties: dict, required: list[str] | None = None) -> dict:
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


ASSET_CREATE_TOOL_DEFINITIONS = [
    {
        "name": "create_asset",
        "description": (
            "Create a new asset in the current organization. Use this when the user asks to add/create "
            "a new asset. Required: name and product_id. If tag is not provided, the system will auto-generate one. "
            "This performs a real database create."
        ),
        "parameters": _obj(
            {
                "name": {"type": "string", "description": "Asset name."},
                "product_id": {"type": "string", "description": "Product UUID for the asset (preferred)."},
                "product_name": {"type": "string", "description": "Product name if product_id is not known (must exist)."},
                "tag": {"type": "string", "description": "Optional asset tag. If omitted, auto-generates using org tag config."},
                "serial_no": {"type": "string", "description": "Serial number."},
                "price": {"type": "number", "description": "Asset price."},
                "purchase_type": {"type": "string", "description": "Purchase type (e.g. Owned, Rented)."},
                "purchase_date": {"type": "string", "description": "Purchase date (YYYY-MM-DD)."},
                "warranty_expiry_date": {"type": "string", "description": "Warranty expiry date (YYYY-MM-DD)."},
                "description": {"type": "string", "description": "Asset description/notes."},
                "vendor_id": {"type": "string", "description": "Vendor UUID."},
                "vendor_name": {"type": "string", "description": "Vendor name if vendor_id is not known (must exist)."},
                "location_id": {"type": "string", "description": "Location UUID."},
                "location_name": {"type": "string", "description": "Location office name if location_id is not known (must exist)."},
                "client_id": {"type": "string", "description": "Client UUID."},
                "client_name": {"type": "string", "description": "Client name if client_id is not known (must exist)."},
                "status": {"type": "string", "description": "Initial asset status name or UUID (defaults to Available)."},
            },
            required=["name"],
        ),
    }
]


def get_asset_create_tool_definitions() -> list[dict]:
    """Return LLM-facing tool definitions for asset create operations."""
    return list(ASSET_CREATE_TOOL_DEFINITIONS)
