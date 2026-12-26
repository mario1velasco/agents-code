# agents-code

**Tu propio Claude Code, en el navegador y con un equipo de agentes.**

Claude Code es el agente de programación de Anthropic: le hablas en la terminal y lee, cambia y prueba el código de tu repositorio. **agents-code es una versión propia de esa idea**, construida sobre el Claude Agent SDK, que es el mismo motor que usa Claude Code por dentro:

- hablas con los agentes desde un **panel web**, y ves en directo cada fichero que leen, cada comando que ejecutan y lo que cuesta cada uno;
- pueden trabajar **varios agentes a la vez**, cada uno con su papel, y siempre en una **copia aparte** de tu repositorio, nunca en tu carpeta;
- le das una **issue de GitHub** y un equipo de agentes la convierte en un **pull request**, con un commit por tarea y cada tarea comprobada por código antes de aceptarla.

```bash
./scripts/docker.sh        # y abre http://localhost:8000
```

## Claude Code y agents-code

| | Claude Code | agents-code |
|---|---|---|
| **Dónde lo usas** | En la terminal o en tu editor | En el navegador: un panel con conversaciones, agentes e issues |
| **Qué lo mueve** | Claude Code | Lo mismo: el Claude Agent SDK lanza un Claude Code por cada agente |
| **Cuántos agentes** | Una conversación por terminal, con sus subagentes | Varios a la vez (hasta 4 trabajando), cada uno con su papel: revisores, General, Planificador y Workers |
| **Dónde trabajan** | En tu carpeta | En un worktree de git (una copia del repositorio): tu carpeta no se toca hasta que tú lo apruebas |
| **Seguridad** | Te pide permiso para cada acción delicada | No pregunta: hooks en el código bloquean `rm`, cualquier ruta fuera del repositorio y los ficheros que no le tocan |
| **Coste** | El de la sesión, con `/cost` | Tokens y coste de cada agente, en directo. Tope de 1 $ y 25 turnos por agente |
| **Tareas grandes** | Se las vas pidiendo tú | Despachas una issue y el equipo la convierte en un PR |
| **Probarlo gratis** | — | Modo simulación: el mismo panel con agentes de guion, sin modelo y sin coste |

## Qué hay dentro

El repositorio tiene **dos proyectos** en `src/`:

| Proyecto | Qué es | Dónde |
|---|---|---|
| `chat_agentes` | **agents-code**, la herramienta: el panel web y los agentes | http://localhost:8000 |
| `facturas_api` | Un proyecto de prueba sobre el que trabajan los agentes: una API de facturas (FastAPI + SQLite) | http://localhost:8001/docs |

```
  Tú, en el navegador
        │
        ▼
  agents-code (:8000) ──lanza──► agentes de Claude ──trabajan en──► una copia de este repositorio (worktree)
                                                                          │
                                                                          ├─ cambian src/facturas_api
                                                                          └─ te dejan un pull request en GitHub
```

