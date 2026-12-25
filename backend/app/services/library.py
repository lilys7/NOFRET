"""library items scoped to the signed-in owner."""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LibraryItem, User
from app.schemas.library import LibraryItemCreate, LibraryItemResponse


def item_response(item: LibraryItem) -> LibraryItemResponse:
    return LibraryItemResponse(
        id=item.id,
        title=item.title,
        notes=item.notes,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def list_items(db: AsyncSession, owner: User) -> list[LibraryItem]:
    result = await db.execute(
        select(LibraryItem)
        .where(LibraryItem.owner_id == owner.id)
        .order_by(LibraryItem.created_at.desc())
    )
    return list(result.scalars())


async def create_item(db: AsyncSession, owner: User, payload: LibraryItemCreate) -> LibraryItem:
    item = LibraryItem(owner_id=owner.id, title=payload.title.strip(), notes=payload.notes)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


async def delete_item(db: AsyncSession, owner: User, item_id: UUID) -> None:
    item = await db.get(LibraryItem, item_id)
    if item is None or item.owner_id != owner.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="library item not found")
    await db.delete(item)
    await db.commit()
