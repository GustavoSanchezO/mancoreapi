import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.auth.dependencias import get_current_user
from app.database.base import Base
from app.database.dependencias import get_db
from app.main import app
from app.models.cliente import Cliente
from app.models.formato_montacargas import FormatoMontacargas
from app.models.formato_montacargas_schema import (
    ITEMS_FLUIDOS,
    ITEMS_INSPECCION_VISUAL,
    ITEMS_REVISION_PREVENTIVA_DER,
    ITEMS_REVISION_PREVENTIVA_IZQ,
)
from app.models.usuario import Usuario
from app.services.usuario import purgar_usuario_test


@pytest.fixture
def db_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture
def db_session(db_engine):
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = TestingSession()

    empleado = Usuario(
        id=1,
        email="tecnico@mancore.mx",
        nombre="JOSÉ ISIDRO NEVAREZ",
        rol="EMPLEADO",
        activo=True,
        es_test=False,
    )
    usuario_test = Usuario(
        id=2,
        email="test_mt@mancore.test",
        nombre="Tecnico Test",
        rol="EMPLEADO",
        activo=True,
        es_test=True,
    )
    session.add_all([empleado, usuario_test])
    session.flush()

    cliente = Cliente(
        id=1,
        nombre_empresa="YED (Bodega Externa)",
        direccion="Parque Industrial",
        activo=True,
        usuario_id=empleado.id,
        es_test=False,
    )
    cliente_test = Cliente(
        id=2,
        nombre_empresa="CLIENTE TEST",
        direccion="Test 123",
        activo=True,
        usuario_id=usuario_test.id,
        es_test=True,
    )
    session.add_all([cliente, cliente_test])
    session.commit()

    yield session
    session.close()


@pytest.fixture
def client(db_session):
    empleado = db_session.query(Usuario).filter(Usuario.id == 1).first()

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    def override_get_current_user():
        return empleado

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


def _payload_valido(cliente_id=1, folio="0202"):
    return {
        "folio": folio,
        "nombre_documento": "Formato Preventivo Montacargas",
        "cliente_id": cliente_id,
        "recibio": "GENARO",
        "tipo_mantenimiento": "250 HRS.",
        "hora_inicio": "10:13",
        "hora_fin": "10:58",
        "unidad": "#13 ELÉCTRICO",
        "marca": "TOYOTA",
        "modelo": "7FBEU20",
        "circulos_montacargas": [
            {"x": 125.5, "y": 260.0, "r": 40.0},
            {"x": 330.0, "y": 240.0, "r": 35.0},
        ],
        "inspeccion_visual": [
            {
                "item": item,
                "codigo": "04" if item == "Contrapeso" else "OK",
                "observaciones": "EMPASTADO" if item == "Contrapeso" else None,
            }
            for item in ITEMS_INSPECCION_VISUAL
        ],
        "llantas": {
            "delantera_izq": "OK",
            "delantera_der": "OK",
            "trasera_izq": "OK",
            "trasera_der": "OK",
        },
        "revision_preventiva": [
            {
                "item": item,
                "estado": "REP" if item == "Luces" else "OK",
            }
            for item in (ITEMS_REVISION_PREVENTIVA_IZQ + ITEMS_REVISION_PREVENTIVA_DER)
        ],
        "revision_comentarios": "*CALAVERA IZQ. ROTA.",
        "programacion": {
            "revision": "",
            "lubricacion": "OK",
            "limpieza": "OK",
        },
        "fluidos": [
            {
                "item": item,
                "nivel": "OK",
                "estado": None if item == "Batería" else "OK",
            }
            for item in ITEMS_FLUIDOS
        ],
        "fluidos_comentarios": "Celdas con voltajes normales.",
        "comentarios_generales": "Cambio de calavera trasera lado izquierdo.",
        "anexos_fotograficos": [],
    }


def test_empleado_crea_formato_con_tecnico_automatico_y_circulos(client):
    res = client.post("/formatos-montacargas", json=_payload_valido())
    assert res.status_code == 201, res.text
    data = res.json()

    hoy_mx = datetime.now(ZoneInfo("America/Mexico_City")).date().isoformat()
    assert data["fecha"] == hoy_mx
    assert data["tecnico_nombre"] == "JOSÉ ISIDRO NEVAREZ"
    assert data["titulo_documento"] == "Formato Preventivo Montacargas 0202"
    assert len(data["circulos_montacargas"]) == 2
    assert data["circulos_montacargas"][0] == {"x": 125.5, "y": 260.0, "r": 40.0}

    sig = client.get("/formatos-montacargas/siguiente-folio")
    assert sig.status_code == 200
    assert sig.json()["folio"] == "0203"


def test_no_permite_saltarse_pasos_o_fallas_sin_observacion(client):
    # Falla visual sin observaciones
    payload_falla = _payload_valido()
    payload_falla["inspeccion_visual"][2]["observaciones"] = ""
    res1 = client.post("/formatos-montacargas", json=payload_falla)
    assert res1.status_code == 422

    # Lista visual incompleta
    payload_incompleto = _payload_valido()
    payload_incompleto["inspeccion_visual"].pop()
    res2 = client.post("/formatos-montacargas", json=payload_incompleto)
    assert res2.status_code == 422

    # Revisión en REP sin comentarios
    payload_sin_com = _payload_valido()
    payload_sin_com["revision_comentarios"] = ""
    res3 = client.post("/formatos-montacargas", json=payload_sin_com)
    assert res3.status_code == 422


