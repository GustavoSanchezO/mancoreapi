"""agregar estado activo y fecha actualizacion formatos montacargas

Revision ID: b7e2c4a910f1
Revises: a4d1e7f2b903
Create Date: 2026-12-17 18:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b7e2c4a910f1"
down_revision: Union[str, Sequence[str], None] = "a4d1e7f2b903"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "formatos_montacargas",
        sa.Column("estado", sa.String(length=20), nullable=False, server_default="FINALIZADO"),
    )
    op.add_column(
        "formatos_montacargas",
        sa.Column(
            "fecha_actualizacion",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.alter_column(
        "formatos_montacargas",
        "cliente_id",
        existing_type=sa.Integer(),
        nullable=True,
    )
    op.drop_constraint(
        "uq_formatos_montacargas_folio_test",
        "formatos_montacargas",
        type_="unique",
    )
    op.create_index(
        "uq_formatos_montacargas_folio_finalizado",
        "formatos_montacargas",
        ["folio", "es_test"],
        unique=True,
        postgresql_where=sa.text("estado = 'FINALIZADO'"),
        sqlite_where=sa.text("estado = 'FINALIZADO'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_formatos_montacargas_folio_finalizado",
        table_name="formatos_montacargas",
    )
    op.create_unique_constraint(
        "uq_formatos_montacargas_folio_test",
        "formatos_montacargas",
        ["folio", "es_test"],
    )
    op.alter_column(
        "formatos_montacargas",
        "cliente_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.drop_column("formatos_montacargas", "fecha_actualizacion")
    op.drop_column("formatos_montacargas", "estado")
