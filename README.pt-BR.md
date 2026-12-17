# kwin-gamepad-pointer

Modo **controle como mouse/teclado** para KDE Plasma, com **mapeamento
configurável** e alternância por um atalho no próprio controle.

> 🇺🇸 English version: [README.md](README.md)

Foi criado para resolver o caso clássico de streaming com Sunshine em que os
analógicos movem o cursor e os gatilhos dão clique — inclusive por USB e
Bluetooth, e mesmo dentro do stream. O daemon lê o controle pelo `evdev`,
injeta mouse/teclado via `/dev/uinput` (funciona em Wayland) e, no start,
desliga o plugin `gamecontroller` do KWin para evitar mapeamento duplo.

> Validado em Fedora 44 · KDE Plasma 6.7.5 (Wayland) · 8BitDo Ultimate 2 Wireless.

Ligar ou desligar o modo — pelo atalho no controle ou por
`--on`/`--off`/`--toggle` — exibe uma **notificação na área de trabalho**
(`Modo ponteiro: LIGADO/DESLIGADO`). Desative com `notify = false` no
`mapping.conf` ou com `KWIN_GAMEPAD_POINTER_NO_NOTIFY=1`.

## Como funciona

1. O daemon lê o controle pelo `evdev`.
2. No modo ponteiro, injeta mouse/teclado via `/dev/uinput` (funciona em Wayland).
3. O atalho **Guide + Start**, segurado por **2 s**, liga/desliga o modo.
4. O mapeamento fica em `~/.config/kwin-gamepad-pointer/mapping.conf` e pode ser
   recarregado sem reiniciar (`systemctl --user reload gamepad-pointer-toggle`).
5. No start, o plugin `gamecontroller` do KWin é desligado via D-Bus para evitar
   mapeamento duplo (era ele que transformava o controle em mouse).

## Instalação

### A partir do PyPI (recomendado)

```bash
pipx install kwin-gamepad-pointer
kwin-gamepad-pointer install   # dependencias do sistema + servico systemd + mapeamento padrao
```

O `pipx` instala o pacote Python e sua dependência `evdev` em ambiente
isolado. O comando `install` então:

- instala as dependências do sistema (`python3-evdev`, `busctl`/systemd,
  `notify-send`/libnotify) com o gerenciador da sua distro (`dnf`, `apt`,
  `pacman`, `zypper`) via `sudo`;
- escreve `~/.config/systemd/user/gamepad-pointer-toggle.service` apontando
  para o binário instalado e o habilita;
- cria o mapeamento padrão (sem sobrescrever um existente).

`pip install kwin-gamepad-pointer` também funciona; rode
`kwin-gamepad-pointer install` em seguida para configurar o serviço.

### A partir do código-fonte

```bash
cd ~/kwin-gamepad-pointer
./install.sh
```

O `install.sh` faz tudo acima de uma vez (pacotes do sistema primeiro, depois
o pacote Python via pipx ou venv em `~/.local/share/kwin-gamepad-pointer/venv`).

### Opções

```bash
./install.sh --help
./install.sh --chord BTN_THUMBL+BTN_THUMBR       # troca o atalho
./install.sh --include-virtual                   # aceita também o controle virtual do Sunshine
./install.sh --method venv                       # força venv em vez de pipx
./install.sh --no-system-deps                    # pula os passos com sudo
./install.sh --no-service                        # só o pacote, sem unidade systemd
./install.sh --dry-run                           # mostra os comandos, não muda nada
./install.sh --uninstall                         # remove binário e serviço (preserva o mapeamento)
./install.sh --uninstall --purge-config          # remove também o mapeamento
```

Requisitos: acesso de leitura ao `/dev/input/eventX` (grupo `input`/ACL
`uaccess` da sessão) e escrita em `/dev/uinput`. As notificações usam
`notify-send` (com fallback para `kdialog`/`zenity`).

## Uso

Os dois nomes de comando funcionam; `gamepad-pointer-toggle` é o nome
histórico mantido pelo serviço e por scripts existentes:

