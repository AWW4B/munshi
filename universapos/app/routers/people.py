"""People endpoints: customers and suppliers."""
from ..routers.coreutil import entity_router
from fastapi import APIRouter

router = APIRouter(tags=["people"])
customers_router = entity_router(
    "customers", "customers",
    search_cols=["name", "phone", "email", "tax_number"],
    writable_cols=["name", "phone", "email", "address", "tax_number",
                   "balance", "credit_limit", "discount_percent"])
suppliers_router = entity_router(
    "suppliers", "suppliers",
    search_cols=["name", "phone", "email"],
    writable_cols=["name", "phone", "email", "address", "balance"])
router.include_router(customers_router)
router.include_router(suppliers_router)
