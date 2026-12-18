import re
import unicodedata
from datetime import date, datetime, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.models.formato_montacargas import FormatoMontacargas
from app.models.formato_montacargas_schema import (
    CODIGOS_VISUALES_FALLA,
    FormatoMontacargasActualizar,
    FormatoMontacargasCrear,
    ITEMS_FLUIDOS,
    ITEMS_INSPECCION_VISUAL,
    ITEMS_REVISION_PREVENTIVA_DER,
    ITEMS_REVISION_PREVENTIVA_IZQ,
)
from app.models.usuario import Usuario
from app.services.reporte_mantenimiento import (
    _incrementar_folio,
    _limpiar_archivos_huerfanos,
    _validar_cliente_activo,
    fecha_actual_mexico,
)
from app.services.seguridad_db import aplicar_filtro_test
from app.services.usuario import registrar_cambio_test


NOMBRE_DOCUMENTO_DEFAULT = "Formato Preventivo Montacargas"

MESES_CORTOS = [
    "ENE",
    "FEB",
    "MAR",
    "ABR",
    "MAY",
    "JUN",
    "JUL",
    "AGO",
    "SEP",
    "OCT",
    "NOV",
    "DIC",
]


def fecha_corta_montacargas(fecha: date) -> str:
    return f"{fecha.day:02d}/{MESES_CORTOS[fecha.month - 1]}/{str(fecha.year)[-2:]}"


def normalizar_nombre_documento(nombre_documento: str | None) -> str:
    limpio = (nombre_documento or NOMBRE_DOCUMENTO_DEFAULT).strip()
    return limpio or NOMBRE_DOCUMENTO_DEFAULT


def construir_titulo_documento(nombre_documento: str | None, folio: str) -> str:
    base = normalizar_nombre_documento(nombre_documento)
    folio_limpio = str(folio or "").strip()
    if not folio_limpio:
        return base
    if base.lower().endswith(folio_limpio.lower()):
        return base
    return f"{base} {folio_limpio}"


def construir_nombre_archivo_pdf(formato: FormatoMontacargas) -> str:
    titulo = construir_titulo_documento(formato.nombre_documento, formato.folio)
    if titulo.lower().endswith(".pdf"):
        titulo = titulo[:-4]

    nombre_ascii = unicodedata.normalize("NFKD", titulo)
    nombre_ascii = nombre_ascii.encode("ascii", "ignore").decode("ascii")
    nombre_ascii = re.sub(r"[^A-Za-z0-9\s-]+", " ", nombre_ascii)
    nombre_ascii = re.sub(r"\s+", " ", nombre_ascii).strip().strip(".")

    if not nombre_ascii:
        nombre_ascii = f"Formato Preventivo Montacargas {formato.folio}".strip()

    return f"{nombre_ascii}.pdf"


def _es_admin(usuario: Usuario) -> bool:
    return (usuario.rol or "").upper() == "ADMIN"


