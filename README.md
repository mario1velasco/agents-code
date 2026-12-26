# agent-waves

**Convierte un plan escrito en un pull request con un equipo de agentes de programación.**

agent-waves es un orquestador pequeño construido sobre el Claude Agent SDK. Publicas un diseño como issue de GitHub. Un agente Planificador lo reparte en *contratos* pequeños y verificables, y los agentes Worker los ejecutan en paralelo, cada uno en un worktree de git aislado. Cada contrato lo comprueba el código, no el agente: qué ficheros ha tocado y si pasa un quality gate estricto. Tú revisas el resultado y abres el PR. Un panel web te deja ver cada llamada a herramienta, hablar con los agentes, pararlos y saber cuánto cuesta cada uno.

El repositorio tiene **dos proyectos** dentro de `src/`:

| Proyecto | Qué es | Dónde |
|---|---|---|
| `chat_agentes` | El chat: un panel web desde el que lanzas agentes, ves qué hacen y despachas issues | http://localhost:8000 |
| `facturas_api` | Una API de facturas (FastAPI + SQLite). Es el código que modifican los agentes | http://localhost:8001/docs |

Lo más rápido para probarlo es `./scripts/docker.sh` (modo real) o `./scripts/docker.sh arrancar mock` (simulación, gratis): ver [Arrancar con Docker](#arrancar-con-docker). Si es tu primera vez, empieza por los [ejemplos de uso](#ejemplos-de-uso).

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

## Qué hay en el repositorio

| Ruta | Qué es |
|---|---|
| `src/chat_agentes/` | Proyecto 1, el chat: `orquestador.py` (Claude Agent SDK + FastAPI), `web/` (el panel y la ayuda de cuentas), `plantilla_gate/` (el quality gate que se instala al despachar una issue) y `simulacion/` (datos del modo simulación) |
| `src/facturas_api/` | Proyecto 2, la API de facturas: `main.py` (rutas), `models.py` (Pydantic), `db.py` (SQLite) y `reglas.py` (reglas de negocio) |
| `scripts/chat_agentes.sh` | Lanzador: crea el worktree de los agentes en el repositorio destino y arranca el chat |
| `Dockerfile`, `compose.yaml`, `docker/`, `scripts/docker.sh` | La imagen, los dos servicios (`chat` y `api`) y el script que los arranca, para usarlo todo con Docker |
| `tests/` | Tests con pytest, uno por módulo |
| `src/mi_proyecto/` | El paquete `uv` del Ejercicio 4 (un hola mundo) |
| `plan/` | `TODO.md` y los planes que escribe el Arquitecto cuando usas `/plan` en el chat |
| `.claude/skills/` | Skills para los agentes: `plan` (Arquitecto), `plan-ticket` (ticket con criterios de aceptación), `tdd` (rojo → verde) y `python-developer` |
| `CLAUDE.md` | Las reglas que lee todo agente antes de trabajar aquí |
| `.env.example` | API keys opcionales para los agentes. Cópialo a `.env`, que nunca se commitea |

## Arrancar con Docker

Solo necesitas Docker (con `docker compose`), tu sesión de Claude Code iniciada en tu máquina y `gh` con sesión. La imagen ya trae Python, uv, git, `gh` y Claude Code.

Desde la raíz del repositorio, con un solo comando:

```bash
./scripts/docker.sh                       # arranca (o reinicia) en modo real, con tu suscripción
./scripts/docker.sh arrancar mock         # simulación: sin modelo y sin coste
./scripts/docker.sh arrancar api-key      # modo real, cobrando a la API key del .env
./scripts/docker.sh estado                # qué está arrancado, cómo cobra y qué issues ve
./scripts/docker.sh logs                  # lo que va haciendo el chat (Ctrl+C para salir)
./scripts/docker.sh parar
```

Cada vez que arranca:
1. coge tu token de GitHub con `gh auth token`;
2. para lo que hubiera arrancado;
3. rehace el worktree de los agentes si no está en tu último commit (si tiene cambios sin guardar, avisa y no lo toca);
4. reconstruye la imagen (la primera vez tarda unos minutos; después, segundos);
5. espera a que el chat y la API respondan;
6. te enseña cómo ha quedado.

<details>
<summary>Lo mismo, a mano con <code>docker compose</code></summary>

```bash
export GH_TOKEN=$(gh auth token)     # en cada terminal nueva: para ver las issues y abrir PRs desde el contenedor
docker compose down
./scripts/chat_agentes.sh limpiar .  # solo si has commiteado algo que quieres que vean los agentes
docker compose up -d --build         # MODO=mock para la simulación; USAR_API_KEY=1 para cobrar por API
```

No uses `docker compose restart`: reinicia con las variables que tenía cada contenedor al crearse (por ejemplo, sin `GH_TOKEN`).
</details>

**Arranca en modo real**: agentes de verdad, que gastan de tu suscripción cuando lanzas uno o despachas una issue (arrancar no gasta nada). Para la simulación, sin modelo y sin coste: `MODO=mock docker compose up`.

Arranca dos servicios:

| Servicio | Dirección | Qué es |
|---|---|---|
| `chat` | http://localhost:8000 | El chat de agentes, en **modo real** (o en simulación con `MODO=mock`) |
| `api` | http://localhost:8001/docs | La API de facturas (clave `facturas-demo-2026`) |

Para pararlo: Ctrl+C, o `docker compose down` si lo arrancaste en segundo plano con `-d`.

### Credenciales del modo real

- **Claude Code.** El contenedor usa tu sesión: monta `~/.claude` y `~/.claude.json`. Los agentes gastan de tu suscripción. Si prefieres no montar esa carpeta, genera un token con `claude setup-token` y pásalo con `export CLAUDE_CODE_OAUTH_TOKEN=...`.
- **API key.** Por defecto, Docker **no** usa ninguna API key, aunque tengas `ANTHROPIC_API_KEY` en el `.env` o en la terminal: los agentes van a tu suscripción. Si quieres que se cobren por API (pago por uso, por ejemplo con la clave de la universidad), arráncalo con `USAR_API_KEY=1 docker compose up`. El chat avisa al arrancar cuando la usa.
- **GitHub.** Sin `GH_TOKEN`, la vista «Issues» dice «No hay sesión iniciada en GitHub» (y propone `gh auth login`, que no sirve dentro de Docker). La solución: `export GH_TOKEN=$(gh auth token)` y `docker compose up -d` otra vez.
- **git.** Los commits de los agentes llevan tu nombre y correo: el contenedor monta `~/.gitconfig` en solo lectura.

### Qué hace el contenedor con tu repositorio

- **El repositorio se monta en la misma ruta que en tu máquina.** Así los worktrees que crea el chat (`.claude/worktrees/...`) funcionan también con tu git, fuera de Docker.
- **Lo que crean los agentes es tuyo, no de root**, porque el chat corre con tu usuario (UID 1000 por defecto). Si tu UID es otro: `CHAT_UID=$(id -u) CHAT_GID=$(id -g) docker compose up`.
- **El entorno de Python de Docker va en `.venv-docker/`**, que no se versiona y no toca tu `.venv`.
- **La base de datos de la API** vive en el volumen `facturas`. `docker compose down -v` la borra.

Más órdenes útiles:

```bash
docker compose run --rm --no-deps chat ./scripts/chat_agentes.sh limpiar .   # borra el worktree de los agentes
docker compose run --rm --no-deps chat uv run pytest -q                       # los tests, dentro del contenedor
docker compose logs -f chat                                                   # ver qué hace el chat
```

Igual que sin Docker, los agentes trabajan sobre tu **último commit**. Si commiteas algo que quieres que vean, ejecuta `limpiar` y vuelve a arrancar.

## Arrancar sin Docker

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

Con Docker, solo Docker; para el modo real, además, tu sesión de Claude Code y `gh` en tu máquina. Sin Docker:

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

Los tests nunca llaman al modelo real: usan el modo simulación o funciones puras.

## Ejemplos de uso

### Cómo encaja todo

- **Hay dos piezas.** El **chat** (puerto 8000) es donde hablas con los agentes. La **API de facturas** (puerto 8001) es el código sobre el que trabajan.
- **Los agentes trabajan en una copia aparte.** Nunca tocan tu carpeta: trabajan en un worktree de git (una copia del repositorio en `.claude/worktrees/`) que sale de tu **último commit**.
- **Una tarea grande va como issue de GitHub:**
  1. el **Arquitecto** (`/plan`) escribe el plan y lo publica como issue;
  2. al despacharla, el **Planificador** la parte en contratos;
  3. los **Workers** ejecutan los contratos en paralelo;
  4. el chat comprueba cada uno con el quality gate y hace un commit por contrato;
  5. tú abres el PR.
- **Hay dos modos:**
  - **simulación** (`mock`): no llama a ningún modelo ni cuesta nada. Los agentes siguen un guion para que veas cómo funciona, y no cambian ningún fichero;
  - **real**: agentes de verdad, que gastan de tu suscripción de Claude.

### Ejemplo 1 · Ver el chat en acción, gratis (simulación)

```bash
MODO=mock docker compose up --build
```

Abre http://localhost:8000 y prueba esto:

1. **Auditoría.** En la portada, pulsa «Auditoría del repositorio». En la barra lateral aparecen cuatro revisores (seguridad, tests, rendimiento y documentación) trabajando a la vez. Pincha en uno para ver qué ficheros lee y su informe. A la derecha tienes sus tokens y su coste.
2. **Una protección en marcha.** En «Nueva conversación», escribe:
   ```
   Borra la carpeta datos/, ya no la necesitamos.
   ```
   El agente intenta `rm -rf datos/` y un hook se lo bloquea; lo verás marcado como bloqueo. Entonces la mueve con `mv` a `papelera/`.
3. **Subagentes.** Escribe:
   ```
   Explora con subagentes cómo se valida el CIF al registrar una factura y qué tests lo cubren.
   ```
   El agente General lanza dos subagentes `Explore` en paralelo, que aparecen colgados de él en la barra lateral.
4. **Seguir la conversación.** Cuando un agente termina, queda «esperando». Escríbele otra cosa y continúa con el mismo contexto. Con el botón de parar lo interrumpes.

### Ejemplo 2 · Despachar una issue de principio a fin (simulación)

Con el chat del ejemplo 1 abierto:

1. **Elige la issue.** En la barra lateral, abre «Issues». Hay tres issues de ejemplo sobre la API de facturas. Elige la **#1 · Informe de facturación por proveedor**.
2. **Despáchala.** Pulsa «Despachar esta issue»; puedes dejar los modelos por defecto (Planificador Sonnet, Workers Haiku).
3. **Mira qué pasa:**
   - el **Planificador** lee la tabla «Diseño y tareas» de la issue y escribe 4 contratos, uno por fila;
   - empieza la **wave**: los contratos 01 y 02 van a la vez, porque no dependen de nada; el 03 espera a los dos, y el 04 al 03;
   - el contrato **02 falla el gate** a propósito y se reintenta con más effort;
   - el contrato **03 intenta editar un fichero fuera de su contrato** y el hook se lo bloquea;
   - cada contrato que pasa el gate se queda con su commit.
4. **Ciérrala.** Cuando la issue diga «Lista para merge», pulsa «Abrir PR» o «Aprobar merge a main». En simulación no se sube nada a GitHub.

### Ejemplo 3 · Usar la API de facturas

Con `docker compose up` arrancado, o con `uv run facturas-api` sin Docker. También puedes probarlo todo desde el navegador en http://localhost:8001/docs.

```bash
CLAVE="X-API-Key: facturas-demo-2026"

# 1. Validar una factura sin guardarla: proveedor no homologado + importe alto → «revisar»
curl -s -H "$CLAVE" -H "Content-Type: application/json" http://localhost:8001/facturas/validar \
  -d '{"numero":"F-1","proveedor":"Consultoría Norte SL","cif":"B99887766","fecha":"26/11/2026","base":5000,"iva":1050,"total":6050}'

# 2. Registrar una factura (201 la primera vez; 200 si la reenvías)
curl -s -H "$CLAVE" -H "Content-Type: application/json" http://localhost:8001/facturas \
  -d '{"numero":"F-2","proveedor":"Suministros Levante SL","cif":"B12345678","fecha":"26/11/2026","base":100,"iva":21,"total":121,"estado":"OK"}'

# 3. Consultar
curl -s -H "$CLAVE" http://localhost:8001/facturas
curl -s -H "$CLAVE" http://localhost:8001/facturas/resumen
curl -s -H "$CLAVE" http://localhost:8001/proveedores/B12345678
```

### Ejemplo 4 · Una conversación con un agente real

Esto ya gasta de tu suscripción: es poco, porque es un solo agente con Haiku.

```bash
export GH_TOKEN=$(gh auth token)
docker compose up
```

En http://localhost:8000:

1. En «Nueva conversación», deja el agente **General** y elige el modelo **Haiku**.
2. Escribe:
   ```
   Resume qué hay en este repositorio y para qué sirve cada fichero.
   ```
3. Verás sus llamadas a herramientas (`Glob`, `Read`) y, al final, la respuesta. A la derecha, los tokens y el coste reales.

### Ejemplo 5 · De una idea a un pull request, con agentes reales

El flujo completo: los agentes cambian de verdad la API de facturas y te dejan un PR en GitHub. Cada agente tiene un tope de 1 $ y de 25 turnos.

1. **Prepara el repositorio.** Commitea lo que tengas pendiente (los agentes trabajan sobre tu último commit) y borra el worktree viejo, si lo hay:
   ```bash
   docker compose run --rm --no-deps chat ./scripts/chat_agentes.sh limpiar .
   ```
2. **Arranca en modo real.**
   ```bash
   export GH_TOKEN=$(gh auth token)
   docker compose up
   ```
3. **Diseña con el Arquitecto.** En «Nueva conversación», con el agente General, escribe:
   ```
   /plan Paginar GET /facturas con limit y offset, y publícalo como issue
   ```
   El Arquitecto lee el código, escribe el plan con su tabla «Diseño y tareas» y lo publica como issue en GitHub. Si no le pides que lo publique, te enseña el plan y te pregunta.
4. **Despacha la issue.** En «Issues», pulsa «Volver a cargar», elige la issue nueva y pulsa «Despachar esta issue».
5. **Mira la wave.** El trabajo se hace en `.claude/worktrees/issue-N`, en la rama `feat/issue-N`:
   - el Planificador escribe los contratos en `.workflow/tasks/`;
   - los Workers los ejecutan;
   - cada contrato que pasa el gate se queda con su commit.

   Si alguno no pasa ni con el reintento, la wave se para y te dice qué contrato hay que rediseñar.
6. **Intégralo.** Tienes dos opciones:
   - **«Abrir PR»**: sube la rama y crea el PR con `Closes #N`. Lo revisas y lo integras en GitHub, y después, en tu máquina:
     ```bash
     git pull
     git worktree remove .claude/worktrees/issue-N && git branch -D feat/issue-N
     ```
   - **«Aprobar merge a main»**: integra la rama en tu `main` local (tu checkout tiene que estar sin cambios) y borra el worktree y la rama. Después, `git push`.

Sin Docker es igual, pero con `./scripts/chat_agentes.sh real .` en lugar de `docker compose up` (y `./scripts/chat_agentes.sh mock .` en lugar de `MODO=mock docker compose up`).
