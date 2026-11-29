"""0004 approval execution tracking columns."""

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    from app.core.db import Base, engine
    from app.modules import approvals as ApSvc
    from app.modules import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    ApSvc.ensure_approval_execution_columns(engine)


def downgrade():
    pass  # Existing project migration policy is forward-only.
