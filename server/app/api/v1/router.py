from fastapi import APIRouter

from .auth import router as auth_router
from .towers import router as towers_router
from .trades import router as trades_router
from .lookups import router as lookups_router
from .complaints import router as complaints_router
from .vendor import router as vendor_router
from .gm import router as gm_router
from .admin import router as admin_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router, prefix="/auth", tags=["auth"])
router.include_router(towers_router, prefix="/towers", tags=["towers"])
router.include_router(trades_router, prefix="/trades", tags=["trades"])
router.include_router(lookups_router, prefix="", tags=["lookups"])
router.include_router(complaints_router, prefix="/complaints", tags=["complaints"])
router.include_router(vendor_router, prefix="/vendor", tags=["vendor"])
router.include_router(gm_router, prefix="/gm", tags=["gm"])
router.include_router(admin_router, prefix="/admin", tags=["admin"])
