from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.dependencias import get_current_user
from app.database.dependencias import get_db
from app.models.formato_montacargas_schema import (
    FormatoMontacargasActualizar,
    FormatoMontacargasCrear,
    FormatoMontacargasDetalleRespuesta,
    FormatoMontacargasListaRespuesta,
)
from app.models.reporte_mantenimiento_schema import SiguienteFolioRespuesta
from app.models.usuario import Usuario
from app.services.formato_montacargas import (
    actualizar_formato_montacargas,
    crear_formato_montacargas,
    eliminar_formato_montacargas,
    obtener_formato_montacargas_detalle,
    obtener_formato_para_pdf,
    obtener_formatos_montacargas,
    obtener_siguiente_folio,
)
from app.services.pdf import generar_pdf_formato_montacargas


router = APIRouter(
    prefix="/formatos-montacargas",
    tags=["Formatos Montacargas"],
)


@router.get(
    "/siguiente-folio",
    response_model=SiguienteFolioRespuesta,
)
def siguiente_folio(
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"folio": obtener_siguiente_folio(db, usuario)}


@router.get(
    "",
    response_model=list[FormatoMontacargasListaRespuesta],
)
def listar_formatos_montacargas(
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return obtener_formatos_montacargas(db, usuario)


@router.post(
    "",
    response_model=FormatoMontacargasDetalleRespuesta,
    status_code=201,
)
def crear_formato_endpoint(
    datos: FormatoMontacargasCrear,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        formato = crear_formato_montacargas(
            db=db,
            datos=datos,
            usuario=usuario,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not formato:
        raise HTTPException(
            status_code=400,
            detail="El cliente seleccionado no es válido o está inactivo.",
        )

    return formato


@router.get(
    "/{formato_id}",
    response_model=FormatoMontacargasDetalleRespuesta,
)
def obtener_formato_endpoint(
    formato_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    formato = obtener_formato_montacargas_detalle(
        db=db,
        formato_id=formato_id,
        usuario=usuario,
    )
    if not formato:
        raise HTTPException(
            status_code=404,
            detail="El formato de montacargas no existe.",
        )
    return formato


@router.put(
    "/{formato_id}",
    response_model=FormatoMontacargasDetalleRespuesta,
)
def actualizar_formato_endpoint(
    formato_id: int,
    datos: FormatoMontacargasActualizar,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        formato = actualizar_formato_montacargas(
            db=db,
            formato_id=formato_id,
            datos=datos,
            usuario=usuario,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not formato:
        raise HTTPException(
            status_code=404,
            detail="El formato de montacargas no existe.",
        )

    return formato


@router.delete("/{formato_id}")
def eliminar_formato_endpoint(
    formato_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    eliminado = eliminar_formato_montacargas(
        db=db,
        formato_id=formato_id,
        usuario=usuario,
    )
    if not eliminado:
        raise HTTPException(
            status_code=404,
            detail="El formato de montacargas no existe.",
        )
    return {"ok": True}


@router.get("/{formato_id}/pdf")
def generar_pdf_formato_endpoint(
    formato_id: int,
    usuario: Usuario = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        datos_pdf = obtener_formato_para_pdf(
            db=db,
            formato_id=formato_id,
            usuario=usuario,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not datos_pdf:
        raise HTTPException(
            status_code=404,
            detail="El formato de montacargas no existe.",
        )

    pdf = generar_pdf_formato_montacargas(datos_pdf)
    nombre_archivo = datos_pdf["nombre_archivo_pdf"]

    return StreamingResponse(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre_archivo}"',
        },
    )