```bash
gamepad-pointer-toggle --status    # modo, plugin do KWin, mapeamento, atalho
gamepad-pointer-toggle --on
gamepad-pointer-toggle --off
gamepad-pointer-toggle --toggle
gamepad-pointer-toggle --listen    # descobre os nomes/codigos dos botoes
gamepad-pointer-toggle --init-config
kwin-gamepad-pointer install       # (re)instala dependencias + servico
python -m kwin_gamepad_pointer --status
```

Atalho padrão: **Guide + Start**. Os botões usados no atalho **nunca** são
mapeados, mesmo que apareçam em `[buttons]`. Toda ativação/desativação
exibe uma notificação na área de trabalho; `--on`/`--off` já no estado
desejado também notificam, e os três comandos são **imediatos** (não passam
pelo `hold`).

## Mapeamento

Arquivo: `~/.config/kwin-gamepad-pointer/mapping.conf`.

```ini
[general]
chord = BTN_MODE+BTN_START
hold = 2
grab = false
notify = true

[sticks]
left = pointer
right = scroll
deadzone = 0.15
sensitivity = 1000
curve = 1.6
scroll_speed = 8

[buttons]
BTN_SOUTH = MOUSE_LEFT
BTN_EAST = MOUSE_RIGHT
BTN_NORTH = MOUSE_MIDDLE
BTN_WEST = KEY_ENTER
BTN_TL = KEY_BACKSPACE
BTN_TR = KEY_SPACE
# gatilhos analogicos: quanto mais puxa, mais rapido rola
TRIGGER_LEFT = SCROLL_UP
TRIGGER_RIGHT = SCROLL_DOWN
DPAD_UP = KEY_UP
DPAD_DOWN = KEY_DOWN
DPAD_LEFT = KEY_LEFT
DPAD_RIGHT = KEY_RIGHT
BTN_SELECT = KEY_ESC
BTN_THUMBL = KEY_TAB
BTN_THUMBR = KEY_MENU
# paddles L4/R4 do 8BitDo Ultimate
BTN_TRIGGER_HAPPY1 = KEY_VOLUMEDOWN
BTN_TRIGGER_HAPPY2 = KEY_VOLUMEUP
```

### Layout padrão (resumo)

| Controle | Função |
|---|---|
| Stick esquerdo | cursor |
| Stick direito | scroll |
| Gatilho esquerdo / direito | scroll analógico (cima/baixo, velocidade proporcional) |
| A / B | clique esquerdo / direito |
| Y / X | clique do meio / Enter |
| LB / RB | Backspace / Espaço |
| D-pad | setas |
| Select | Esc |
| L3 / R3 | Tab / Menu |
| L4 / R4 | volume - / volume + |
| **Guide + Start (2 s)** | liga/desliga o modo |

### Ações aceitas

| Valor | Efeito |
|---|---|
| `MOUSE_LEFT` / `MOUSE_RIGHT` / `MOUSE_MIDDLE` | clique do mouse |
| `KEY_<NOME>` | tecla do Linux (`KEY_ENTER`, `KEY_ESC`, `KEY_A`, `KEY_LEFTMETA`, ...) |
| `SCROLL_UP` / `SCROLL_DOWN` / `SCROLL_LEFT` / `SCROLL_RIGHT` | scroll contínuo enquanto pressionado |
| `NONE` | botão sem função |

Em **gatilhos** (`TRIGGER_LEFT/RIGHT`), `SCROLL_*` vira scroll **analógico**: a
velocidade acompanha o quanto o gatilho está puxado. Em botões comuns, rola a
uma velocidade fixa (`scroll_speed`) enquanto estiver pressionado.

Nomes de botão são códigos `evdev` (`BTN_SOUTH`, `BTN_EAST`, `BTN_TL`,
`BTN_THUMBL`, `BTN_TRIGGER_HAPPY1`, ...). Use `--listen` para descobrir os
nomes exatos do seu controle.

