#!/usr/bin/env bash
# Arranca, para y revisa el chat y la API con Docker, sin acordarse de nada.
#   ./scripts/docker.sh                    arrancar en modo real, con tu suscripción (igual que «arrancar»)
#   ./scripts/docker.sh arrancar [mock] [api-key]
#                                          para lo que haya, pone el worktree al día, reconstruye y arranca
#                                          mock: simulación, sin modelo ni coste · api-key: cobrar por API (la del .env)
#   ./scripts/docker.sh parar              para los dos servicios
#   ./scripts/docker.sh logs               lo que va haciendo el chat (Ctrl+C para salir)
#   ./scripts/docker.sh estado             qué está arrancado, cómo cobra y qué issues ve
set -euo pipefail
cd "$(dirname "$0")/.."                                                 # raíz del proyecto (compose.yaml)

CHAT=http://127.0.0.1:8000
API=http://127.0.0.1:8001
WT=.claude/worktrees/chat-agentes

error() { echo "Error: $1" >&2; exit 1; }

comprobar_requisitos() {
  command -v docker >/dev/null || error "no encuentro docker"
  docker compose version >/dev/null 2>&1 || error "no encuentro docker compose"
}

preparar_github() {                                                     # GH_TOKEN para «Issues» y los PR
  if [ -n "${GH_TOKEN:-}" ]; then return; fi
  if command -v gh >/dev/null && GH_TOKEN=$(gh auth token 2>/dev/null) && [ -n "$GH_TOKEN" ]; then
    export GH_TOKEN
  else
    unset GH_TOKEN
    echo "Aviso: gh no tiene sesión (gh auth login): el chat arrancará sin issues de GitHub."
  fi
}

poner_worktree_al_dia() {                                               # los agentes trabajan sobre tu último commit
  [ -d "$WT" ] || return 0
  [ "$(git -C "$WT" rev-parse HEAD)" != "$(git rev-parse HEAD)" ] || return 0
  if [ -n "$(git -C "$WT" status --porcelain)" ]; then
    echo "Aviso: el worktree de los agentes está desfasado pero tiene cambios sin guardar: no lo borro."
    echo "       Revísalo en $WT y, si no te sirven, ./scripts/chat_agentes.sh limpiar ."
    return 0
  fi
  ./scripts/chat_agentes.sh limpiar . >/dev/null
  echo "Worktree de los agentes rehecho desde tu último commit."
}

esperar() {                                                             # hasta que respondan los dos
  for _ in $(seq 1 120); do
    if curl -sf "$CHAT/api/estado" >/dev/null && curl -sf "$API/health" >/dev/null; then return 0; fi
    sleep 1
  done
  docker compose logs --tail 20 chat api
  error "el chat o la API no responden después de 2 minutos (arriba, sus últimos logs)"
}

estado() {
  if ! curl -sf "$CHAT/api/estado" >/dev/null; then
    echo "El chat no está arrancado. Para arrancarlo: ./scripts/docker.sh"
    return 0
  fi
  local modo cobro github
  modo=$(curl -s "$CHAT/api/estado" | python3 -c 'import json,sys; print("simulación (mock)" if json.load(sys.stdin)["mock"] else "real")')
  if [ "$modo" != real ]; then cobro="nadie: no llama al modelo"
  elif docker compose logs chat 2>/dev/null | grep -q "ANTHROPIC_API_KEY está definida"; then cobro="API key (pago por uso)"
  else cobro="tu suscripción"; fi
  github=$(curl -s "$CHAT/api/issues" | python3 -c '
import json, sys
d = json.load(sys.stdin)
numeros = ["#" + str(i["numero"]) for i in d["issues"]]
if d["github"]["ok"]:
    print("conectado · issues: " + (", ".join(numeros) or "ninguna abierta"))
else:
    print("sin conexión (" + d["github"]["motivo"] + ")")')
  echo
  echo "  Chat:    $CHAT   · modo $modo · cobra a $cobro"
  echo "  API:     $API/docs   · clave facturas-demo-2026"
  echo "  GitHub:  $github"
  if [ -d "$WT" ]; then echo "  Agentes: $WT · $(git -C "$WT" log --oneline -1 | cut -c1-60)"; fi
  echo
  echo "  Parar: ./scripts/docker.sh parar · Logs: ./scripts/docker.sh logs"
}

arrancar() {
  local modo=real usar_api=""
  for opcion in "$@"; do
    case "$opcion" in
      mock) modo=mock ;;
      api-key) usar_api=1 ;;
      *) error "opción desconocida: $opcion (las opciones son mock y api-key)" ;;
    esac
  done
  comprobar_requisitos
  preparar_github
  docker compose down --remove-orphans >/dev/null 2>&1 || true
  poner_worktree_al_dia
  echo "Arrancando (modo $modo)… la primera vez construye la imagen y tarda unos minutos."
  MODO=$modo USAR_API_KEY=$usar_api docker compose up -d --build --quiet-pull 2>&1 | grep -E "Error|error" || true
  esperar
  estado
}

case "${1:-arrancar}" in
  arrancar|reiniciar) shift || true; arrancar "$@" ;;
  parar) docker compose down; echo "Parado." ;;
  logs) docker compose logs -f chat ;;
  estado) estado ;;
  *) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
