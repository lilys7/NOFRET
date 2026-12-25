"""sqlalchemy declarative base. product tables arrive in later phases."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