def _calcular_pasos_completados(formato: FormatoMontacargas) -> tuple[int, int]:
    if formato.estado == "FINALIZADO":
        return 5, 5

    paso1_ok = all(
        [
            bool(formato.cliente_id),
            bool((formato.folio or "").strip()),
            bool((formato.nombre_documento or "").strip()),
            formato.tipo_mantenimiento in {"250 HRS.", "1000 HRS"},
            bool((formato.hora_inicio or "").strip()),
            bool((formato.hora_fin or "").strip()),
            bool((formato.unidad or "").strip()),
            bool((formato.marca or "").strip()),
            bool((formato.modelo or "").strip()),
            bool((formato.recibio or "").strip()),
        ]
    )

    visual_map = {
        v.get("item"): v for v in (formato.inspeccion_visual or []) if isinstance(v, dict)
    }
    llantas = formato.llantas or {}
    paso2_ok = (
        all(
            bool(visual_map.get(req, {}).get("codigo"))
            and (
                visual_map.get(req, {}).get("codigo") not in CODIGOS_VISUALES_FALLA
                or bool((visual_map.get(req, {}).get("observaciones") or "").strip())
            )
            for req in ITEMS_INSPECCION_VISUAL
        )
        and all(
            bool(llantas.get(k))
            for k in ("delantera_izq", "delantera_der", "trasera_izq", "trasera_der")
        )
    )

    rev_req = ITEMS_REVISION_PREVENTIVA_IZQ + ITEMS_REVISION_PREVENTIVA_DER
    rev_map = {
        r.get("item"): r for r in (formato.revision_preventiva or []) if isinstance(r, dict)
    }
    tiene_falla_rev = any(
        rev_map.get(req, {}).get("estado") in {"AJU", "REP"} for req in rev_req
    )
    paso3_ok = all(bool(rev_map.get(req, {}).get("estado")) for req in rev_req) and (
        not tiene_falla_rev or bool((formato.revision_comentarios or "").strip())
    )

    prog = formato.programacion or {}
    fluid_map = {
        f.get("item"): f for f in (formato.fluidos or []) if isinstance(f, dict)
    }
    paso4_ok = (
        bool(prog.get("lubricacion"))
        and bool(prog.get("limpieza"))
        and all(
            bool(fluid_map.get(req, {}).get("nivel"))
            and (req == "Batería" or bool(fluid_map.get(req, {}).get("estado")))
            for req in ITEMS_FLUIDOS
        )
    )

    completados = int(paso1_ok) + int(paso2_ok) + int(paso3_ok) + int(paso4_ok)
    return completados, 5


def obtener_siguiente_folio(db: Session, usuario: Usuario) -> str:
    query = db.query(FormatoMontacargas).filter(
        FormatoMontacargas.estado == "FINALIZADO"
    )
    query = aplicar_filtro_test(query, FormatoMontacargas, usuario)
    ultimo = query.order_by(FormatoMontacargas.id.desc()).first()
    if not ultimo or not ultimo.folio:
        return "0001"
    return _incrementar_folio(ultimo.folio)


def _cargar_formato_por_id(
    db: Session,
    formato_id: int,
    usuario: Usuario,
) -> FormatoMontacargas | None:
    query = (
        db.query(FormatoMontacargas)
        .options(
            joinedload(FormatoMontacargas.cliente),
            joinedload(FormatoMontacargas.usuario),
        )
        .filter(FormatoMontacargas.id == formato_id)
    )
    query = aplicar_filtro_test(query, FormatoMontacargas, usuario)
    if not _es_admin(usuario):
        query = query.filter(
            or_(
                FormatoMontacargas.estado == "FINALIZADO",
                FormatoMontacargas.usuario_id == usuario.id,
            )
        )
    return query.first()


def _serializar_formato_detalle(formato: FormatoMontacargas) -> dict:
    tecnico = (
        formato.tecnico_nombre
        or (formato.usuario.nombre if formato.usuario else "")
        or ""
    )
    pasos_completados, total_pasos = _calcular_pasos_completados(formato)
    return {
        "id": formato.id,
        "estado": formato.estado,
        "folio": formato.folio or "",
        "nombre_documento": formato.nombre_documento,
        "titulo_documento": construir_titulo_documento(
            formato.nombre_documento, formato.folio or ""
        ),
        "fecha": formato.fecha,
        "cliente_id": formato.cliente_id,
        "cliente_nombre": formato.cliente.nombre_empresa if formato.cliente else "",
        "cliente_direccion": formato.cliente.direccion if formato.cliente else "",
        "usuario_id": formato.usuario_id,
        "tecnico_nombre": tecnico,
        "recibio": formato.recibio or "",
        "tipo_mantenimiento": formato.tipo_mantenimiento or "",
        "hora_inicio": formato.hora_inicio or "",
        "hora_fin": formato.hora_fin or "",
        "unidad": formato.unidad or "",
        "marca": formato.marca or "",
        "modelo": formato.modelo or "",
        "circulos_montacargas": formato.circulos_montacargas or [],
        "inspeccion_visual": formato.inspeccion_visual or [],
        "llantas": formato.llantas or {},
        "revision_preventiva": formato.revision_preventiva or [],
        "revision_comentarios": formato.revision_comentarios,
        "programacion": formato.programacion or {},
        "fluidos": formato.fluidos or [],
        "fluidos_comentarios": formato.fluidos_comentarios,
        "comentarios_generales": formato.comentarios_generales,
        "anexos_fotograficos": formato.anexos_fotograficos or [],
        "pasos_completados": pasos_completados,
        "total_pasos": total_pasos,
        "fecha_creacion": formato.fecha_creacion,
        "fecha_actualizacion": formato.fecha_actualizacion or formato.fecha_creacion,
    }


