"""
Base repository with ownership filtering.

All repositories inherit from this base class which provides:
- Automatic filtering by owner_id on all queries
- Standard CRUD operations
- 404-style "get or none" methods that respect ownership
"""

from typing import Generic, TypeVar, Optional, List, Type
from uuid import UUID

from sqlalchemy import select, delete, func
from sqlalchemy.orm import Session, DeclarativeBase

from app.models import Base

ModelType = TypeVar("ModelType", bound=Base)


class BaseRepository(Generic[ModelType]):
    """
    Base repository for a single model type.

    All queries automatically filter by owner_id to enforce access control.
    Returns None instead of raising when a record is not found or belongs to another user.
    """

    def __init__(self, db: Session, model: Type[ModelType], owner_id: str):
        self.db = db
        self.model = model
        self.owner_id = owner_id

    def _base_query(self):
        """Base query filtered by owner_id."""
        return select(self.model).where(self.model.owner_id == self.owner_id)

    def get(self, id: str) -> Optional[ModelType]:
        """Get a single record by ID, returns None if not found or not owned."""
        stmt = self._base_query().where(self.model.id == id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_id_unchecked(self, id: str) -> Optional[ModelType]:
        """Get by ID without ownership check (for internal use only)."""
        return self.db.get(self.model, id)

    def list(self, *, offset: int = 0, limit: int = 100, order_by: str = "created_at") -> List[ModelType]:
        """List records with pagination, ordered by created_at desc by default."""
        stmt = self._base_query()
        if hasattr(self.model, order_by):
            order_col = getattr(self.model, order_by)
            stmt = stmt.order_by(order_col.desc())
        stmt = stmt.offset(offset).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    def count(self) -> int:
        """Count total records owned by this user."""
        stmt = select(func.count()).select_from(self.model).where(self.model.owner_id == self.owner_id)
        return self.db.execute(stmt).scalar_one()

    def create(self, **kwargs) -> ModelType:
        """Create a new record with owner_id set."""
        obj = self.model(owner_id=self.owner_id, **kwargs)
        self.db.add(obj)
        self.db.flush()
        return obj

    def update(self, obj: ModelType, **kwargs) -> ModelType:
        """Update an owned record."""
        for key, value in kwargs.items():
            setattr(obj, key, value)
        self.db.flush()
        return obj

    def delete(self, obj: ModelType) -> None:
        """Delete an owned record."""
        self.db.delete(obj)
        self.db.flush()

    def exists(self, id: str) -> bool:
        """Check if a record exists and is owned by this user."""
        stmt = select(func.count()).select_from(self.model).where(
            self.model.id == id,
            self.model.owner_id == self.owner_id
        )
        return self.db.execute(stmt).scalar_one() > 0
