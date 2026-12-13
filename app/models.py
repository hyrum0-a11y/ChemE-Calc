"""Tables. Kept plain so the spreadsheet + Python API (roadmap step 4) can read them.

A saved calculation stores its inputs exactly as entered (value + unit per
variable) plus the result the engine produced, so it can be re-run, edited or
laid out as a table row later.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LoginSession(Base):
    __tablename__ = "sessions"

    # sha256 of the cookie token; the token itself is never stored
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Calculation(Base):
    __tablename__ = "calculations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str] = mapped_column(Text, default="")
    calculator: Mapped[str] = mapped_column(String(64))  # chemecalc registry id
    solve_for: Mapped[str] = mapped_column(String(64))
    inputs: Mapped[dict] = mapped_column(JSON)  # {key: {"value": float, "unit": str}}
    output_unit: Mapped[str] = mapped_column(String(64))
    result_value: Mapped[float] = mapped_column(Float)
    result_unit: Mapped[str] = mapped_column(String(64))
    result_extras: Mapped[dict] = mapped_column(JSON, default=dict)
    # Where loaded inputs came from, e.g. {"substance": "Water", "name": "Water / steam",
    # "phase": "liquid", "T": {...}, "P": {...}, "inputs": ["rho", "mu"]}. None if typed in.
    fluid: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