def crear_formato_montacargas(
    db: Session,
    datos: FormatoMontacargasCrear,
    usuario: Usuario,
) -> dict | None:
    if datos.cliente_id is not None:
        cliente = _validar_cliente_activo(db, datos.cliente_id, usuario)
        if not cliente:
            return None

    folio_limpio = (datos.folio or "").strip()
    if datos.estado == "FINALIZADO":
        folio_existente = (
            db.query(FormatoMontacargas.id)
            .filter(
                FormatoMontacargas.folio == folio_limpio,
                FormatoMontacargas.es_test == usuario.es_test,
                FormatoMontacargas.estado == "FINALIZADO",
            )
            .first()
        )
        if folio_existente:
            raise ValueError(f"Ya existe un formato finalizado con el folio '{folio_limpio}'.")

    tecnico_nombre = (usuario.nombre or usuario.email).strip()
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)

    try:
        formato = FormatoMontacargas(
            estado=datos.estado,
            folio=folio_limpio,
            nombre_documento=normalizar_nombre_documento(datos.nombre_documento),
            fecha=fecha_actual_mexico(),
            cliente_id=datos.cliente_id,
            usuario_id=usuario.id,
            tecnico_nombre=tecnico_nombre,
            recibio=(datos.recibio or "").strip(),
            tipo_mantenimiento=datos.tipo_mantenimiento or "",
            hora_inicio=(datos.hora_inicio or "").strip(),
            hora_fin=(datos.hora_fin or "").strip(),
            unidad=(datos.unidad or "").strip(),
            marca=(datos.marca or "").strip(),
            modelo=(datos.modelo or "").strip(),
            circulos_montacargas=[c.model_dump() for c in datos.circulos_montacargas],
            inspeccion_visual=[i.model_dump() for i in datos.inspeccion_visual],
            llantas=datos.llantas.model_dump(),
            revision_preventiva=[r.model_dump() for r in datos.revision_preventiva],
            revision_comentarios=(
                datos.revision_comentarios.strip()
                if datos.revision_comentarios and datos.revision_comentarios.strip()
                else None
            ),
            programacion=datos.programacion.model_dump(),
            fluidos=[f.model_dump() for f in datos.fluidos],
            fluidos_comentarios=(
                datos.fluidos_comentarios.strip()
                if datos.fluidos_comentarios and datos.fluidos_comentarios.strip()
                else None
            ),
            comentarios_generales=(
                datos.comentarios_generales.strip()
                if datos.comentarios_generales and datos.comentarios_generales.strip()
                else None
            ),
            anexos_fotograficos=[
                str(r).strip() for r in (datos.anexos_fotograficos or []) if str(r).strip()
            ],
            fecha_creacion=ahora,
            fecha_actualizacion=ahora,
            es_test=usuario.es_test,
        )

        db.add(formato)
        db.commit()
        registrar_cambio_test(db, usuario)

        creado = _cargar_formato_por_id(db, formato.id, usuario)
        return _serializar_formato_detalle(creado) if creado else None
    except Exception:
        db.rollback()
        raise


