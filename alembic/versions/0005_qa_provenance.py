"""0005 QA provenance columns (conversation links, evidence refs, review/finding statuses)."""

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    from app.core.db import Base, engine
    from app.modules import models  # noqa: F401
    from app.modules import qa_db as QaDb

    Base.metadata.create_all(bind=engine)
    QaDb.ensure_qa_provenance_columns(engine)


def downgrade():
    pass  # Existing project migration policy is forward-only.
