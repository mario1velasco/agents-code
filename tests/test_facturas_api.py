"""Tests de las rutas HTTP de facturas_api.main.

Usan la clave por defecto: no se define FACTURAS_API_KEY.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

CLAVE = {"X-API-Key": "facturas-demo-2026"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("FACTURAS_DB", str(tmp_path / "test.db"))
    from facturas_api.main import app

    with TestClient(app) as cliente:
        yield cliente


def datos_factura(numero: str = "F-2026-0147", total: float = 508.2, estado: str = "OK") -> dict[str, Any]:
    return {"numero": numero, "proveedor": "Suministros Levante SL", "cif": "B12345678", "fecha": "26/11/2026",
            "base": 420.0, "iva": 88.2, "total": total, "estado": estado}


def test_health_no_pide_clave(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.parametrize("cabeceras", [{}, {"X-API-Key": "otra"}])
def test_sin_clave_valida_401(client: TestClient, cabeceras: dict[str, str]) -> None:
    assert client.get("/facturas", headers=cabeceras).status_code == 401


def test_validar_sugiere_estado_sin_guardar(client: TestClient) -> None:
    datos = datos_factura()
    del datos["estado"]
    respuesta = client.post("/facturas/validar", json=datos, headers=CLAVE).json()
    assert respuesta["estado_sugerido"] == "OK"
    assert client.get("/facturas", headers=CLAVE).json() == []


def test_registrar_201_y_reenviar_200(client: TestClient) -> None:
    assert client.post("/facturas", json=datos_factura(), headers=CLAVE).status_code == 201
    assert client.post("/facturas", json=datos_factura(), headers=CLAVE).status_code == 200
    factura = client.get("/facturas/F-2026-0147", headers=CLAVE).json()
    assert factura["fecha"] == "2026-11-26" and factura["total"] == 508.2


def test_json_que_no_cumple_el_modelo_422(client: TestClient) -> None:
    datos = datos_factura()
    datos["fecha"] = "26-11-2026"
    assert client.post("/facturas", json=datos, headers=CLAVE).status_code == 422


def test_factura_inexistente_404(client: TestClient) -> None:
    assert client.get("/facturas/NO-EXISTE", headers=CLAVE).status_code == 404


def test_resumen_por_estado(client: TestClient) -> None:
    client.post("/facturas", json=datos_factura("F-1", estado="OK"), headers=CLAVE)
    client.post("/facturas", json=datos_factura("F-2", estado="revisar"), headers=CLAVE)
    resumen = client.get("/facturas/resumen", headers=CLAVE).json()
    assert resumen["num_facturas"] == 2
    assert resumen["por_estado"] == {"OK": 1, "revisar": 1}
    assert resumen["importe_total"] == 1016.4


def test_proveedor_del_maestro(client: TestClient) -> None:
    assert client.get("/proveedores/b12345678", headers=CLAVE).json()["nombre"] == "Suministros Levante SL"
    assert client.get("/proveedores/B00000000", headers=CLAVE).status_code == 404


def test_vaciar_facturas(client: TestClient) -> None:
    client.post("/facturas", json=datos_factura(), headers=CLAVE)
    assert client.delete("/facturas", headers=CLAVE).json() == {"borradas": 1}