def test_listar_actualizar_eliminar_y_pdf_montacargas(client):
    res = client.post("/formatos-montacargas", json=_payload_valido(folio="0202"))
    assert res.status_code == 201
    fmt_id = res.json()["id"]

    lista = client.get("/formatos-montacargas")
    assert lista.status_code == 200
    assert len(lista.json()) == 1
    assert lista.json()[0]["total_circulos"] == 2

    pdf_res = client.get(f"/formatos-montacargas/{fmt_id}/pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert 'filename="Formato Preventivo Montacargas 0202.pdf"' in pdf_res.headers["content-disposition"]
    assert pdf_res.content.startswith(b"%PDF-")

    upd_payload = _payload_valido(folio="0205")
    upd_payload["recibio"] = "CARLOS"
    upd = client.put(f"/formatos-montacargas/{fmt_id}", json=upd_payload)
    assert upd.status_code == 200
    assert upd.json()["recibio"] == "CARLOS"
    assert upd.json()["titulo_documento"] == "Formato Preventivo Montacargas 0205"

    del_res = client.delete(f"/formatos-montacargas/{fmt_id}")
    assert del_res.status_code == 200
    assert client.get(f"/formatos-montacargas/{fmt_id}").status_code == 404


def test_purgar_usuario_test_elimina_formatos_montacargas(db_session):
    usuario_test = db_session.query(Usuario).filter(Usuario.id == 2).first()

    def override_get_db():
        yield db_session

    def override_user_test():
        return usuario_test

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_user_test

    with TestClient(app) as c:
        res = c.post("/formatos-montacargas", json=_payload_valido(cliente_id=2, folio="0202"))
        assert res.status_code == 201

    app.dependency_overrides.clear()

    assert db_session.query(FormatoMontacargas).filter(FormatoMontacargas.es_test == True).count() == 1
    assert purgar_usuario_test(db_session, usuario_test.id) is True
    assert db_session.query(FormatoMontacargas).filter(FormatoMontacargas.es_test == True).count() == 0


def test_guardar_activo_parcial_finalizar_y_visibilidad_admin(db_session):
    empleado = db_session.query(Usuario).filter(Usuario.id == 1).first()
    otro_empleado = Usuario(
        id=3,
        email="otro@mancore.mx",
        nombre="OTRO TECNICO",
        rol="EMPLEADO",
        activo=True,
        es_test=False,
    )
    admin = Usuario(
        id=4,
        email="admin@mancore.mx",
        nombre="ADMIN MANCORE",
        rol="ADMIN",
        activo=True,
        es_test=False,
    )
    db_session.add_all([otro_empleado, admin])
    db_session.commit()

    current_user = {"user": empleado}

    def override_get_db():
        yield db_session

    def override_current_user():
        return current_user["user"]

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_current_user

    with TestClient(app) as c:
        # 1. Empleado guarda formato ACTIVO incompleto (sin cliente ni pasos completos)
        res_activo = c.post(
            "/formatos-montacargas",
            json={
                "estado": "ACTIVO",
                "folio": "",
                "unidad": "#13 ELÉCTRICO",
                "inspeccion_visual": [
                    {"item": "Cabina", "codigo": "OK", "observaciones": None}
                ],
            },
        )
        assert res_activo.status_code == 201, res_activo.text
        activo_data = res_activo.json()
        assert activo_data["estado"] == "ACTIVO"
        assert activo_data["pasos_completados"] == 0
        activo_id = activo_data["id"]

        # 2. No permite PDF mientras está ACTIVO
        pdf_res = c.get(f"/formatos-montacargas/{activo_id}/pdf")
        assert pdf_res.status_code == 400

        # 3. No permite finalizar si sigue incompleto
        bad_fin = c.put(
            f"/formatos-montacargas/{activo_id}",
            json={
                "estado": "FINALIZADO",
                "folio": "0202",
                "unidad": "#13 ELÉCTRICO",
            },
        )
        assert bad_fin.status_code == 422

        # 4. Otro empleado NO ve el ACTIVO de otro compañero
        current_user["user"] = otro_empleado
        res_otro = c.get("/formatos-montacargas")
        assert res_otro.status_code == 200
        assert len(res_otro.json()) == 0

        # 5. Admin SÍ ve el ACTIVO actualmente en curso del empleado
        current_user["user"] = admin
        res_admin = c.get("/formatos-montacargas")
        assert res_admin.status_code == 200
        assert len(res_admin.json()) == 1
        assert res_admin.json()[0]["id"] == activo_id
        assert res_admin.json()[0]["estado"] == "ACTIVO"

        # 6. Empleado completa todo y finaliza
        current_user["user"] = empleado
        payload_final = _payload_valido(folio="0202")
        payload_final["estado"] = "FINALIZADO"
        res_fin = c.put(f"/formatos-montacargas/{activo_id}", json=payload_final)
        assert res_fin.status_code == 200, res_fin.text
        assert res_fin.json()["estado"] == "FINALIZADO"
        assert res_fin.json()["pasos_completados"] == 5

        # 7. Ahora sí genera PDF
        pdf_ok = c.get(f"/formatos-montacargas/{activo_id}/pdf")
        assert pdf_ok.status_code == 200
        assert pdf_ok.content.startswith(b"%PDF-")

    app.dependency_overrides.clear()
