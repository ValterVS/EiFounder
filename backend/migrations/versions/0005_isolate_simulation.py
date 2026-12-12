"""Identify simulated knowledge and isolated demo businesses."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "businesses",
        sa.Column("demo_only", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    for table in ("founder_knowledge", "founder_knowledge_versions"):
        op.add_column(
            table, sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    # Quarantine the entire lineage when a legacy revision derives from a test run.
    op.execute("""
        UPDATE founder_knowledge k SET simulated = true
        WHERE EXISTS (
            SELECT 1 FROM founder_knowledge_versions v
            JOIN founder_generations g ON g.mode = 'test'
            LEFT JOIN founder_proposals p ON p.id = v.proposal_id
            WHERE v.knowledge_id = k.id AND
                (p.generation_id = g.id OR v.source_message_id = g.user_message_id)
        )
    """)
    op.execute("""
        UPDATE founder_knowledge_versions v SET simulated = true
        FROM founder_knowledge k WHERE k.id = v.knowledge_id AND k.simulated
    """)


def downgrade() -> None:
    op.drop_column("founder_knowledge_versions", "simulated")
    op.drop_column("founder_knowledge", "simulated")
    op.drop_column("businesses", "demo_only")
