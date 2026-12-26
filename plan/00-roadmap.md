# agent-waves · Roadmap

## Objetivo

**agent-waves** es un orquestador pequeño de agentes de programación construido sobre el Claude Agent SDK. Recibe un plan escrito, publicado como issue de GitHub, y lo convierte en un pull request:

1. un **Arquitecto** diseña el cambio y escribe el plan (`/plan`);
2. un **Planificador** lo reparte en **contratos** pequeños y verificables;
3. los **workers** ejecutan los contratos en paralelo, en su propio worktree de git;
4. el código (no el agente) **verifica** cada contrato (ficheros permitidos más un quality gate) y hace un commit por contrato;
5. una persona lo aprueba y abre el PR.

Incluye un panel web para hablar con los agentes, ver cada llamada a herramienta, pararlos o continuarlos, y ver los tokens y el coste de cada uno.

Para quién es:

- **Para mí**, como herramienta para mis propios repositorios.
- **Para recruiters y revisores**, como proyecto de portfolio. Tiene que ser fácil de probar (un modo simulación que no necesita API key), fácil de leer (un paquete pequeño, tipado y con tests) y fácil de defender línea a línea.

## Reglas básicas

- **Mismo comportamiento que la referencia.** La referencia es *EBIS Agents* (material del Ejercicio 4, Tema 11 · Sesión 3 del máster de EBIS). Su copia funcional es `src/chat_agentes/`. El original (el PDF del ejercicio y el código) se borró del repositorio el 2026-12-26, pero sigue en el historial de git: commit `d1c1416`, carpeta `example/`, para poder contrastar cualquier comportamiento. agent-waves tiene que funcionar exactamente igual: los mismos flujos, comprobaciones, límites y demo de simulación (ver *Comportamiento de la referencia que hay que igualar*). Se pueden reutilizar y adaptar su código, sus prompts, su HTML y su quality gate. El README la cita.
- **Español** para el código, los identificadores, el README, la documentación y los textos del panel, como la referencia y como dice `CLAUDE.md`. Los commits siguen en inglés (Conventional Commits), también por `CLAUDE.md`.
- **Una fase = un ticket.** Cada fase se planifica con `plan-ticket` (historia de usuario y criterios de aceptación) y se construye test-first con `tdd`, un criterio de aceptación por ciclo rojo → verde.
- **Cada fase termina con algo demostrable**, escrito en su línea *Hecho cuando*.
- **Sin modelo real en los tests.** El SDK queda detrás de una interfaz. Los tests usan un ejecutor falso, y solo unos pocos tests marcados `live` llaman al modelo real.
- **El coste es una funcionalidad.** Cada agente tiene un tope de turnos y otro de dólares, y el panel siempre enseña los tokens y el coste.

## Cambio de rumbo (2026-12-26)

El proyecto pasa a tener dos proyectos dentro de `src/`:

1. **`src/chat_agentes/`, hecho.** Es una copia de EBIS Agents con nombres más claros, no una reescritura:
   - `orquestador.py`, `web/`, `plantilla_gate/`, `simulacion/` y el lanzador `scripts/chat_agentes.sh`;
   - el chat trabaja sobre este mismo repositorio, cuyo `CLAUDE.md` y skill `/plan` hacen de plantilla; por eso no hay una carpeta aparte con la plantilla;
   - los flujos en simulación dan el mismo resultado que el original (comparado con el mismo guion);
   - el JSON que lee el panel no cambia;
   - 15 tests en `tests/test_orquestador.py`;
   - todavía no pasa basedpyright estricto.
