"""Tests de las funciones puras de chat_agentes.orquestador (hooks, plan y contratos)."""

import asyncio
from graphlib import CycleError
from pathlib import Path
from typing import Any

import pytest

from chat_agentes.orquestador import (
    ISSUES_DEMO,
    Ejecucion,
    a_slug,
    contrato_a_markdown,
    fuera_de_carpeta,
    hooks_de_ejecucion,
    leer_tabla_tareas,
    numerar_contratos,
)


def decision_previa(ejecucion: Ejecucion, herramienta: str, entrada: dict[str, str]) -> dict[str, Any]:
    """Lo que responde el hook PreToolUse de la ejecución ante una llamada a herramienta."""
    antes = hooks_de_ejecucion(ejecucion)["PreToolUse"][0].hooks[0]
    return asyncio.run(antes({"tool_name": herramienta, "tool_input": entrada}, None, None))


def es_denegada(respuesta: dict[str, Any]) -> bool:
    return respuesta.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


# ---------------------------------------------------------------- confinamiento de carpeta
@pytest.mark.parametrize(
    ("herramienta", "entrada", "esperado"),
    [
        ("Read", {"file_path": "src/app.py"}, ""),
        ("Read", {"file_path": "../.env"}, "../.env"),
        ("Bash", {"command": "cat /etc/passwd"}, "/etc/passwd"),
        ("Bash", {"command": "ls ~/secretos"}, "~/secretos"),
        ("Bash", {"command": "grep '/etc/passwd' notas.txt"}, ""),
        ("Bash", {"command": "make > /dev/null"}, ""),
    ],
)
def test_fuera_de_carpeta(tmp_path: Path, herramienta: str, entrada: dict[str, str], esperado: str) -> None:
    assert fuera_de_carpeta(herramienta, entrada, str(tmp_path)) == esperado


# ---------------------------------------------------------------- hooks
def test_hook_bloquea_rm(tmp_path: Path) -> None:
    ejecucion = Ejecucion(1, "general", "borra", carpeta=str(tmp_path))
    respuesta = decision_previa(ejecucion, "Bash", {"command": "rm -rf datos/"})
    assert es_denegada(respuesta)
    assert ejecucion.bloqueos == 1
    assert ejecucion.eventos[-1]["tipo"] == "bloqueo"


def test_hook_deja_pasar_mv(tmp_path: Path) -> None:
    ejecucion = Ejecucion(1, "general", "mueve", carpeta=str(tmp_path))
    respuesta = decision_previa(ejecucion, "Bash", {"command": "mkdir -p papelera && mv datos papelera/"})
    assert respuesta == {}
    assert ejecucion.bloqueos == 0


def test_hook_bloquea_escritura_fuera_de_contrato(tmp_path: Path) -> None:
    ejecucion = Ejecucion(1, "worker", "contrato", carpeta=str(tmp_path), permitidos=["src/a.py"])
    fuera = decision_previa(ejecucion, "Write", {"file_path": str(tmp_path / "src/b.py")})
    dentro = decision_previa(ejecucion, "Write", {"file_path": str(tmp_path / "src/a.py")})
    assert es_denegada(fuera)
    assert dentro == {}
    assert ejecucion.eventos[0]["tipo"] == "contrato"


# ---------------------------------------------------------------- plan semilla y contratos
def test_a_slug_quita_tildes_y_limita_a_cuatro_palabras() -> None:
    assert a_slug("Agregación por proveedor") == "agregacion-por-proveedor"
    assert a_slug("Endpoint GET /informes/proveedores completo") == "endpoint-get-informes-proveedores"


def test_leer_tabla_tareas_de_la_issue_de_ejemplo() -> None:
    filas = leer_tabla_tareas(ISSUES_DEMO[0]["cuerpo"])
    assert [fila["titulo"] for fila in filas] == [
        "Agregación por proveedor",
        "Maestro de proveedores completo",
        "Endpoint GET /informes/proveedores",
        "Documentación del endpoint",
    ]
    assert [fila["depende_de"] for fila in filas] == [[], [], [1, 2], [3]]
    assert filas[3]["effort"] == "low"
    assert filas[0]["ficheros"] == ["src/ebis_facturas_api/agregados.py", "tests/test_agregados.py"]


def test_leer_tabla_tareas_sin_tabla() -> None:
    assert leer_tabla_tareas("## Objetivo\nNada que repartir.") == []


def contrato(depende_de: list[int]) -> dict[str, Any]:
    return {"titulo": "t", "slug": "t", "effort": "low", "depende_de": depende_de, "ficheros": ["README.md"]}


def test_numerar_contratos_da_ids_y_dependencias() -> None:
    contratos = numerar_contratos(7, {"contratos": [contrato([]), contrato([1])]})
    assert [c["id"] for c in contratos] == ["I7-01", "I7-02"]
    assert contratos[1]["depende_de"] == ["I7-01"]


def test_numerar_contratos_rechaza_ciclos() -> None:
    with pytest.raises(CycleError):
        numerar_contratos(1, {"contratos": [contrato([2]), contrato([1])]})


def test_contrato_a_markdown_con_reintento() -> None:
    datos = {
        "id": "I1-02", "titulo": "Ruta", "effort": "medium", "objetivo": "o",
        "ficheros": ["src/a.py", "tests/test_a.py"], "contexto": [], "contratos_pegados": "",
        "especificacion": "e", "tests": ["tests/test_a.py"], "hecho_cuando": "h",
    }
    texto = contrato_a_markdown(datos, "GATE: FAIL (ruff)")
    assert texto.startswith("# TASK-I1-02: Ruta\neffort: medium")
    assert "scripts/gate.sh --tests tests/test_a.py src/a.py tests/test_a.py" in texto
    assert "## Previous attempt failed" in texto
