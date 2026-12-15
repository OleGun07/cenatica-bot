"""Safe canonical keys for products explicitly selected from search results."""
import hashlib


def selected_product_key(provider: str, external_id: str) -> str:
    """Create a stable key for the same provider SKU, without cross-store guessing."""
    provider = provider.strip()
    external_id = external_id.strip()
    if not provider or not external_id:
        raise ValueError("provider and external_id must not be empty")
    digest = hashlib.sha256(
        f"{provider.casefold()}\\0{external_id}".encode("utf-8")
    ).hexdigest()
    return f"sku:{digest}"
