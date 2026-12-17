#!/usr/bin/env bash
# Instalador do kwin-gamepad-pointer (controle como ponteiro do KWin).
#
# Delega para kwin_gamepad_pointer.installer, que:
#   1. instala as dependencias do sistema (python3-evdev, busctl/systemd,
#      libnotify) com dnf/apt/pacman/zypper via sudo;
#   2. instala o pacote Python (pipx, venv ou pip --user) com a dep evdev;
#   3. escreve a unidade systemd de usuario e o mapeamento padrao;
#   4. habilita/reinicia o servico.
#
# Opcoes: ./install.sh --help
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# Sem python3 nem o instalador roda: tenta instala-lo primeiro.
if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 nao encontrado; tentando instala-lo..." >&2
    if command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3 python3-evdev || true
    elif command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update && sudo apt-get install -y python3 python3-evdev || true
    elif command -v pacman >/dev/null 2>&1; then
        sudo pacman -Sy --noconfirm python python-evdev || true
    elif command -v zypper >/dev/null 2>&1; then
        sudo zypper --non-interactive install python3 python3-evdev || true
    fi
    command -v python3 >/dev/null 2>&1 || {
        echo "erro: python3 nao encontrado e nao consegui instala-lo." >&2
        echo "       Instale python3 (e python3-evdev) e rode novamente." >&2
        exit 1
    }
fi

PYTHONPATH="$HERE/src${PYTHONPATH:+:$PYTHONPATH}" \
    exec python3 -m kwin_gamepad_pointer.installer --source-dir "$HERE" "$@"
