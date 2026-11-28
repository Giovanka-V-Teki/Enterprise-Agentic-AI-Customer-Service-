"""0003 canonical email envelopes, verified channel bindings, and email OTP state."""

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    from app.core.db import engine
    from app.modules.email_channel import models  # noqa: F401 — register email tables
    from app.core.db import Base
    Base.metadata.create_all(bind=engine)


def downgrade():
    pass  # Existing project migration policy is forward-only.
