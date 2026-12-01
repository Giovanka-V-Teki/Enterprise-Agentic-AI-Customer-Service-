"""0006 durable worker/notification tables and widened sla_event.computed_from."""

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    from sqlalchemy import text
    from app.core.db import Base, engine
    from app.modules import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE sla_event ALTER COLUMN computed_from TYPE VARCHAR(64)"))


def downgrade():
    pass  # Existing project migration policy is forward-only.
