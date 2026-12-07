"""Alembic runtime configuration for the EAICS SQLAlchemy metadata."""
from __future__ import annotations

from alembic import context

from app.core.db import Base, engine
from app.modules import models as _models  # noqa: F401
from app.modules import models_a as _models_a  # noqa: F401
from app.modules.email_channel import models as _email_models  # noqa: F401

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=engine.url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
