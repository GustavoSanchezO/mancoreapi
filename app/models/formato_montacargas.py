from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class FormatoMontacargas(Base):
    __tablename__ = "formatos_montacargas"
    __table_args__ = (
        Index(
            "uq_formatos_montacargas_folio_finalizado",
            "folio",
            "es_test",
            unique=True,
            postgresql_where=text("estado = 'FINALIZADO'"),
            sqlite_where=text("estado = 'FINALIZADO'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    estado: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="FINALIZADO",
    )

    folio: Mapped[str] = mapped_column(String(100), nullable=False, default="")

    nombre_documento: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        default="Formato Preventivo Montacargas",
    )

    fecha: Mapped[date] = mapped_column(Date, nullable=False)

    cliente_id: Mapped[int | None] = mapped_column(
        ForeignKey("clientes.id"),
        nullable=True,
    )

    usuario_id: Mapped[int] = mapped_column(
        ForeignKey("usuarios.id"),
        nullable=False,
    )

    tecnico_nombre: Mapped[str] = mapped_column(String(255), nullable=False)

    recibio: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    tipo_mantenimiento: Mapped[str] = mapped_column(String(50), nullable=False, default="")

    hora_inicio: Mapped[str] = mapped_column(String(20), nullable=False, default="")

    hora_fin: Mapped[str] = mapped_column(String(20), nullable=False, default="")

    unidad: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    marca: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    modelo: Mapped[str] = mapped_column(String(255), nullable=False, default="")

    # Solo guarda posiciones {x, y, r} en coordenadas del viewBox de montacargas.svg
    circulos_montacargas: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    inspeccion_visual: Mapped[list] = mapped_column(JSON, nullable=False)

    llantas: Mapped[dict] = mapped_column(JSON, nullable=False)

    revision_preventiva: Mapped[list] = mapped_column(JSON, nullable=False)

    revision_comentarios: Mapped[str | None] = mapped_column(Text, nullable=True)

    programacion: Mapped[dict] = mapped_column(JSON, nullable=False)

    fluidos: Mapped[list] = mapped_column(JSON, nullable=False)

    fluidos_comentarios: Mapped[str | None] = mapped_column(Text, nullable=True)

    comentarios_generales: Mapped[str | None] = mapped_column(Text, nullable=True)

    anexos_fotograficos: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    fecha_creacion: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )

    fecha_actualizacion: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
        onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )

    es_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    cliente = relationship("Cliente")
    usuario = relationship("Usuario")
