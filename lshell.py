#!/usr/bin/env bash
set -Eeuo pipefail

VERSION="1.9"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_URL="https://github.com/deploydy/lshell-macos"
STATE_DIR="$HOME/.local/share/lshell"
REPO_DIR="$STATE_DIR/repo"
MANIFEST="$STATE_DIR/manifest"
BACKUP_DIR="$STATE_DIR/backup"
OVERWRITTEN_DIR="$STATE_DIR/overwritten"
NEWPKGS="$STATE_DIR/packages.new"
LOG="$STATE_DIR/lshell.log"
CONFIG_DIR="$HOME/.config"

PACMAN_PKGS=(
    git autotiling swaybg waybar kitty swaylock
    papirus-icon-theme ttf-fira-code ttf-jetbrains-mono-nerd
    ttf-nerd-fonts-symbols ttf-font-awesome noto-fonts-emoji
    gsimplecal wtype dolphin bluez bluez-utils blueman
    nwg-displays fastfetch python python-pip polkit-gnome
    python-cryptography python-requests python-beautifulsoup4
    python-rich wl-clipboard python-gobject python-cairo
    gtk3 gtk-layer-shell networkmanager
    cliphist brightnessctl playerctl libpulse swaync libnotify librsvg
    xdg-utils wireplumber hicolor-icon-theme adwaita-icon-theme
    firefox pavucontrol gnome-keyring xorg-xhost pciutils
)
AUR_PKGS=(waypaper grim slurp pachub apple-fonts wlogout swayr)
AUR_BUILD=(scenefx0.5 swayfx)

if [ -t 1 ]; then
    R=$'\033[0m'; B=$'\033[1m'; D=$'\033[2m'
    RED=$'\033[38;5;203m'; GRN=$'\033[38;5;114m'; YLW=$'\033[38;5;221m'
    BLU=$'\033[38;5;75m';  PRP=$'\033[38;5;141m'; GRY=$'\033[38;5;245m'
    HIDE=$'\033[?25l'; SHOW=$'\033[?25h'
else
    R=""; B=""; D=""; RED=""; GRN=""; YLW=""; BLU=""; PRP=""; GRY=""; HIDE=""; SHOW=""
fi

mkdir -p "$STATE_DIR"
: >> "$LOG"

cleanup() { [ "${TUI:-0}" = 1 ] && tui_off; printf '%s' "$SHOW"; [ -n "${SUDO_PID:-}" ] && kill "$SUDO_PID" 2>/dev/null || true; }
trap cleanup EXIT
trap 'printf "\n%s\n" "${RED}Interrupted.${R}"; exit 130' INT

logo() {
    local face=(231 195 159 123 87 81)
    local side=(75 69 63 62 61 60)
    local lines=(
"██╗     ███████╗██╗  ██╗███████╗██╗     ██╗     "
"██║     ██╔════╝██║  ██║██╔════╝██║     ██║     "
"██║     ███████╗███████║█████╗  ██║     ██║     "
"██║     ╚════██║██╔══██║██╔══╝  ██║     ██║     "
"███████╗███████║██║  ██║███████╗███████╗███████╗"
"╚══════╝╚══════╝╚═╝  ╚═╝╚══════╝╚══════╝╚══════╝"
    )
    clear 2>/dev/null || true
    echo
    local i f d
    for i in "${!lines[@]}"; do
        f=""; d=""
        if [ -n "$R" ]; then
            f=$'\033[1;38;5;'"${face[$i]}m"
            d=$'\033[0;38;5;'"${side[$i]}m"
        fi
        printf '     %s%s%s\n' "$d" "${lines[$i]//█/${f}█${d}}" "$R"
        [ -t 1 ] && sleep 0.05
    done
    printf '       %s▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀%s\n' "$D$GRY" "$R"
    printf '   %s✦  L I Q U I D   S H E L L  ✦%s   %sv%s%s\n' "$PRP$B" "$R" "$GRY" "$VERSION" "$R"
    printf '   %sSwayFX desktop · by Deploydy · github.com/deploydy%s\n' "$D$GRY" "$R"
    echo
}

