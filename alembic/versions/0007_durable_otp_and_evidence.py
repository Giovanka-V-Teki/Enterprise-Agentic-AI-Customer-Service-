"""0007 durable OTP challenges and uploaded evidence files."""

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    from app.core.db import Base, engine
    from app.modules import models, models_a  # noqa: F401

    Base.metadata.create_all(bind=engine)


def downgrade():
    pass  # Existing project migration policy is forward-only.
