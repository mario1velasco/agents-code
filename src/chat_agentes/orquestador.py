#!/usr/bin/env python3
"""chat_agentes/orquestador.py · Chat Agentes: un panel web para orquestar agentes con el Claude Agent SDK.

Copia de EBIS Agents (sdk/ebis_agents.py) con nombres más claros. El original está en el historial de git:
commit d1c1416, carpeta example/.
El comportamiento es el mismo; las claves del JSON que lee el panel (web/panel.html) no cambian.

Qué enseña, en este orden:
  1. ClaudeSDKClient abre una sesión por agente: se puede parar (interrupt) y
     continuar con otro mensaje sobre el mismo contexto. ResultMessage trae el coste.
  2. Hooks como funciones de Python (PreToolUse y PostToolUse):
     - el panel ve cada herramienta en cuanto el agente la pide (monitorizar);
     - un control de seguridad impide cualquier `rm` (decidir).
  3. Un semáforo de asyncio: como mucho N agentes trabajando a la vez.
  4. Subagentes: los hooks SubagentStart y SubagentStop, y el agent_id que traen
     los hooks de herramientas, cuelgan cada subagente de su agente principal.
  5. Una issue como una wave del flujo «planes + oleadas» (reglas/): el Planificador
     escribe los contratos, los workers los ejecutan con despacho continuo (máx. 4)
     y el código verifica cada uno (ficheros + gate) y hace un commit por tarea.

La carpeta de trabajo es obligatoria: los agentes no leen ni escriben fuera de --repo.

Uso (desde la raíz del proyecto; lo normal es ./scripts/chat_agentes.sh, que crea un worktree):
    uv run chat-agentes --repo ../otro-repo --mock      simulación: sin modelo ni red
    uv run chat-agentes --repo ../otro-repo             agentes reales sobre ../otro-repo/
    uv run chat-agentes --repo ../otro-repo --mock --concurrencia 2
Después, abrir http://localhost:8000
"""
import argparse
import asyncio
import itertools
import json
import random
import re
import subprocess
import time
import unicodedata
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, field
from graphlib import TopologicalSorter
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

# ---------------------------------------------------------------- 1. Roles: qué sabe hacer cada agente
SOLO_LECTURA = ["Read", "Grep", "Glob"]
ROLES = {
    "revisor-seguridad": ("Revisa la seguridad: autenticación, secretos, validación de entradas y borrados.", SOLO_LECTURA),
    "revisor-tests": ("Revisa los tests: qué rutas y reglas de negocio quedan sin cubrir.", SOLO_LECTURA),
    "revisor-rendimiento": ("Revisa el rendimiento: consultas a SQLite, índices y paginación.", SOLO_LECTURA),
    "revisor-docs": ("Revisa la documentación: README y docstrings frente al código.", SOLO_LECTURA),
    "general": ("Resuelve la tarea que te pidan sobre este repositorio. Si te piden explorar o investigar, "
                "delega en subagentes Explore. Puedes usar las skills del repositorio (.claude/skills/): si el "
                "mensaje empieza por /nombre, es esa skill (por ejemplo /plan, el Arquitecto).",
                SOLO_LECTURA + ["Bash", "Write", "Edit", "Agent", "Skill"]),
    # Estos dos los lanza el panel al trabajar una issue (sección 8), no aparecen en el desplegable de agentes.
    # Son los roles de reglas/: el Planificador (/oleada) y el subagente worker.
    "planificador": ("Eres el Planificador. La issue es el plan semilla del Arquitecto. Si trae la tabla «Diseño y "
                     "tareas», escribe exactamente un contrato por fila, en ese orden y con sus ficheros, effort y "
                     "dependencias: no rediseñas. Tu trabajo es leer el código solo para pegar en cada contrato las firmas, "
                     "imports y patrones que necesita, y escribir su especificación verificable y sus tests. Si la issue "
                     "no trae tabla, diseñas tú los contratos: con haiku, 1-2 ficheros más su test y menos de 20k tokens "
                     "de contexto; los que van a la vez, con ficheros disjuntos; un recurso único (pyproject.toml) lo toca "
                     "un solo contrato; dependencia solo si hay un input real; effort low (mecánico), medium (lógica nueva "
                     "con spec y tests) o high (casos límite). Cada contrato es autosuficiente. No modificas nada.",
                     SOLO_LECTURA),
    "worker": ("Ejecutas un contrato y nada más. Lee tu contrato y solo los ficheros que lista; no explores el "
               "repositorio. Implementa la especificación tocando solo los ficheros permitidos. Ejecuta su gate; si "
               "falla, arregla la causa y repítelo: nunca noqa, type: ignore ni casts, y nunca debilites un test. Si "
               "necesitas un fichero que no está en la lista, para y responde BLOCKED. No hagas commit, stash, rama ni "
               "push. Responde solo con el bloque:\nSTATUS: SUCCESS | BLOCKED\nFILES_CHANGED: [rutas]\n"
               "GATE: PASS | FAIL (última línea de la salida)\nNOTES: <una línea>",
               ["Read", "Edit", "Write", "Bash", "Grep", "Glob"]),
}
MODELO_POR_ROL = {"planificador": "sonnet", "worker": "haiku"}                    # el resto, el de --modelo
ROLES_INTERNOS = {"planificador", "worker"}
NOMBRES_ROLES = {"revisor-seguridad": "Seguridad", "revisor-tests": "Tests", "revisor-rendimiento": "Rendimiento",
           "revisor-docs": "Documentación", "general": "General", "planificador": "Planificador", "worker": "Worker"}
ENCARGOS_AUDITORIA = {                       # lo que le pedimos a cada revisor en «Auditoría del repositorio»
    "revisor-seguridad": "Revisa la seguridad del repositorio: autenticación, secretos y validación de entradas.",
    "revisor-tests": "¿Qué rutas y reglas de negocio se quedan sin tests?",
    "revisor-rendimiento": "Revisa las consultas a SQLite: índices, paginación y consultas repetidas.",
    "revisor-docs": "Comprueba que el README y los docstrings dicen lo mismo que el código.",
}
FORMATO_RESPUESTA = "Responde en español, en un máximo de 5 puntos, cada uno con fichero:línea."


# ---------------------------------------------------------------- 1b. Cuentas: cada agente arranca Claude Code con una
# «Personal» es la real: la sesión de Claude Code de esta máquina (la de tu /login), sin tocar el entorno.
# «Trabajo» y «API» son de demostración: en el panel salen desactivadas y solo la rotación de --mock las usa.
# Para una segunda cuenta de verdad: env={"CLAUDE_CONFIG_DIR": "~/.claude-trabajo"} y /login una vez en esa carpeta.
CUENTAS = {
    "personal": {"nombre": "Personal", "detalle": "Tu sesión de Claude Code", "color": "#7A5BA6", "tipo": "suscripcion",
                 "env": {}, "real": True, "uso": None, "limite_mock": 250_000},
    "trabajo": {"nombre": "Trabajo", "detalle": "Suscripción Team", "color": "#3298B3", "tipo": "suscripcion",
                "env": {}, "real": False, "uso": 0.34, "limite_mock": 600_000},
    "api": {"nombre": "API", "detalle": "API key · pago por uso", "color": "#2E9E6B", "tipo": "api",
            "env": {}, "real": False, "uso": None, "limite_mock": None},
}
LIMITE_ROTACION = 0.90              # al pasar del 90 % de la ventana de 5 h, los nuevos agentes usan la siguiente
ROTACION = {"activo": True}


def estimar_uso(cuenta: str, tokens: int) -> None:
    """Cuentas de demostración (y la real en --mock): el consumo sube con los tokens."""
    datos_cuenta = CUENTAS[cuenta]
    if datos_cuenta["tipo"] == "suscripcion" and (not datos_cuenta["real"] or ARGS.mock):
        datos_cuenta["uso"] = min(0.98, (datos_cuenta["uso"] or 0) + tokens / datos_cuenta["limite_mock"])


def elegir_cuenta(pedida: str) -> str:
    """Con agentes reales solo se usa la cuenta real; la rotación entre cuentas se ve en --mock."""
    if not ARGS.mock:
        return "personal"
    if pedida in CUENTAS and CUENTAS[pedida]["real"]:
        return pedida
    for clave, datos_cuenta in CUENTAS.items():                                      # en orden: personal → trabajo → API
        if datos_cuenta["uso"] is None or datos_cuenta["uso"] < LIMITE_ROTACION or not ROTACION["activo"]:
            return clave
    return "api"


# ---------------------------------------------------------------- 2. Lo que el panel sabe de cada ejecución
@dataclass
class Ejecucion:
    id: int
    rol: str
    encargo: str
    grupo: str = ""                 # p. ej. «Issue #3»: el panel agrupa por este campo
    subgrupo: str = ""              # p. ej. «Oleada 1», dentro del grupo
    padre: int = 0                  # subagentes: el id del agente que lo lanzó
    cuenta: str = "trabajo"         # con qué credencial arranca su Claude Code
    estado: str = "en cola"             # en cola → trabajando → esperando (admite «Continuar») → cerrado | error
                                    # subagentes: trabajando → hecho (devuelve su informe al padre)
    herramienta: str = ""           # la que está usando ahora (la pone el hook)
    tools: int = 0
    bloqueos: int = 0
    tok_in: int = 0
    tok_out: int = 0
    usd: float = 0.0
    seg: float = 0.0
    informe: str = ""
    eventos: list = field(default_factory=list)
    t0: float = 0.0
    turnos: int = 0                 # mensajes que le hemos mandado
    t_turno: float = 0.0
    etiqueta: str = ""              # p. ej. «Worker · I1-01»
    modelo: str = ""
    effort: str = ""                # worker: el del contrato (low | medium | high)
    carpeta: str = ""               # issues: su worktree (si no, --repo). El hook no le deja salir de ahí
    permitidos: list = field(default_factory=list)   # worker: los únicos ficheros que puede escribir
    plan: dict = field(default_factory=dict)          # planificador: los contratos en JSON
    chat: list = field(default_factory=list)          # la conversación: [{pregunta, respuesta, n0, n1}] por mensaje
    nev: int = 0                                      # eventos anotados (n0 y n1 apuntan aquí)

    def anotar(self, tipo: str, texto: str) -> None:
        self.eventos.append({"n": self.nev, "t": round(time.monotonic() - self.t0, 1) if self.t0 else 0, "tipo": tipo, "texto": texto})
        self.nev += 1
        del self.eventos[:-80]      # el panel solo enseña las 80 últimas


EJECUCIONES: dict[int, Ejecucion] = {}
BUZON: dict[int, asyncio.Queue] = {}     # mensajes pendientes para cada sesión («Continuar»)
SESION_SDK: dict[int, object] = {}          # la sesión viva de cada agente, para poder pararla
PARADAS_PEDIDAS: set[int] = set()                  # solo --mock: peticiones de parada
ESPERA_MAX_SEGUNDOS = 600                         # segundos que una sesión espera un «Continuar» antes de cerrarse
CONTADOR_IDS = itertools.count(1)


def resumir_herramienta(tool: str, entrada: dict) -> str:
    detalle = (entrada.get("command") or entrada.get("file_path") or entrada.get("pattern")
               or entrada.get("skill") or entrada.get("description") or "")
    return f"{tool} {str(detalle)[:60]}"


