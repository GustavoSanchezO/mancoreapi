from datetime import datetime, timezone, timedelta
import secrets

from sqlalchemy.orm import Session
from app.models.usuario import Usuario
from app.models.proyecto import Proyecto
from app.models.codigo_invitacion import CodigoInvitacion
from app.models.cotizacion_db import CotizacionDB
from app.models.partida_cotizacion import PartidaCotizacion
from app.models.material_cotizacion import MaterialCotizacion
from app.models.mano_obra_cotizada import ManoObraCotizada
from app.models.gasto_extra_cotizado import GastoExtraCotizado
from app.models.venta import Venta
from app.models.costo_material_real import CostoMaterialReal
from app.models.costo_mano_obra_real import CostoManoObraReal
from app.models.costo_gasto_extra_real import CostoGastoExtraReal


def obtener_usuarios(db: Session, admin: Usuario) -> list[dict]:
    query = db.query(Usuario)
    if admin.es_test:
        query = query.filter(Usuario.es_test == True)
    else:
        query = query.filter(Usuario.es_test == False)
    usuarios = query.all()
    resultado = []
    for u in usuarios:
        resultado.append({
            "id": u.id,
            "email": u.email,
            "nombre": u.nombre,
            "rol": u.rol,
            "activo": u.activo,
            "es_test": u.es_test,
            "fecha_creacion": u.fecha_creacion,
            "ultimo_acceso": u.ultimo_acceso,
            "ultimo_cambio": u.ultimo_cambio,
            "foto_perfil": u.foto_perfil,
            "proyectos": [{"id": p.id, "nombre": p.nombre} for p in u.proyectos]
        })
    return resultado


def actualizar_rol_usuario(db: Session, usuario_id: int, nuevo_rol: str) -> Usuario | None:
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        return None
    usuario.rol = nuevo_rol
    if usuario.es_test:
        usuario.ultimo_cambio = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return usuario


def actualizar_estado_usuario(db: Session, usuario_id: int, activo: bool, admin_id: int) -> Usuario | None:
    if usuario_id == admin_id:
        raise ValueError("No puedes desactivarte a ti mismo")
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        return None
    usuario.activo = activo
    if usuario.es_test:
        usuario.ultimo_cambio = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    return usuario


def asignar_proyecto_usuario(db: Session, usuario_id: int, proyecto_id: int) -> bool:
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    proyecto = db.query(Proyecto).filter(Proyecto.id == proyecto_id).first()
    if not usuario or not proyecto:
        return False

    if usuario.es_test != proyecto.es_test:
        raise ValueError("No se puede mezclar usuarios de prueba con proyectos reales (o viceversa)")

    if proyecto not in usuario.proyectos:
        usuario.proyectos.append(proyecto)
        if usuario.es_test:
            usuario.ultimo_cambio = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
    return True


def remover_proyecto_usuario(db: Session, usuario_id: int, proyecto_id: int) -> bool:
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    proyecto = db.query(Proyecto).filter(Proyecto.id == proyecto_id).first()
    if not usuario or not proyecto:
        return False

    if proyecto in usuario.proyectos:
        usuario.proyectos.remove(proyecto)
        if usuario.es_test:
            usuario.ultimo_cambio = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
    return True


