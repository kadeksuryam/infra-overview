from __future__ import annotations

from fastapi import APIRouter

from app.admin.cost_overrides import router as cost_overrides_router
from app.admin.customers import router as customers_router
from app.admin.hosts import router as hosts_router
from app.admin.providers import router as providers_router
from app.admin.services import router as services_router

# Re-export helpers so that existing imports (e.g. tests, app/main.py)
# referencing ``from app.admin.routes import router`` continue to work.
from app.admin.helpers import require_admin_auth  # noqa: F401

router = APIRouter(prefix="/admin")
router.include_router(providers_router)
router.include_router(customers_router)
router.include_router(hosts_router)
router.include_router(services_router)
router.include_router(cost_overrides_router)
