#!/usr/bin/env bash
# Chat Agentes sobre un worktree del repositorio (rama worktree-chat-agentes): tu checkout no se toca.
# Copia de scripts/ebis_agents.sh de EBIS Agents (el original está en el historial de git: commit d1c1416, carpeta example/).
#   ./scripts/chat_agentes.sh mock <repo>               sin modelo: agentes, cuentas e issues simulados
#   ./scripts/chat_agentes.sh real <repo>               agentes reales sobre <repo>; issues de GitHub con gh
#   ./scripts/chat_agentes.sh limpiar <repo>            borra el worktree y su rama
# Argumentos extra se pasan al servidor (p. ej. ./scripts/chat_agentes.sh mock ~/repo --concurrencia 2 --puerto 8010).
# Después, abrir http://localhost:8000
set -uo pipefail
DESDE="$PWD"                                                            # una ruta relativa se lee desde donde lo ejecutas
cd "$(dirname "$0")/.."                                                 # raíz del proyecto: aquí está el pyproject.toml
modo="${1:-mock}"; shift 2>/dev/null
REPO=""
if [ $# -gt 0 ] && [ "${1#-}" = "$1" ]; then REPO="$1"; shift; fi     # 2.º argumento sin guion = carpeta del repositorio
[ -n "$REPO" ] || { echo "Uso: $0 mock|real|limpiar <carpeta del repositorio> [opciones]"; exit 1; }
REPO="${REPO/#\~/$HOME}"; [[ "$REPO" = /* ]] || REPO="$DESDE/$REPO"; ARG="$REPO"
[ -d "$REPO" ] || { echo "No existe $REPO"; exit 1; }
REPO=$(git -C "$REPO" rev-parse --show-toplevel 2>/dev/null) || { echo "$ARG no es un repositorio git"; exit 1; }
NOMBRE_WT=chat-agentes
RAMA_WT="worktree-$NOMBRE_WT"
WT="$REPO/.claude/worktrees/$NOMBRE_WT"

limpiar() {                                                             # falla si el worktree sigue ahí
  if [ -e "$WT" ]; then git -C "$REPO" worktree remove --force ".claude/worktrees/$NOMBRE_WT" || return 1; fi
  git -C "$REPO" branch -q -D "$RAMA_WT" 2>/dev/null
  git -C "$REPO" worktree prune
  [ ! -e "$WT" ]
}

preparar() {
  base=$(git -C "$REPO" symbolic-ref --short HEAD)
  exclude=$(git -C "$REPO" rev-parse --git-path info/exclude); [[ "$exclude" = /* ]] || exclude="$REPO/$exclude"
  grep -qx '.claude/worktrees/' "$exclude" 2>/dev/null || echo '.claude/worktrees/' >> "$exclude"   # que los worktrees no salgan en git status
  [ -d "$WT" ] || git -C "$REPO" worktree add -q ".claude/worktrees/$NOMBRE_WT" -b "$RAMA_WT" "$base"
  echo "Repositorio: $REPO (rama $base)"
  echo "Worktree:    $WT (rama $RAMA_WT)"
  if [ "$(git -C "$WT" rev-parse HEAD)" != "$(git -C "$REPO" rev-parse HEAD)" ]; then   # se reutilizó uno antiguo
    echo "Aviso: el worktree no está en tu último commit de $base; los agentes no verán lo más nuevo."
    echo "       Para rehacerlo: $0 limpiar <repositorio> y vuelve a arrancar."
  fi
}

case "$modo" in
  mock)    preparar; exec uv run chat-agentes --mock --repo "$WT" "$@" ;;
  real)
    [ -n "${ANTHROPIC_API_KEY:-}" ] && echo "Aviso: ANTHROPIC_API_KEY está definida; los agentes se cobrarán por API, no a tu suscripción."
    preparar; exec uv run chat-agentes --repo "$WT" "$@" ;;
  limpiar)
    limpiar || { echo "No se ha podido borrar el worktree $WT"; exit 1; }
    echo "Worktree $NOMBRE_WT borrado"; git -C "$REPO" worktree list ;;
  *) echo "Uso: $0 mock|real|limpiar <carpeta del repositorio> [opciones]"; exit 1 ;;
esac
