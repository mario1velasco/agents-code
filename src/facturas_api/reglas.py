"""Reglas de negocio de una factura. Funciones puras: no tocan la base de datos."""

from decimal import Decimal

from .models import Estado, FacturaBase, Proveedor, Validacion

LETRAS_CIF = "ABCDEFGHJNPQRSUVW"        # letra inicial: el tipo de sociedad
TOLERANCIA = Decimal("0.01")            # redondeo admitido entre base + IVA y total
IMPORTE_REVISION = Decimal("5000")      # a partir de aquí, la factura la aprueba una persona


def formato_cif_valido(cif: str) -> bool:
    """Una letra de tipo de sociedad, 7 dígitos y un carácter de control (dígito o letra)."""
    return (
        len(cif) == 9
        and cif[0] in LETRAS_CIF
        and cif[1:8].isdigit()
        and cif[8].isascii()
        and cif[8].isalnum()
    )


def validar(factura: FacturaBase, proveedor: Proveedor | None) -> Validacion:
    """Aplica las cuatro reglas y sugiere un estado.

    Errores (la factura se rechaza):
      1. base + IVA no coincide con el total.
    Avisos (la factura se revisa a mano):
      2. el CIF falta o no tiene formato válido;
      3. el proveedor no está en el maestro o no está homologado;
      4. el total es de IMPORTE_REVISION o más.

    Args:
        factura: la factura que se quiere registrar.
        proveedor: su ficha en el maestro de proveedores, o None si el CIF no está dado de alta.
    """
    errores: list[str] = []
    avisos: list[str] = []
    if abs(factura.base + factura.iva - factura.total) > TOLERANCIA:
        errores.append(f"base + IVA ({factura.base + factura.iva}) no coincide con el total ({factura.total})")
    if not factura.cif:
        avisos.append("La factura no trae CIF")
    elif not formato_cif_valido(factura.cif):
        avisos.append(f"El CIF {factura.cif} no tiene un formato válido")
    if factura.cif and proveedor is None:
        avisos.append(f"El proveedor {factura.cif} no está dado de alta en el maestro")
    elif proveedor is not None and not proveedor.homologado:
        avisos.append(f"El proveedor {proveedor.nombre} no está homologado")
    if factura.total >= IMPORTE_REVISION:
        avisos.append(f"Importe de {factura.total} €: necesita aprobación manual")
    estado = Estado.RECHAZAR if errores else Estado.REVISAR if avisos else Estado.OK
    return Validacion(valida=not errores, estado_sugerido=estado, errores=errores, avisos=avisos)