def procesar_codigo_invitacion(db: Session, codigo_str: str, pendiente: dict | None = None) -> Usuario | None:
    codigo_clean = codigo_str.strip().lower()
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    # Registro mediante código especial de prueba
    if codigo_clean in ("testempleado", "testadmin"):
        rol_test = "ADMIN" if codigo_clean == "testadmin" else "EMPLEADO"
        
        google_id = pendiente["google_id"] if (pendiente and "google_id" in pendiente) else f"test_google_{codigo_clean}"
        email = pendiente["email"] if (pendiente and "email" in pendiente) else f"{codigo_clean}@mancore.test"
        nombre = pendiente["nombre"] if (pendiente and "nombre" in pendiente) else f"Usuario {codigo_clean.upper()}"

        # Verificar si el usuario ya existe en DB para actualizarlo como test o crearlo
        usuario_existente = db.query(Usuario).filter(
            (Usuario.google_id == google_id) | (Usuario.email == email)
        ).first()

        if usuario_existente:
            usuario_existente.rol = rol_test
            usuario_existente.es_test = True
            usuario_existente.activo = True
            usuario_existente.ultimo_cambio = now_utc
            usuario_existente.ultimo_acceso = now_utc
            db.commit()
            db.refresh(usuario_existente)
            return usuario_existente

        usuario = Usuario(
            google_id=google_id,
            email=email,
            nombre=nombre,
            rol=rol_test,
            activo=True,
            es_test=True,
            fecha_creacion=now_utc,
            ultimo_acceso=now_utc,
            ultimo_cambio=now_utc
        )
        db.add(usuario)
        db.commit()
        db.refresh(usuario)
        return usuario

    # Registro mediante código de invitación estándar (requiere pendiente de Google)
    if not pendiente:
        return None
    codigo = (
        db.query(CodigoInvitacion)
        .filter(
            CodigoInvitacion.codigo == codigo_str,
            CodigoInvitacion.usado.is_(False)
        )
        .with_for_update()
        .first()
    )

    if not codigo:
        return None

    usuario = Usuario(
        google_id=pendiente["google_id"],
        email=pendiente["email"],
        nombre=pendiente["nombre"],
        rol="EMPLEADO",
        activo=True,
        es_test=False,
        fecha_creacion=now_utc,
        ultimo_acceso=now_utc
    )

    db.add(usuario)
    db.flush()

    codigo.usado = True
    codigo.usuario_id = usuario.id
    codigo.fecha_uso = now_utc

    db.commit()
    db.refresh(usuario)
    return usuario


def generar_codigo_invitacion(db: Session, creador_id: int) -> CodigoInvitacion:
    codigo_str = f"MANC-{secrets.token_urlsafe(8).upper()}"

    nueva_invitacion = CodigoInvitacion(
        codigo=codigo_str,
        usado=False,
        creado_por=creador_id,
        fecha_creacion=datetime.now(timezone.utc).replace(tzinfo=None)
    )

    db.add(nueva_invitacion)
    db.commit()
    db.refresh(nueva_invitacion)

    return nueva_invitacion