Nomes lógicos (independentes do modelo):

| Nome | Origem |
|---|---|
| `TRIGGER_LEFT` / `TRIGGER_RIGHT` | gatilhos analógicos (ABS_Z/ABS_RZ ou GAS/BRAKE) |
| `DPAD_UP/DOWN/LEFT/RIGHT` | D-pad (ABS_HAT0X/ABS_HAT0Y) |

### Sticks

| Chave | Valor |
|---|---|
| `left` / `right` | `pointer` (move o cursor), `scroll` (rola) ou `none` |
| `deadzone` | 0.0 – 0.9 (zona morta) |
| `sensitivity` | pixels/s com o stick no fundo do curso |
| `curve` | >1 deixa mais preciso perto do centro |
| `scroll_speed` | "linhas"/s com o stick no fundo do curso |

### Outras opções

- `hold = 2`: segundos que o atalho precisa ficar **continuamente** pressionado
  para alternar (`0` = imediato). Soltar antes cancela.
- `grab = true`: pega o controle para si no modo ponteiro; jogos/aplicativos
  deixam de receber os eventos. `false` (padrão) deixa o controle visível.
- `notify = false`: desativa a notificação de ligar/desligar.
- `chord = BOTAO1+BOTAO2`: atalho de alternância. Recomendado usar botões que
  jogos não usem (Guide+Start, paddles L4+R4, ...).
- `--chord` na CLI (e na unidade systemd via instalador) sobrescreve o atalho
  do arquivo de mapeamento.

Os comandos `--on`, `--off` e `--toggle` são **imediatos** e não passam pelo
`hold` — úteis em scripts.

### Recarregar depois de editar

```bash
systemctl --user reload gamepad-pointer-toggle
# ou: kill -HUP <pid do daemon>
```

Um mapeamento inválido é rejeitado e o anterior continua ativo.

## Estrutura do projeto

```
kwin-gamepad-pointer/
├── pyproject.toml                 # metadados do pacote (pronto para o PyPI)
├── README.md / README.pt-BR.md
├── LICENSE / CHANGELOG.md
├── install.sh                     # bootstrap fino -> modulo installer
├── gamepad-pointer-toggle         # shim de desenvolvimento (so no checkout)
├── src/kwin_gamepad_pointer/
│   ├── cli.py                     # --on/--off/--status/--listen/install…
│   ├── engine.py                  # engine evdev -> uinput + atalho de alternancia
│   ├── mapping.py                 # parsing do mapping.conf / config padrao
│   ├── notify.py                  # notificacoes (notify-send/kdialog/zenity)
│   ├── kwin.py                    # plugin gamecontroller do KWin on/off (D-Bus)
│   ├── devices.py                 # descoberta interativa (--listen)
│   ├── state.py                   # arquivos pid/state, sinalizacao do daemon
│   ├── installer.py               # dependencias + pacote + servico systemd
│   ├── constants.py / util.py
│   └── data/                      # mapping.conf padrao + unidade systemd
└── tests/
```

| Instalado | Destino |
|---|---|
| comandos | `~/.local/bin/{kwin-gamepad-pointer,gamepad-pointer-toggle}` (pipx/venv) |
| serviço | `~/.config/systemd/user/gamepad-pointer-toggle.service` |
| mapeamento | `~/.config/kwin-gamepad-pointer/mapping.conf` |
| estado/pid | `$XDG_RUNTIME_DIR/kwin-gamepad-pointer.{state,pid}` |

## Diagnóstico

```bash
systemctl --user status gamepad-pointer-toggle
journalctl --user -u gamepad-pointer-toggle -f
gamepad-pointer-toggle --status
gamepad-pointer-toggle --listen

# APENAS leitura: estado do plugin antigo do KWin
busctl --user get-property org.kde.KWin /Plugins org.kde.KWin.Plugins LoadedPlugins
```

Se o atalho não dispara:

