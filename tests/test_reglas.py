"""Tests de las reglas de negocio de facturas_api.reglas."""

from datetime import date
from decimal import Decimal

import pytest

from facturas_api.models import Estado, FacturaBase, Proveedor
from facturas_api.reglas import formato_cif_valido, validar

LEVANTE = Proveedor(cif="B12345678", nombre="Suministros Levante SL", email="f@levante.example", homologado=True)
NORTE = Proveedor(cif="B99887766", nombre="Consultoría Norte SL", email="c@norte.example", homologado=False)


def factura(base: str = "100", iva: str = "21", total: str = "121", cif: str = "B12345678") -> FacturaBase:
    return FacturaBase(numero="F-1", proveedor="Proveedor", cif=cif, fecha=date(2026, 11, 26),
                       base=Decimal(base), iva=Decimal(iva), total=Decimal(total))


@pytest.mark.parametrize(
    ("cif", "valido"),
    [
        ("B12345678", True),
        ("A1122334J", True),      # carácter de control en letra
        ("B1234567", False),      # corto
        ("X12345678", False),     # letra inicial que no es de sociedad
        ("B12A45678", False),     # letra en medio de los dígitos
        ("", False),
    ],
)
def test_formato_cif_valido(cif: str, valido: bool) -> None:
    assert formato_cif_valido(cif) is valido


def test_factura_correcta_de_proveedor_homologado_es_ok() -> None:
    resultado = validar(factura(), LEVANTE)
    assert resultado.valida
    assert resultado.estado_sugerido == Estado.OK
    assert resultado.errores == [] and resultado.avisos == []


def test_importes_que_no_cuadran_se_rechazan() -> None:
    resultado = validar(factura(total="130"), LEVANTE)
    assert not resultado.valida
    assert resultado.estado_sugerido == Estado.RECHAZAR


def test_redondeo_de_un_centimo_se_admite() -> None:
    assert validar(factura(base="100", iva="21", total="121.01"), LEVANTE).estado_sugerido == Estado.OK


def test_proveedor_fuera_del_maestro_se_revisa() -> None:
    resultado = validar(factura(cif="B11111111"), None)
    assert resultado.valida
    assert resultado.estado_sugerido == Estado.REVISAR
    assert "no está dado de alta" in resultado.avisos[0]


def test_proveedor_no_homologado_se_revisa() -> None:
    resultado = validar(factura(cif="B99887766"), NORTE)
    assert resultado.estado_sugerido == Estado.REVISAR
    assert "no está homologado" in resultado.avisos[0]


def test_factura_sin_cif_se_revisa() -> None:
    resultado = validar(factura(cif=""), None)
    assert resultado.avisos == ["La factura no trae CIF"]


def test_importe_alto_se_revisa() -> None:
    resultado = validar(factura(base="5000", iva="1050", total="6050"), LEVANTE)
    assert resultado.estado_sugerido == Estado.REVISAR
    assert "aprobación manual" in resultado.avisos[0]
