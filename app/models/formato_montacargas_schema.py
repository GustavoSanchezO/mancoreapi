from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


CODIGOS_VISUALES_FALLA = {"01", "02", "03", "04", "05", "06", "07"}

ITEMS_INSPECCION_VISUAL = [
    "Cabina",
    "Asiento",
    "Contrapeso",
    "Cinturón de Seg.",
    "Eje de dirección",
    "Eje de tracción",
    "Horquillas",
    "Carro de horquillas",
    "Apoyo de carga",
    "Volante de dirección",
    "Mástil",
]

ITEMS_REVISION_PREVENTIVA_IZQ = [
    "Cadena",
    "Claxon",
    "Rótulas",
    "Carbones",
    "Luces",
    "Conector pila",
    "Terminales batería",
    "Tornillos / Perno de contrapeso",
    "Balero de contrapeso",
    "Extintor",
    "Soporte de Motor",
    "Palanca de dirección",
    "Contactor",
]

ITEMS_REVISION_PREVENTIVA_DER = [
    "Retrovisores",
    "Respirador tanque",
    "Lineas hidráulicas",
    "Filtros",
    "Luces de seguridad",
    "Cilindros",
]

ITEMS_FLUIDOS = [
    "Aceite de motor",
    "Aceite de transmisión",
    "Aceite hidráulico",
    "Liquido de frenos",
    "Anticongelante",
    "Batería",
]


class CirculoMontacargas(BaseModel):
    x: float = Field(..., ge=0, le=533)
    y: float = Field(..., ge=0, le=469)
    r: float = Field(..., gt=0, le=200)

    @model_validator(mode="after")
    def ajustar_dentro_del_dibujo(self):
        max_w = 532.16816
        max_h = 468.20477
        borde = 4.0
        r_lim = min(self.r, (max_w - 2 * borde) / 2, (max_h - 2 * borde) / 2)
        self.r = round(r_lim, 2)
        margen = self.r + borde
        self.x = round(max(margen, min(max_w - margen, self.x)), 2)
        self.y = round(max(margen, min(max_h - margen, self.y)), 2)
        return self


class InspeccionVisualItem(BaseModel):
    item: str = Field(..., min_length=1)
    codigo: Literal["OK", "01", "02", "03", "04", "05", "06", "07", "N/A", ""] = ""
    observaciones: str | None = None


class LlantasInspeccion(BaseModel):
    delantera_izq: Literal["OK", "AJU", "REP", "N/A", ""] = ""
    delantera_der: Literal["OK", "AJU", "REP", "N/A", ""] = ""
    trasera_izq: Literal["OK", "AJU", "REP", "N/A", ""] = ""
    trasera_der: Literal["OK", "AJU", "REP", "N/A", ""] = ""


class RevisionPreventivaItem(BaseModel):
    item: str = Field(..., min_length=1)
    estado: Literal["OK", "AJU", "REP", "N/A", ""] = ""


class ProgramacionInspeccion(BaseModel):
    revision: str | None = None
    lubricacion: Literal["OK", "NO", "N/A", ""] = ""
    limpieza: Literal["OK", "NO", "N/A", ""] = ""


class FluidoItem(BaseModel):
    item: str = Field(..., min_length=1)
    nivel: Literal["OK", "BAJO", "RELLENADO", "N/A", ""] = ""
    estado: Literal["OK", "CAMBIO", "CONTAMINADO", "N/A", ""] | None = None