def purgar_usuario_test(db: Session, usuario_id: int) -> bool:
    """
    Realiza un borrado físico total (Hard Delete) del usuario test
    y de todos los registros creados o asociados a él.
    """
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        return False

    try:
        from app.models.proyecto import Proyecto
        from app.models.cliente import Cliente
        from app.models.material import Material
        from app.models.impuesto_mensual import ImpuestoMensual

        # Obtener dependencias para evitar errores de FK
        cliente_ids = [c[0] for c in db.query(Cliente.id).filter(Cliente.usuario_id == usuario.id).all()]
        proyecto_ids = [p[0] for p in db.query(Proyecto.id).filter(Proyecto.usuario_id == usuario.id).all()]
        material_ids = [m[0] for m in db.query(Material.id).filter(Material.usuario_id == usuario.id).all()]

        # 1. Obtener IDs de cotizaciones pertenecientes al usuario o que usan sus clientes/proyectos
        condiciones = [CotizacionDB.usuario_id == usuario.id]
        if cliente_ids:
            condiciones.append(CotizacionDB.cliente_id.in_(cliente_ids))
        if proyecto_ids:
            condiciones.append(CotizacionDB.proyecto_id.in_(proyecto_ids))
            
        from sqlalchemy import or_
        cot_ids = [c[0] for c in db.query(CotizacionDB.id).filter(or_(*condiciones)).all()]
        
        # Obtener IDs de ventas creadas por el usuario o relacionadas a las cotizaciones a eliminar
        ventas_query = db.query(Venta.id).filter(Venta.usuario_id == usuario.id)
        if cot_ids:
            ventas_query = db.query(Venta.id).filter(
                (Venta.usuario_id == usuario.id) | (Venta.cotizacion_id.in_(cot_ids))
            )
        venta_ids = [v[0] for v in ventas_query.all()]

        if venta_ids:
            # Costos reales asociados a las ventas
            db.query(CostoMaterialReal).filter(CostoMaterialReal.venta_id.in_(venta_ids)).delete(synchronize_session=False)
            db.query(CostoManoObraReal).filter(CostoManoObraReal.venta_id.in_(venta_ids)).delete(synchronize_session=False)
            db.query(CostoGastoExtraReal).filter(CostoGastoExtraReal.venta_id.in_(venta_ids)).delete(synchronize_session=False)
            # Eliminar ventas
            db.query(Venta).filter(Venta.id.in_(venta_ids)).delete(synchronize_session=False)

        if cot_ids:
            # Partidas asociadas a las cotizaciones
            partida_ids = [p[0] for p in db.query(PartidaCotizacion.id).filter(PartidaCotizacion.cotizacion_id.in_(cot_ids)).all()]
            if partida_ids:
                # Hijos de las partidas
                db.query(MaterialCotizacion).filter(MaterialCotizacion.partida_id.in_(partida_ids)).delete(synchronize_session=False)
                db.query(ManoObraCotizada).filter(ManoObraCotizada.partida_id.in_(partida_ids)).delete(synchronize_session=False)
                db.query(GastoExtraCotizado).filter(GastoExtraCotizado.partida_id.in_(partida_ids)).delete(synchronize_session=False)
                db.query(PartidaCotizacion).filter(PartidaCotizacion.id.in_(partida_ids)).delete(synchronize_session=False)

            # Eliminar archivos físicos de los anexos
            from app.models.anexo_fotografico import AnexoFotografico
            import os
            anexos = db.query(AnexoFotografico.ruta_imagen).filter(AnexoFotografico.cotizacion_id.in_(cot_ids)).all()
            for (ruta,) in anexos:
                if ruta and ruta.startswith("/static/anexos/"):
                    file_name = ruta.split("/")[-1]
                    file_path = os.path.join("app/static/anexos", file_name)
                    if os.path.exists(file_path):
                        os.remove(file_path)
            
            # Los registros de AnexoFotografico se eliminan por CASCADE,
            # pero por precaución los borramos manualmente si es necesario,
            # aunque SQLAlchemy con ondelete="CASCADE" se encarga a nivel BD.
            db.query(AnexoFotografico).filter(AnexoFotografico.cotizacion_id.in_(cot_ids)).delete(synchronize_session=False)

            # Eliminar cotizaciones
            db.query(CotizacionDB).filter(CotizacionDB.id.in_(cot_ids)).delete(synchronize_session=False)

        # 1b. Reportes de Mantenimiento pertenecientes al usuario o a sus clientes
        from app.models.reporte_mantenimiento import (
            ReporteMantenimiento,
            ReporteMantenimientoSeccion,
            ReporteMantenimientoActividad,
            ReporteMantenimientoAnexo,
            ReporteMantenimientoParte,
            ReporteMantenimientoParteImagen,
        )
        rep_condiciones = [ReporteMantenimiento.usuario_id == usuario.id]
        if cliente_ids:
            rep_condiciones.append(ReporteMantenimiento.cliente_id.in_(cliente_ids))
        rep_ids = [r[0] for r in db.query(ReporteMantenimiento.id).filter(or_(*rep_condiciones)).all()]

        if rep_ids:
            import os
            anexos_rep = db.query(ReporteMantenimientoAnexo.ruta_imagen).filter(
                ReporteMantenimientoAnexo.reporte_id.in_(rep_ids)
            ).all()
            parte_ids = [p[0] for p in db.query(ReporteMantenimientoParte.id).filter(
                ReporteMantenimientoParte.reporte_id.in_(rep_ids)
            ).all()]
            parte_imgs = []
            if parte_ids:
                parte_imgs = db.query(ReporteMantenimientoParteImagen.ruta_imagen).filter(
                    ReporteMantenimientoParteImagen.parte_id.in_(parte_ids)
                ).all()

            sec_ids = [s[0] for s in db.query(ReporteMantenimientoSeccion.id).filter(
                ReporteMantenimientoSeccion.reporte_id.in_(rep_ids)
            ).all()]
            if sec_ids:
                db.query(ReporteMantenimientoActividad).filter(
                    ReporteMantenimientoActividad.seccion_id.in_(sec_ids)
                ).delete(synchronize_session=False)
                db.query(ReporteMantenimientoSeccion).filter(
                    ReporteMantenimientoSeccion.id.in_(sec_ids)
                ).delete(synchronize_session=False)

            if parte_ids:
                db.query(ReporteMantenimientoParteImagen).filter(
                    ReporteMantenimientoParteImagen.parte_id.in_(parte_ids)
                ).delete(synchronize_session=False)
                db.query(ReporteMantenimientoParte).filter(
                    ReporteMantenimientoParte.id.in_(parte_ids)
                ).delete(synchronize_session=False)

            db.query(ReporteMantenimientoAnexo).filter(
                ReporteMantenimientoAnexo.reporte_id.in_(rep_ids)
            ).delete(synchronize_session=False)
            db.query(ReporteMantenimiento).filter(
                ReporteMantenimiento.id.in_(rep_ids)
            ).delete(synchronize_session=False)

            for (ruta,) in anexos_rep + parte_imgs:
                if ruta and ruta.startswith("/static/anexos/"):
                    file_name = ruta.split("/")[-1]
                    file_path = os.path.join("app/static/anexos", file_name)
                    if os.path.exists(file_path):
                        os.remove(file_path)

        # 1c. Formatos de Montacargas pertenecientes al usuario o a sus clientes
        from app.models.formato_montacargas import FormatoMontacargas
        fmt_condiciones = [FormatoMontacargas.usuario_id == usuario.id]
        if cliente_ids:
            fmt_condiciones.append(FormatoMontacargas.cliente_id.in_(cliente_ids))
        formatos_usuario = db.query(FormatoMontacargas).filter(or_(*fmt_condiciones)).all()
        if formatos_usuario:
            import os
            rutas_fmt = []
            for fmt in formatos_usuario:
                rutas_fmt.extend(fmt.anexos_fotograficos or [])
            db.query(FormatoMontacargas).filter(
                FormatoMontacargas.id.in_([f.id for f in formatos_usuario])
            ).delete(synchronize_session=False)
            for ruta in rutas_fmt:
                if ruta and ruta.startswith("/static/anexos/"):
                    file_name = ruta.split("/")[-1]
                    file_path = os.path.join("app/static/anexos", file_name)
                    if os.path.exists(file_path):
                        os.remove(file_path)

        # 2. Desvincular materiales para evitar FK en otras cotizaciones
        if material_ids:
            db.query(MaterialCotizacion).filter(MaterialCotizacion.material_id.in_(material_ids)).update({MaterialCotizacion.material_id: None}, synchronize_session=False)

        # 3. Códigos de invitación del usuario
        db.query(CodigoInvitacion).filter(
            (CodigoInvitacion.creado_por == usuario.id) | (CodigoInvitacion.usuario_id == usuario.id)
        ).delete(synchronize_session=False)

        # 4. Remover de la tabla intermedia usuario_proyecto
        usuario.proyectos.clear()
        db.flush()

        # 5. Eliminar Entidades aisladas: Proyecto, Cliente, Material, ImpuestoMensual
        db.query(Proyecto).filter(Proyecto.usuario_id == usuario.id).delete(synchronize_session=False)
        db.query(Cliente).filter(Cliente.usuario_id == usuario.id).delete(synchronize_session=False)
        db.query(Material).filter(Material.usuario_id == usuario.id).delete(synchronize_session=False)
        db.query(ImpuestoMensual).filter(ImpuestoMensual.usuario_id == usuario.id).delete(synchronize_session=False)

        # 6. Eliminar finalmente el registro de Usuario
        db.delete(usuario)
        
        # 7. Eliminar Notas Importantes test huérfanas
        from app.models.nota_importante import NotaImportante
        db.query(NotaImportante).filter(
            NotaImportante.es_test == True,
            ~NotaImportante.id.in_(
                db.query(CotizacionDB.nota_importante_id).filter(CotizacionDB.nota_importante_id.isnot(None))
            )
        ).delete(synchronize_session=False)

        db.commit()
        return True

    except Exception:
        db.rollback()
        raise


def purgar_usuarios_test_inactivos(db: Session, minutos_inactividad: int = 3) -> int:
    """
    Revisa todos los usuarios con es_test = True y purga aquellos que tengan
    más de minutos_inactividad (por defecto 3) sin registrar cambios/actividad.
    """
    usuarios_test = db.query(Usuario).filter(Usuario.es_test.is_(True)).all()
    ahora = datetime.now(timezone.utc).replace(tzinfo=None)
    limite = ahora - timedelta(minutes=minutos_inactividad)

    purgados = 0
    for u in usuarios_test:
        fechas = [d for d in [u.ultimo_cambio, u.ultimo_acceso, u.fecha_creacion] if d is not None]
        ultima_actividad = max(fechas) if fechas else None
        if ultima_actividad and ultima_actividad <= limite:
            purgado = purgar_usuario_test(db, u.id)
            if purgado:
                purgados += 1
    return purgados


def registrar_cambio_test(db: Session, usuario: Usuario):
    """
    Registra el timestamp de último cambio para usuarios test.
    """
    if usuario and usuario.es_test:
        usuario.ultimo_cambio = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
