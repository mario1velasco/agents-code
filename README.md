# agent-waves

**Convierte un plan escrito en un pull request con un equipo de agentes de programación.**

agent-waves es un orquestador pequeño construido sobre el Claude Agent SDK. Publicas un diseño como issue de GitHub. Un agente Planificador lo reparte en *contratos* pequeños y verificables, y los agentes Worker los ejecutan en paralelo, cada uno en un worktree de git aislado. Cada contrato lo comprueba el código, no el agente: qué ficheros ha tocado y si pasa un quality gate estricto. Tú revisas el resultado y abres el PR. Un panel web te deja ver cada llamada a herramienta, hablar con los agentes, pararlos y saber cuánto cuesta cada uno.

> **Estado (26 de diciembre de 2026).** El repositorio tiene dos proyectos dentro de `src/`:
> 1. **`chat_agentes`, ya funciona.** Es una copia de EBIS Agents (el material del Ejercicio 4 del máster de EBIS) con nombres más claros, y se comporta igual que el original. Ver [Arrancar el chat](#arrancar-el-chat).
> 2. **`facturas_api`, ya funciona.** Es una API de facturas (FastAPI + SQLite) sobre la que trabajan los agentes del chat. Ver [La API de facturas](#la-api-de-facturas).
>
> El [roadmap](plan/00-roadmap.md) describe la versión completa de agent-waves.

## Por qué

Lanzar un agente de programación es fácil. Lanzar varios sobre el mismo repositorio plantea preguntas más difíciles:

- ¿Cómo evitas que unos agentes pisen los ficheros de otros?
- ¿Quién comprueba el trabajo: el agente que lo ha escrito, o algo con lo que no puede discutir?
- ¿Qué pasa cuando un agente se atasca, o intenta un `rm -rf`?
- ¿Cuánto ha costado todo?

agent-waves responde a cada una con un mecanismo que se puede leer y probar: worktrees, contratos, hooks, un quality gate y el coste de cada agente.

## Cómo funciona

```
 /plan (Arquitecto)       Planificador           Workers (≤ 4 a la vez)        Tú
 ─────────────────►  issue ──────► contratos ──► wave en feat/issue-N ──► comprobaciones ──► PR / merge
  escribe plan/NN-*.md     uno por fila de la     cada uno en el worktree   ficheros ⊆ contrato,
  y una issue de GitHub    tabla de tareas        de la issue, solo con     quality gate,
                           del plan, en JSON      sus ficheros              un commit por contrato
```

1. **Arquitecto.** La skill `/plan` diseña contigo un cambio y lo escribe en `plan/NN-<nombre>.md`. Termina con una tabla «Diseño y tareas»: una fila por tarea, con sus ficheros, su effort y sus dependencias. Si se lo pides, publica el plan como issue de GitHub.
2. **Planificador.** Lee la issue y devuelve un contrato por fila, en JSON validado con un esquema. Cada contrato dice:
   - los únicos ficheros que puede tocar;
   - las firmas que necesita, pegadas, para que el worker no tenga que buscarlas;
   - una especificación y sus tests.
3. **Wave.** Cada issue tiene su propio worktree y su rama (`feat/issue-N`). Trabajan hasta cuatro workers a la vez. Cuando uno termina, arrancan los siguientes contratos que ya no esperan a nadie (despacho continuo, en orden de dependencias).
4. **Verificación por código, de la comprobación más barata a la más cara:**
   1. los ficheros que ha tocado el worker tienen que estar en su contrato (lo demás se deshace);
   2. tiene que pasar el quality gate (ruff, basedpyright estricto y pytest);
   3. después, un commit por contrato (Conventional Commits).

   Un contrato que falla tiene un reintento, con los errores del gate y un nivel más de effort. Si vuelve a fallar, se para y pide un rediseño.
5. **Integración.** Lo apruebas tú: o un PR que cierra la issue, o un merge local `--no-ff`. Ese PR es el único push de todo el flujo.

### Agentes

| Rol | Herramientas | Qué hace |
|---|---|---|
| Revisores de seguridad, tests, rendimiento y documentación | solo lectura | Auditoría del repositorio: cuatro sesiones en paralelo |
| General | lectura, escritura, Bash, skills y subagentes | Conversación libre. Ejecuta `/plan` y delega búsquedas en subagentes `Explore` |
| Planificador | solo lectura | Escribe los contratos de una issue |
| Worker | lectura, escritura y Bash | Ejecuta exactamente un contrato |

### Protecciones

- **Hooks** (`PreToolUse`): bloquean el borrado con `rm`, cualquier ruta fuera de la carpeta de trabajo (también dentro de comandos Bash) y las escrituras fuera del contrato. El agente recibe el motivo y tiene que buscar otra forma.
- **Worktrees:** los agentes nunca trabajan en tu checkout, y tu `main` no se toca hasta que lo apruebas.
- **Topes de coste:** cada agente tiene un tope de turnos y otro de dólares. El panel enseña los tokens y el coste por agente y por cuenta.
- **Cuentas:** detecta si Claude Code usa una suscripción o una API key, lee las ventanas de uso de 5 horas y 7 días, y pasa los agentes nuevos a la siguiente cuenta al llegar al 90 %.
- **Modo simulación:** recorre el flujo completo sin modelo, sin red y sin coste, para que cualquiera lo pueda probar.

## Roadmap

El plan completo, con las decisiones y el *Hecho cuando* de cada fase, está en [`plan/00-roadmap.md`](plan/00-roadmap.md).

| Fase | Entregable |
|---|---|
| 0 | Cimientos: paquete `agent_waves`, comando `waves`, herramientas estrictas y CI |
| 1–3 | Un agente, hooks y muchos agentes (sesiones, concurrencia, subagentes y auditoría) |
| 4–5 | API HTTP, lanzador con worktree y panel web |
| 6–7 | Cuentas y rotación, issues de GitHub y skills del repositorio |
| 8–10 | Planificador y contratos, la wave, y PR o merge |
| 11 | Modo simulación |
| 12 | Escaparate: GIF, costes medidos, repositorio de demostración público y `v0.1.0` |

El objetivo es **funcionar igual que la implementación de referencia**, rehecha como un paquete pequeño, tipado y con tests, en lugar de un único script.

## Qué hay en el repositorio (hoy)

| Ruta | Qué es |
|---|---|
| `src/chat_agentes/` | Proyecto 1, el chat: `orquestador.py` (Claude Agent SDK + FastAPI), `web/` (el panel y la ayuda de cuentas), `plantilla_gate/` (el quality gate que se instala al despachar una issue) y `simulacion/` (datos del modo simulación) |
| `src/facturas_api/` | Proyecto 2, la API de facturas: `main.py` (rutas), `models.py` (Pydantic), `db.py` (SQLite) y `reglas.py` (reglas de negocio) |
| `scripts/chat_agentes.sh` | Lanzador: crea el worktree de los agentes en el repositorio destino y arranca el chat |
| `tests/` | Tests con pytest, uno por módulo |
| `src/mi_proyecto/` | El paquete `uv` del Ejercicio 4 (un hola mundo) |
| `plan/` | El roadmap (`00-roadmap.md`) y `TODO.md`, que escribe el Arquitecto |
| `.claude/skills/` | Skills para los agentes: `plan` (Arquitecto), `plan-ticket` (ticket con criterios de aceptación), `tdd` (rojo → verde) y `python-developer` |
| `CLAUDE.md` | Las reglas que lee todo agente antes de trabajar aquí |
| `.env.example` | API keys opcionales para los agentes. Cópialo a `.env`, que nunca se commitea |

## Arrancar el chat

Desde la raíz de este proyecto. El `.` del final es el repositorio sobre el que trabajan los agentes: este mismo.

```bash
uv sync                                  # una vez: instala claude-agent-sdk, fastapi y uvicorn
./scripts/chat_agentes.sh mock .         # simulación, sin modelo ni coste · abre http://localhost:8000
./scripts/chat_agentes.sh real .         # agentes reales, con tu sesión de Claude Code
./scripts/chat_agentes.sh limpiar .      # borra el worktree de los agentes
```

Para pararlo, Ctrl+C en la terminal.

Los agentes no trabajan en tu carpeta, sino en un worktree creado a partir de tu último commit: `.claude/worktrees/chat-agentes`, en la rama `worktree-chat-agentes`. Por eso lo que quieras que vean (por ejemplo, una skill nueva) tiene que estar commiteado antes de arrancar. Si cambias algo después, ejecuta `limpiar` y vuelve a arrancar.

En modo real:

- comprueba que `echo $ANTHROPIC_API_KEY` sale vacío, o los agentes se cobrarán por API en vez de a tu suscripción;
- para ver las issues de GitHub, hace falta `gh auth login`.

Opciones extra, al final del comando: `--puerto 8010`, `--concurrencia 2`, `--modelo haiku` y `--velocidad 2` (esta última, solo en simulación).

También puedes apuntarlo a otro repositorio git (`./scripts/chat_agentes.sh mock ~/otro-repo`). Para que allí funcione `/plan`, ese repositorio necesita su propio `CLAUDE.md`, la skill `.claude/skills/plan/` y `plan/TODO.md`: puedes copiar los de este.

## La API de facturas

Un ERP simulado: valida y registra facturas de proveedores y las guarda en SQLite. Es el proyecto sobre el que trabajan los agentes del chat: las issues que despachas piden cambios en esta API.

```bash
uv run facturas-api        # http://localhost:8001/docs (el 8000 es del chat)
```

Todas las rutas salvo `/health` exigen la cabecera `X-API-Key: facturas-demo-2026` (variable `FACTURAS_API_KEY`). La base de datos es `facturas.db` en la carpeta desde la que la arrancas (variable `FACTURAS_DB`), y no se versiona.

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/health` | Comprobación de vida |
| POST | `/facturas/validar` | Reglas de negocio y estado sugerido (no guarda) |
| POST | `/facturas` | Registra la factura (201) o la actualiza si ya existe (200) |
| GET | `/facturas` · `/facturas/{numero}` · `/facturas/resumen` | Consultas |
| GET | `/proveedores/{cif}` | Maestro de proveedores (404 si no existe) |
| DELETE | `/facturas` | Vacía las facturas (reiniciar la demo) |

Un JSON que no cumple el modelo devuelve **422** indicando el campo.

Las reglas (`reglas.py`) sugieren un estado:
- **rechazar** si base + IVA no coincide con el total;
- **revisar** si el CIF falta o no tiene formato válido, si el proveedor no está en el maestro o no está homologado, o si el total es de 5.000 € o más;
- **OK** en el resto de casos.

```bash
curl -H "X-API-Key: facturas-demo-2026" http://localhost:8001/facturas/resumen
```

### Deuda dejada a propósito

La API trae tres problemas para que los agentes tengan trabajo de verdad. Son las tres issues de ejemplo del chat:

1. **Falta un informe de facturación por proveedor.**
2. **`GET /facturas` no pagina.**
3. **La API arranca con una clave por defecto conocida** si falta `FACTURAS_API_KEY`.

Además, `db.py` y `models.py` no pasan basedpyright estricto. El contrato que los toque tiene que dejarlos en `GATE: PASS`.

## Requisitos

- Linux, macOS o WSL, con `git` y [`uv`](https://docs.astral.sh/uv/)
- Python 3.12 o superior
- Claude Code con la sesión iniciada (`/login`). Deja `ANTHROPIC_API_KEY` sin definir, salvo que quieras pagar por API
- La [CLI de GitHub](https://cli.github.com/) (`gh`) con sesión iniciada, para las issues y los pull requests

## Desarrollo

```bash
uv sync
uv run pytest -q       # solo recoge tests/
uv run chat-agentes --help
uv run facturas-api    # la API, en el puerto 8001
```

Cada fase se planifica como un ticket con criterios de aceptación (`plan-ticket`) y se construye test-first (`tdd`). Los tests nunca llaman al modelo real, salvo los marcados `live`.

## Créditos

agent-waves reproduce el comportamiento de **EBIS Agents**, el material de los Ejercicios 4 y 5 (Tema 11 · Sesión 3, *Orquestar agentes con Claude Code y el Claude Agent SDK*) del máster de EBIS Business Techschool. El código original y el enunciado del ejercicio son de EBIS. Ya no están en la versión actual del repositorio, pero siguen en el historial de git: commit `d1c1416`, carpeta `example/`.

## Licencia

Todavía sin licencia: está prevista una licencia MIT para el código propio de agent-waves en la Fase 0. El material de EBIS que queda en el historial de git no está cubierto por ella.