def obtener_formatos_montacargas(db: Session, usuario: Usuario) -> list[dict]:
    query = db.query(FormatoMontacargas).options(
        joinedload(FormatoMontacargas.cliente),
        joinedload(FormatoMontacargas.usuario),
    )
    query = aplicar_filtro_test(query, FormatoMontacargas, usuario)
    if not _es_admin(usuario):
        query = query.filter(
            or_(
                FormatoMontacargas.estado == "FINALIZADO",
                FormatoMontacargas.usuario_id == usuario.id,
            )
        )
    formatos = query.order_by(
        FormatoMontacargas.fecha_actualizacion.desc(),
        FormatoMontacargas.id.desc(),
    ).all()

    resultado = []
    for fmt in formatos:
        pasos_completados, total_pasos = _calcular_pasos_completados(fmt)
        resultado.append(
            {
                "id": fmt.id,
                "estado": fmt.estado,
                "folio": fmt.folio or "",
                "nombre_documento": fmt.nombre_documento,
                "titulo_documento": construir_titulo_documento(
                    fmt.nombre_documento, fmt.folio or ""
                ),
                "fecha": fmt.fecha,
                "cliente_id": fmt.cliente_id,
                "cliente_nombre": fmt.cliente.nombre_empresa if fmt.cliente else "",
                "usuario_id": fmt.usuario_id,
                "tecnico_nombre": fmt.tecnico_nombre
                or (fmt.usuario.nombre if fmt.usuario else ""),
                "recibio": fmt.recibio or "",
                "tipo_mantenimiento": fmt.tipo_mantenimiento or "",
                "hora_inicio": fmt.hora_inicio or "",
                "hora_fin": fmt.hora_fin or "",
                "unidad": fmt.unidad or "",
                "marca": fmt.marca or "",
                "modelo": fmt.modelo or "",
                "total_circulos": len(fmt.circulos_montacargas or []),
                "pasos_completados": pasos_completados,
                "total_pasos": total_pasos,
                "fecha_creacion": fmt.fecha_creacion,
                "fecha_actualizacion": fmt.fecha_actualizacion or fmt.fecha_creacion,
            }
        )
    return resultado


def obtener_formato_montacargas_detalle(
    db: Session,
    formato_id: int,
    usuario: Usuario,
) -> dict | None:
    formato = _cargar_formato_por_id(db, formato_id, usuario)
    if not formato:
        return None
    return _serializar_formato_detalle(formato)


def obtener_formato_para_pdf(
    db: Session,
    formato_id: int,
    usuario: Usuario,
) -> dict | None:
    formato = _cargar_formato_por_id(db, formato_id, usuario)
    if not formato:
        return None
    if formato.estado != "FINALIZADO":
        raise ValueError("Solo se puede generar el PDF de un formato finalizado.")

    detalle = _serializar_formato_detalle(formato)
    detalle["fecha_corta"] = fecha_corta_montacargas(formato.fecha)
    detalle["nombre_archivo_pdf"] = construir_nombre_archivo_pdf(formato)

    rev_por_nombre = {r["item"]: r for r in detalle["revision_preventiva"]}
    detalle["revision_izq"] = [
        rev_por_nombre[name]
        for name in ITEMS_REVISION_PREVENTIVA_IZQ
        if name in rev_por_nombre
    ]
    detalle["revision_der"] = [
        rev_por_nombre[name]
        for name in ITEMS_REVISION_PREVENTIVA_DER
        if name in rev_por_nombre
    ]
    # Incluir cualquier item adicional si existiera fuera de los predefinidos
    conocidos = set(ITEMS_REVISION_PREVENTIVA_IZQ + ITEMS_REVISION_PREVENTIVA_DER)
    for r in detalle["revision_preventiva"]:
        if r["item"] not in conocidos:
            detalle["revision_der"].append(r)

    return detalle


