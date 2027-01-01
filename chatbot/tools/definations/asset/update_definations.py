"""
LLM-facing tool definitions for asset update operations.
"""

from __future__ import annotations


def _obj(properties: dict, required: list[str] | None = None) -> dict:
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    return schema


ASSET_UPDATE_TOOL_DEFINITIONS = [
    {
        "name": "update_asset",
        "description": (
            "Update an existing asset's fields. Use this when the user asks to change/edit/update "
            "an asset's name, tag, serial number, price, purchase details, warranty, description, "
            "product, vendor, location, client, or status. Identify the asset by asset_id or tag. "
            "Only provided fields are changed. This performs a real database update."
        ),
        "parameters": _obj(
            {
                "asset_id": {
                    "type": "string",
                    "description": "Asset UUID to update. Provide this or tag.",
                },
                "tag": {
                    "type": "string",
                    "description": "Exact asset tag to identify the asset when asset_id is not known.",
                },
                "new_tag": {"type": "string", "description": "New asset tag."},
                "name": {"type": "string", "description": "New asset name."},
                "serial_no": {"type": "string", "description": "New serial number."},
                "price": {"type": "number", "description": "New asset price."},
                "purchase_type": {"type": "string", "description": "Purchase type (e.g. Owned, Rented)."},
                "purchase_date": {"type": "string", "description": "Purchase date (YYYY-MM-DD)."},
                "warranty_expiry_date": {"type": "string", "description": "Warranty expiry date (YYYY-MM-DD)."},
                "description": {"type": "string", "description": "Asset description/notes."},
                "product_id": {"type": "string", "description": "Product UUID to associate with the asset."},
                "product_name": {"type": "string", "description": "Product name if product_id is not known (must exist)."},
                "vendor_id": {"type": "string", "description": "Vendor UUID to associate with the asset."},
                "vendor_name": {"type": "string", "description": "Vendor name if vendor_id is not known (must exist)."},
                "location_id": {"type": "string", "description": "Location UUID to associate with the asset."},
                "location_name": {"type": "string", "description": "Location office name if location_id is not known (must exist)."},
                "client_id": {"type": "string", "description": "Client UUID to associate with the asset."},
                "client_name": {"type": "string", "description": "Client name if client_id is not known (must exist)."},
                "status": {
                    "type": "string",
                    "description": "Asset status name or status UUID (e.g. Available, Assigned, Repair Required).",
                },
            }
        ),
    },
    {
        "name": "update_asset_status",
        "description": (
            "Change only an asset's status. Use when the user specifically asks to mark an asset as "
            "Available/Assigned/Repair Required/Lost/Stolen/Broken/Ready To Deploy/Out for Repair etc. "
            "Identify asset by asset_id or tag. This performs a real database update."
        ),
        "parameters": _obj(
            {
                "asset_id": {"type": "string", "description": "Asset UUID to update. Provide this or tag."},
                "tag": {"type": "string", "description": "Exact asset tag when asset_id is not known."},
                "status": {"type": "string", "description": "New status name or asset-status UUID."},
            },
            required=["status"],
        ),
    },
]


def get_asset_update_tool_definitions() -> list[dict]:
    """Return LLM-facing tool definitions for asset update operations."""
    return list(ASSET_UPDATE_TOOL_DEFINITIONS)