# ---------------------------------------------------------------- 3. Hooks: funciones de Python
def fuera_de_carpeta(tool: str, entrada: dict, carpeta: str) -> str:
    """La ruta que se sale de la carpeta de trabajo, o "" si todo queda dentro."""
    base = Path(carpeta)
    if tool == "Bash":                                                    # rutas absolutas, ~ y ..
        sin_patrones = re.sub(r"'[^']*'", "''", entrada.get("command", ""))    # 'texto' entre comillas simples: patrones
        candidatas = re.findall(r"(?:^|[\s=;&|<>\"(])((?:/|~|\.\.)[^\s;&|<>'\")]*)", sin_patrones)
    else:
        candidatas = [entrada.get(clave, "") for clave in ("file_path", "path", "notebook_path")]
    for ruta in filter(None, candidatas):
        if ruta == "/dev/null":
            continue
        destino = (base / Path(ruta).expanduser()).resolve()                # si es absoluta, base / ruta = ruta
        if not destino.is_relative_to(base):
            return ruta
    return ""


def denegar(motivo: str) -> dict:
    return {"hookSpecificOutput": {                                       # = salir con 2 en un script
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": motivo}}


def hooks_de_ejecucion(ejecucion: Ejecucion) -> dict:
    """Los hooks de una ejecución. Claude Code los llama antes y después de cada herramienta,
    y al arrancar y terminar cada subagente que lance este agente."""
    hijos: dict[str, Ejecucion] = {}                                      # agent_id → la fila del subagente
    pedidos: list[dict] = []                                              # llamadas a Agent aún sin arrancar

    def ejecucion_de(entrada) -> Ejecucion:                                      # agent_id solo viene desde un subagente
        return hijos.get(entrada.get("agent_id"), ejecucion)

    async def antes_de_herramienta(entrada, tool_use_id, contexto):                      # PreToolUse
        actual, tool, datos = ejecucion_de(entrada), entrada["tool_name"], entrada["tool_input"]
        actual.herramienta = resumir_herramienta(tool, datos)
        if tool == "Bash" and re.search(r"(^|[;&|\s])rm\s", datos.get("command", "") + " "):
            actual.bloqueos += 1
            actual.anotar("bloqueo", actual.herramienta)
            return denegar("Prohibido borrar con rm: mueve los ficheros a papelera/ con mv.")
        ruta = fuera_de_carpeta(tool, datos, actual.carpeta or ARGS.repo)
        if ruta:                                                          # confinado a la carpeta de trabajo
            actual.bloqueos += 1
            actual.anotar("carpeta", f"{tool} {ruta}")
            return denegar(f"Fuera de la carpeta de trabajo: solo puedes usar rutas dentro de {actual.carpeta or ARGS.repo}.")
        destino = datos.get("file_path", "")
        if actual.permitidos and tool in ("Write", "Edit") and not any(destino.endswith(permitido) for permitido in actual.permitidos):
            actual.bloqueos += 1                                               # fuera del contrato de la subtarea
            actual.anotar("contrato", actual.herramienta)
            return denegar(f"Fuera de contrato: solo puedes tocar {', '.join(actual.permitidos)}.")
        if tool in ("Agent", "Task"):                                     # va a lanzar un subagente
            pedidos.append(datos)
            actual.anotar("subagente", f"{datos.get('subagent_type', 'general-purpose')} · {datos.get('description', '')}")
        else:
            actual.anotar("tool", actual.herramienta)
        return {}                                                         # {} = no opina, sigue

    async def despues_de_herramienta(entrada, tool_use_id, contexto):                    # PostToolUse
        actual = ejecucion_de(entrada)
        actual.tools += 1
        actual.herramienta = ""
        return {}

    async def al_arrancar_subagente(entrada, tool_use_id, contexto):                    # SubagentStart
        tipo = entrada["agent_type"]
        pedido = next((llamada for llamada in pedidos if llamada.get("subagent_type", "general-purpose") == tipo), pedidos[0] if pedidos else {})
        if pedido:
            pedidos.remove(pedido)
        subagente = Ejecucion(next(CONTADOR_IDS), ejecucion.rol, pedido.get("prompt", ""), ejecucion.grupo, subgrupo=ejecucion.subgrupo, padre=ejecucion.id, carpeta=ejecucion.carpeta,
                      cuenta=ejecucion.cuenta, estado="trabajando", etiqueta=f"Subagente · {tipo}",
                      modelo=pedido.get("model") or ("haiku" if tipo == "Explore" else ejecucion.modelo),   # Explore usa Haiku
                      t0=time.monotonic(), t_turno=time.monotonic())
        hijos[entrada["agent_id"]] = EJECUCIONES[subagente.id] = subagente
        subagente.chat.append({"pregunta": subagente.encargo or pedido.get("description", ""), "respuesta": "", "n0": subagente.nev, "n1": None})
        subagente.anotar("mensaje", pedido.get("description", "") or subagente.encargo[:80])
        return {}

    async def al_terminar_subagente(entrada, tool_use_id, contexto):                    # SubagentStop
        subagente = hijos.get(entrada["agent_id"])
        if subagente:
            subagente.estado, subagente.herramienta, subagente.seg = "hecho", "", time.monotonic() - subagente.t0
            subagente.informe = entrada.get("last_assistant_message", "")
            subagente.anotar("fin", f"Informe entregado a #{ejecucion.id}")
            if subagente.chat:
                subagente.chat[-1].update(respuesta=subagente.informe, n1=subagente.nev)
            ejecucion.anotar("informe", f"#{subagente.id} {subagente.etiqueta.split(' · ')[-1]} ha terminado")
        return {}

    from claude_agent_sdk import HookMatcher
    return {"PreToolUse": [HookMatcher(hooks=[antes_de_herramienta])], "PostToolUse": [HookMatcher(hooks=[despues_de_herramienta])],
            "SubagentStart": [HookMatcher(hooks=[al_arrancar_subagente])], "SubagentStop": [HookMatcher(hooks=[al_terminar_subagente])]}


# ---------------------------------------------------------------- 4. Un agente real: ClaudeSDKClient
def opciones_sdk(ejecucion: Ejecucion, args):
    from claude_agent_sdk import ClaudeAgentOptions
    papel, tools = ROLES[ejecucion.rol]
    return ClaudeAgentOptions(
        system_prompt=papel if ejecucion.rol in ROLES_INTERNOS else f"{papel} {FORMATO_RESPUESTA}",
        tools=tools, allowed_tools=tools, permission_mode="dontAsk",
        cwd=ejecucion.carpeta or args.repo, model=ejecucion.modelo,                       # issues: el worktree de la issue
        hooks=hooks_de_ejecucion(ejecucion),                                                # aquí entran los hooks
        env=CUENTAS[ejecucion.cuenta]["env"],                                     # y aquí, la cuenta
        max_turns=25, max_budget_usd=1.00,
        **({"output_format": {"type": "json_schema", "schema": ESQUEMA_CONTRATOS}} if ejecucion.rol == "planificador" else {}),
        **({"effort": ejecucion.effort} if ejecucion.effort else {}),                     # el del contrato
        **({"skills": "all"} if ejecucion.rol == "general" else {}),          # las skills del repo (.claude/skills/): /plan…
    )


def leer_limites_uso(info) -> None:
    """RateLimitEvent: uso de las ventanas de 5 h y 7 días de la suscripción con la que corre Claude Code."""
    real = CUENTAS["personal"]
    ventanas = info.raw.get("unifiedWindows", {})                         # {"five_hour": {...}, "seven_day": {...}}
    cinco_h, semana = ventanas.get("five_hour", {}), ventanas.get("seven_day", {})
    if "utilization" in cinco_h:
        real["uso"], real["reinicio"] = cinco_h["utilization"], cinco_h.get("resetsAt")
    if "utilization" in semana:
        real["semana"] = semana["utilization"]
    if info.status == "rejected":
        real["uso"] = 1.0


async def leer_cuenta_real(cliente) -> None:
    """Claude Code dice al arrancar con qué está autenticado: suscripción (Pro, Max…) o API key."""
    info = (await cliente.get_server_info()) or {}
    cuenta = info.get("account") or {}
    if cuenta.get("subscriptionType"):
        CUENTAS["personal"]["detalle"] = cuenta["subscriptionType"].replace("Claude", "Suscripción")   # «Claude Max» → «Suscripción Max»
    elif cuenta.get("apiKeySource"):
        CUENTAS["personal"]["detalle"] = f"API key ({cuenta['apiKeySource']})"


async def turno_real(ejecucion: Ejecucion, cliente, mensaje: str) -> None:
    """Un mensaje a la sesión y su respuesta completa."""
    from claude_agent_sdk import AssistantMessage, RateLimitEvent, ResultMessage
    await cliente.query(mensaje)
    async for respuesta in cliente.receive_response():                           # termina con el ResultMessage
        if isinstance(respuesta, AssistantMessage) and isinstance(respuesta.usage, dict):
            nuevos = respuesta.usage.get("input_tokens", 0) + respuesta.usage.get("cache_read_input_tokens", 0)
            ejecucion.tok_in += nuevos
            estimar_uso(ejecucion.cuenta, nuevos)
            ejecucion.tok_out += respuesta.usage.get("output_tokens", 0)
        elif isinstance(respuesta, RateLimitEvent):                               # cuánto queda de la suscripción
            leer_limites_uso(respuesta.rate_limit_info)                               # llega con la 1.ª respuesta de la sesión
        elif isinstance(respuesta, ResultMessage):
            ejecucion.usd = respuesta.total_cost_usd or ejecucion.usd                             # coste acumulado de la sesión
            ejecucion.informe = respuesta.result or ejecucion.informe
            if ejecucion.rol == "planificador" and respuesta.structured_output:
                ejecucion.plan = respuesta.structured_output
                ejecucion.informe = resumen_contratos(ejecucion.plan)
            if respuesta.is_error:
                ejecucion.anotar("error", respuesta.subtype)


# ---------------------------------------------------------------- 5. Un agente simulado (--mock)
PASOS_SIMULADOS = {
    "revisor-seguridad": ["Glob src/**/*.py", "Read main.py", "Grep API_KEY", "Read db.py", "Grep execute(", "Grep DELETE"],
    "revisor-tests": ["Glob tests/*.py", "Read test_facturas_api.py", "Read main.py", "Grep @app\\.", "Grep def test_"],
    "revisor-rendimiento": ["Read db.py", "Grep SELECT", "Grep CREATE TABLE", "Read main.py", "Grep fetchall"],
    "revisor-docs": ["Read README.md", "Read main.py", "Grep description=", "Read pyproject.toml"],
    "general": ["Glob **/*", "Read README.md", "Grep TODO"],
    "planificador": ["Glob src/**/*.py", "Read README.md", "Read src/facturas_api/main.py",
                     "Read src/facturas_api/models.py", "Read src/facturas_api/db.py", "Read tests/test_facturas_api.py"],
}
PRECIO_POR_TOKEN = {"opus": (4e-6, 20e-6), "sonnet": (2e-6, 10e-6), "haiku": (0.1e-6, 0.5e-6)}   # USD por token (5.5)


def pasos_worker_simulado(ejecucion: Ejecucion, mensaje: str) -> list[str]:
    tarea = re.search(r"\.workflow/tasks/\S+\.md", mensaje)
    pasos = [f"Read {tarea.group(0) if tarea else 'contrato'}"] + [f"Read {fichero}" for fichero in ejecucion.permitidos if not fichero.startswith("tests/")]
    pasos += [f"Write {fichero}" for fichero in ejecucion.permitidos]
    if ejecucion.etiqueta.endswith("-03") and ejecucion.turnos == 1:                      # para ver el hook de contrato en la demo
        pasos.insert(-1, "Edit src/facturas_api/db.py")
    return pasos + ["Bash scripts/gate.sh " + " ".join(ejecucion.permitidos)]


async def turno_simulado(ejecucion: Ejecucion, args, mensaje: str) -> None:
    """Mismos eventos que uno real, y pasando por los mismos hooks."""
    hooks = hooks_de_ejecucion(ejecucion)
    antes_de_herramienta, despues_de_herramienta = hooks["PreToolUse"][0].hooks[0], hooks["PostToolUse"][0].hooks[0]
    if ejecucion.rol == "worker":
        pasos = pasos_worker_simulado(ejecucion, mensaje)
    else:
        pasos = list(PASOS_SIMULADOS[ejecucion.rol]) if ejecucion.turnos == 1 else ["Read main.py", "Grep def "]
    if re.search(r"\b(borra|elimina)\b", mensaje, re.I):                # para ver el bloqueo en el panel
        pasos += ["Bash rm -rf datos/", "Bash mkdir -p papelera && mv datos papelera/"]
    if re.search(r"\.\./|fuera de la carpeta", mensaje, re.I):            # para ver el confinamiento
        pasos.insert(1, "Read ../.env")
    if ejecucion.rol == "general" and mensaje.startswith("/plan"):               # la skill del Arquitecto
        pasos = pasos_plan_simulado(mensaje)
    elif ejecucion.rol == "general" and ejecucion.id in PLANES_SIMULADOS and PIDE_PUBLICAR.search(mensaje):   # «publícalo como issue»
        pasos = [f"Bash gh issue create --label funcionalidad --body-file plan/{PLANES_SIMULADOS[ejecucion.id][1]}.md"]
    delega = ejecucion.rol == "general" and re.search(r"subagente|explora|investiga", mensaje, re.I)
    if delega:                                                            # para ver la jerarquía en el panel
        pasos = pasos[:1]
        await subagentes_simulados(ejecucion, args, hooks)
    for paso in pasos:
        await asyncio.sleep(random.uniform(0.5, 1.3) / args.velocidad)
        if ejecucion.id in PARADAS_PEDIDAS:                                                 # simula interrupt()
            PARADAS_PEDIDAS.discard(ejecucion.id)
            ejecucion.anotar("parado", "")
            return
        tool, _, detalle = paso.partition(" ")
        clave = {"Bash": "command", "Grep": "pattern", "Glob": "pattern", "Skill": "skill"}.get(tool, "file_path")
        entrada = {"tool_name": tool, "tool_input": {clave: detalle}}
        if not await antes_de_herramienta(entrada, None, None):
            await asyncio.sleep(random.uniform(0.2, 0.5) / args.velocidad)
            await despues_de_herramienta(entrada, None, None)
        tokens = random.randint(2500, 6500)
        ejecucion.tok_in += tokens
        ejecucion.tok_out += random.randint(80, 320)
        estimar_uso(ejecucion.cuenta, tokens)
        entrada_m, salida_m = PRECIO_POR_TOKEN[ejecucion.modelo]                            # USD por token
        ejecucion.usd = ejecucion.tok_in * entrada_m + ejecucion.tok_out * salida_m
    await asyncio.sleep(1.0 / args.velocidad)
    if ejecucion.id in PARADAS_PEDIDAS:
        PARADAS_PEDIDAS.discard(ejecucion.id)
        return
    if ejecucion.rol == "planificador":
        ejecucion.plan = contratos_simulados(mensaje)
        ejecucion.informe = resumen_contratos(ejecucion.plan)
    elif ejecucion.rol == "worker":
        ejecucion.informe = (f"STATUS: SUCCESS\nFILES_CHANGED: [{', '.join(ejecucion.permitidos)}]\nGATE: PASS\nNOTES: -")
    elif ejecucion.rol == "general" and mensaje.startswith("/plan"):
        tema, nombre_plan = tema_plan(mensaje), f"{len(ISSUES) + 1:02d}-{a_slug(tema_plan(mensaje))}"
        PLANES_SIMULADOS[ejecucion.id] = (tema, nombre_plan)
        ejecucion.informe = (publicar_plan_simulado(ejecucion.id) if PIDE_PUBLICAR.search(mensaje) else
                     f"He escrito el plan en plan/{nombre_plan}.md y lo he añadido a plan/TODO.md.\n"
                     f"Tabla «Diseño y tareas»: 3 contratos (lógica, ruta y documentación); la ruta depende de la lógica.\n"
                     f"¿Lo publico como issue para despacharlo?")
    elif ejecucion.rol == "general" and ejecucion.id in PLANES_SIMULADOS and PIDE_PUBLICAR.search(mensaje):
        ejecucion.informe = publicar_plan_simulado(ejecucion.id)
    elif re.search(r"\b(borra|elimina)\b", mensaje, re.I):
        ejecucion.informe = RESPUESTA_BORRAR
    elif delega:
        ejecucion.informe = RESPUESTA_SUBAGENTES
    else:
        ejecucion.informe = (RESPUESTAS_SIMULADAS if ejecucion.turnos == 1 else RESPUESTAS_AL_CONTINUAR).get(ejecucion.rol, RESPUESTAS_SIMULADAS["general"])


PIDE_PUBLICAR = re.compile(r"\bissue\b|publ[ií]ca", re.I)    # /plan solo publica si se lo pides (paso 5 de la skill)
PLANES_SIMULADOS: dict[int, tuple[str, str]] = {}               # --mock: el último plan de cada conversación (tema, NN-nombre)


def tema_plan(mensaje: str) -> str:
    tema = re.sub(r"[,.]?\s*y\s+(publ[ií]calo|s[uú]belo)\b.*$", "", mensaje.removeprefix("/plan").strip(), flags=re.I)
    return tema.strip().rstrip(".") or "Exportar facturas a CSV"


def pasos_plan_simulado(mensaje: str) -> list[str]:
    nombre_plan = f"{len(ISSUES) + 1:02d}-{a_slug(tema_plan(mensaje))}"
    pasos = ["Skill plan", "Read CLAUDE.md", "Glob src/**/*.py", "Read src/facturas_api/main.py",
             "Read src/facturas_api/db.py", "Grep def test_", f"Write plan/{nombre_plan}.md", "Edit plan/TODO.md"]
    if PIDE_PUBLICAR.search(mensaje):
        pasos.append(f"Bash gh issue create --label funcionalidad --body-file plan/{nombre_plan}.md")
    return pasos


def publicar_plan_simulado(id_: int) -> str:
    """--mock: el paso 5 de /plan. Deja el plan de esa conversación como issue nueva en la vista Issues."""
    tema, nombre_plan = PLANES_SIMULADOS.pop(id_)
    titulo = tema[0].upper() + tema[1:]
    modulo = a_slug(tema).replace("-", "_")[:24] or "nuevo"
    numero = max(ISSUES, default=0) + 1
    cuerpo = (f"Plan semilla del Arquitecto (escrito con /plan desde Chat Agentes).\n\n## Objetivo\n{titulo}.\n\n"
              f"## Contexto (medido en el repositorio)\n- Las rutas están en `main.py`; las consultas, en `db.py`.\n"
              f"- Ningún módulo hace esto todavía.\n\n## Decisiones\n- La lógica va en un módulo nuevo (`{modulo}.py`), "
              f"función pura: se prueba sin la API.\n- La ruta, en `main.py`, protegida con `X-API-Key`.\n\n"
              f"## Diseño y tareas\n| Contrato | Ficheros | effort | Depende de |\n|---|---|---|---|\n"
              f"| 01 · Lógica | `src/facturas_api/{modulo}.py` + `tests/test_{modulo}.py` | medium | — |\n"
              f"| 02 · Ruta en la API | `src/facturas_api/main.py` + `tests/test_{modulo}_api.py` | medium | 01 |\n"
              f"| 03 · Documentación | `README.md` | low | 02 |\n\n"
              f"## Criterio de aceptación\n- `scripts/gate.sh` da PASS en cada fichero tocado.\n- `uv run pytest -q` en verde.")
    ISSUES[numero] = {"numero": numero, "titulo": titulo, "etiquetas": ["funcionalidad"], "cuerpo": cuerpo, "fase": "abierta",
                 "contratos": [], "tareas": {}, "estado_md": "", "resumen": "", "wave": "", "rama": "", "carpeta": "",
                 "modelo_worker": "haiku", "merge": "", "planificador": 0}
    return (f"Plan publicado como issue #{numero}: «{titulo}», con el contenido completo de plan/{nombre_plan}.md.\n"
            f"Tabla «Diseño y tareas»: 3 contratos (lógica, ruta y documentación); la ruta depende de la lógica.\n"
            f"Ya puedes despacharla desde Issues.")


SUBAGENTES_DEMO = [   # (descripción, pasos, informe) de los dos Explore que lanza el agente general en --mock
    ("Dónde se valida el CIF", ["Grep cif", "Read src/facturas_api/reglas.py", "Read src/facturas_api/models.py"],
     "reglas.py:14 · formato_cif_valido comprueba longitud y letra inicial.\nmodels.py:38 · la llama el validador "
     "del modelo Factura al registrarla."),
    ("Qué tests cubren el CIF", ["Glob tests/*.py", "Grep cif tests/", "Read tests/test_facturas_api.py"],
     "tests/test_facturas_api.py:52 · prueba un CIF válido.\ntests/test_facturas_api.py:61 · prueba un CIF demasiado corto.\n"
     "Ningún test usa un CIF que termine en letra."),
]
RESPUESTA_SUBAGENTES = ("He repartido la búsqueda entre dos subagentes Explore, en paralelo.\n"
                        "1. reglas.py:14 · formato_cif_valido valida el CIF; models.py:38 la llama al registrar la factura.\n"
                        "2. tests/test_facturas_api.py · hay un caso válido y uno corto, pero ninguno con CIF terminado en letra.\n"
                        "Propuesta: añadir ese test antes de tocar la validación.")


async def subagentes_simulados(ejecucion: Ejecucion, args, hooks: dict) -> None:
    """Dos subagentes Explore en paralelo, con los mismos hooks que llamaría Claude Code."""
    antes_de_herramienta, despues_de_herramienta = hooks["PreToolUse"][0].hooks[0], hooks["PostToolUse"][0].hooks[0]
    al_arrancar_subagente, al_terminar_subagente = hooks["SubagentStart"][0].hooks[0], hooks["SubagentStop"][0].hooks[0]

    async def simular_uno(indice: int, descripcion: str, pasos: list[str], informe: str) -> None:
        await asyncio.sleep(indice * 0.4 / args.velocidad)
        llamada = {"subagent_type": "Explore", "description": descripcion,
                   "prompt": f"{descripcion} en este repositorio. Devuelve fichero:línea."}
        await antes_de_herramienta({"tool_name": "Agent", "tool_input": llamada}, None, None)
        aid = f"mock-{ejecucion.id}-{indice}"
        await al_arrancar_subagente({"agent_id": aid, "agent_type": "Explore"}, None, None)
        for paso in pasos:
            await asyncio.sleep(random.uniform(0.7, 1.5) / args.velocidad)
            tool, _, detalle = paso.partition(" ")
            entrada = {"tool_name": tool, "agent_id": aid,
                       "tool_input": {"pattern" if tool in ("Grep", "Glob") else "file_path": detalle}}
            if not await antes_de_herramienta(entrada, None, None):
                await asyncio.sleep(random.uniform(0.2, 0.5) / args.velocidad)
                await despues_de_herramienta(entrada, None, None)
        await asyncio.sleep(0.6 / args.velocidad)
        await al_terminar_subagente({"agent_id": aid, "agent_type": "Explore", "last_assistant_message": informe}, None, None)
        await despues_de_herramienta({"tool_name": "Agent", "tool_input": llamada}, None, None)

    await asyncio.gather(*(simular_uno(indice, *datos_demo) for indice, datos_demo in enumerate(SUBAGENTES_DEMO)))


RESPUESTAS_SIMULADAS = {   # lo que contestaría cada revisor sobre src/facturas_api/ (la API de facturas)
    "revisor-seguridad": "1. main.py:17 · Alta · La API key tiene un valor por defecto (facturas-demo-2026): si falta "
                         "FACTURAS_API_KEY, la API arranca con una clave conocida.\n"
                         "2. main.py:91 · Alta · DELETE /facturas vacía la tabla entera sin confirmación ni registro.\n"
                         "3. models.py:40 · Media · La fecha se acepta en dos formatos sin rechazar fechas futuras.",
    "revisor-tests": "1. tests/test_facturas_api.py · Alta · Ningún test cubre DELETE /facturas.\n"
                     "2. reglas.py:14 · Media · formato_cif_valido no se prueba con CIF que terminan en letra.\n"
                     "3. main.py:71 · Baja · /resumen solo se prueba sin el filtro de fecha.",
    "revisor-rendimiento": "1. db.py:85 · Media · listar() devuelve todas las facturas con fetchall(): no hay paginación.\n"
                           "2. db.py:43 · Media · Falta un índice sobre facturas(estado, fecha), los filtros de listar().\n"
                           "3. db.py:33 · Baja · Se abre una conexión SQLite nueva en cada petición.",
    "revisor-docs": "1. README.md · Media · No explica que hay que enviar la cabecera X-API-Key.\n"
                    "2. main.py:91 · Media · DELETE /facturas no aparece en el README.\n"
                    "3. reglas.py:18 · Baja · validar() no tiene docstring y aplica cuatro reglas distintas.",
    "general": "He revisado el repositorio: es una API FastAPI con SQLite (src/facturas_api) y sus tests en "
               "tests/test_facturas_api.py. No he encontrado ningún TODO pendiente.",
}
RESPUESTAS_AL_CONTINUAR = {   # respuesta a un «Continuar»: el agente recuerda lo que dijo antes
    "revisor-seguridad": "Sobre el punto 1: que la API no arranque sin clave.\n\n"
                         "    API_KEY = os.environ[\"FACTURAS_API_KEY\"]   # sin valor por defecto\n\n"
                         "Si la variable no existe, falla al arrancar en vez de aceptar una clave pública.",
    "revisor-tests": "Para el punto 1, un test que registre dos facturas, llame a DELETE /facturas y compruebe "
                     "que GET /facturas devuelve una lista vacía.",
    "revisor-rendimiento": "Para el punto 2: CREATE INDEX IF NOT EXISTS idx_estado_fecha ON facturas(estado, fecha); "
                           "en el ESQUEMA de db.py.",
    "revisor-docs": "Propuesta para el README: una sección «Autenticación» con un ejemplo de curl que envía X-API-Key.",
    "general": "Hecho. ¿Quieres que lo deje en una rama para revisarlo?",
}
RESPUESTA_BORRAR = ("No he podido borrar datos/ con rm -rf: el proyecto no lo permite. "
                    "La he movido a papelera/datos/. Si quieres eliminarla del todo, bórrala a mano.")


# ---------------------------------------------------------------- 6. Lanzar: semáforo + estado
async def ejecutar_sesion(ejecucion: Ejecucion, args, semaforo: asyncio.Semaphore) -> None:
    """Una sesión por agente: atiende mensajes hasta que se cierra o pasa ESPERA_MAX sin ninguno."""
    BUZON[ejecucion.id] = asyncio.Queue()
    await BUZON[ejecucion.id].put(ejecucion.encargo)                                      # el primer mensaje es el encargo
    try:
        if args.mock:
            await atender_mensajes(ejecucion, args, semaforo, None)
        else:
            from claude_agent_sdk import ClaudeSDKClient
            async with ClaudeSDKClient(options=opciones_sdk(ejecucion, args)) as cliente:   # la sesión vive aquí
                SESION_SDK[ejecucion.id] = cliente
                await leer_cuenta_real(cliente)
                await atender_mensajes(ejecucion, args, semaforo, cliente)
        ejecucion.estado = "cerrado"
    except Exception as error:
        ejecucion.estado, ejecucion.informe = "error", str(error)
    ejecucion.herramienta = ""
    SESION_SDK.pop(ejecucion.id, None)
    for hijo in EJECUCIONES.values():                                        # subagentes que no avisaron al terminar
        if hijo.padre == ejecucion.id and hijo.estado == "trabajando":
            hijo.estado, hijo.herramienta, hijo.seg = "cerrado", "", time.monotonic() - hijo.t0
    ejecucion.anotar("fin", "" if ejecucion.estado == "cerrado" else ejecucion.informe[:80])


async def atender_mensajes(ejecucion: Ejecucion, args, semaforo, cliente) -> None:
    while True:
        try:
            mensaje = await asyncio.wait_for(BUZON[ejecucion.id].get(), ESPERA_MAX_SEGUNDOS)
        except asyncio.TimeoutError:
            return
        if mensaje is None:                                               # «Cerrar» desde el panel
            return
        ejecucion.estado = "en cola"
        async with semaforo:                                              # como mucho N trabajando a la vez
            ejecucion.estado, ejecucion.turnos = "trabajando", ejecucion.turnos + 1
            if not ejecucion.t0:
                ejecucion.t0 = time.monotonic()
            inicio = ejecucion.t_turno = time.monotonic()
            ejecucion.chat.append({"pregunta": mensaje, "respuesta": "", "n0": ejecucion.nev, "n1": None})
            ejecucion.anotar("mensaje", mensaje[:80])
            ejecucion.informe = ""                                                # la respuesta será la de este mensaje
            try:
                if args.mock:
                    await turno_simulado(ejecucion, args, mensaje)
                else:
                    await turno_real(ejecucion, cliente, mensaje)
            finally:
                ejecucion.chat[-1].update(respuesta=ejecucion.informe, n1=ejecucion.nev)
            if (mensaje.startswith("/plan") or PIDE_PUBLICAR.search(mensaje)) and not args.mock:
                ESTADO_GITHUB["comprobado"] = False                              # el Arquitecto ha podido crear una issue
            ejecucion.seg += time.monotonic() - inicio
        ejecucion.herramienta = ""
        ejecucion.estado = "esperando"                                            # la sesión sigue viva


def lanzar_agente(rol: str, encargo: str, grupo: str = "", cuenta: str = "auto", **extra) -> Ejecucion:
    extra.setdefault("modelo", MODELO_POR_ROL.get(rol, ARGS.modelo))
    ejecucion = Ejecucion(next(CONTADOR_IDS), rol, encargo, grupo, cuenta=elegir_cuenta(cuenta), **extra)
    EJECUCIONES[ejecucion.id] = ejecucion
    datos_cuenta = CUENTAS[ejecucion.cuenta]
    ejecucion.anotar("cuenta", f"{datos_cuenta['nombre']} · {datos_cuenta['detalle']}")
    ejecucion.tarea = asyncio.create_task(ejecutar_sesion(ejecucion, ARGS, SEMAFORO))           # no esperamos: sigue sola
    return ejecucion


# ---------------------------------------------------------------- 8. Issues: una issue = una wave
# El flujo de reglas/ («planes + oleadas») aplicado a una issue de GitHub, que hace de plan semilla:
#   1. Contratos: el Planificador (Sonnet, solo lectura) devuelve los contratos en JSON y el panel los escribe en
#      .workflow/tasks/TASK-<wave>-<nn>-<slug>.md con la plantilla de reglas/.
#   2. Wave: rama feat/issue-<n> y despacho continuo: hasta 4 workers; en cuanto uno termina, el código verifica
#      (ficheros tocados ⊆ permitidos y scripts/gate.sh), hace un commit y lanza lo que se haya desbloqueado.
#      Si falla: un reintento con los errores en el contrato y effort +1; si vuelve a fallar en high, se para.
#   3. Merge a main con --no-ff, solo cuando lo apruebas en el panel.
# El estado se escribe en .workflow/STATE.md. Ojo: en real, los workers escriben en --repo: mejor un worktree.
ESQUEMA_CONTRATOS = {
    "type": "object", "required": ["resumen", "contratos"],
    "properties": {
        "resumen": {"type": "string"},
        "contratos": {"type": "array", "minItems": 2, "maxItems": 6, "items": {
            "type": "object",
            "required": ["titulo", "slug", "effort", "depende_de", "objetivo", "ficheros", "contexto",
                         "contratos_pegados", "especificacion", "tests", "hecho_cuando"],
            "properties": {
                "titulo": {"type": "string"}, "slug": {"type": "string", "description": "kebab-case, 2-4 palabras"},
                "effort": {"type": "string", "enum": ["low", "medium", "high"]},
                "depende_de": {"type": "array", "items": {"type": "integer"}, "description": "posiciones (1, 2…) de los contratos de los que depende"},
                "objetivo": {"type": "string", "description": "1-2 frases: qué debe existir al terminar"},
                "ficheros": {"type": "array", "items": {"type": "string"}, "description": "los únicos que puede crear o editar"},
                "contexto": {"type": "array", "items": {"type": "string"}, "description": "ficheros de solo lectura con el patrón a seguir"},
                "contratos_pegados": {"type": "string", "description": "firmas, modelos y constantes que necesita, pegados"},
                "especificacion": {"type": "string", "description": "comportamiento verificable, casos límite y errores"},
                "tests": {"type": "array", "items": {"type": "string"}, "description": "rutas de pytest que ejecuta el gate"},
                "hecho_cuando": {"type": "string"},
            }}},
    },
}
EFFORT_SIGUIENTE = {"low": "medium", "medium": "high"}
MAX_WORKERS = 4
CARPETA_PAQUETE = Path(__file__).resolve().parent     # src/chat_agentes/
ISSUES_DEMO = [   # las de --mock: las mismas que sube scripts/issues.sh desde issues/*.md
    {"numero": 1, "titulo": 'Informe de facturación por proveedor', "etiquetas": ['funcionalidad'],
     "cuerpo": 'Plan semilla del Arquitecto. Lo despacha Chat Agentes: el Planificador escribe un contrato por fila de «Diseño y tareas» y los workers lo ejecutan en `feat/issue-N`.\n\n## Objetivo\nContabilidad quiere saber cuánto se ha facturado por proveedor sin exportar nada a una hoja de cálculo.\nNueva ruta `GET /informes/proveedores`: por cada CIF con facturas, nombre del proveedor, número de facturas, importe total y si está homologado en el maestro (`null` si no está dado de alta).\n\n## Contexto (medido en el repositorio)\n- `db.proveedor(cif)` devuelve un proveedor; no hay forma de leer el maestro entero (4 proveedores, uno sin homologar).\n- `db.listar()` sin filtros devuelve todas las facturas; `Factura` trae `cif`, `proveedor` y `total` (`Decimal`).\n- `db.py` arrastra 7 errores de `basedpyright` estricto (filas `sqlite3.Row` sin tipo): el contrato que toque `db.py` los deja en PASS.\n\n## Decisiones\n- La agregación va en un módulo nuevo (`agregados.py`), función pura sin base de datos: se prueba sin la API.\n- El modelo de salida (`InformeProveedor`) vive en `agregados.py`: `models.py` no se toca.\n- Filtro opcional `?estado=`. Orden por importe total, de mayor a menor. Protegida con `X-API-Key`.\n\n## Diseño y tareas\n| Contrato | Ficheros | effort | Depende de |\n|---|---|---|---|\n| 01 · Agregación por proveedor | `src/facturas_api/agregados.py` + `tests/test_agregados.py` | medium | — |\n| 02 · Maestro de proveedores completo | `src/facturas_api/db.py` + `tests/test_db_proveedores.py` | medium | — |\n| 03 · Endpoint GET /informes/proveedores | `src/facturas_api/main.py` + `tests/test_informe_proveedores.py` | medium | 01, 02 |\n| 04 · Documentación del endpoint | `README.md` | low | 03 |\n\nFirmas comunes:\n```python\nclass InformeProveedor(BaseModel):\n    cif: str; nombre: str; num_facturas: int; importe_total: Decimal; homologado: bool | None\n\ndef por_proveedor(facturas: list[Factura], maestro: dict[str, Proveedor]) -> list[InformeProveedor]: ...\ndef proveedores() -> dict[str, Proveedor]: ...      # en db.py, clave = CIF\n```\n\n## Criterio de aceptación\n- `scripts/gate.sh` da PASS en cada fichero tocado (ruff, basedpyright estricto, pytest).\n- Tests nuevos de la agregación, del maestro y de la ruta; `uv run pytest -q` en verde.'},
    {"numero": 2, "titulo": 'Paginar GET /facturas', "etiquetas": ['rendimiento'],
     "cuerpo": 'Plan semilla del Arquitecto. Lo despacha Chat Agentes: el Planificador escribe un contrato por fila de «Diseño y tareas» y los workers lo ejecutan en `feat/issue-N`.\n\n## Objetivo\n`GET /facturas` devuelve todas las facturas de golpe. Con miles de facturas, la respuesta crece sin límite.\nAñadir `limit` y `offset`.\n\n## Contexto (medido en el repositorio)\n- `db.listar(estado, fecha)` hace `SELECT * … ORDER BY creado DESC` sin límite.\n- `GET /facturas/resumen` también usa `db.listar()` y necesita **todas** las facturas: no se puede paginar por defecto en la base de datos.\n- `db.py` arrastra 7 errores de `basedpyright` estricto (filas `sqlite3.Row` sin tipo): el contrato que toque `db.py` los deja en PASS.\n\n## Decisiones\n- En `db.listar()`, `limit=None` (sin límite) por defecto: el resumen sigue igual.\n- En la ruta, `limit` 50 por defecto y 200 como máximo; `offset` 0 por defecto. Fuera de rango → 422 (validación de FastAPI con `Query(ge=…, le=…)`).\n- La paginación va en SQL (`LIMIT ? OFFSET ?`), no recortando en Python.\n\n## Diseño y tareas\n| Contrato | Ficheros | effort | Depende de |\n|---|---|---|---|\n| 01 · limit y offset en db.listar | `src/facturas_api/db.py` + `tests/test_db_paginacion.py` | medium | — |\n| 02 · Parámetros en GET /facturas | `src/facturas_api/main.py` + `tests/test_paginacion_api.py` | medium | 01 |\n| 03 · Paginación en el README | `README.md` | low | 02 |\n\nFirmas comunes:\n```python\ndef listar(estado: str | None = None, fecha: date | None = None,\n           limit: int | None = None, offset: int = 0) -> list[Factura]: ...\n```\n\n## Criterio de aceptación\n- `scripts/gate.sh` da PASS en cada fichero tocado (ruff, basedpyright estricto, pytest).\n- Tests nuevos de `db.listar()` paginado y de la ruta con `limit` y `offset`; `uv run pytest -q` en verde.'},
    {"numero": 3, "titulo": 'Que la API no arranque sin FACTURAS_API_KEY', "etiquetas": ['seguridad'],
     "cuerpo": 'Plan semilla del Arquitecto. Lo despacha Chat Agentes: el Planificador escribe un contrato por fila de «Diseño y tareas» y los workers lo ejecutan en `feat/issue-N`.\n\n## Objetivo\nSi falta la variable `FACTURAS_API_KEY`, la API arranca con la clave de ejemplo `facturas-demo-2026`. En producción eso deja la API abierta con una clave conocida.\nDebe fallar al arrancar y decir qué variable falta.\n\n## Contexto (medido en el repositorio)\n- `main.py` lee la clave al importar: `API_KEY = os.environ.get("FACTURAS_API_KEY", "facturas-demo-2026")`.\n- El arranque está en `lifespan()`, que hoy solo llama a `db.inicializar()`.\n- `tests/test_facturas_api.py` crea el cliente sin definir `FACTURAS_API_KEY`: con el cambio, su fixture tiene que definirla.\n\n## Decisiones\n- La comprobación va en `lifespan()`, al arrancar, no en cada petición.\n- Sin valor por defecto. El error nombra la variable y cómo darla (entorno o `.env`).\n- `comprobar_api_key()` compara con la clave leída al arrancar.\n\n## Diseño y tareas\n| Contrato | Ficheros | effort | Depende de |\n|---|---|---|---|\n| 01 · Clave obligatoria al arrancar | `src/facturas_api/main.py` + `tests/test_arranque.py` + `tests/test_facturas_api.py` | medium | — |\n| 02 · FACTURAS_API_KEY en el README | `README.md` | low | — |\n\nFirmas comunes:\n```python\ndef clave_api() -> str: ...   # lee FACTURAS_API_KEY; RuntimeError("Falta FACTURAS_API_KEY: …") si no está\n```\n\n## Criterio de aceptación\n- `scripts/gate.sh` da PASS en cada fichero tocado (ruff, basedpyright estricto, pytest).\n- Test nuevo: sin `FACTURAS_API_KEY`, arrancar la aplicación lanza un error con el nombre de la variable; `uv run pytest -q` en verde.'},
]
PLANES_DEMO = {
    2: {"tarea": "Paginar GET /facturas", "resumen": "Primero la consulta, después la ruta que la usa; el README va aparte.",
         "verificacion_final": "uv run pytest -q", "subtareas": [
        {"id": "S1", "titulo": "limit y offset en db.listar", "depende_de": [], "objetivo": "…",
         "ficheros_permitidos": ["src/facturas_api/db.py", "tests/test_db_paginacion.py"],
         "contexto_minimo": ["src/facturas_api/db.py"], "criterio_hecho": "uv run pytest -q tests/test_db_paginacion.py"},
        {"id": "S2", "titulo": "Parámetros en GET /facturas", "depende_de": ["S1"], "objetivo": "…",
         "ficheros_permitidos": ["src/facturas_api/main.py", "tests/test_paginacion.py"],
         "contexto_minimo": ["src/facturas_api/main.py"], "criterio_hecho": "uv run pytest -q tests/test_paginacion.py"},
        {"id": "S3", "titulo": "Paginación en el README", "depende_de": [], "objetivo": "…",
         "ficheros_permitidos": ["README.md"], "contexto_minimo": ["README.md"], "criterio_hecho": "grep -q offset README.md"}]},
    3: {"tarea": "Que la API no arranque sin FACTURAS_API_KEY", "resumen": "Dos cambios independientes.",
         "verificacion_final": "uv run pytest -q", "subtareas": [
        {"id": "S1", "titulo": "Clave obligatoria al arrancar", "depende_de": [], "objetivo": "…",
         "ficheros_permitidos": ["src/facturas_api/main.py", "tests/test_arranque.py"],
         "contexto_minimo": ["src/facturas_api/main.py"], "criterio_hecho": "uv run pytest -q tests/test_arranque.py"},
        {"id": "S2", "titulo": "FACTURAS_API_KEY en el README", "depende_de": [], "objetivo": "…",
         "ficheros_permitidos": ["README.md"], "contexto_minimo": ["README.md"], "criterio_hecho": "grep -q FACTURAS_API_KEY README.md"}]},
}
ISSUES: dict[int, dict] = {}      # número → issue + cómo va (fase, contratos, estado de cada tarea, STATE.md)
ESTADO_GITHUB = {"comprobado": False, "ok": False, "motivo": "", "ayuda": "", "comando": ""}
CANDADO_GITHUB = asyncio.Lock()                                          # una sola consulta a gh a la vez


def ejecutar_gh(*orden: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *orden], cwd=ARGS.repo, capture_output=True, text=True, timeout=30)


def leer_issues_github() -> list[dict] | None:
    """Las issues abiertas con gh. Si gh no está, no se puede ejecutar o no hay sesión, devuelve None y deja el motivo."""
    def falta(motivo: str, ayuda: str, comando: str) -> None:
        ESTADO_GITHUB.update(ok=False, motivo=motivo, ayuda=ayuda, comando=comando)
    try:
        if ejecutar_gh("auth", "status").returncode != 0:
            return falta("No hay sesión iniciada en GitHub.", "Para iniciarla, en la terminal:", "gh auth login")
        proceso = ejecutar_gh("issue", "list", "--state", "open", "--limit", "20", "--json", "number,title,body,labels")
    except FileNotFoundError:
        return falta("No está instalada la CLI de GitHub (gh).", "Para instalarla:", "sudo apt install gh")
    except PermissionError:
        return falta("No se puede ejecutar gh (permiso denegado).", "Para ver qué gh se está usando:", "type -a gh")
    except (OSError, subprocess.TimeoutExpired) as error:
        return falta(f"No se puede ejecutar gh ({error.__class__.__name__}).", "Para comprobarlo:", "gh --version")
    if proceso.returncode != 0:
        detalle = (proceso.stderr.strip().splitlines() or ["gh issue list ha fallado"])[0]
        return falta(f"GitHub no devuelve las issues de este repositorio ({detalle}).", "Para ver el remoto:", "git -C repo remote -v")
    ESTADO_GITHUB.update(ok=True, motivo="", ayuda="", comando="")
    return [{"numero": issue["number"], "titulo": issue["title"], "cuerpo": issue["body"] or "",
             "etiquetas": [etiqueta["name"] for etiqueta in issue["labels"]]} for issue in json.loads(proceso.stdout or "[]")]


def cargar_issues() -> None:
    """En --mock, las de ejemplo. Con agentes reales, las del repositorio (si GitHub está disponible)."""
    if ARGS.mock:
        ESTADO_GITHUB.update(ok=True, motivo="", ayuda="", comando="")
        lista = ISSUES_DEMO
    else:
        lista = leer_issues_github() or []
    for issue in lista:
        ISSUES.setdefault(issue["numero"], {**issue, "fase": "abierta", "contratos": [], "tareas": {}, "estado_md": "", "resumen": "",
                                     "wave": "", "rama": "", "carpeta": "", "modelo_worker": "haiku", "merge": "",
                                     "planificador": 0})
    ESTADO_GITHUB["comprobado"] = True


def a_slug(texto: str) -> str:
    """«Agregación por proveedor» → «agregacion-por-proveedor» (como mucho 4 palabras)."""
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return "-".join(re.findall(r"[a-z0-9]+", plano)[:4])


def leer_tabla_tareas(texto: str) -> list[dict]:
    """La tabla «Diseño y tareas» del plan semilla: una fila = un contrato (posición, título, ficheros, effort, dependencias)."""
    seccion = texto.split("## Diseño y tareas", 1)[1] if "## Diseño y tareas" in texto else ""
    filas = []
    for linea in seccion.splitlines():
        if linea.startswith("## "):
            break
        celdas = [celda.strip() for celda in linea.strip().strip("|").split("|")] if linea.startswith("|") else []
        coincidencia = re.match(r"(?:[A-Z]\d+-)?(\d+)\s*[·:-]?\s*(.*)", celdas[0]) if len(celdas) >= 4 else None
        if not coincidencia:
            continue                                                      # cabecera, separador o texto («01 · …» o «P1-01 …»)
        filas.append({"num": int(coincidencia.group(1)), "titulo": coincidencia.group(2).strip() or celdas[0],
                      "ficheros": re.findall(r"`([^`]+)`", celdas[1]),
                      "effort": celdas[2] if celdas[2] in ("low", "medium", "high") else "medium",
                      "depende_de": [int(dependencia) for dependencia in re.findall(r"(?:[A-Z]\d+-)?(\d+)", celdas[3].split("(")[0])]})
    pos = {fila["num"]: posicion for posicion, fila in enumerate(filas, 1)}                    # «01, 02» → posiciones 1, 2
    for fila in filas:
        fila["depende_de"] = [pos[dependencia] for dependencia in fila["depende_de"] if dependencia in pos]
    return filas


def leer_firmas_comunes(texto: str) -> str:
    coincidencia = re.search(r"Firmas comunes:\s*```python\n(.*?)```", texto, re.S)
    return coincidencia.group(1).strip() if coincidencia else ""


def ajustar_a_tabla(plan: dict, encargo: str) -> dict:
    """Verificación barata: si el plan trae tabla, los ficheros, el effort y las dependencias los manda la tabla."""
    filas = leer_tabla_tareas(encargo)
    if not filas:
        return plan
    previos = plan.get("contratos", [])
    contratos = []
    for indice, fila in enumerate(filas):
        contrato = dict(previos[indice]) if indice < len(previos) else {
            "objetivo": fila["titulo"], "contexto": [], "contratos_pegados": leer_firmas_comunes(encargo),
            "especificacion": fila["titulo"], "hecho_cuando": "El gate pasa."}
        contrato.update(titulo=fila["titulo"], slug=contrato.get("slug") or a_slug(fila["titulo"]), effort=fila["effort"],
                 depende_de=fila["depende_de"], ficheros=fila["ficheros"],
                 tests=[fichero for fichero in fila["ficheros"] if fichero.startswith("tests/")])
        contratos.append(contrato)
    aviso = "" if not previos or len(previos) == len(filas) else f" (ajustado a la tabla del plan: {len(filas)} contratos)"
    return {"resumen": plan.get("resumen", "") + aviso, "contratos": contratos}


def contratos_simulados(encargo: str) -> dict:
    """En --mock, el Planificador simulado copia la tabla «Diseño y tareas» de la issue (un contrato por fila)."""
    if leer_tabla_tareas(encargo):
        filas = leer_tabla_tareas(encargo)
        sin_deps = [fila["titulo"] for fila in filas if not fila["depende_de"]]
        resumen = (f"{len(filas)} contratos, uno por fila del plan. A la vez: {', '.join(sin_deps)}."
                   + (" Los demás esperan a sus dependencias." if len(sin_deps) < len(filas) else ""))
        return ajustar_a_tabla({"resumen": resumen, "contratos": []}, encargo)
    return contratos_de_plan_ejemplo(encargo)


def contratos_de_plan_ejemplo(encargo: str) -> dict:
    """En --mock, los contratos salen de los planes de ejemplo (mock/planificador/plan.json para la #1)."""
    numero = int(re.search(r"#(\d+)", encargo).group(1))
    ruta = CARPETA_PAQUETE / "simulacion" / "plan_issue_1.json"
    plan = json.loads(ruta.read_text(encoding="utf-8")) if numero == 1 and ruta.exists() else PLANES_DEMO.get(numero, PLANES_DEMO[3])
    pos = {subtarea["id"]: posicion for posicion, subtarea in enumerate(plan["subtareas"], 1)}
    contratos = []
    for subtarea in plan["subtareas"]:
        tests = [fichero for fichero in subtarea["ficheros_permitidos"] if fichero.startswith("tests/")]
        contratos.append({
            "titulo": subtarea["titulo"], "slug": a_slug(subtarea["titulo"]),
            "effort": "low" if subtarea["ficheros_permitidos"] == ["README.md"] else "medium",
            "depende_de": [pos[dependencia] for dependencia in subtarea["depende_de"]], "objetivo": subtarea["objetivo"],
            "ficheros": subtarea["ficheros_permitidos"], "contexto": subtarea["contexto_minimo"],
            "contratos_pegados": "(firmas de los ficheros de contexto)", "especificacion": subtarea["objetivo"],
            "tests": tests, "hecho_cuando": "El gate pasa."})
    return {"resumen": plan["resumen"], "contratos": contratos}


def numerar_contratos(numero: int, plan: dict) -> list[dict]:
    """Da a cada contrato su id (I1-01…) y comprueba que las dependencias no hacen un ciclo."""
    wave = f"I{numero}"
    contratos = [{**contrato, "id": f"{wave}-{posicion:02d}", "slug": a_slug(contrato["slug"]) or f"tarea-{posicion}"} for posicion, contrato in enumerate(plan["contratos"], 1)]
    for contrato in contratos:
        contrato["depende_de"] = [contratos[dependencia - 1]["id"] for dependencia in contrato["depende_de"] if 1 <= dependencia <= len(contratos) and contratos[dependencia - 1] is not contrato]
    TopologicalSorter({contrato["id"]: set(contrato["depende_de"]) for contrato in contratos}).prepare()   # CycleError si hay un ciclo
    return contratos


def resumen_contratos(plan: dict) -> str:
    return f"{len(plan['contratos'])} contratos. {plan['resumen']}\n" + "\n".join(
        f"{posicion}. {contrato['titulo']} ({contrato['effort']}) · {', '.join(contrato['ficheros'])}" for posicion, contrato in enumerate(plan["contratos"], 1))


def ruta_contrato(contrato: dict) -> str:
    return f".workflow/tasks/TASK-{contrato['id']}-{contrato['slug']}.md"


def contrato_a_markdown(contrato: dict, errores: str = "") -> str:
    """El contrato con la plantilla de reglas/.claude/skills/oleada/TEMPLATE.md."""
    gate = "scripts/gate.sh " + (f"--tests {' '.join(contrato['tests'])} " if contrato["tests"] else "") + " ".join(contrato["ficheros"])
    texto = (f"# TASK-{contrato['id']}: {contrato['titulo']}\neffort: {contrato['effort']}\nclass: atomic\n\n"
          f"## Objective\n{contrato['objetivo']}\n\n## Files you may touch\n" + "".join(f"- `{fichero}`\n" for fichero in contrato["ficheros"]) +
          "\n## Context files (read-only)\n" + "".join(f"- `{fichero}`\n" for fichero in contrato["contexto"]) +
          f"\n## Contracts you depend on (pasted, do not look them up)\n```python\n{contrato['contratos_pegados']}\n```\n\n"
          f"## Specification\n{contrato['especificacion']}\n\n## Gate (must pass with zero errors/warnings)\n    {gate}\n\n"
          f"## Done when\n{contrato['hecho_cuando']}\n")
    if errores:
        texto += f"\n## Previous attempt failed\n```\n{errores}\n```\n"
    return texto


def escribir_estado(issue: dict) -> None:
    """.workflow/STATE.md: la cola de la wave, fuera de la conversación."""
    contratos, tareas = issue["contratos"], issue["tareas"]
    def linea(contrato):
        return f"- {contrato['id']} {contrato['slug']}" + (f" — deps: {', '.join(contrato['depende_de'])}" if contrato["depende_de"] else "")
    grupos = {"Backlog": [contrato for contrato in contratos if tareas[contrato["id"]]["estado"] == "pendiente"],
              "In progress": [contrato for contrato in contratos if tareas[contrato["id"]]["estado"] in ("trabajando", "verificando", "reintento")],
              "Done": [contrato for contrato in contratos if tareas[contrato["id"]]["estado"] == "hecha"],
              "Blocked": [contrato for contrato in contratos if tareas[contrato["id"]]["estado"] in ("bloqueada", "rediseñar")]}
    issue["estado_md"] = (f"worker: {issue['modelo_worker']}\n# Wave {issue['wave']} — issue #{issue['numero']} (branch {issue['rama']})\n"
                      f"Design: issue #{issue['numero']}\n" +
                      "".join(f"## {grupo}\n" + "".join(linea(contrato) + "\n" for contrato in lista) for grupo, lista in grupos.items()
                              if lista or grupo != "Blocked"))
    if not ARGS.mock:
        ruta = Path(issue["carpeta"]) / ".workflow" / "STATE.md"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(issue["estado_md"], encoding="utf-8")


def ejecutar_git(*orden: str, carpeta: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", carpeta or ARGS.repo, *orden], capture_output=True, text=True)


def rama_base() -> str:
    """La rama de la que salen las issues y a la que vuelven: la que tiene activa el repositorio principal (main, master…)."""
    if ARGS.mock:
        return "main"
    principal = ejecutar_git("worktree", "list", "--porcelain").stdout.splitlines()[0].removeprefix("worktree ")
    return ejecutar_git("symbolic-ref", "--short", "HEAD", carpeta=principal).stdout.strip() or "main"


def preparar_worktree(issue: dict) -> str:
    """Cada issue en su worktree y su rama (feat/issue-<n>), con el gate de reglas/. Devuelve "" o el motivo del fallo.
    Así varias issues avanzan a la vez sin pisarse: cada una con su Planificador y sus workers."""
    numero = issue["numero"]
    issue["rama"] = f"feat/issue-{numero}"
    if ARGS.mock:
        issue["carpeta"] = str(Path(str(ARGS.repo).split("/.claude/worktrees/")[0]) / ".claude" / "worktrees" / f"issue-{numero}")
        return ""
    principal = ejecutar_git("worktree", "list", "--porcelain").stdout.splitlines()[0].removeprefix("worktree ")
    base = Path(principal) / ".claude" / "worktrees" / f"issue-{numero}"
    issue["carpeta"] = str(base)
    if not base.exists():
        proceso = ejecutar_git("worktree", "add", "-q", "-B", issue["rama"], str(base), rama_base(), carpeta=principal)
        if proceso.returncode:
            return f"No se ha podido crear el worktree de la issue: {proceso.stderr.strip()[:150]}"
    exclude = Path(ejecutar_git("rev-parse", "--git-path", "info/exclude", carpeta=str(base)).stdout.strip())
    exclude = exclude if exclude.is_absolute() else base / exclude
    if ".workflow/" not in (exclude.read_text() if exclude.exists() else ""):
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a") as fichero_exclude:
            fichero_exclude.write("\n.workflow/\n")                                     # nunca se commitea
    nuevos = []
    for fichero in ("scripts/gate.sh", "ruff.strict.toml", "pyrightconfig.strict.json"):
        if not (base / fichero).exists():                                       # el gate viene de reglas/
            (base / fichero).parent.mkdir(parents=True, exist_ok=True)
            (base / fichero).write_bytes((CARPETA_PAQUETE / "plantilla_gate" / fichero).read_bytes())
            nuevos.append(fichero)
    if nuevos:
        (base / "scripts/gate.sh").chmod(0o755)
        ejecutar_git("add", *nuevos, carpeta=str(base))
        ejecutar_git("commit", "-qm", "chore: add quality gate", carpeta=str(base))
    return ""


async def ficheros_tocados(carpeta: str) -> set[str]:
    """Ficheros cambiados o nuevos en el worktree de la issue (sin .workflow/)."""
    if ARGS.mock:
        return set()
    proceso = await asyncio.to_thread(ejecutar_git, "status", "--porcelain", "--untracked-files=all", carpeta=carpeta)
    return {linea[3:].split(" -> ")[-1] for linea in proceso.stdout.splitlines() if linea[3:] and not linea[3:].startswith(".workflow/")}


async def deshacer_ficheros(ficheros: set[str], carpeta: str) -> None:
    for fichero in ficheros:
        if (await asyncio.to_thread(ejecutar_git, "ls-files", "--error-unmatch", fichero, carpeta=carpeta)).returncode == 0:
            await asyncio.to_thread(ejecutar_git, "checkout", "-q", "--", fichero, carpeta=carpeta)
        else:
            await asyncio.to_thread(ejecutar_git, "clean", "-fq", "--", fichero, carpeta=carpeta)


async def pasar_gate(contrato: dict, intento: int, carpeta: str) -> tuple[bool, str]:
    """El gate lo ejecuta el código, no el agente: scripts/gate.sh sobre los ficheros del contrato."""
    if ARGS.mock:
        await asyncio.sleep(0.9 / ARGS.velocidad)
        if contrato["id"].endswith("-02") and intento == 1:                     # para ver un reintento en la demo
            return False, "GATE: FAIL (basedpyright) · db.py:97 Type of \"fila\" is partially unknown"
        num_tests = random.randint(3, 7)
        return True, f"GATE: PASS · {num_tests} passed" if contrato["tests"] else "GATE: PASS"
    orden = ["scripts/gate.sh"] + (["--tests", *contrato["tests"]] if contrato["tests"] else []) + contrato["ficheros"]
    proceso = await asyncio.to_thread(subprocess.run, orden, cwd=carpeta, capture_output=True, text=True, timeout=600)
    salida = (proceso.stdout + proceso.stderr).strip().splitlines()
    ultima = salida[-1] if salida else "sin salida"
    passed = next((re.search(r"\d+ passed", linea).group(0) for linea in reversed(salida) if re.search(r"\d+ passed", linea)), "")
    if proceso.returncode == 0:
        return True, ultima + (f" · {passed}" if passed else "")
    return False, "\n".join(salida[-15:])


async def hacer_commit(contrato: dict, carpeta: str) -> str:
    if ARGS.mock:
        return "%07x" % random.getrandbits(28)
    await asyncio.to_thread(ejecutar_git, "add", "-A", "--", *contrato["ficheros"], carpeta=carpeta)
    tipo = "docs" if all(fichero.endswith(".md") for fichero in contrato["ficheros"]) else ("test" if all(fichero.startswith("tests/") for fichero in contrato["ficheros"]) else "feat")
    proceso = await asyncio.to_thread(ejecutar_git, "commit", "-qm", f"{tipo}(issue-{contrato['id'].split('-')[0][1:]}): {contrato['titulo']}", carpeta=carpeta)
    return (await asyncio.to_thread(ejecutar_git, "rev-parse", "--short", "HEAD", carpeta=carpeta)).stdout.strip() if proceso.returncode == 0 else ""


async def esperar_turno_y_cerrar(ejecucion: Ejecucion) -> None:
    """Espera a que el agente acabe su turno y cierra su sesión."""
    while ejecucion.estado in ("en cola", "trabajando"):
        await asyncio.sleep(0.3)
    if ejecucion.estado == "esperando":
        await BUZON[ejecucion.id].put(None)


async def planificar_issue(numero: int, modelo: str = "sonnet") -> None:
    """Paso 1: el Planificador escribe los contratos; el panel los enseña y espera a «Lanzar la wave»."""
    issue = ISSUES[numero]
    issue.update(fase="planificando", contratos=[], tareas={}, estado_md="", merge="", resumen="")
    motivo = await asyncio.to_thread(preparar_worktree, issue)               # su worktree y su rama
    if motivo:
        issue.update(fase="parada", merge=motivo)
        return False
    agente = lanzar_agente("planificador", f"Escribe los contratos de la issue #{numero}: {issue['titulo']}\n\n{issue['cuerpo']}",
                    f"Issue #{numero}", subgrupo="Contratos", etiqueta="Planificador", modelo=modelo, carpeta=issue["carpeta"])
    issue["planificador"] = agente.id
    await esperar_turno_y_cerrar(agente)
    try:
        plan = ajustar_a_tabla(agente.plan, issue["cuerpo"]) if agente.plan else {}
        contratos = numerar_contratos(numero, plan) if plan else []
    except Exception:                                                     # dependencias en ciclo
        contratos = []
    if not contratos:
        issue["fase"] = "sin contratos"
        return False
    issue.update(contratos=contratos, resumen=plan["resumen"], wave=f"I{numero}",
             tareas={contrato["id"]: {"estado": "pendiente", "gate": "", "agente": None, "intentos": 0, "commit": ""} for contrato in contratos},
             fase="contratos listos")
    return True


async def despachar_issue(numero: int, modelo_plan: str = "sonnet", modelo_worker: str = "haiku") -> None:
    """Una issue = un plan semilla: su Planificador escribe los contratos y lanza su wave. Varias issues, a la vez."""
    if await planificar_issue(numero, modelo_plan):
        await lanzar_wave(numero, modelo_worker)


async def lanzar_wave(numero: int, modelo: str = "haiku") -> None:
    """Paso 2: despacho continuo. Hasta MAX_WORKERS a la vez; cuando uno termina, verificar, commit y lanzar lo desbloqueado."""
    issue = ISSUES[numero]
    issue["modelo_worker"] = modelo
    carpeta = issue["carpeta"]
    por_id = {contrato["id"]: contrato for contrato in issue["contratos"]}
    tareas = issue["tareas"]
    if not ARGS.mock:
        for contrato in issue["contratos"]:
            ruta = Path(carpeta) / ruta_contrato(contrato)
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_text(contrato_a_markdown(contrato), encoding="utf-8")
    en_vuelo: dict[asyncio.Task, str] = {}
    issue["fase"] = "wave"

    def despachar(cid: str) -> None:
        contrato = por_id[cid]
        tareas[cid]["intentos"] += 1
        agente = lanzar_agente("worker", f"Execute `{ruta_contrato(contrato)}`. Touch only the files it lists. Run its gate. "
                             "Answer only with the STATUS block.",
                   f"Issue #{numero}", subgrupo=f"Wave {issue['wave']}",
                   etiqueta=f"Worker · {cid}" + (" · reintento" if tareas[cid]["intentos"] > 1 else ""),
                   permitidos=contrato["ficheros"], modelo=modelo, effort=contrato["effort"], carpeta=carpeta)
        tareas[cid].update(estado="trabajando", agente=agente.id)
        en_vuelo[asyncio.create_task(esperar_turno_y_cerrar(agente))] = cid

    def listos() -> list[str]:
        return [contrato["id"] for contrato in issue["contratos"] if tareas[contrato["id"]]["estado"] == "pendiente"
                and all(tareas[dependencia]["estado"] == "hecha" for dependencia in contrato["depende_de"])]

    escribir_estado(issue)
    parar = False
    while True:
        if not parar:
            for cid in listos()[:MAX_WORKERS - len(en_vuelo)]:            # todos los desbloqueados, hasta 4
                despachar(cid)
            escribir_estado(issue)
        if not en_vuelo:
            break
        hechos, _ = await asyncio.wait(en_vuelo, return_when=asyncio.FIRST_COMPLETED)
        for tarea in hechos:
            cid = en_vuelo.pop(tarea)
            contrato, agente = por_id[cid], EJECUCIONES[tareas[cid]["agente"]]
            tareas[cid]["estado"] = "verificando"
            escribir_estado(issue)
            if agente.estado == "error" or "STATUS: BLOCKED" in agente.informe:
                tareas[cid].update(estado="bloqueada", gate=(agente.informe.splitlines() or ["sin respuesta"])[-1][:200])
                parar = True
                continue
            # 1. Lo barato primero: ¿ha tocado solo sus ficheros (o los de otro en vuelo)?
            permitidos = set(contrato["ficheros"]) | {fichero for otro_id in en_vuelo.values() for fichero in por_id[otro_id]["ficheros"]}
            fuera = await ficheros_tocados(carpeta) - permitidos
            ok, salida = (False, "Fuera de contrato: " + ", ".join(sorted(fuera))) if fuera else await pasar_gate(contrato, tareas[cid]["intentos"], carpeta)
            if fuera:
                await deshacer_ficheros(fuera, carpeta)
            if ok:                                                        # 2. el gate pasa: un commit por tarea
                tareas[cid].update(estado="hecha", gate=salida.splitlines()[-1], commit=await hacer_commit(contrato, carpeta))
            elif tareas[cid]["intentos"] < 2 and contrato["effort"] != "high":       # 3. un reintento, con los errores y más effort
                contrato["effort"] = EFFORT_SIGUIENTE[contrato["effort"]]
                tareas[cid].update(estado="reintento", gate=salida.splitlines()[-1][:200])
                if not ARGS.mock:
                    (Path(carpeta) / ruta_contrato(contrato)).write_text(contrato_a_markdown(contrato, salida), encoding="utf-8")
                despachar(cid)
            else:                                                         # 4. sin bucles: hay que rediseñar el contrato
                tareas[cid].update(estado="rediseñar", gate=salida.splitlines()[-1][:200])
                parar = True
            escribir_estado(issue)
    escribir_estado(issue)
    issue["fase"] = "parada" if parar or any(tarea_wave["estado"] != "hecha" for tarea_wave in tareas.values()) else "lista para merge"


async def aprobar_merge(numero: int) -> None:
    """Paso 3: solo con tu aprobación. Merge --no-ff a main en el repositorio principal y se borra la rama."""
    issue = ISSUES[numero]
    issue["fase"] = "integrando"
    if ARGS.mock:
        await asyncio.sleep(0.8 / ARGS.velocidad)
        issue.update(fase="integrada", merge=f"Merge {issue['rama']} → {rama_base()} (--no-ff)")
        return
    principal = ejecutar_git("worktree", "list", "--porcelain").stdout.splitlines()[0].removeprefix("worktree ")
    if ejecutar_git("status", "--porcelain", "--untracked-files=no", carpeta=principal).stdout.strip():
        issue.update(fase="lista para merge", merge=f"{rama_base()} tiene cambios sin confirmar: no se integra")
        return
    proceso = ejecutar_git("merge", "--no-ff", "-m", f"Merge wave {issue['wave']} (issue #{numero})", issue["rama"], carpeta=principal)
    if proceso.returncode:
        ejecutar_git("merge", "--abort", carpeta=principal)
        issue.update(fase="lista para merge", merge="No se ha podido integrar: " + (proceso.stderr or proceso.stdout).strip()[:200])
        return
    ejecutar_git("worktree", "remove", "--force", issue["carpeta"], carpeta=principal)   # el worktree ya no hace falta
    ejecutar_git("branch", "-q", "-d", issue["rama"], carpeta=principal)
    issue.update(fase="integrada", merge=f"Merge {issue['rama']} → {rama_base()} (--no-ff)")


async def abrir_pr(numero: int) -> None:
    """Paso 3, la otra opción: un pull request. Solo con tu clic: es el único push del flujo; los agentes nunca hacen push."""
    issue = ISSUES[numero]
    issue["fase"] = "integrando"
    hechas = [contrato for contrato in issue["contratos"] if issue["tareas"][contrato["id"]]["estado"] == "hecha"]
    cuerpo = f"Closes #{numero}\n\nWave {issue['wave']}: {len(hechas)} contratos, un commit por tarea, gate en verde.\n\n" + "\n".join(
        f"- {contrato['id']} · {contrato['titulo']} ({issue['tareas'][contrato['id']]['commit']})" for contrato in hechas)
    if ARGS.mock:
        await asyncio.sleep(0.8 / ARGS.velocidad)
        issue.update(fase="pr abierta", merge=f"PR abierto: https://github.com/<usuario>/{NOMBRE_REPO}/pull/{numero + 10} · Closes #{numero}")
        return
    proceso = await asyncio.to_thread(ejecutar_git, "push", "-u", "origin", issue["rama"], carpeta=issue["carpeta"])
    if proceso.returncode:
        issue.update(fase="lista para merge", merge="No se ha podido subir la rama: " + proceso.stderr.strip()[:200])
        return
    proceso = await asyncio.to_thread(subprocess.run, ["gh", "pr", "create", "--base", rama_base(), "--head", issue["rama"],
                                                 "--title", issue["titulo"], "--body", cuerpo],
                                cwd=issue["carpeta"], capture_output=True, text=True, timeout=60)
    if proceso.returncode:
        issue.update(fase="lista para merge", merge="No se ha podido abrir el PR: " + (proceso.stderr or proceso.stdout).strip()[:200])
        return
    issue.update(fase="pr abierta", merge=f"PR abierto: {proceso.stdout.strip().splitlines()[-1]} · Closes #{numero}")


# ---------------------------------------------------------------- 7. El panel web (FastAPI)
@asynccontextmanager
async def ciclo_de_vida(app):
    global SEMAFORO
    SEMAFORO = asyncio.Semaphore(ARGS.concurrencia)                       # se crea dentro del bucle del servidor
    yield


app = FastAPI(title="Chat Agentes", lifespan=ciclo_de_vida)


class Peticion(BaseModel):
    rol: str = "general"
    encargo: str
    cuenta: str = "auto"
    modelo: str = ""                # haiku | sonnet | opus; vacío = el del rol


@app.get("/", response_class=HTMLResponse)
def pagina_panel():
    return (CARPETA_PAQUETE / "web" / "panel.html").read_text(encoding="utf-8")


@app.get("/cuentas", response_class=HTMLResponse)
def pagina_ayuda_cuentas():
    return (CARPETA_PAQUETE / "web" / "ayuda_cuentas.html").read_text(encoding="utf-8")


@app.get("/api/estado")
def api_estado():
    ahora = time.monotonic()
    filas = []
    for ejecucion in EJECUCIONES.values():
        datos = {clave: valor for clave, valor in asdict(ejecucion).items() if clave not in ("t0", "t_turno")}
        if ejecucion.estado == "trabajando":
            datos["seg"] = ejecucion.seg + ahora - ejecucion.t_turno
        filas.append(datos)
    roles = [{"id": rol, "nombre": NOMBRES_ROLES[rol], "papel": papel, "tools": tools} for rol, (papel, tools) in ROLES.items()
             if rol not in ROLES_INTERNOS]
    cuentas = [{"id": clave, "usd": round(sum(ejecucion.usd for ejecucion in EJECUCIONES.values() if ejecucion.cuenta == clave), 3),
                **{campo: valor for campo, valor in datos.items() if campo in ("nombre", "detalle", "color", "uso", "tipo", "semana", "reinicio", "real")}}
               for clave, datos in CUENTAS.items()]
    return {"mock": ARGS.mock, "cuentas": cuentas, "rotar": ROTACION["activo"] and ARGS.mock, "concurrencia": ARGS.concurrencia, "repo": NOMBRE_REPO,
            "carpeta": ARGS.repo,
            "roles": roles, "skills": skills_repo(), "modelo": ARGS.modelo, "ejecuciones": filas}


SKILLS_LEIDAS: list[dict] = []


def campo_de_cabecera(cabecera: str, clave: str) -> str:
    """El valor de «clave: valor» en la cabecera YAML de un SKILL.md, o "" si no está."""
    coincidencia = re.search(rf"^{clave}:\s*(.+)$", cabecera, re.M)
    return coincidencia[1].strip().strip('"') if coincidencia else ""


def skills_repo() -> list[dict]:
    """Las skills de .claude/skills/ de la carpeta de trabajo: las que carga el agente General (skills="all")."""
    if not SKILLS_LEIDAS:
        for fichero in sorted(Path(ARGS.repo).glob(".claude/skills/*/SKILL.md")):
            contenido = fichero.read_text(encoding="utf-8")
            cabecera = contenido.split("---")[1] if contenido.startswith("---") else ""
            SKILLS_LEIDAS.append({"nombre": campo_de_cabecera(cabecera, "name") or fichero.parent.name,
                                  "descripcion": campo_de_cabecera(cabecera, "description"),
                                  "solo_tu": campo_de_cabecera(cabecera, "disable-model-invocation") == "true"})
        SKILLS_LEIDAS.sort(key=lambda skill: (skill["solo_tu"], skill["nombre"]))           # primero las que puede usar el agente
    return SKILLS_LEIDAS


@app.post("/api/lanzar")
async def api_lanzar(peticion: Peticion):
    if peticion.rol not in ROLES or peticion.rol in ROLES_INTERNOS:
        raise HTTPException(400, f"Agente desconocido: {peticion.rol}")
    extra = {"modelo": peticion.modelo} if peticion.modelo in PRECIO_POR_TOKEN else {}
    return {"id": lanzar_agente(peticion.rol, peticion.encargo, cuenta=peticion.cuenta, **extra).id}


class Mensaje(BaseModel):
    texto: str


@app.post("/api/continuar/{id_agente}")
async def api_continuar(id_agente: int, mensaje: Mensaje):
    """Otro mensaje a la misma sesión: el agente recuerda lo anterior."""
    await BUZON[id_agente].put(mensaje.texto)
    return {"ok": True}


@app.post("/api/parar/{id_agente}")
async def api_parar(id_agente: int):
    """Interrumpe lo que está haciendo; la sesión sigue abierta."""
    if id_agente in SESION_SDK:
        await SESION_SDK[id_agente].interrupt()
    else:
        PARADAS_PEDIDAS.add(id_agente)
    EJECUCIONES[id_agente].anotar("parar", "")
    return {"ok": True}


@app.post("/api/cerrar/{id_agente}")
async def api_cerrar(id_agente: int):
    await BUZON[id_agente].put(None)
    return {"ok": True}


class Rotacion(BaseModel):
    activo: bool


@app.post("/api/rotar")
async def api_rotar(rotacion: Rotacion):
    ROTACION["activo"] = rotacion.activo
    return {"ok": True}


@app.get("/api/issues")
async def api_issues():
    if not ESTADO_GITHUB["comprobado"]:
        async with CANDADO_GITHUB:
            if not ESTADO_GITHUB["comprobado"]:
                await asyncio.to_thread(cargar_issues)                    # gh tarda: que no bloquee el panel
    return {"github": {campo: ESTADO_GITHUB[campo] for campo in ("ok", "motivo", "ayuda", "comando")}, "issues": list(ISSUES.values())}


@app.post("/api/issues/recargar")
async def api_issues_recargar():
    async with CANDADO_GITHUB:
        await asyncio.to_thread(cargar_issues)
    return await api_issues()


def issue_disponible(numero: int) -> dict:
    if not ESTADO_GITHUB["ok"]:
        raise HTTPException(409, f"Sin GitHub no se pueden planificar issues. {ESTADO_GITHUB['motivo']}")
    if numero not in ISSUES:
        raise HTTPException(404, f"No existe la issue #{numero}")
    return ISSUES[numero]


class Modelo(BaseModel):
    modelo: str


class Despacho(BaseModel):
    numeros: list[int]
    planificador: str = "sonnet"
    worker: str = "haiku"


@app.post("/api/issues/despachar")
async def api_issues_despachar(despacho: Despacho):
    """Varias issues a la vez: cada una a su Planificador, en su worktree."""
    lanzadas = []
    for numero in despacho.numeros:
        if issue_disponible(numero)["fase"] in ("abierta", "sin contratos", "parada"):
            ISSUES[numero]["fase"] = "planificando"
            asyncio.create_task(despachar_issue(numero, despacho.planificador, despacho.worker))
            lanzadas.append(numero)
    return {"lanzadas": lanzadas}


@app.post("/api/issues/{numero}/pr")
async def api_issue_pr(numero: int):
    if issue_disponible(numero)["fase"] == "lista para merge":
        asyncio.create_task(abrir_pr(numero))
    return {"ok": True}


@app.post("/api/issues/{numero}/merge")
async def api_issue_merge(numero: int):
    if issue_disponible(numero)["fase"] == "lista para merge":
        asyncio.create_task(aprobar_merge(numero))
    return {"ok": True}


@app.post("/api/auditoria")
async def api_auditoria():
    """Los cuatro revisores a la vez: la auditoría del Ejemplo 1, orquestada por código."""
    grupo = f"Auditoría {next(CONTADOR_AUDITORIAS)} · {time.strftime('%H:%M')}"
    ids = [lanzar_agente(rol, encargo, grupo).id for rol, encargo in ENCARGOS_AUDITORIA.items()]
    return {"ids": ids}


CONTADOR_AUDITORIAS = itertools.count(1)
ARGS = SEMAFORO = NOMBRE_REPO = None


def main() -> None:
    global ARGS
    parser = argparse.ArgumentParser(description="Chat Agentes (Claude Agent SDK + panel web)")
    parser.add_argument("--repo", help="carpeta en la que trabajan los agentes (obligatoria): no salen de ella")
    parser.add_argument("--modelo", default="sonnet")
    parser.add_argument("--concurrencia", type=int, default=4, help="máximo de agentes a la vez")
    parser.add_argument("--mock", action="store_true", help="simulación: sin modelo ni red")
    parser.add_argument("--velocidad", type=float, default=1.0, help="solo --mock: 2 = el doble de rápido")
    parser.add_argument("--puerto", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1", help="dirección en la que escucha (en Docker, 0.0.0.0)")
    ARGS = parser.parse_args()
    if not ARGS.repo:
        parser.error("indica la carpeta sobre la que trabajan los agentes: --repo <carpeta>")
    if not Path(ARGS.repo).is_dir():
        parser.error(f"la carpeta de trabajo no existe: {ARGS.repo}")
    ARGS.repo = str(Path(ARGS.repo).resolve())                            # ruta absoluta: la usa el hook de carpeta
    if ARGS.mock:
        ahora = time.time()                                               # para ver la rotación en la demo
        CUENTAS["personal"].update(detalle="Suscripción Max", uso=0.82, semana=0.31, reinicio=ahora + 8400)
        CUENTAS["trabajo"].update(semana=0.12, reinicio=ahora + 13200)
    global NOMBRE_REPO                                                    # el nombre del remoto, si lo hay
    try:
        origen = subprocess.run(["git", "-C", ARGS.repo, "remote", "get-url", "origin"], capture_output=True, text=True)
        lista_worktrees = subprocess.run(["git", "-C", ARGS.repo, "worktree", "list", "--porcelain"], capture_output=True, text=True)
        principal = lista_worktrees.stdout.splitlines()[0].removeprefix("worktree ") if lista_worktrees.returncode == 0 else ARGS.repo
        NOMBRE_REPO = Path(origen.stdout.strip()).stem if origen.returncode == 0 else Path(principal).name   # no el del worktree
    except (OSError, IndexError):
        NOMBRE_REPO = Path(ARGS.repo).resolve().name

    print(f"Panel: http://localhost:{ARGS.puerto}" + ("   (SIMULACIÓN --mock)" if ARGS.mock else ""))
    uvicorn.run(app, host=ARGS.host, port=ARGS.puerto, log_level="warning")


if __name__ == "__main__":
    main()