card() {
    local color="$1" text="$2" width pad bar
    width=$(( ${#text} + 4 ))
    printf -v pad '%*s' "$width" ''
    bar="${pad// /─}"
    printf '   %s╭%s╮%s\n' "$color" "$bar" "$R"
    printf '   %s│%s  %s%s%s  %s│%s▌%s\n' "$color" "$R" "$B" "$text" "$R" "$color" "$D$GRY" "$R"
    printf '   %s╰%s╯%s▌%s\n' "$color" "$bar" "$D$GRY" "$R"
    printf '    %s%s%s\n' "$D$GRY" "${pad// /▀}▀▀" "$R"
}

line() { printf '   %s%s%s\n' "$GRY" "──────────────────────────────────────────────────" "$R"; }
info() { printf '   %s●%s %s\n' "$BLU" "$R" "$1"; }
ok()   { printf '   %s✔%s %s\n' "$GRN" "$R" "$1"; }
warn() { printf '   %s▲%s %s\n' "$YLW" "$R" "$1"; }
err()  { printf '   %s✘%s %s\n' "$RED" "$R" "$1" >&2; }
die()  { [ "${TUI:-0}" = 1 ] && tui_off; err "$1"; exit 1; }

section() { echo; printf '   %s%s%s\n' "$B$PRP" "$1" "$R"; line; }

confirm() { [ "${2:-n}" = "y" ]; }

run_step() {
    if [ "${TUI:-0}" = 1 ]; then tui_step "$@"; return; fi
    local msg="$1"; shift
    local frames=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')
    local i=0 rc=0
    printf '\n### [%s] v%s: %s\n' "$(date '+%F %T')" "$VERSION" "$msg" >> "$LOG"
    "$@" >> "$LOG" 2>&1 &
    local pid=$!
    printf '%s' "$HIDE"
    while kill -0 "$pid" 2>/dev/null; do
        printf '\r   %s%s%s %s' "$PRP" "${frames[i % 10]}" "$R" "$msg"
        i=$((i + 1)); sleep 0.08
    done
    wait "$pid" || rc=$?
    printf '\r\033[K%s' "$SHOW"
    if [ "$rc" -eq 0 ]; then
        ok "$msg"
    else
        err "$msg ${D}(exit code $rc)${R}"
        printf '   %sLog:%s %s\n' "$GRY" "$R" "$LOG" >&2
        tail -n 12 "$LOG" | sed 's/^/     /' >&2
        return "$rc"
    fi
}

run_live() {
    if [ "${TUI:-0}" = 1 ]; then tui_step "$@"; return; fi
    local msg="$1"; shift
    info "$msg"
    if "$@" 2>&1 | tee -a "$LOG" | sed 's/^/     /'; then
        ok "$msg"
    else
        err "$msg"; return 1
    fi
}

preflight() {
    [ "$EUID" -ne 0 ] || die "Do not run this script as root!"
    command -v pacman >/dev/null || die "pacman not found. This script requires Arch Linux."
    command -v sudo   >/dev/null || die "sudo is not installed."
    if ! ping -c1 -W3 github.com >/dev/null 2>&1 && ! curl -sI --max-time 5 https://github.com >/dev/null 2>&1; then
        warn "Cannot reach github.com — check your internet connection."
    fi
}

install_yay() {
    local dir rc=0
    sudo pacman -S --needed --noconfirm base-devel git || return 1
    dir=$(mktemp -d) || return 1
    { git clone --depth=1 https://aur.archlinux.org/yay-bin.git "$dir/yay-bin" \
        && (cd "$dir/yay-bin" && makepkg -si --noconfirm); } || rc=1
    rm -rf "$dir"
    [ "$rc" = 0 ] && command -v yay >/dev/null
}

start_sudo() {
    info "Sudo privileges required"
    sudo -v || die "Could not obtain sudo."
    ( while true; do sudo -n true; sleep 50; kill -0 "$$" 2>/dev/null || exit; done ) 2>/dev/null &
    SUDO_PID=$!
}

is_installed() { [ -f "$MANIFEST" ]; }

install_file() {
    local src="$1" rel="$2" ts="$3"
    local dst="$CONFIG_DIR/$rel"
    if [ -d "$dst" ] && [ ! -L "$dst" ]; then
        echo "skip (target is a directory): $rel"
        return 0
    fi
    mkdir -p "$(dirname "$dst")"
    if [ -e "$dst" ]; then
        if grep -qxF -- "$rel" "$MANIFEST"; then
            if ! cmp -s "$src" "$dst"; then
                mkdir -p "$(dirname "$OVERWRITTEN_DIR/$ts/$rel")"
                cp -a "$dst" "$OVERWRITTEN_DIR/$ts/$rel"
            fi
        elif [ ! -e "$BACKUP_DIR/$rel" ]; then
            mkdir -p "$(dirname "$BACKUP_DIR/$rel")"
            cp -a "$dst" "$BACKUP_DIR/$rel"
        fi
    fi
    cp -a "$src" "$dst"
    grep -qxF -- "$rel" "$MANIFEST" || echo "$rel" >> "$MANIFEST"
}

apply_local_files() {
    local ts="$1" pair name rel
    for pair in lshell.py:lshell.py spotlight.py:spotlight.py \
        controlcenter.py:waybar/controlcenter.py applemenu.py:waybar/applemenu.py; do
        name="${pair%%:*}"; rel="${pair#*:}"
        [ -f "$SCRIPT_DIR/$name" ] && install_file "$SCRIPT_DIR/$name" "$rel" "$ts"
    done
    return 0
}

drop_rofi() {
    local rel keep="$MANIFEST.tmp"
    : > "$keep"
    while IFS= read -r rel; do
        if [[ "$rel" == rofi/* ]]; then
            rm -f -- "$CONFIG_DIR/$rel"
            [ -e "$BACKUP_DIR/$rel" ] && cp -a "$BACKUP_DIR/$rel" "$CONFIG_DIR/$rel"
        else
            echo "$rel" >> "$keep"
        fi
    done < "$MANIFEST"
    mv "$keep" "$MANIFEST"
    rmdir "$CONFIG_DIR/rofi" 2>/dev/null || true

    local sway="$CONFIG_DIR/sway/config" bar="$CONFIG_DIR/waybar/config"
    if [ -f "$sway" ]; then
        sed -i --follow-symlinks -E \
            -e '/^[[:space:]]*(bindsym|bindgesture)[[:space:]].*rofi -show (window|emoji|run)/d' \
            -e '/^[[:space:]]*layer_effects "rofi"/d' \
            -e 's|exec rofi -show drun|exec python3 $HOME/.config/spotlight.py|' \
            -e 's|exec kitty python3 \$HOME/\.config/lshell\.py|exec python3 $HOME/.config/lshell.py|' \
            "$sway"
        sed -i --follow-symlinks 's|/home/ashwani/|$HOME/|g' "$sway"
        sed -i --follow-symlinks '/^[[:space:]]*exec.*xwaylandvideobridge/d' "$sway"
        mkdir -p "$HOME/Pictures/Screenshots"
    fi
    if [ -f "$bar" ]; then
        sed -i --follow-symlinks 's|"rofi -show drun"|"python3 ~/.config/spotlight.py"|' "$bar"
    fi
    return 0
}

sync_configs() {
    local ts; ts="$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$CONFIG_DIR" "$BACKUP_DIR"
    touch "$MANIFEST"

    local src
    while IFS= read -r -d '' src; do
        install_file "$src" "${src#"$REPO_DIR"/}" "$ts"
    done < <(find "$REPO_DIR" \
                -path "$REPO_DIR/.git" -prune -o \
                -path "$REPO_DIR/.github" -prune -o \
                -path "$REPO_DIR/rofi" -prune -o \
                -type f ! -iname 'README*' ! -iname 'LICENSE*' ! -name '.gitignore' \
                ! -name 'install.sh' ! -name 'lshell.sh' \
                -print0)
    apply_local_files "$ts"
    drop_rofi
    sort -u -o "$MANIFEST" "$MANIFEST"
    local f
    for f in "$CONFIG_DIR/waybar/config" "$CONFIG_DIR/waybar/controlcenter.py"; do
        if [ -f "$f" ]; then
            sed -i --follow-symlinks -E "s#(kitty --class='python_popup' )?python3 ~/.config/wifi(menu)?\.py#python3 ~/.config/lshell.py --page wifi#g" "$f"
        fi
    done
    for f in lshell.py spotlight.py; do
        [ -f "$CONFIG_DIR/$f" ] || echo "!! $f not found: put it next to the installer"
    done
}

fetch_repo() {
    if [ -d "$REPO_DIR/.git" ]; then
        git -C "$REPO_DIR" fetch --depth=1 origin >/dev/null 2>&1 \
            && git -C "$REPO_DIR" reset --hard FETCH_HEAD >/dev/null 2>&1
    else
        rm -rf "$REPO_DIR"
        git clone --depth=1 "$REPO_URL" "$REPO_DIR"
    fi
}

record_new_pkgs() {
    : > "$NEWPKGS.tmp"
    local p
    for p in "$@"; do
        pacman -Qq "$p" >/dev/null 2>&1 || echo "$p" >> "$NEWPKGS.tmp"
    done
    touch "$NEWPKGS"
    cat "$NEWPKGS.tmp" >> "$NEWPKGS"; rm -f "$NEWPKGS.tmp"
    sort -u -o "$NEWPKGS" "$NEWPKGS"
}

build_aur() {
    local name="$1" dir
    dir="$(mktemp -d)"
    git clone --depth=1 "https://aur.archlinux.org/$name.git" "$dir/$name" \
        && ( cd "$dir/$name" && makepkg -si --noconfirm --needed )
    local rc=$?
    rm -rf "$dir"
    return $rc
}

install_aur() {
    local p failed=()
    for p in "${AUR_PKGS[@]}"; do
        pacman -Qq "$p" >/dev/null 2>&1 && { echo "$p is already installed"; continue; }
        if yay -S --needed --noconfirm "$p"; then
            continue
        fi
        if [ "$p" = "apple-fonts" ]; then
            echo "!! apple-fonts: clearing yay cache and retrying a clean download"
            rm -rf "$HOME/.cache/yay/apple-fonts"
            if yay -S --needed --noconfirm "$p"; then
                continue
            fi
            echo "!! apple-fonts: checksum mismatch, retrying with --skipchecksums"
            if yay -S --needed --noconfirm --mflags "--skipchecksums" "$p"; then
                echo "!! apple-fonts was installed WITHOUT checksum verification"
                continue
            fi
            echo "!! apple-fonts: build failed, retrying with 7-Zip warnings tolerated"
            local d="$HOME/.cache/yay/apple-fonts"
            if [ -f "$d/PKGBUILD" ]; then
                sed -i -E '/^[[:space:]]*7z[a-z]*[[:space:]]/{/\\$/!{/\|\|/!s/$/ || [ $? -eq 1 ]/}}' "$d/PKGBUILD"
                if ( cd "$d" && makepkg -si --noconfirm --needed --skipchecksums ); then
                    echo "!! apple-fonts was installed WITHOUT checksum verification"
                    continue
                fi
            fi
        fi
        failed+=("$p")
    done
    if [ "${#failed[@]}" -gt 0 ]; then
        echo "!! could not install: ${failed[*]} (continuing anyway)"
    fi
    return 0
}

remove_packages() {
    local list=() p
    if [ -s "$NEWPKGS" ]; then
        mapfile -t list < "$NEWPKGS"
    else
        list=("${AUR_BUILD[@]}" "${AUR_PKGS[@]}" autotiling nwg-displays)
    fi

    start_sudo

    _remove_pkgs() {
        local pass p progress left=()
        left=("$@")
        for pass in 1 2 3 4; do
            progress=0; local next=()
            for p in "${left[@]}"; do
                pacman -Qq "$p" >/dev/null 2>&1 || continue
                [ "$p" != networkmanager ] || continue
                if sudo pacman -Rns --noconfirm "$p"; then
                    progress=1
                else
                    next+=("$p")
                fi
            done
            left=("${next[@]}")
            [ "${#left[@]}" -eq 0 ] && break
            [ "$progress" -eq 0 ] && break
        done
        for p in "${left[@]}"; do echo "kept (required by other packages): $p"; done
        return 0
    }

    local rev=() i
    for ((i=${#list[@]}-1; i>=0; i--)); do rev+=("${list[$i]}"); done
    run_live "Removing packages" _remove_pkgs "${rev[@]}"
}

remove_rofi_packages() {
    local p
    for p in rofi-emoji rofi rofi-wayland; do
        pacman -Qq "$p" >/dev/null 2>&1 || continue
        sudo pacman -Rns --noconfirm "$p" || echo "kept (required by other packages): $p"
    done
    return 0
}

enable_services() {
    sudo systemctl enable --now bluetooth.service || echo "!! could not enable bluetooth"
    if systemctl is-active --quiet iwd.service || systemctl is-active --quiet systemd-networkd.service; then
        echo "!! another network service is active: NetworkManager was not enabled"
    else
        sudo systemctl enable --now NetworkManager.service || echo "!! could not enable NetworkManager"
    fi
    return 0
}

do_install() {
    section "Installing LSHELL"
    start_sudo

    record_new_pkgs "${PACMAN_PKGS[@]}" "${AUR_PKGS[@]}" "${AUR_BUILD[@]}"

    run_live "Removing rofi" remove_rofi_packages
    run_live "Updating system" sudo pacman -Syu --noconfirm
    if ! command -v yay >/dev/null; then
        run_live "Installing yay" install_yay || die "Could not install yay. See $LOG"
    fi
    run_live "Installing packages (pacman)" sudo pacman -S --needed --noconfirm "${PACMAN_PKGS[@]}"
    run_live "Installing packages (AUR)" install_aur

    local p
    for p in "${AUR_BUILD[@]}"; do
        if pacman -Qq "$p" >/dev/null 2>&1; then
            ok "$p is already installed"
        else
            run_live "Building $p" build_aur "$p"
        fi
    done

    run_live "Enabling services" enable_services

    if [ ! -f "$CONFIG_DIR/fastfetch/config.jsonc" ]; then
        run_step "Generating fastfetch config" fastfetch --gen-config || true
    fi

    run_step "Downloading lshell repository" fetch_repo
    run_step "Copying configs to ~/.config" sync_configs
    local f
    for f in lshell.py spotlight.py; do
        [ -f "$CONFIG_DIR/$f" ] || warn "$f is missing: put it next to the installer and run Update"
    done

    echo
    card "$GRN" "Installation completed successfully!"
    echo
    ask_reboot
}

do_update_configs() {
    section "Updating LSHELL configs"
    is_installed || die "LSHELL is not installed. Choose \"Install\" first."

    local before after
    before="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
    run_step "Fetching updates from GitHub" fetch_repo
    after="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"

    if [ "$before" = "$after" ]; then
        ok "Already up to date ($after)"
    else
        info "Version: ${D}$before${R} → ${GRN}$after${R}"
    fi

    run_step "Applying configs" sync_configs

    echo
    ok "Configs updated"
    echo
}

do_update_system() {
    section "Updating system"
    start_sudo
    run_live "Updating packages (pacman)" sudo pacman -Syu --noconfirm
    if command -v yay >/dev/null && confirm "Update AUR packages too?" y; then
        run_live "Updating packages (AUR)" yay -Sua --noconfirm
    fi
    echo
    ok "System updated"
    echo
    ask_reboot
}

do_update() {
    do_update_configs
    do_update_system
}

PW_COPY=""

# пароли это данные пользователя: перед удалением сохраняем копию в домашней папке
save_passwords() {
    local data="${XDG_DATA_HOME:-$HOME/.local/share}/lshell" name dst
    for name in passwords.json passwords.vault; do
        [ -f "$data/$name" ] || continue
        dst="$HOME/lshell-$(date +%Y%m%d-%H%M%S)-$name"
        (umask 077; cp "$data/$name" "$dst") || die "Could not save a copy of your passwords"
        PW_COPY="$dst"
        warn "Passwords saved to $dst"
    done
}

# то, что LSHELL создаёт сам во время работы и чего нет в манифесте
purge_user_files() {
    local cache="${XDG_CACHE_HOME:-$HOME/.cache}" data="${XDG_DATA_HOME:-$HOME/.local/share}"
    pkill -u "$(id -u)" -f '\.config/(lshell|spotlight|waybar/(controlcenter|applemenu|aboutpc))\.py' 2>/dev/null || true
    rm -rf -- "$CONFIG_DIR/lshell" "$data/lshell" "$cache/macos-cc-art" "$CONFIG_DIR/waybar/__pycache__"
    rm -f -- "$cache"/macos-{aboutpc,applemenu,controlcenter}.log "$cache/macos-controlcenter-state.json" \
        "$CONFIG_DIR/waybar/config.bak" "$CONFIG_DIR/waybar/style.css.bak"
    rmdir "$CONFIG_DIR/waybar" 2>/dev/null || true
}

do_uninstall() {
    section "Uninstalling LSHELL"
    is_installed || { warn "LSHELL not found (no install manifest)."; return 0; }

    _remove_configs() {
        local rel
        while IFS= read -r rel; do
            [ -n "$rel" ] || continue
            if [ -d "$CONFIG_DIR/$rel" ] && [ ! -L "$CONFIG_DIR/$rel" ]; then
                echo "skip directory entry: $rel"
                continue
            fi
            rm -f -- "$CONFIG_DIR/$rel" || true
            if [ -e "$BACKUP_DIR/$rel" ]; then
                mkdir -p "$(dirname "$CONFIG_DIR/$rel")"
                cp -a "$BACKUP_DIR/$rel" "$CONFIG_DIR/$rel" || true
            else
                rmdir -p --ignore-fail-on-non-empty "$(dirname "$CONFIG_DIR/$rel")" 2>/dev/null || true
            fi
        done < "$MANIFEST"
        return 0
    }
    save_passwords
    run_step "Removing configs and restoring backup" _remove_configs

    remove_packages

    purge_user_files
    rm -rf "$STATE_DIR"
    ok "Support files removed"

    echo
    card "$PRP" "LSHELL removed. Thanks for trying!"
    echo
    ask_reboot
}

ask_reboot() { :; }

status_line() {
    if is_installed; then
        local v; v="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
        printf '   %sStatus:%s %s● installed%s %s(version %s)%s\n' "$GRY" "$R" "$GRN" "$R" "$D" "$v" "$R"
    else
        printf '   %sStatus:%s %s○ not installed%s\n' "$GRY" "$R" "$YLW" "$R"
    fi
}

TUI=0
STEP=0
DONE_STEPS=0
TOTAL_STEPS=1
TICK=0
WIDTH=92
HEIGHT=27
LEFT=1
TOP=1
REDRAW=1

LANGS=(
"English|Language|Action|What should LSHELL do?|Install|Update|Uninstall|Exit|Remove LSHELL?|No|Yes|Enter your sudo password|All done!|move|choose|quit|Loading"
"Polski|Język|Akcja|Co zrobić z LSHELL?|Zainstaluj|Aktualizuj|Odinstaluj|Wyjście|Usunąć LSHELL?|Nie|Tak|Wpisz hasło sudo|Gotowe!|ruch|wybierz|wyjdź|Ładowanie"
"Deutsch|Sprache|Aktion|Was soll LSHELL tun?|Installieren|Aktualisieren|Entfernen|Beenden|LSHELL entfernen?|Nein|Ja|sudo-Passwort eingeben|Fertig!|bewegen|wählen|beenden|Laden"
"Español|Idioma|Acción|¿Qué hacer con LSHELL?|Instalar|Actualizar|Desinstalar|Salir|¿Eliminar LSHELL?|No|Sí|Escribe la contraseña sudo|¡Listo!|mover|elegir|salir|Cargando"
"Français|Langue|Action|Que faire avec LSHELL ?|Installer|Mettre à jour|Désinstaller|Quitter|Supprimer LSHELL ?|Non|Oui|Mot de passe sudo|Terminé !|bouger|choisir|quitter|Chargement"
"Italiano|Lingua|Azione|Cosa fare con LSHELL?|Installa|Aggiorna|Disinstalla|Esci|Rimuovere LSHELL?|No|Sì|Inserisci la password sudo|Fatto!|muovi|scegli|esci|Caricamento"
"Português|Idioma|Ação|O que fazer com o LSHELL?|Instalar|Atualizar|Desinstalar|Sair|Remover o LSHELL?|Não|Sim|Digite a senha sudo|Concluído!|mover|escolher|sair|Carregando"
"Nederlands|Taal|Actie|Wat moet LSHELL doen?|Installeren|Bijwerken|Verwijderen|Afsluiten|LSHELL verwijderen?|Nee|Ja|Voer je sudo-wachtwoord in|Klaar!|bewegen|kiezen|stoppen|Laden"
"Čeština|Jazyk|Akce|Co má LSHELL udělat?|Instalovat|Aktualizovat|Odinstalovat|Konec|Odstranit LSHELL?|Ne|Ano|Zadejte heslo sudo|Hotovo!|pohyb|vybrat|konec|Načítání"
"Svenska|Språk|Åtgärd|Vad ska LSHELL göra?|Installera|Uppdatera|Avinstallera|Avsluta|Ta bort LSHELL?|Nej|Ja|Ange sudo-lösenord|Klart!|flytta|välj|avsluta|Laddar"
"Română|Limbă|Acțiune|Ce să facă LSHELL?|Instalează|Actualizează|Dezinstalează|Ieșire|Ștergi LSHELL?|Nu|Da|Introdu parola sudo|Gata!|mișcare|alege|ieșire|Se încarcă"
"Magyar|Nyelv|Művelet|Mit tegyen az LSHELL?|Telepítés|Frissítés|Eltávolítás|Kilépés|Törli az LSHELL-t?|Nem|Igen|Add meg a sudo jelszót|Kész!|mozgás|választás|kilépés|Betöltés"
"Türkçe|Dil|İşlem|LSHELL ne yapsın?|Kur|Güncelle|Kaldır|Çıkış|LSHELL kaldırılsın mı?|Hayır|Evet|sudo parolasını girin|Tamamlandı!|gezin|seç|çık|Yükleniyor"
"Русский|Язык|Действие|Что сделать с LSHELL?|Установить|Обновить|Удалить|Выход|Точно удалить LSHELL?|Нет|Да|Введи пароль sudo|Всё готово!|выбор|принять|выход|Загрузка"
"Українська|Мова|Дія|Що зробити з LSHELL?|Встановити|Оновити|Видалити|Вихід|Точно видалити LSHELL?|Ні|Так|Введи пароль sudo|Все готово!|вибір|прийняти|вихід|Завантаження"
"日本語|言語|操作|LSHELL をどうしますか？|インストール|更新|削除|終了|LSHELL を削除しますか？|いいえ|はい|sudo パスワードを入力|完了！|移動|決定|終了|読み込み中"
"한국어|언어|작업|LSHELL로 무엇을 할까요?|설치|업데이트|삭제|종료|LSHELL을 삭제할까요?|아니요|예|sudo 암호를 입력하세요|완료!|이동|선택|종료|로딩 중"
"简体中文|语言|操作|要对 LSHELL 做什么？|安装|更新|卸载|退出|删除 LSHELL？|否|是|请输入 sudo 密码|完成！|移动|选择|退出|加载中"
"Indonesia|Bahasa|Tindakan|Apa yang dilakukan LSHELL?|Pasang|Perbarui|Hapus|Keluar|Hapus LSHELL?|Tidak|Ya|Masukkan kata sandi sudo|Selesai!|pindah|pilih|keluar|Memuat"
"Tiếng Việt|Ngôn ngữ|Thao tác|LSHELL cần làm gì?|Cài đặt|Cập nhật|Gỡ bỏ|Thoát|Gỡ LSHELL?|Không|Có|Nhập mật khẩu sudo|Xong!|di chuyển|chọn|thoát|Đang tải"
)

use_lang() {
    IFS='|' read -r L_NAME L_LANG L_ACTION L_QUESTION L_INSTALL L_UPDATE L_REMOVE L_EXIT \
        L_SURE L_NO L_YES L_SUDO L_DONE L_MOVE L_CHOOSE L_QUIT L_LOADING <<< "${LANGS[$1]}"
}

put() { printf '\033[%d;%dH%s\033[0m\033[K' "$((TOP + $1))" "$((LEFT + $2))" "$3" >&3; }

tui_size() {
    local rows cols
    while true; do
        IFS=' ' read -r rows cols < <(stty size 2>/dev/null < /dev/tty || echo "30 100")
        ((rows >= HEIGHT && cols >= WIDTH)) && break
        printf '\033[2J\033[H%sx%s → %sx%s' "$cols" "$rows" "$WIDTH" "$HEIGHT" >&3
        sleep 0.3
    done
    LEFT=$(( (cols - WIDTH) / 2 + 1 ))
    TOP=$(( (rows - HEIGHT) / 2 + 1 ))
}

redraw() {
    REDRAW=0
    tui_size
    printf '\033[2J' >&3
    header
}

tui_on() {
    exec 3>&1
    TUI=1
    printf '\033[?1049h\033[?25l\033[2J' >&3
    trap 'REDRAW=1' WINCH
}

tui_off() {
    [ "$TUI" = 1 ] || return 0
    TUI=0
    trap - WINCH
    printf '\033[?25h\033[?1049l' >&3
}

logo_frame() {
    local shape=(
        "###......."
        "###......."
        "###......."
        "###......."
        "#########."
        "##########"
    )
    local y x out wave color
    for y in "${!shape[@]}"; do
        out=""
        for ((x = 0; x < 10; x++)); do
            if [ "${shape[$y]:x:1}" = "#" ]; then
                wave=$(( (x + y - TICK % 24 + 24) % 24 ))
                case "$wave" in
                    0) color=231 ;; 1|23) color=195 ;; 2|22) color=159 ;; 3|21) color=116 ;; *) color=66 ;;
                esac
                out+=$'\033[38;5;'"${color}m•"
            else
                out+=" "
            fi
        done
        printf '\033[%d;%dH%s\033[0m' $((TOP + y)) $((LEFT + 1)) "$out" >&3
    done
}

stepper() {
    local i out=""
    for ((i = 0; i < 4; i++)); do
        if ((i <= STEP)); then out+=$'\033[1;97m●'; else out+=$'\033[38;5;242m○'; fi
        ((i < 3)) && out+=$'\033[38;5;239m──────'
    done
    put 3 $((WIDTH - 22)) "$out"
}

header() {
    local names=("$L_LANG" "$L_ACTION" "$L_LOADING" "$L_DONE")
    logo_frame
    put 2 15 $'\033[1;97mLSHELL'
    put 3 15 $'\033[38;5;115m'"${names[$STEP]}"
    put 2 $((WIDTH - 6)) $'\033[38;5;242m'"V$VERSION"
    stepper
    local rule
    printf -v rule '%*s' "$WIDTH" ''
    put 7 0 $'\033[38;5;239m'"${rule// /─}"
}

body_clear() {
    local r
    for ((r = 8; r < HEIGHT; r++)); do put "$r" 0 ""; done
}

read_key() {
    local k rest
    KEY=""
    IFS= read -rsn1 -t 0.08 k < /dev/tty || return 0
    case "$k" in
        $'\033')
            IFS= read -rsn2 -t 0.05 rest < /dev/tty || true
            case "$rest" in '[A') KEY=up ;; '[B') KEY=down ;; '[C') KEY=right ;; '[D') KEY=left ;; esac ;;
        "") KEY=enter ;;
        q|Q) KEY=quit ;;
    esac
}

button_at() {
    local row=$((TOP + $1)) col=$((LEFT + $2)) style="$3" label="$4"
    printf '\033[%d;%dH\033[%sm%20s\033[%d;%dH%s\033[0m' "$row" "$col" "$style" "" "$row" "$((col + 2))" "$label" >&3
}

choose() {
    local title="$1" text="$2" sel="$3"; shift 3
    local items=("$@") n=$# i row col dirty=1
    body_clear
    REDRAW=1
    while true; do
        if [ "$REDRAW" = 1 ]; then redraw; dirty=2; fi
        if [ "$dirty" = 2 ]; then
            put 9 0 $'\033[1;97m'"$title"
            put 10 0 $'\033[38;5;245m'"$text"
            put 24 0 $'\033[38;5;115m↑ ↓ ← →\033[38;5;242m '"$L_MOVE"$'   \033[38;5;115mEnter\033[38;5;242m '"$L_CHOOSE"$'   \033[38;5;115mq\033[38;5;242m '"$L_QUIT"
        fi
        if [ "$dirty" != 0 ]; then
            for i in "${!items[@]}"; do
                row=$((12 + i / 4 * 2)); col=$((i % 4 * 23))
                if ((i == sel)); then
                    button_at "$row" "$col" "48;5;116;38;5;16" "${items[$i]}"
                else
                    button_at "$row" "$col" "48;5;236;38;5;252" "${items[$i]}"
                fi
            done
            dirty=0
        fi
        read_key
        TICK=$((TICK + 1))
        logo_frame
        case "$KEY" in
            left)  sel=$(( (sel + n - 1) % n )); dirty=1 ;;
            right) sel=$(( (sel + 1) % n )); dirty=1 ;;
            up)    if ((sel >= 4)); then sel=$((sel - 4)); dirty=1; fi ;;
            down)  if ((sel + 4 < n)); then sel=$((sel + 4)); dirty=1; fi ;;
            enter) CHOICE=$sel; return 0 ;;
            quit)  tui_off; exit 0 ;;
        esac
    done
}

progress() {
    local msg="$1" part="$2" width=$((WIDTH - 8)) filled percent bar empty last frames='|/-\'
    percent=$(( (DONE_STEPS * 100 + part) / TOTAL_STEPS ))
    ((percent > 100)) && percent=100
    filled=$((width * percent / 100))
    printf -v bar '%*s' "$filled" ''
    printf -v empty '%*s' $((width - filled)) ''
    last="$(tail -n 1 "$LOG" 2>/dev/null | tr -d '\r' | sed 's/\x1b\[[0-9;?]*[A-Za-z]//g')"
    put 10 0 $'\033[38;5;115m'"${frames:TICK % 4:1}"$'  \033[1;97m'"$msg"
    put 13 0 $'\033[38;5;116m'"${bar// /━}"$'\033[38;5;238m'"${empty// /━}"$'  \033[97m'"$percent%"
    put 15 0 $'\033[38;5;242m'"${last:0:WIDTH}"
}

tui_step() {
    local msg="$1"; shift
    local rc=0 part=0
    printf '\n### [%s] v%s: %s\n' "$(date '+%F %T')" "$VERSION" "$msg" >> "$LOG"
    "$@" < /dev/null >> "$LOG" 2>&1 &
    local pid=$!
    while kill -0 "$pid" 2>/dev/null; do
        if [ "$REDRAW" = 1 ]; then redraw; fi
        TICK=$((TICK + 1))
        ((part < 90 && TICK % 4 == 0)) && part=$((part + 1))
        logo_frame
        progress "$msg" "$part"
        sleep 0.08
    done
    wait "$pid" || rc=$?
    if [ "$rc" -ne 0 ]; then
        tui_off
        err "$msg (exit code $rc)"
        tail -n 15 "$LOG" >&2
        exit "$rc"
    fi
    DONE_STEPS=$((DONE_STEPS + 1))
    progress "$msg" 0
}

tui_sudo() {
    body_clear
    put 10 0 $'\033[1;97m'"$L_SUDO"
    printf '\033[%d;%dH\033[?25h' $((TOP + 12)) "$LEFT" >&3
    sudo -v < /dev/tty >&3 2>&3 || die "Could not obtain sudo."
    printf '\033[?25l' >&3
    body_clear
}

done_screen() {
    put 10 0 $'\033[1;38;5;115m✔  '"$L_DONE"
    put 12 0 $'\033[38;5;245m'"$LOG"
    if [ "$1" != 2 ] && [ ! -f "$CONFIG_DIR/spotlight.py" ]; then
        put 14 0 $'\033[38;5;221m▲  spotlight.py ✘  →  '"$L_UPDATE"
    fi
    if [ "$1" = 2 ] && [ -n "$PW_COPY" ]; then
        put 14 0 $'\033[38;5;221m▲  '"$PW_COPY"
    fi
    put 24 0 $'\033[38;5;115mEnter\033[38;5;242m '"$L_QUIT"
}

tui_main() {
    local action i names=() p
    for i in "${!LANGS[@]}"; do names+=("${LANGS[$i]%%|*}"); done
    use_lang 0
    tui_on
    STEP=0
    choose "Language" "The language of this installer." 0 "${names[@]}"
    use_lang "$CHOICE"
    STEP=1
    choose "$L_ACTION" "$L_QUESTION" 0 "$L_INSTALL" "$L_UPDATE" "$L_REMOVE" "$L_EXIT"
    action=$CHOICE
    [ "$action" = 3 ] && { tui_off; exit 0; }
    if [ "$action" = 2 ]; then
        choose "$L_SURE" "" 0 "$L_NO" "$L_YES"
        [ "$CHOICE" = 1 ] || { tui_off; exit 0; }
    fi
    STEP=2
    body_clear
    redraw
    tui_sudo
    case "$action" in
        0) TOTAL_STEPS=$((7 + ${#AUR_BUILD[@]}))
           command -v yay >/dev/null || TOTAL_STEPS=$((TOTAL_STEPS + 1))
           [ -f "$CONFIG_DIR/fastfetch/config.jsonc" ] && TOTAL_STEPS=$((TOTAL_STEPS - 1))
           for p in "${AUR_BUILD[@]}"; do pacman -Qq "$p" >/dev/null 2>&1 && TOTAL_STEPS=$((TOTAL_STEPS - 1)); done
           do_install >> "$LOG" ;;
        1) TOTAL_STEPS=4; do_update >> "$LOG" ;;
        2) TOTAL_STEPS=2; do_uninstall >> "$LOG" ;;
    esac
    STEP=3
    REDRAW=1
    while true; do
        if [ "$REDRAW" = 1 ]; then redraw; done_screen "$action"; fi
        read_key
        TICK=$((TICK + 1))
        logo_frame
        if [ "$KEY" = enter ] || [ "$KEY" = quit ]; then break; fi
    done
    tui_off
}

preflight
case "${1:-}" in
    install)   logo; do_install ;;
    update)    logo; do_update_configs ;;
    uninstall) logo; do_uninstall ;;
    ""|menu)   tui_main ;;
    *) echo "Usage: $0 [install|update|uninstall]"; exit 1 ;;
esac