1. `journalctl` deve mostrar `monitorando: <controle> (/dev/input/eventX)`.
2. Confirme os botões do atalho com `--listen`.
3. Verifique permissões de `/dev/input/eventX` e `/dev/uinput` e se um
   backend de notificação funciona (`notify-send teste`).

### Ubuntu / problemas com sudo

- **Nunca rode `./install.sh` com `sudo`** (nem como root). O script já
  usa `sudo` internamente, só para os pacotes do sistema. Todo o resto —
  venv, `~/.config`, o serviço systemd **de usuário** — é do seu usuário
  normal. Com sudo, tudo vai parar em `/root` e o `systemctl --user`
  falha com `$DBUS_SESSION_BUS_ADDRESS and $XDG_RUNTIME_DIR not defined`.
  O instalador agora recusa rodar como root e avisa isso.
  (`KWIN_GAMEPAD_POINTER_ALLOW_ROOT=1` ignora, só para containers/testes.)
- Habilite/inicie o serviço **sem** sudo, numa sessão gráfica/logind:
  `systemctl --user enable --now gamepad-pointer-toggle.service` — e
  nunca `sudo systemctl --user …`.
- `Cannot update time stamp of directory 'src/kwin_gamepad_pointer.egg-info'`:
  uma execução anterior como root deixou artefatos de build do root no
  checkout. Remova (`sudo rm -rf src/*.egg-info build dist`) e rode
  `./install.sh` de novo como seu usuário. Os instaladores atuais
  compilam a partir de uma cópia temporária limpa, então isso só afeta o
  `pip install .` manual.
- No Ubuntu, o `ensurepip` fica no pacote `python3-venv`; o instalador
  já o inclui nas dependências do `apt` (`python3 -m venv` falha sem ele).

## O problema original (contexto)

O sintoma era o controle virar mouse no Sunshine, igual por USB e BT. O
culpado era o plugin `gamecontroller` do KWin (`kwinrc` →
`[Plugins] gamecontrollerEnabled=true`), que converte qualquer controle em
ponteiro/teclado — inclusive o controle virtual injetado pelo Sunshine na mesma
sessão.

Detalhe importante: gravar `gamecontrollerEnabled=false` e chamar
`org.kde.KWin.reconfigure` **não descarrega** um plugin já carregado; por isso o
logout parecia necessário. A troca ao vivo é feita por D-Bus:

```bash
busctl --user call org.kde.KWin /Plugins org.kde.KWin.Plugins UnloadPlugin s gamecontroller
busctl --user call org.kde.KWin /Plugins org.kde.KWin.Plugins LoadPlugin   s gamecontroller
```

O daemon faz isso no start (garante desligado) e não depende mais do plugin.

## Desinstalar

```bash
kwin-gamepad-pointer uninstall        # ou: ./install.sh --uninstall
pipx uninstall kwin-gamepad-pointer   # remove o pacote gerenciado pelo pipx
```

O mapeamento em `~/.config/kwin-gamepad-pointer/` é preservado. Para remover
também:

```bash
./install.sh --uninstall --purge-config
```

## Observações

- `grab = false` mantém o controle acessível a jogos; no modo ponteiro os
  eventos chegam ao aplicativo focado **e** são convertidos. Use `grab = true`
  se quiser exclusividade.
- Fechar o daemon libera automaticamente qualquer grab e solta teclas/botões
  pressionados.
- Se o **Steam** estiver aberto, o *Desktop Layout* do Steam Input produz o
  mesmo sintoma (analógico = cursor, gatilhos = clique); desative-o ou feche o
  Steam.
- Em versões sem `/dev/uinput` acessível, o daemon falha ao iniciar; ajuste as
  permissões (grupo `input`, regra udev) ou use `logind`/ACL da sessão.

## Desenvolvimento / publicação

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest
python -m build && twine check dist/*
```

Releases são publicados no PyPI pelo workflow do GitHub Actions em
`.github/workflows/publish.yml` (disparado por tag, com trusted publishing).
