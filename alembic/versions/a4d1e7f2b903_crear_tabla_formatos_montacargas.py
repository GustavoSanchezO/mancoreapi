"""crear tabla formatos montacargas

Revision ID: a4d1e7f2b903
Revises: 8f3c9b2e1a40
Create Date: 2026-12-17 18:10:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a4d1e7f2b903"
down_revision: Union[str, Sequence[str], None] = "8f3c9b2e1a40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "formatos_montacargas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("folio", sa.String(length=100), nullable=False),
        sa.Column("nombre_documento", sa.String(length=255), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=False),
        sa.Column("tecnico_nombre", sa.String(length=255), nullable=False),
        sa.Column("recibio", sa.String(length=255), nullable=False),
        sa.Column("tipo_mantenimiento", sa.String(length=50), nullable=False),
        sa.Column("hora_inicio", sa.String(length=20), nullable=False),
        sa.Column("hora_fin", sa.String(length=20), nullable=False),
        sa.Column("unidad", sa.String(length=255), nullable=False),
        sa.Column("marca", sa.String(length=255), nullable=False),
        sa.Column("modelo", sa.String(length=255), nullable=False),
        sa.Column("circulos_montacargas", sa.JSON(), nullable=False),
        sa.Column("inspeccion_visual", sa.JSON(), nullable=False),
        sa.Column("llantas", sa.JSON(), nullable=False),
        sa.Column("revision_preventiva", sa.JSON(), nullable=False),
        sa.Column("revision_comentarios", sa.Text(), nullable=True),
        sa.Column("programacion", sa.JSON(), nullable=False),
        sa.Column("fluidos", sa.JSON(), nullable=False),
        sa.Column("fluidos_comentarios", sa.Text(), nullable=True),
        sa.Column("comentarios_generales", sa.Text(), nullable=True),
        sa.Column("anexos_fotograficos", sa.JSON(), nullable=False),
        sa.Column("fecha_creacion", sa.DateTime(), nullable=False),
        sa.Column("es_test", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["cliente_id"], ["clientes.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("folio", "es_test", name="uq_formatos_montacargas_folio_test"),
    )


def downgrade() -> None:
    op.drop_table("formatos_montacargas")