class FormatoMontacargasBase(BaseModel):
    estado: Literal["ACTIVO", "FINALIZADO"] = "FINALIZADO"
    folio: str = Field(default="", max_length=100)
    nombre_documento: str | None = Field(
        default="Formato Preventivo Montacargas",
        max_length=255,
    )
    cliente_id: int | None = Field(default=None)
    recibio: str = Field(default="", max_length=255)
    tipo_mantenimiento: Literal["250 HRS.", "1000 HRS", ""] = ""
    hora_inicio: str = Field(default="", max_length=20)
    hora_fin: str = Field(default="", max_length=20)
    unidad: str = Field(default="", max_length=255)
    marca: str = Field(default="", max_length=255)
    modelo: str = Field(default="", max_length=255)
    circulos_montacargas: list[CirculoMontacargas] = Field(default_factory=list)
    inspeccion_visual: list[InspeccionVisualItem] = Field(default_factory=list)
    llantas: LlantasInspeccion = Field(default_factory=LlantasInspeccion)
    revision_preventiva: list[RevisionPreventivaItem] = Field(default_factory=list)
    revision_comentarios: str | None = None
    programacion: ProgramacionInspeccion = Field(default_factory=ProgramacionInspeccion)
    fluidos: list[FluidoItem] = Field(default_factory=list)
    fluidos_comentarios: str | None = None
    comentarios_generales: str | None = None
    anexos_fotograficos: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validar_segun_estado(self):
        if self.cliente_id is not None and self.cliente_id <= 0:
            raise ValueError("El cliente seleccionado no es válido.")

        if self.estado != "FINALIZADO":
            return self

        if not self.folio.strip():
            raise ValueError("El folio es obligatorio.")
        if self.cliente_id is None or self.cliente_id <= 0:
            raise ValueError("Debes seleccionar un cliente para finalizar.")
        if not self.recibio.strip():
            raise ValueError("El campo 'Recibió' es obligatorio.")
        if self.tipo_mantenimiento not in {"250 HRS.", "1000 HRS"}:
            raise ValueError("Selecciona el tipo de mantenimiento (250 HRS. o 1000 HRS).")
        if not self.hora_inicio.strip() or not self.hora_fin.strip():
            raise ValueError("Debes capturar la hora de inicio y fin de servicio.")
        if not self.unidad.strip() or not self.marca.strip() or not self.modelo.strip():
            raise ValueError("Debes completar Unidad, Marca y Modelo.")

        visual_map = {i.item: i for i in self.inspeccion_visual}
        faltantes_visual = [
            req
            for req in ITEMS_INSPECCION_VISUAL
            if req not in visual_map or not visual_map[req].codigo
        ]
        if faltantes_visual:
            raise ValueError(
                f"Faltan puntos de inspección visual: {', '.join(faltantes_visual)}"
            )

        for v in self.inspeccion_visual:
            if v.codigo in CODIGOS_VISUALES_FALLA and (
                not v.observaciones or not v.observaciones.strip()
            ):
                raise ValueError(
                    f"Debes capturar observaciones para '{v.item}' al usar el código '{v.codigo}'."
                )

        if (
            not self.llantas.delantera_izq
            or not self.llantas.delantera_der
            or not self.llantas.trasera_izq
            or not self.llantas.trasera_der
        ):
            raise ValueError("Debes evaluar las 4 llantas antes de finalizar.")

        rev_requeridos = ITEMS_REVISION_PREVENTIVA_IZQ + ITEMS_REVISION_PREVENTIVA_DER
        rev_map = {r.item: r for r in self.revision_preventiva}
        faltantes_rev = [
            req
            for req in rev_requeridos
            if req not in rev_map or not rev_map[req].estado
        ]
        if faltantes_rev:
            raise ValueError(
                f"Faltan puntos de revisión preventiva: {', '.join(faltantes_rev)}"
            )

        requiere_comentario_rev = any(
            r.estado in {"AJU", "REP"} for r in self.revision_preventiva
        )
        if requiere_comentario_rev and (
            not self.revision_comentarios or not self.revision_comentarios.strip()
        ):
            raise ValueError(
                "Debes capturar comentarios en Revisión Preventiva cuando hay ítems en AJU o REP."
            )

        if not self.programacion.lubricacion or not self.programacion.limpieza:
            raise ValueError("Debes completar Lubricación y Limpieza en Programación.")

        fluidos_map = {f.item: f for f in self.fluidos}
        faltantes_fluidos = [
            req
            for req in ITEMS_FLUIDOS
            if req not in fluidos_map
            or not fluidos_map[req].nivel
            or (req != "Batería" and not fluidos_map[req].estado)
        ]
        if faltantes_fluidos:
            raise ValueError(
                f"Faltan puntos de fluidos: {', '.join(faltantes_fluidos)}"
            )

        return self


class FormatoMontacargasCrear(FormatoMontacargasBase):
    pass


class FormatoMontacargasActualizar(FormatoMontacargasBase):
    pass


class FormatoMontacargasListaRespuesta(BaseModel):
    id: int
    estado: Literal["ACTIVO", "FINALIZADO"]
    folio: str
    nombre_documento: str
    titulo_documento: str
    fecha: date
    cliente_id: int | None
    cliente_nombre: str
    usuario_id: int
    tecnico_nombre: str
    recibio: str
    tipo_mantenimiento: str
    hora_inicio: str
    hora_fin: str
    unidad: str
    marca: str
    modelo: str
    total_circulos: int
    pasos_completados: int
    total_pasos: int
    fecha_creacion: datetime
    fecha_actualizacion: datetime


class FormatoMontacargasDetalleRespuesta(BaseModel):
    id: int
    estado: Literal["ACTIVO", "FINALIZADO"]
    folio: str
    nombre_documento: str
    titulo_documento: str
    fecha: date
    cliente_id: int | None
    cliente_nombre: str
    cliente_direccion: str
    usuario_id: int
    tecnico_nombre: str
    recibio: str
    tipo_mantenimiento: str
    hora_inicio: str
    hora_fin: str
    unidad: str
    marca: str
    modelo: str
    circulos_montacargas: list[CirculoMontacargas]
    inspeccion_visual: list[InspeccionVisualItem]
    llantas: LlantasInspeccion
    revision_preventiva: list[RevisionPreventivaItem]
    revision_comentarios: str | None = None
    programacion: ProgramacionInspeccion
    fluidos: list[FluidoItem]
    fluidos_comentarios: str | None = None
    comentarios_generales: str | None = None
    anexos_fotograficos: list[str] = Field(default_factory=list)
    pasos_completados: int
    total_pasos: int
    fecha_creacion: datetime
    fecha_actualizacion: datetime

    model_config = ConfigDict(from_attributes=True)