def actualizar_formato_montacargas(
    db: Session,
    formato_id: int,
    datos: FormatoMontacargasActualizar,
    usuario: Usuario,
) -> dict | None:
    formato = _cargar_formato_por_id(db, formato_id, usuario)
    if not formato:
        return None

    if formato.estado == "FINALIZADO" and datos.estado == "ACTIVO":
        raise ValueError("Un formato finalizado no puede regresar a estado activo.")

    if datos.cliente_id is not None:
        cliente = _validar_cliente_activo(db, datos.cliente_id, usuario)
        if not cliente:
            raise ValueError("El cliente seleccionado no existe o está inactivo.")

    folio_limpio = (datos.folio or "").strip()
    if datos.estado == "FINALIZADO":
        folio_existente = (
            db.query(FormatoMontacargas.id)
            .filter(
                FormatoMontacargas.folio == folio_limpio,
                FormatoMontacargas.es_test == usuario.es_test,
                FormatoMontacargas.estado == "FINALIZADO",
                FormatoMontacargas.id != formato.id,
            )
            .first()
        )
        if folio_existente:
            raise ValueError(f"Ya existe otro formato finalizado con el folio '{folio_limpio}'.")

    rutas_anteriores = list(formato.anexos_fotograficos or [])

    try:
        formato.estado = datos.estado
        formato.folio = folio_limpio
        formato.nombre_documento = normalizar_nombre_documento(datos.nombre_documento)
        formato.cliente_id = datos.cliente_id
        formato.recibio = (datos.recibio or "").strip()
        formato.tipo_mantenimiento = datos.tipo_mantenimiento or ""
        formato.hora_inicio = (datos.hora_inicio or "").strip()
        formato.hora_fin = (datos.hora_fin or "").strip()
        formato.unidad = (datos.unidad or "").strip()
        formato.marca = (datos.marca or "").strip()
        formato.modelo = (datos.modelo or "").strip()
        formato.fecha_actualizacion = datetime.now(timezone.utc).replace(tzinfo=None)
        formato.circulos_montacargas = [
            c.model_dump() for c in datos.circulos_montacargas
        ]
        formato.inspeccion_visual = [i.model_dump() for i in datos.inspeccion_visual]
        formato.llantas = datos.llantas.model_dump()
        formato.revision_preventiva = [r.model_dump() for r in datos.revision_preventiva]
        formato.revision_comentarios = (
            datos.revision_comentarios.strip()
            if datos.revision_comentarios and datos.revision_comentarios.strip()
            else None
        )
        formato.programacion = datos.programacion.model_dump()
        formato.fluidos = [f.model_dump() for f in datos.fluidos]
        formato.fluidos_comentarios = (
            datos.fluidos_comentarios.strip()
            if datos.fluidos_comentarios and datos.fluidos_comentarios.strip()
            else None
        )
        formato.comentarios_generales = (
            datos.comentarios_generales.strip()
            if datos.comentarios_generales and datos.comentarios_generales.strip()
            else None
        )
        nuevas_rutas = [
            str(r).strip() for r in (datos.anexos_fotograficos or []) if str(r).strip()
        ]
        formato.anexos_fotograficos = nuevas_rutas

        db.commit()
        registrar_cambio_test(db, usuario)

        rutas_removidas = [r for r in rutas_anteriores if r not in set(nuevas_rutas)]
        if rutas_removidas:
            _limpiar_archivos_huerfanos(db, rutas_removidas)

        actualizado = _cargar_formato_por_id(db, formato.id, usuario)
        return _serializar_formato_detalle(actualizado) if actualizado else None
    except Exception:
        db.rollback()
        raise


def eliminar_formato_montacargas(
    db: Session,
    formato_id: int,
    usuario: Usuario,
) -> bool:
    formato = _cargar_formato_por_id(db, formato_id, usuario)
    if not formato:
        return False

    rutas = list(formato.anexos_fotograficos or [])

    try:
        db.delete(formato)
        db.commit()
        registrar_cambio_test(db, usuario)
        _limpiar_archivos_huerfanos(db, rutas)
        return True
    except Exception:
        db.rollback()
        raise
