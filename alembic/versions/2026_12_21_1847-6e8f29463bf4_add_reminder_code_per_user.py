"""add reminder code per user

Revision ID: 6e8f29463bf4
Revises: 1e99bed1358a
Create Date: 2026-12-21 18:47:05.055836
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "6e8f29463bf4"
down_revision: Union[str, Sequence[str], None] = "1e99bed1358a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1) agregar columna nullable para permitir backfill
    op.add_column("reminders", sa.Column("code", sa.Integer(), nullable=True))

    # 2) backfill: código secuencial por usuario (orden por fecha de creación)
    op.execute(
        """
        UPDATE reminders
        SET code = sub.rn
        FROM (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY created_by_user_id
                       ORDER BY created_at, id
                   ) AS rn
            FROM reminders
        ) AS sub
        WHERE reminders.id = sub.id
        """
    )

    # 3) hacerla obligatoria + unicidad por usuario
    op.alter_column("reminders", "code", nullable=False)
    op.create_unique_constraint(
        "uq_reminders_user_code", "reminders", ["created_by_user_id", "code"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_reminders_user_code", "reminders", type_="unique")
    op.drop_column("reminders", "code")