Los agentes trabajan sobre **este mismo repositorio**, y por eso lo primero que leen es su `CLAUDE.md`, con las reglas del proyecto. También pueden apuntar a otro repositorio git (ver [Sin Docker](#sin-docker)).

## Arrancar

Necesitas Docker, tu sesión de Claude Code iniciada en tu máquina (`claude` y después `/login`) y `gh` con sesión (`gh auth login`). La imagen trae todo lo demás.

```bash
./scripts/docker.sh                       # arranca (o reinicia) con agentes reales, que gastan de tu suscripción
./scripts/docker.sh arrancar mock         # simulación: sin modelo y sin coste
./scripts/docker.sh estado                # qué está arrancado, cómo cobra y qué issues ve
./scripts/docker.sh logs                  # lo que va haciendo el chat (Ctrl+C para salir)
./scripts/docker.sh parar
```

Al terminar te enseña cómo ha quedado:

```
  Chat:    http://127.0.0.1:8000   · modo real · cobra a tu suscripción
  API:     http://127.0.0.1:8001/docs   · clave facturas-demo-2026
  GitHub:  conectado · issues: #2
  Agentes: .claude/worktrees/chat-agentes · a9663d4 …
```

Arrancar no gasta nada: solo se gasta cuando lanzas un agente o despachas una issue.

## Cómo se usa

En el panel hay tres formas de trabajar.

### 1. Conversar con un agente, como en Claude Code

Pulsa «Nueva conversación» y elige el agente (normalmente, **General**) y el modelo (Haiku, Sonnet u Opus). Después escribe lo que quieras:

```
Resume qué hay en este repositorio y para qué sirve cada fichero.
Añade un test para el caso de un CIF que termina en letra.
Explora con subagentes cómo se valida el CIF y qué tests lo cubren.
```

- **Mientras trabaja**, ves cada herramienta que usa (`Read`, `Grep`, `Bash`, `Edit`…) y, a la derecha, sus tokens y su coste.
- **Cuando termina**, queda «esperando». Si le escribes otra cosa, sigue con el mismo contexto. Con el botón de parar lo interrumpes.
- **Lo que cambia** se queda en su worktree (`.claude/worktrees/chat-agentes`), no en tu carpeta.

### 2. Auditar el repositorio

Pulsa «Auditoría del repositorio». Cuatro revisores, de seguridad, tests, rendimiento y documentación, leen el código a la vez, sin poder cambiar nada, y cada uno te deja como mucho 5 hallazgos con su `fichero:línea`.

### 3. De una issue a un pull request

Para tareas más grandes trabaja un equipo:

```
 Arquitecto (/plan)  →  issue de GitHub  →  Planificador  →  Workers (hasta 4 a la vez)  →  comprobación  →  PR
 diseña contigo         el plan, con su     lo parte en      cada uno hace un contrato,     ficheros +
 y escribe el plan      tabla de tareas     contratos        en la rama feat/issue-N        quality gate
```

1. **Arquitecto.** En una conversación escribes `/plan <lo que quieres> y publícalo como issue`. Lee el código, escribe el plan con una tabla «Diseño y tareas» (una fila por tarea, con sus ficheros y dependencias) y lo publica en GitHub.
2. **Despachar.** En «Issues», pulsas «Volver a cargar», eliges la issue y pulsas «Despachar esta issue».
3. **Planificador.** Convierte cada fila de la tabla en un **contrato**: qué ficheros puede tocar ese worker, qué tiene que hacer y qué tests lo comprueban.
4. **Workers.** Cada uno ejecuta su contrato. Los que no dependen de nadie van a la vez; los demás esperan a sus dependencias.
5. **Comprobación, por código.** El agente no decide si ha terminado bien: lo decide el código.
   - **Ficheros:** si ha tocado algo fuera de su contrato, se deshace.
   - **Quality gate:** tiene que pasar ruff, basedpyright estricto y sus tests.
   - **Commit:** si pasa, se hace un commit. Si falla, se reintenta una vez con los errores y más esfuerzo, y si vuelve a fallar, se para.
6. **Tú decides.** «Abrir PR» sube la rama y crea el pull request (`Closes #N`); «Aprobar merge a main» lo integra en local.

## Cómo funciona por dentro

### Los agentes

| Agente | Herramientas | Qué hace |
|---|---|---|
| Revisores (seguridad, tests, rendimiento y documentación) | Solo lectura | La auditoría: cuatro a la vez |
| General | Lectura, escritura, Bash, skills y subagentes | La conversación libre. Ejecuta `/plan` y delega búsquedas en subagentes `Explore` |
| Planificador | Solo lectura | Escribe los contratos de una issue (Sonnet) |
| Worker | Lectura, escritura y Bash | Ejecuta exactamente un contrato (Haiku) |

Cada agente es una sesión del Claude Agent SDK (`ClaudeSDKClient`), es decir, un Claude Code con su rol, su modelo y sus herramientas. Las skills del repositorio (`.claude/skills/`) las carga el agente General: por eso funciona `/plan`.

### Las protecciones

- **Hooks**: funciones de Python que el SDK llama antes de cada herramienta.
  - Bloquean el borrado con `rm`, cualquier ruta fuera de la carpeta de trabajo (también dentro de un comando Bash) y la escritura de ficheros que no son de su contrato.
  - El agente recibe el motivo y busca otra forma: por ejemplo, mueve la carpeta con `mv` en vez de borrarla.
- **Worktrees**: los agentes nunca trabajan en tu carpeta.
  - Las conversaciones van en `.claude/worktrees/chat-agentes` y cada issue en `.claude/worktrees/issue-N`, en ramas propias.
  - Es una función de git: el mismo repositorio, con otra carpeta de trabajo. Salen de tu **último commit**, así que lo que quieras que vean los agentes tiene que estar commiteado.
- **Topes**: 25 turnos y 1 $ por agente, y como mucho 4 agentes trabajando a la vez (los demás esperan en cola).
- **Cuentas**: detecta si Claude Code usa una suscripción o una API key, y enseña el uso de las ventanas de 5 horas y 7 días.

## Ejemplos

### Ejemplo 1 · Verlo funcionar, gratis

```bash
./scripts/docker.sh arrancar mock
```

En http://localhost:8000:

1. **Auditoría.** Pulsa «Auditoría del repositorio». Aparecen cuatro revisores trabajando a la vez. Pincha en uno para ver qué lee y su informe.
2. **Una protección en marcha.** En «Nueva conversación», escribe `Borra la carpeta datos/, ya no la necesitamos.` El hook bloquea el `rm -rf datos/` y el agente la mueve con `mv` a `papelera/`.
3. **Subagentes.** Escribe `Explora con subagentes cómo se valida el CIF al registrar una factura y qué tests lo cubren.` El General lanza dos subagentes `Explore` a la vez.
4. **Una issue de principio a fin.** En «Issues», elige la **#1 · Informe de facturación por proveedor** y pulsa «Despachar esta issue». Verás:
   - el Planificador escribe 4 contratos;
   - los contratos 01 y 02 van a la vez;
   - el 02 falla el gate a propósito y se reintenta;
   - el 03 intenta tocar un fichero que no es suyo y se le bloquea.

   Al final, «Abrir PR». En simulación no se sube nada a GitHub.

### Ejemplo 2 · Una conversación real (cuesta muy poco)

```bash
./scripts/docker.sh
```

En «Nueva conversación», deja el agente **General**, elige **Haiku** y escribe:

```
Resume qué hay en este repositorio y para qué sirve cada fichero.
```

Verás sus `Glob` y `Read` y la respuesta, con los tokens y el coste reales.

### Ejemplo 3 · De una idea a un pull request, con agentes reales

1. **Arranca.** Commitea lo que tengas pendiente, porque los agentes trabajan sobre tu último commit, y arranca: `./scripts/docker.sh`.
2. **Diseña con el Arquitecto.** En «Nueva conversación», con el agente General:
   ```
   /plan Paginar GET /facturas con limit y offset, y publícalo como issue
   ```
3. **Despacha.** En «Issues», pulsa «Volver a cargar», elige la issue nueva y pulsa «Despachar esta issue».
4. **Mira la wave.** Trabaja en `.claude/worktrees/issue-N` (rama `feat/issue-N`): un commit `chore: add quality gate` y después uno por contrato.
5. **Intégralo:**
   - **«Abrir PR»**: lo revisas y lo integras en GitHub, y después, en tu máquina:
     ```bash
     git pull
     git worktree remove .claude/worktrees/issue-N && git branch -D feat/issue-N
     ```
   - **«Aprobar merge a main»**: integra la rama en tu `main` local. Tu checkout tiene que estar sin cambios. Después, `git push`.

### Ejemplo 4 · Usar la API de facturas

Con el chat arrancado (o con `uv run facturas-api` sin Docker). También desde el navegador, en http://localhost:8001/docs.

```bash
CLAVE="X-API-Key: facturas-demo-2026"

# Validar sin guardar: proveedor no homologado + importe alto → «revisar»
curl -s -H "$CLAVE" -H "Content-Type: application/json" http://localhost:8001/facturas/validar \
  -d '{"numero":"F-1","proveedor":"Consultoría Norte SL","cif":"B99887766","fecha":"26/11/2026","base":5000,"iva":1050,"total":6050}'

# Registrar (201 la primera vez; 200 si la reenvías) y consultar
curl -s -H "$CLAVE" -H "Content-Type: application/json" http://localhost:8001/facturas \
  -d '{"numero":"F-2","proveedor":"Suministros Levante SL","cif":"B12345678","fecha":"26/11/2026","base":100,"iva":21,"total":121,"estado":"OK"}'
curl -s -H "$CLAVE" http://localhost:8001/facturas/resumen
```

## La API de facturas (el proyecto de prueba)

Un ERP simulado: valida y registra facturas de proveedores y las guarda en SQLite. Todas las rutas salvo `/health` exigen la cabecera `X-API-Key: facturas-demo-2026` (variable `FACTURAS_API_KEY`).

| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/health` | Comprobación de vida |
| POST | `/facturas/validar` | Reglas de negocio y estado sugerido (no guarda) |
| POST | `/facturas` | Registra la factura (201) o la actualiza si ya existe (200) |
| GET | `/facturas` · `/facturas/{numero}` · `/facturas/resumen` | Consultas |
| GET | `/proveedores/{cif}` | Maestro de proveedores (404 si no existe) |
| DELETE | `/facturas` | Vacía las facturas (reiniciar la demo) |

Un JSON que no cumple el modelo devuelve **422** indicando el campo. Las reglas (`reglas.py`) sugieren un estado:
- **rechazar**, si base + IVA no coincide con el total;
- **revisar**, si el CIF falta o no es válido, si el proveedor no está en el maestro o no está homologado, o si el total es de 5.000 € o más;
- **OK**, en el resto de casos.

**Trae deuda a propósito**, para que los agentes tengan trabajo de verdad:
- falta un informe por proveedor;
- `GET /facturas` no pagina;
- la API arranca con una clave por defecto conocida.

Son las tres issues de ejemplo del modo simulación. Además, `db.py` y `models.py` no pasan basedpyright estricto, así que el contrato que los toque tiene que arreglarlos.

## Más detalles

### Docker

<details>
<summary>Lo que hace <code>scripts/docker.sh</code>, y cómo hacerlo a mano con <code>docker compose</code></summary>

Cada vez que arranca:
1. coge tu token de GitHub con `gh auth token`;
2. para lo que hubiera;
3. rehace el worktree de los agentes si no está en tu último commit (si tiene cambios sin guardar, avisa y no lo toca);
4. reconstruye la imagen (la primera vez tarda unos minutos; después, segundos);
5. arranca;
6. espera a que todo responda.

A mano:

```bash
export GH_TOKEN=$(gh auth token)     # en cada terminal nueva
docker compose down
./scripts/chat_agentes.sh limpiar .  # solo si has commiteado algo que quieres que vean los agentes
docker compose up -d --build         # MODO=mock para la simulación; USAR_API_KEY=1 para cobrar por API
```

No uses `docker compose restart`: reinicia con las variables que tenía cada contenedor al crearse (por ejemplo, sin `GH_TOKEN`).
</details>

- **Claude Code**: el contenedor usa tu sesión, porque monta `~/.claude` y `~/.claude.json`. Si prefieres no montarlas, genera un token con `claude setup-token` y pásalo con `export CLAUDE_CODE_OAUTH_TOKEN=...`.
- **API key**: por defecto no se usa ninguna, aunque tengas `ANTHROPIC_API_KEY` en el `.env`. Para cobrar por API (pago por uso): `./scripts/docker.sh arrancar api-key`.
- **GitHub**: `gh` dentro del contenedor usa `GH_TOKEN`. Sin él, «Issues» dice «No hay sesión iniciada en GitHub».
- **git**: los commits de los agentes llevan tu nombre, porque se monta tu `~/.gitconfig` en solo lectura.
- **Tu repositorio** se monta en la misma ruta que en tu máquina, para que los worktrees sirvan también a tu git.
  - Lo que crean los agentes es tuyo, no de root (UID 1000; si el tuyo es otro, `CHAT_UID=$(id -u) CHAT_GID=$(id -g)`).
  - El entorno de Python va en `.venv-docker/`, no en tu `.venv`.
  - La base de datos de la API vive en el volumen `facturas`.

### Sin Docker

```bash
uv sync                                  # una vez
./scripts/chat_agentes.sh real .         # agentes reales; el «.» es el repositorio sobre el que trabajan
./scripts/chat_agentes.sh mock .         # simulación
./scripts/chat_agentes.sh limpiar .      # borra el worktree de los agentes
uv run facturas-api                      # la API, en el puerto 8001
```

- **API key:** comprueba que `echo $ANTHROPIC_API_KEY` sale vacío, o los agentes se cobrarán por API.
- **Opciones extra:** al final del comando, `--puerto 8010`, `--concurrencia 2`, `--modelo haiku` y `--velocidad 2` (esta última, solo en simulación).
- **Otro repositorio:** en lugar del `.`, pon la ruta de otro repositorio git (`./scripts/chat_agentes.sh real ~/otro-repo`). Para que allí funcione `/plan`, necesita su propio `CLAUDE.md`, la skill `.claude/skills/plan/` y `plan/TODO.md`.

### Qué hay en el repositorio

| Ruta | Qué es |
|---|---|
| `src/chat_agentes/` | agents-code: `orquestador.py` (Claude Agent SDK + FastAPI), `web/` (el panel), `plantilla_gate/` (el quality gate que se instala al despachar una issue) y `simulacion/` |
| `src/facturas_api/` | La API de prueba: `main.py` (rutas), `models.py` (Pydantic), `db.py` (SQLite) y `reglas.py` |
| `scripts/docker.sh` · `scripts/chat_agentes.sh` | Arrancar con Docker · el lanzador del chat (crea el worktree y arranca el servidor) |
| `Dockerfile` · `compose.yaml` · `docker/` | La imagen y los dos servicios (`chat` y `api`) |
| `tests/` | Tests con pytest, uno por módulo. Nunca llaman al modelo real |
| `.claude/skills/` | Skills para los agentes: `plan` (el Arquitecto), `plan-ticket`, `tdd` y `python-developer` |
| `CLAUDE.md` · `plan/` | Las reglas que lee todo agente · los planes que escribe el Arquitecto |
| `src/mi_proyecto/` | El hola mundo del ejercicio con el que empezó el repositorio |

### Desarrollo

```bash
uv sync
uv run pytest -q
uv run chat-agentes --help
```
