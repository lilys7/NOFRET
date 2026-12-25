"""private library endpoints for the signed-in user."""

from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, DbSession, require_csrf
from app.schemas.library import LibraryItemCreate, LibraryItemResponse, LibraryListResponse
from app.services import library as library_service

router = APIRouter(prefix="/users/me/library", tags=["library"])


@router.get("", response_model=LibraryListResponse)
async def list_library(db: DbSession, user: CurrentUser) -> LibraryListResponse:
    items = await library_service.list_items(db, user)
    return LibraryListResponse(items=[library_service.item_response(item) for item in items])


@router.post("", response_model=LibraryItemResponse, dependencies=[Depends(require_csrf)])
async def add_library_item(
    payload: LibraryItemCreate, db: DbSession, user: CurrentUser
) -> LibraryItemResponse:
    item = await library_service.create_item(db, user, payload)
    return library_service.item_response(item)


@router.delete("/{item_id}", dependencies=[Depends(require_csrf)])
async def delete_library_item(item_id: UUID, db: DbSession, user: CurrentUser) -> dict[str, str]:
    await library_service.delete_item(db, user, item_id)
    return {"status": "ok"}
