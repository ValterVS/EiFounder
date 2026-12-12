"""Quarantine legacy research derived from a simulation."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "research_investigations",
        sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("""
        WITH RECURSIVE simulated(id) AS (
            SELECT i.id FROM research_investigations i WHERE i.mode = 'test'
                OR EXISTS (
                    SELECT 1 FROM founder_knowledge k WHERE k.id = i.knowledge_id AND k.simulated
                )
                OR EXISTS (
                    SELECT 1 FROM founder_generations g
                    WHERE g.mode = 'test' AND g.assistant_message_id = i.message_id
                )
            UNION
            SELECT i.id FROM research_investigations i JOIN simulated s ON i.previous_id = s.id
        )
        UPDATE research_investigations i SET simulated = true FROM simulated s WHERE i.id = s.id
    """)


def downgrade() -> None:
    op.drop_column("research_investigations", "simulated")