2. **`src/facturas_api/`, hecho.** Es la API de facturas sobre la que trabajan los agentes (FastAPI + SQLite):
   - es el estado *anterior* a las issues de ejemplo, reconstruido desde los ficheros de `mock/` de la referencia (`models.py`, `db.py` y `main.py`, quitando lo que añadía la issue #1);
   - `reglas.py` es nuevo (no estaba en el material): cuatro reglas puras;
   - nombres: `FACTURAS_API_KEY`, `FACTURAS_DB` y la clave `facturas-demo-2026`; puerto 8001, porque el 8000 es del chat;
   - 28 tests en `tests/test_reglas.py`, `tests/test_db.py` y `tests/test_facturas_api.py`;
   - las tres issues de ejemplo del chat describen su estado real, así que se pueden despachar de verdad;
   - deuda a propósito: `db.py` (7 errores) y `models.py` (4 errores) no pasan basedpyright estricto. Lo demás pasa el gate.

Las fases de abajo planeaban reescribir la herramienta desde cero. Hay que revisarlas con esta nueva estructura.

## Contexto (medido en el repositorio, 2026-12-23)

- El repositorio se creó para el Ejercicio 4 con `uv init --package`. Paquete `mi-proyecto` (`src/mi_proyecto/__init__.py`, un hola mundo), Python 3.12, y `pytest` como única dependencia de desarrollo.
- `CLAUDE.md`, `.claude/skills/plan/SKILL.md` y `plan/TODO.md` vienen del material del curso (`para_tu_repo/`) y están en español.
- GitHub: `mario1velasco/agent-waves`, privado. Se renombró el 2026-12-23 desde `ebis-orquestacion-ejercicio-4-repo-agentes`, y GitHub redirige la URL antigua. La issue #1 («Probar gh») está cerrada. La carpeta local conserva el nombre antiguo.
- También hay en el repositorio:
  - las skills `plan-ticket`, `tdd` y `python-developer` en `.claude/skills/`;
  - `.env.example`, con tres huecos para API keys (`ANTHROPIC_API_KEY`, `_2` y `_3`);
  - un `.gitignore` reforzado para secretos, `.workflow/` y `.claude/worktrees/`;
  - un `README.md` en español que describe el proyecto y su estado.
- La referencia, EBIS Agents, estaba en `example/Practica_4/ebis-agents/` (se borró el 2026-12-26; sigue en el historial de git: commit `d1c1416`, carpeta `example/`):
  - usa `claude-agent-sdk==0.2.190`, FastAPI, uvicorn y Pydantic;
  - tiene un único script de 1.293 líneas (`sdk/ebis_agents.py`), un panel de 611 líneas (`sdk/ebis_agents.html`), una página de ayuda de cuentas de 84 líneas (`sdk/ebis_agents_ayuda.html`), un lanzador (`scripts/ebis_agents.sh`) y un quality gate en bash (`reglas/`: ruff, basedpyright estricto y pytest);
  - de `mock/planificador/`, el script solo lee `plan.json`. Los ficheros de `S1` a `S4` son salidas de ejemplo que nada carga.

## Requisito previo · Ejercicio 5

El Ejercicio 5 se hace **en este repositorio, tal como está ahora**. Usa el `CLAUDE.md` y la skill `/plan` del curso y el paquete `mi-proyecto`:

1. `/plan` diseña un módulo de facturas y lo publica como issue #2.
2. Chat Agentes la despacha.
3. Un PR la cierra.

Tiene que hacerse **antes de la Fase 0**, por dos motivos:

- La Fase 0 adapta esos ficheros.
- Al despachar una issue, Chat Agentes commitea sus ficheros del gate (`scripts/gate.sh`, `ruff.strict.toml`, `pyrightconfig.strict.json`). La Fase 0 los sustituye por los nuestros.

El historial del repositorio conserva el ejercicio como punto de partida del proyecto.

**Hecho cuando:** el PR del Ejercicio 5 está integrado, `uv run pytest -q` pasa en `main` y la issue #2 está cerrada.

## Paridad con la referencia

| Capacidad de la referencia | Fase |
|---|---|
| Una sesión del SDK por agente (`ClaudeSDKClient`); coste y tokens del `ResultMessage` | 1 |
| Roles: cuatro revisores de solo lectura, un agente General con skills y subagentes, Planificador y Worker | 1 |
| Hooks: bloquear `rm`, confinar a la carpeta de trabajo, limitar la escritura a los ficheros del contrato, informar de cada herramienta | 2 |
| Tope de concurrencia (semáforo), continuar, parar (`interrupt`), cerrar, y subagentes colgados de su padre | 3 |
| Auditoría del repositorio: cuatro revisores en paralelo | 3 |
| API HTTP y el lanzador que crea y limpia el worktree de los agentes | 4 |
| Panel web: conversaciones, chat, ficha del agente, skills y hooks | 5 |
| Cuentas: detección de suscripción o API key, ventanas de uso de 5 horas y 7 días, rotación al 90 % | 6 |
| Issues de GitHub con `gh`, skills del repositorio y ficheros para copiar en un repositorio destino | 7 |
| Planificador con salida en JSON validada con un esquema y ajustada a la tabla de tareas del plan; dependencias; `STATE.md` | 8 |
| Wave: worktree por issue, hasta cuatro workers, comprobaciones baratas primero, gate, un commit por contrato y un reintento con más effort | 9 |
| Pull request (`Closes #N`) o merge local `--no-ff` | 10 |
| Modo simulación, sin modelo y sin coste | 11 |

## Comportamiento de la referencia que hay que igualar (medido en EBIS Agents el 2026-12-23; hoy, en `src/chat_agentes/`)

Los detalles que cada fase tiene que reproducir. Cuando se escriba el ticket de una fase, sus criterios de aceptación salen de aquí y del código de la referencia.

- **Fase 1 · Agentes.**
  - Un system prompt por rol. Los roles que no son internos añaden una regla de formato: como mucho 5 puntos, cada uno con `fichero:línea`.
  - Herramientas:
    - revisores: `Read`, `Grep` y `Glob`;
    - General: además `Bash`, `Write`, `Edit`, `Agent` y `Skill`, y carga las skills del repositorio (`skills="all"`);
    - Worker: `Read`, `Edit`, `Write`, `Bash`, `Grep` y `Glob`;
    - Planificador: solo lectura.
  - Modelos por defecto: Sonnet para el Planificador, Haiku para el Worker y, para el resto, el valor de `--modelo` (Sonnet).
  - Opciones: `permission_mode="dontAsk"`, `max_turns=25` y `max_budget_usd=1.00`; el `effort` sale del contrato (solo en los workers).
  - Tokens de `AssistantMessage.usage`: los de entrada más los leídos de caché, y los de salida. El coste, de `ResultMessage.total_cost_usd`.
- **Fase 2 · Hooks.**
  - `rm` se deniega en cualquier posición de un comando Bash, con un motivo que propone moverlo con `mv` a `papelera/`.
  - Se deniegan las rutas fuera de la carpeta: absolutas, con `~` y con `..`, también dentro de comandos Bash. Se ignoran el texto entre comillas simples y `/dev/null`.
  - Se deniegan los `Write`/`Edit` fuera de los ficheros del contrato.
  - Tipos de evento: cuenta, mensaje, tool, bloqueo, carpeta, contrato, subagente, informe, parar, parado, fin y error. Cada ejecución guarda sus 80 últimos eventos.
- **Fase 3 · Sesiones.**
  - Estados: en cola → trabajando → esperando → cerrado | error. Los subagentes terminan en *hecho* y entregan su informe al padre.
  - Una sesión se cierra tras 600 s sin un mensaje nuevo. Cuando termina un padre, se cierran sus subagentes que sigan trabajando.
  - La auditoría lanza cuatro encargos fijos (seguridad, tests, rendimiento y documentación), agrupados como «Auditoría N · HH:MM».
- **Fase 4 · Lanzador y API.**
  - `mock | real | limpiar [repositorio] [opciones]`; cualquier argumento extra pasa al servidor.
  - El worktree de los agentes es `.claude/worktrees/<nombre>`, en su propia rama, creado desde la rama actual y añadido a `info/exclude`.
  - Avisa si `ANTHROPIC_API_KEY` está definida, porque entonces los agentes se cobrarían por API.
  - Opciones: `--puerto 8000`, `--concurrencia 4`, `--modelo sonnet` y `--velocidad 1.0` (solo en simulación). Escucha solo en `127.0.0.1`.
  - El nombre del repositorio se lee del remoto `origin`, no de la carpeta del worktree.
- **Fase 5 · Panel.**
  - Portada: cuatro sugerencias (auditoría, un ejemplo de `/plan`, explorar con subagentes y borrar una carpeta).
  - Barra lateral: nueva conversación, la tabla de agentes, las issues (con un punto naranja cuando `gh` no se puede usar) y las conversaciones agrupadas por grupo y subgrupo.
  - Chat: markdown, llamadas a herramientas en línea, un estado «Pensando…», y parar, continuar y cerrar.
  - Columna derecha: la ficha del agente (rol, herramientas, cuenta, estado, bloqueos, tokens, coste y tiempo), las skills del repositorio («solo tú» cuando tienen `disable-model-invocation`) y los hooks activos.
  - Pie: las cuentas, con sus barras de uso.
  - Selectores de modelo y de cuenta. El panel consulta la API periódicamente y avisa cuando pierde la conexión.
- **Fase 6 · Cuentas.**
  - Una página de ayuda de cuentas (`/cuentas`) y un interruptor de rotación.
  - Un rate limit rechazado cuenta como 100 %. El panel enseña cuándo se reinicia la ventana de 5 horas y el coste por cuenta.
- **Fase 7 · GitHub y `/plan`.**
  - Cada error de `gh` (no instalado, sin permiso, sin sesión, no se pueden leer las issues) enseña un motivo, una línea de ayuda, el comando que lo arregla y un botón *Reintentar*.
  - Solo se listan las issues abiertas, 20 como mucho.
  - `/plan` escrito en el chat lanza al Arquitecto: escribe `plan/NN-<slug>.md`, lo añade a `plan/TODO.md` y solo lo publica como issue si se le pide. Después de un mensaje así, se vuelven a leer las issues.
- **Fase 8 · Planificador.**
  - El esquema JSON admite de 2 a 6 contratos. Cada uno tiene: título, slug, effort, dependencias, objetivo, ficheros, contexto, contratos pegados, especificación, tests y *hecho cuando*.
  - El lector de la tabla acepta tanto `01 · título` como `P1-01 …`. El bloque de Python «Firmas comunes» se pega en cada contrato.
  - Los ficheros de contrato se llaman `TASK-I<n>-NN-<slug>.md`. Llevan las secciones Objective, Files you may touch, Context files, Contracts you depend on, Specification, Gate y Done when, más *Previous attempt failed* en un reintento.
  - Los modelos del Planificador y de los workers se eligen al despachar la issue.
- **Fase 9 · Wave.**
  - Un worktree por issue (`.claude/worktrees/issue-N`), en la rama `feat/issue-N`, con `.workflow/` en `info/exclude`. Los ficheros del gate se commitean ahí como `chore: add quality gate`.
  - Los workers responden con un bloque: `STATUS: SUCCESS | BLOCKED`, `FILES_CHANGED`, `GATE` y `NOTES`.
  - Los ficheros tocados tienen que estar entre los del contrato más los de los contratos que siguen en marcha. Todo lo demás se deshace: los ficheros versionados se restauran y los nuevos se borran.
  - El gate lo ejecuta el código, con un timeout de 600 s. El tipo del commit (`docs`, `test` o `feat`) sale de los ficheros, con el ámbito `issue-N`.
  - Se pueden despachar varias issues a la vez.
- **Fase 10 · Integración.**
  - El cuerpo del PR lista cada contrato con su commit.
  - El merge se rechaza si el checkout principal tiene cambios sin commitear, y se aborta si hay conflicto. Después del merge se borran el worktree y la rama de la issue.
- **Fase 11 · Simulación.** No necesita modelo, red ni coste, y pasa por los mismos hooks:
  - tres issues de ejemplo: un informe por proveedor, paginar `GET /facturas` y una API key obligatoria;
  - tres cuentas de demostración (Personal al 82 %, Trabajo y API) que enseñan la rotación;
  - si se pide borrar algo, el `rm` se bloquea y se hace con `mv`; una ruta con `../` la bloquea el confinamiento de carpeta;
  - el contrato `-02` falla el gate una vez y se reintenta, y el contrato `-03` intenta editar un fichero fuera de su contrato;
  - dos subagentes `Explore` en paralelo;
  - `/plan` escribe un plan y, si se le pide, lo publica como issue nueva;
  - un precio por token para cada modelo, y esperas aleatorias divididas por `--velocidad`.

## Más allá de la paridad

Lo que hace mío el proyecto, y de lo que merece la pena hablar en una entrevista:

- **Un paquete, no un script.** Módulos pequeños con una sola responsabilidad (hooks, sesiones, flujo, GitHub, API), en vez de un fichero de 1.300 líneas.
- **Tests y CI.** Las funciones puras de hooks, lectura del plan y planificación tienen tests unitarios, y el ejecutor falso cubre los flujos. GitHub Actions lo ejecuta todo sin API key.
- **Tipado estricto.** El proyecto pasa su propio quality gate (ruff y basedpyright estricto).
- **Varias cuentas de verdad.** Las cuentas se configuran en `.env`, por ejemplo una API key de la universidad y otras de reserva. La referencia solo tiene una cuenta real: las demás son fichas de demostración.
- **Opcional:** guardar las ejecuciones y los costes en SQLite, para que el historial sobreviva a un reinicio.

## Estructura objetivo (primer borrador, se afina en la Fase 0)

```
src/agent_waves/
  roles.py         roles: system prompt, herramientas y modelo por defecto
  ejecutor.py      protocolo Ejecutor; EjecutorSdk (real) y EjecutorFalso (tests y simulación)
  hooks.py         decisiones puras (rm, carpeta, contrato) y adaptadores de hooks del SDK
  sesiones.py      modelo Ejecucion y su máquina de estados, buzón, semáforo y subagentes
  cuentas.py       cuentas, detección de credencial, ventanas de uso y rotación
  github.py        envoltorio de gh: sesión, issues y PR
  operaciones_git.py   worktrees, ficheros tocados, deshacer y commit
  flujo/
    plan.py        lectura de la tabla de tareas, contratos y grafo de dependencias
    wave.py        despacho continuo, verificación, reintento y fichero de estado
    gate.py        ejecución del quality gate
  api.py           aplicación FastAPI
  web/             panel estático (HTML, CSS y JS)
  cli.py           `waves servir | preguntar | auditar | limpiar`
plantillas/repo_destino/   CLAUDE.md, skill /plan, plan/TODO.md y quality gate
tests/
```

## Fases

### Fase 0 · Cimientos

- **Renombrar** el repositorio a `agent-waves`. El repositorio de GitHub y la URL del remoto ya están (2026-12-23). Falta la carpeta local: primero hay que parar Chat Agentes y después ejecutar `git worktree repair`.
- **Renombrar el paquete** de `mi-proyecto` a `agent-waves` (`src/agent_waves/`), con un comando `waves`.
- **Decidir qué se hace con el módulo de facturas del Ejercicio 5:** moverlo a `examples/` o quitarlo.
- **Adaptar los ficheros del curso** a agent-waves: `CLAUDE.md`, la skill `/plan`, el quality gate y su configuración.
- **Herramientas:** ruff y basedpyright estrictos, pytest con un marcador `live`, GitHub Actions (lint, tipos y tests) y licencia MIT. El README ya existe: hay que mantener al día su sección *Estado*.

**Hecho cuando:** el CI está en verde en `main` y `uv run waves --help` funciona.

### Fase 1 · Un agente

- Protocolo `Ejecutor` con dos implementaciones:
  - `EjecutorSdk`, que envuelve `ClaudeSDKClient`;
  - `EjecutorFalso`, con guion, para los tests.
- Roles: los cuatro revisores (herramientas de solo lectura), General (herramientas, skills y subagentes), Planificador y Worker.
- Opciones del agente: modo de permisos sin preguntas, carpeta de trabajo, modelo, tope de turnos y tope de dólares.
- Uso: tokens y coste leídos del mensaje de resultado.

**Hecho cuando:** `waves preguntar "Resume este repositorio"` responde y enseña los tokens y el coste.

### Fase 2 · Hooks

- Funciones de decisión puras:
  - bloquear `rm`;
  - bloquear rutas fuera de la carpeta de trabajo (absolutas, con `~` o con `..`, también dentro de comandos Bash);
  - bloquear escrituras fuera de la lista de ficheros del contrato.
- Cada decisión lleva un motivo que lee el agente.
- Adaptadores del SDK para `PreToolUse` y `PostToolUse`, y un registro de eventos por ejecución (herramienta, bloqueo, mensaje y fin).

**Hecho cuando:** un agente al que se le pide borrar una carpeta queda bloqueado, y el registro de eventos dice por qué. Las funciones de decisión tienen tests unitarios para cada regla.

### Fase 3 · Muchos agentes

- Un modelo `Ejecucion`: rol, encargo, modelo, cuenta, estado, tokens, coste, tiempo, eventos y chat.
- Estados: en cola → trabajando → esperando → cerrado | error.
- Un semáforo de concurrencia (4 por defecto) y un buzón por ejecución:
  - *continuar* manda un mensaje nuevo a la misma sesión;
  - *parar* la interrumpe;
  - *cerrar* la termina;
  - y un tiempo máximo de espera la cierra si nadie le escribe.
- Subagentes: los hooks `SubagentStart` y `SubagentStop` cuelgan cada subagente de la ejecución que lo lanzó.
- Auditoría del repositorio: los cuatro revisores en paralelo.

**Hecho cuando:** `waves auditar` lanza los cuatro revisores, nunca más que el tope a la vez, y enseña cada informe con su coste.

### Fase 4 · API y worktree

- Endpoints de FastAPI: estado, lanzar, continuar, parar, cerrar y auditoría.
- Lanzador (`waves servir <repositorio>`):
  1. crea el worktree de los agentes y su rama;
  2. lo añade a `.git/info/exclude`;
  3. arranca el servidor.
- `waves limpiar <repositorio>` borra el worktree y su rama.
- Los agentes nunca trabajan en el checkout del usuario.

**Hecho cuando:** se puede llevar una conversación entera con `curl`, y `git status` sigue limpio en el repositorio destino.

### Fase 5 · Panel web

- Un panel estático de una sola página, que consulta la API periódicamente:
  - una barra lateral con las conversaciones, agrupadas por issue o auditoría;
  - el chat, con las llamadas a herramientas en línea;
  - la ficha del agente: cuenta, estado, herramientas, bloqueos, tokens, coste y tiempo;
  - las skills del repositorio, los hooks activos y la carpeta de trabajo;
  - botones de parar, continuar y cerrar;
  - un selector de modelo.

**Hecho cuando:** el README tiene una captura o un GIF de una conversación real.

### Fase 6 · Cuentas

- **Detección de la credencial:** suscripción (Pro, Max) o API key, según lo que dice Claude Code al arrancar la sesión.
- **Ventanas de uso** (5 horas y 7 días), a partir de los eventos de rate limit.
- **Cuentas configuradas en `.env`:** la sesión local de Claude Code, API keys u otra carpeta de configuración. El `.env` no entra en git, y ninguna clave se registra ni se enseña.
- **Rotación:** los agentes nuevos pasan a la siguiente cuenta cuando la actual supera el 90 % de su ventana.

**Hecho cuando:** la ficha enseña bien *API key* o *Suscripción*. Con dos cuentas y un límite bajo de prueba, los agentes nuevos rotan.

### Fase 7 · GitHub

- Un envoltorio de `gh`: comprueba la sesión y, si falta, explica cómo arreglarlo; lista y recarga las issues abiertas.
- Leer las skills del repositorio destino de `.claude/skills/`.
- `plantillas/repo_destino/`: lo que un usuario copia en su repositorio (`CLAUDE.md`, `/plan`, `plan/TODO.md` y el quality gate), a partir de `src/chat_agentes/plantilla_gate/` y de los `CLAUDE.md`, `/plan` y `plan/TODO.md` de este repositorio.

**Hecho cuando:** el panel lista las issues abiertas del repositorio destino y su skill `/plan`.

### Fase 8 · Planificador y contratos

- El Planificador (solo lectura) devuelve los contratos en JSON, forzado con un esquema JSON y validado con Pydantic.
- Si la issue trae la tabla «Diseño y tareas», el resultado se ajusta a ella: un contrato por fila, con los mismos ficheros, effort y dependencias.
- **Grafo de dependencias:** orden topológico; los ciclos se rechazan con un mensaje claro.
- **Ficheros de contrato** en `.workflow/tasks/`, más un fichero `STATE.md` (backlog, en curso, hechos y bloqueados). `.workflow/` nunca se commitea.

**Hecho cuando:** al despachar una issue, el panel enseña sus contratos y los escribe en `.workflow/`. La lectura del plan y el grafo tienen tests unitarios.

### Fase 9 · Wave

- Un worktree y una rama por issue (`feat/issue-N`), con el quality gate instalado en el primer despacho.
- **Despacho continuo:** hasta cuatro workers. Cuando uno termina, arrancan los siguientes contratos desbloqueados.
- **Verificación por código, lo más barato primero:**
  1. ficheros tocados ⊆ ficheros permitidos (lo demás se deshace);
  2. el gate sobre los ficheros del contrato;
  3. un commit por contrato (Conventional Commits).
- **Fallos:** un reintento con los errores del gate y un nivel más de effort. Si vuelve a fallar, se marca para *rediseñar* y se para. Un worker que responde `BLOCKED` para la wave.

**Hecho cuando:** una issue en un repositorio de demostración termina con un commit por contrato, cada uno con `GATE: PASS`. Un fallo forzado del gate enseña el reintento.

### Fase 10 · Integración

- **Abrir un PR:** subir la rama y ejecutar `gh pr create`, con `Closes #N` y una línea por contrato y commit. Es el único push del flujo, y necesita un clic.
- **O hacer un merge local** con `--no-ff`. Se rechaza si el checkout principal tiene cambios sin commitear.
- Borrar el worktree y la rama de la issue después del merge.

**Hecho cuando:** un PR real en el repositorio de demostración cierra su issue al integrarse.

### Fase 11 · Modo simulación

- `waves servir --mock`: el `EjecutorFalso`, con issues de ejemplo, llamadas a herramientas creíbles, un reintento forzado, un comando bloqueado y un subagente.
- Sin modelo, sin red y sin coste. Un factor de velocidad acorta las demos.

**Hecho cuando:** cualquiera puede clonar el repositorio, ejecutar un comando y ver el flujo completo: issue → contratos → wave → listo para PR.

### Fase 12 · Escaparate

- **README:**
  - qué es y por qué;
  - un diagrama de la arquitectura;
  - un GIF;
  - un arranque rápido, en simulación y en real;
  - las decisiones de diseño;
  - los costes medidos de una ejecución real;
  - los créditos.
- **Un repositorio de demostración público**, con issues y PRs hechos por los agentes, enlazado desde el README.
- Publicar la versión `v0.1.0` y hacer público el repositorio.

**Hecho cuando:** el repositorio es público y su enlace está listo para el CV.

## Decisiones abiertas (cada una se cierra en el ticket de su fase)

- **Módulo de facturas del Ejercicio 5** (Fase 0): a `examples/` o fuera.
- **Librería de la CLI** (Fase 0): `argparse` (sin dependencias) o Typer.
- **Front del panel** (Fase 5): JavaScript sin librerías, o una ligera como htmx o Alpine.
- **Persistencia** (opcional, después de la Fase 10): en memoria, como la referencia, o en SQLite.

## Riesgos

- **Coste de la API.** Las ejecuciones reales gastan dinero, así que cada agente tiene un tope de dólares. Los tests nunca llaman al modelo, salvo los marcados `live`.
- **Cambios del SDK.** `claude-agent-sdk` cambia rápido. La versión está fijada, y todo lo específico del SDK vive en `ejecutor.py` y en los adaptadores de hooks.
- **Plataformas.** Solo Linux, macOS y WSL, igual que Claude Code con worktrees y bash.
- **Material del curso en el repositorio.** El código de EBIS Agents es de EBIS, y `src/chat_agentes/` es una copia suya. El PDF y el original ya no están en la versión actual, pero siguen en el historial (commit `d1c1416`). Antes de hacer público el repositorio (Fase 12), hay que pedir permiso a EBIS o limpiar el historial y sustituir la copia por código propio. Además, queda fuera de la licencia MIT, que solo cubre el código propio de agent-waves.
