#!/usr/bin/env bash
# Busca el Arduino, lo pasa de Windows a WSL y arranca la estación terrena.
# Uso, desde Ubuntu en WSL:  bash scripts/run_board.sh
# Al salir con Ctrl+C devuelve la placa a Windows, lista para subir firmware desde el IDE.
set -euo pipefail                      # frenar ante cualquier error o variable sin definir
cd "$(dirname "$0")/.."                # pararse en la raíz del repo

BOARD_VIDS="2341|2a03|1a86"            # fabricantes: Arduino LLC, Arduino SRL y CH340 (clones)
CHECK_S=3                              # cada cuánto revisar si hay que reconectarla
WAIT_S=20                              # cuánto esperar a que aparezca el puerto

# usbipd es un programa de Windows; WSL puede ejecutarlo agregando .exe
USBIPD=$(command -v usbipd.exe || true)
if [ -z "$USBIPD" ]; then
  USBIPD="/mnt/c/Program Files/usbipd-win/usbipd.exe"
fi
if [ ! -x "$USBIPD" ]; then
  echo "ERROR: no encuentro usbipd.exe. ¿Está instalado usbipd-win en Windows?" >&2
  exit 1
fi

# Línea de 'usbipd list' que corresponde a la placa (vacía si no está enchufada)
board_line() {
  "$USBIPD" list </dev/null | tr -d '\r' | awk -v vids="^($BOARD_VIDS):" '
    /^Persisted:/ { past = 1 }
    !past && !found && tolower($2) ~ vids { print; found = 1 }'
}

# Si la placa está compartida pero no conectada a WSL, la conecta
attach_board() {
  local line busid
  line=$(board_line)
  busid=${line%% *}                    # primera palabra: el BUSID, por ejemplo 4-3
  case "$line" in
    *Attached*) ;;                     # ya está en WSL
    *"Not shared"*)
      echo "Compartiendo la placa $busid: aceptá el permiso de administrador en Windows"
      powershell.exe -NoProfile -Command \
        "Start-Process usbipd -ArgumentList 'bind --busid $busid' -Verb RunAs -Wait" </dev/null
      "$USBIPD" attach --wsl --busid "$busid" </dev/null
      ;;
    *Shared*) "$USBIPD" attach --wsl --busid "$busid" </dev/null ;;
  esac
}

# Se repite de fondo: si desenchufás y volvés a enchufar, aunque sea en otro puerto, reconecta
keep_attached() {
  while true; do
    sleep "$CHECK_S"
    case "$(board_line || true)" in
      *Attached*|*"Not shared"*|"") ;;
      *) attach_board >/dev/null 2>&1 || true ;;
    esac
  done
}

serial_port() {
  local port
  for port in /dev/ttyACM* /dev/ttyUSB*; do
    if [ -e "$port" ]; then echo "$port"; return; fi
  done
}

WATCHER=""
cleanup() {
  local line
  if [ -n "$WATCHER" ]; then kill "$WATCHER" 2>/dev/null || true; fi
  line=$(board_line || true)
  if [ -n "$line" ]; then
    "$USBIPD" detach --busid "${line%% *}" </dev/null >/dev/null 2>&1 || true
    echo "Placa devuelta a Windows"
  fi
}

LINE=$(board_line)
if [ -z "$LINE" ]; then
  echo "ERROR: no hay ningún Arduino enchufado. Para correr sin placa: uvicorn ground.api:app" >&2
  exit 1
fi
echo "Placa encontrada: $LINE"

trap cleanup EXIT                      # pase lo que pase, al salir se ejecuta cleanup
attach_board

echo "Esperando el puerto serie..."
for ((i = 0; i < WAIT_S; i++)); do
  if [ -n "$(serial_port)" ]; then break; fi
  sleep 1
done
if [ -z "$(serial_port)" ]; then
  echo "ERROR: la placa no apareció en /dev después de $WAIT_S s" >&2
  exit 1
fi
echo "Puerto: $(serial_port)"

keep_attached &
WATCHER=$!

GROUND_PORT=auto .venv/bin/uvicorn ground.api:app --host 0.0.0.0 --port 8000
