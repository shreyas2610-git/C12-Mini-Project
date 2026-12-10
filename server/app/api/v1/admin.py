from __future__ import annotations

"""GM Admin CRUD router (/admin/*). Exclusively accessible by GM role (others get 403)."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, status

from app.api.schemas.gm import (
    AdminAreaCreate,
    AdminAreaUpdate,
    AdminCategoryCreate,
    AdminCategoryUpdate,
    AdminFlatCreate,
    AdminFlatUpdate,
    AdminParameterUpdate,
    AdminTowerCreate,
    AdminTowerUpdate,
    AdminTradeCreate,
    AdminTradeUpdate,
    AdminUserCreate,
    AdminUserUpdate,
    AdminVendorCreate,
    AdminVendorUpdate,
    AdminZoneCreate,
    AdminZoneUpdate,
)
from app.auth.scopes import require_role
from app.core.exceptions import bad_request_exception
from app.data_access.gm import (
    admin_create_area,
    admin_create_category,
    admin_create_flat,
    admin_create_tower,
    admin_create_trade,
    admin_create_user,
    admin_create_vendor,
    admin_create_zone,
    admin_delete_parameter_override,
    admin_list_areas,
    admin_list_categories,
    admin_list_flats,
    admin_list_parameters,
    admin_list_towers,
    admin_list_trades,
    admin_list_users,
    admin_list_vendors,
    admin_list_zones,
    admin_update_area,
    admin_update_category,
    admin_update_flat,
    admin_update_parameter,
    admin_update_tower,
    admin_update_trade,
    admin_update_user,
    admin_update_vendor,
    admin_update_zone,
)
from app.data_access.session import get_conn

router = APIRouter(dependencies=[Depends(require_role("GM"))])


# ── Users ─────────────────────────────────────────────────────────────────────

@router.get("/users")
async def list_users(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_users(conn)


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(body: AdminUserCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_user(conn, body)


@router.patch("/users/{user_id}")
async def update_user(user_id: int, body: AdminUserUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_user(conn, user_id, body)


@router.delete("/users/{user_id}")
async def deactivate_user(user_id: int, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_user(conn, user_id, AdminUserUpdate(is_active=False))


# ── Zones ─────────────────────────────────────────────────────────────────────

@router.get("/zones")
async def list_zones(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_zones(conn)


@router.post("/zones", status_code=status.HTTP_201_CREATED)
async def create_zone(body: AdminZoneCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_zone(conn, body)


@router.patch("/zones/{zone_id}")
async def update_zone(zone_id: int, body: AdminZoneUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_zone(conn, zone_id, body)


# ── Towers ────────────────────────────────────────────────────────────────────

@router.get("/towers")
async def list_towers(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_towers(conn)


@router.post("/towers", status_code=status.HTTP_201_CREATED)
async def create_tower(body: AdminTowerCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_tower(conn, body)


@router.patch("/towers/{tower_id}")
async def update_tower(tower_id: int, body: AdminTowerUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_tower(conn, tower_id, body)


# ── Flats ─────────────────────────────────────────────────────────────────────

@router.get("/flats")
async def list_flats(
    tower_id: Optional[int] = Query(None),
    conn=Depends(get_conn),
) -> list[dict[str, Any]]:
    return await admin_list_flats(conn, tower_id=tower_id)


@router.post("/flats", status_code=status.HTTP_201_CREATED)
async def create_flat(body: AdminFlatCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_flat(conn, body)


@router.patch("/flats/{flat_id}")
async def update_flat(flat_id: int, body: AdminFlatUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_flat(conn, flat_id, body)


# ── Common Areas (/areas + alias /common-areas) ───────────────────────────────

@router.get("/areas")
@router.get("/common-areas")
async def list_areas(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_areas(conn)


@router.post("/areas", status_code=status.HTTP_201_CREATED)
@router.post("/common-areas", status_code=status.HTTP_201_CREATED)
async def create_area(body: AdminAreaCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_area(conn, body)


@router.patch("/areas/{area_id}")
@router.patch("/common-areas/{area_id}")
async def update_area(area_id: int, body: AdminAreaUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_area(conn, area_id, body)


# ── Categories ────────────────────────────────────────────────────────────────

@router.get("/categories")
async def list_categories(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_categories(conn)


@router.post("/categories", status_code=status.HTTP_201_CREATED)
async def create_category(body: AdminCategoryCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_category(conn, body)


@router.patch("/categories/{category_id}")
async def update_category(category_id: int, body: AdminCategoryUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_category(conn, category_id, body)


# ── Trades ────────────────────────────────────────────────────────────────────

@router.get("/trades")
async def list_trades(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_trades(conn)


@router.post("/trades", status_code=status.HTTP_201_CREATED)
async def create_trade(body: AdminTradeCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_trade(conn, body)


@router.patch("/trades/{trade_id}")
async def update_trade(trade_id: int, body: AdminTradeUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_trade(conn, trade_id, body)


# ── Vendors ───────────────────────────────────────────────────────────────────

@router.get("/vendors")
async def list_vendors(conn=Depends(get_conn)) -> list[dict[str, Any]]:
    return await admin_list_vendors(conn)


@router.post("/vendors", status_code=status.HTTP_201_CREATED)
async def create_vendor(body: AdminVendorCreate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_create_vendor(conn, body)


@router.patch("/vendors/{vendor_id}")
async def update_vendor(vendor_id: int, body: AdminVendorUpdate, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_vendor(conn, vendor_id, body)


@router.delete("/vendors/{vendor_id}")
async def deactivate_vendor(vendor_id: int, conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_update_vendor(conn, vendor_id, AdminVendorUpdate(is_active=False))


# ── Parameters ────────────────────────────────────────────────────────────────

@router.get("/parameters")
async def list_parameters(conn=Depends(get_conn)) -> dict[str, Any]:
    return await admin_list_parameters(conn)


@router.put("/parameters")
async def update_parameter_body(
    body: AdminParameterUpdate,
    current_user: dict[str, Any] = Depends(require_role("GM")),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    if not body.param_key or not body.param_key.strip():
        raise bad_request_exception("param_key is required.")
    return await admin_update_parameter(
        conn,
        body.param_key.strip(),
        body.param_value,
        current_user["user_id"],
        category_id=body.category_id,
    )


@router.put("/parameters/{param_key}")
async def update_parameter_by_key(
    param_key: str,
    body: AdminParameterUpdate,
    current_user: dict[str, Any] = Depends(require_role("GM")),
    conn=Depends(get_conn),
) -> dict[str, Any]:
    return await admin_update_parameter(
        conn,
        param_key,
        body.param_value,
        current_user["user_id"],
        category_id=body.category_id,
    )


@router.delete("/parameters/overrides/{override_id}")
async def delete_parameter_override(override_id: int, conn=Depends(get_conn)) -> dict[str, str]:
    return await admin_delete_parameter_override(conn, override_id)
