"""Tests de la persistencia en SQLite de facturas_api.db."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from facturas_api import db
from facturas_api.models import Estado, FacturaIn


@pytest.fixture(autouse=True)
def base_temporal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FACTURAS_DB", str(tmp_path / "test.db"))
    db.inicializar()


def factura(numero: str = "F-1", total: str = "121", estado: Estado = Estado.OK) -> FacturaIn:
    return FacturaIn(numero=numero, proveedor="Suministros Levante SL", cif="B12345678", fecha=date(2026, 11, 26),
                     base=Decimal("100"), iva=Decimal("21"), total=Decimal(total), estado=estado)


def test_guardar_es_idempotente() -> None:
    _, nueva = db.guardar(factura())
    actualizada, nueva_otra_vez = db.guardar(factura(total="122"))
    assert nueva and not nueva_otra_vez
    assert actualizada.total == Decimal("122")
    assert len(db.listar()) == 1


def test_obtener_devuelve_none_si_no_existe() -> None:
    assert db.obtener("NO-EXISTE") is None


def test_listar_filtra_por_estado() -> None:
    db.guardar(factura("F-1", estado=Estado.OK))
    db.guardar(factura("F-2", estado=Estado.REVISAR))
    assert [f.numero for f in db.listar("revisar")] == ["F-2"]


def test_borrar_todo_cuenta_las_borradas() -> None:
    db.guardar(factura("F-1"))
    db.guardar(factura("F-2"))
    assert db.borrar_todo() == 2
    assert db.listar() == []


def test_maestro_inicial_con_un_proveedor_sin_homologar() -> None:
    norte = db.proveedor("b99887766")      # el CIF se busca en mayúsculas
    assert norte is not None and norte.homologado is False
    assert db.proveedor("B00000000") is None
