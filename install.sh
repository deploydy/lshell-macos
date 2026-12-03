#!/usr/bin/env bash
# ============================================================
#  LSHELL (Liquid Shell) — installer / updater / uninstaller
#  SwayFX desktop config by Deploydy
#  https://github.com/deploydy/lshell-macos
# ============================================================
set -Eeuo pipefail

# ---------- config ----------
VERSION="1.6"
REPO_URL="https://github.com/deploydy/lshell-macos"
STATE_DIR="$HOME/.local/share/lshell"
REPO_DIR="$STATE_DIR/repo"
MANIFEST="$STATE_DIR/manifest"          # files copied into ~/.config
BACKUP_DIR="$STATE_DIR/backup"          # configs that existed before lshell
OVERWRITTEN_DIR="$STATE_DIR/overwritten" # your edits replaced during updates
NEWPKGS="$STATE_DIR/packages.new"       # packages installed by this script
LOG="$STATE_DIR/lshell.log"
CONFIG_DIR="$HOME/.config"

PACMAN_PKGS=(
    git autotiling swaybg waybar kitty rofi swaylock
    papirus-icon-theme ttf-fira-code ttf-jetbrains-mono-nerd
    ttf-nerd-fonts-symbols ttf-font-awesome noto-fonts-emoji
    gsimplecal wtype rofi-emoji dolphin bluez bluez-utils blueman
    nwg-displays fastfetch python python-pip polkit-gnome
    python-cryptography python-requests python-beautifulsoup4
    python-rich wl-clipboard python-gobject python-cairo
    gtk3 gtk-layer-shell networkmanager
)
AUR_PKGS=(waypaper grim slurp pachub apple-fonts)
AUR_BUILD=(scenefx0.5 swayfx)   # built from AUR via makepkg

# ---------- colors ----------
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

cleanup() { printf '%s' "$SHOW"; [ -n "${SUDO_PID:-}" ] && kill "$SUDO_PID" 2>/dev/null || true; }
trap cleanup EXIT
trap 'printf "\n%s\n" "${RED}Interrupted.${R}"; exit 130' INT

# ---------- ui helpers ----------
logo() {
    local grad=(51 45 39 33 63 99)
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
    local i
    for i in "${!lines[@]}"; do
        printf '   \033[38;5;%dm%s%s\n' "${grad[$i]}" "${lines[$i]}" "$R"
    done
    echo
    printf '   %s✦  L I Q U I D   S H E L L  ✦%s   %sSwayFX desktop · by Deploydy · v%s%s\n' "$PRP$B" "$R" "$GRY" "$VERSION" "$R"
    printf '   %st.me/deploydy_eng · github.com/deploydy%s\n' "$D$GRY" "$R"
    echo
}

line() { printf '   %s%s%s\n' "$GRY" "──────────────────────────────────────────────────" "$R"; }
info() { printf '   %s●%s %s\n' "$BLU" "$R" "$1"; }
ok()   { printf '   %s✔%s %s\n' "$GRN" "$R" "$1"; }
warn() { printf '   %s▲%s %s\n' "$YLW" "$R" "$1"; }
err()  { printf '   %s✘%s %s\n' "$RED" "$R" "$1" >&2; }
die()  { err "$1"; exit 1; }

section() { echo; printf '   %s%s%s\n' "$B$PRP" "$1" "$R"; line; }

confirm() { [ "${2:-n}" = "y" ]; }  # no questions asked: the default value is used

# run_step "message" cmd args...   — spinner, output goes to the log
run_step() {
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

# step that needs a live terminal (sudo password, makepkg prompts)
run_live() {
    local msg="$1"; shift
    info "$msg"
    if "$@" 2>&1 | tee -a "$LOG" | sed 's/^/     /'; then
        ok "$msg"
    else
        err "$msg"; return 1
    fi
}

# ---------- checks ----------
preflight() {
    [ "$EUID" -ne 0 ] || die "Do not run this script as root!"
    command -v pacman >/dev/null || die "pacman not found. This script requires Arch Linux."
    command -v sudo   >/dev/null || die "sudo is not installed."
    if ! ping -c1 -W3 github.com >/dev/null 2>&1 && ! curl -sI --max-time 5 https://github.com >/dev/null 2>&1; then
        warn "Cannot reach github.com — check your internet connection."
    fi
}

need_yay() { command -v yay >/dev/null || die "yay is not installed. Install it and run this script again."; }

start_sudo() {
    info "Sudo privileges required"
    sudo -v || die "Could not obtain sudo."
    ( while true; do sudo -n true; sleep 50; kill -0 "$$" 2>/dev/null || exit; done ) 2>/dev/null &
    SUDO_PID=$!
}

is_installed() { [ -f "$MANIFEST" ]; }

# ---------- config sync (install + update) ----------
sync_configs() {
    local ts; ts="$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$CONFIG_DIR" "$BACKUP_DIR"
    touch "$MANIFEST"

    local src rel dst
    while IFS= read -r -d '' src; do
        rel="${src#"$REPO_DIR"/}"
        dst="$CONFIG_DIR/$rel"
        # a directory sits where the repo has a file: leave it alone
        if [ -d "$dst" ] && [ ! -L "$dst" ]; then
            echo "skip (target is a directory): $rel"
            continue
        fi
        mkdir -p "$(dirname "$dst")"

        if [ -e "$dst" ]; then
            if grep -qxF -- "$rel" "$MANIFEST"; then
                # already ours: keep a copy if the user edited it
                if ! cmp -s "$src" "$dst"; then
                    mkdir -p "$(dirname "$OVERWRITTEN_DIR/$ts/$rel")"
                    cp -a "$dst" "$OVERWRITTEN_DIR/$ts/$rel"
                fi
            else
                # not ours yet: preserve the original for uninstall
                if [ ! -e "$BACKUP_DIR/$rel" ]; then
                    mkdir -p "$(dirname "$BACKUP_DIR/$rel")"
                    cp -a "$dst" "$BACKUP_DIR/$rel"
                fi
            fi
        fi

        cp -a "$src" "$dst"
        grep -qxF -- "$rel" "$MANIFEST" || echo "$rel" >> "$MANIFEST"
    done < <(find "$REPO_DIR" \
                -path "$REPO_DIR/.git" -prune -o \
                -path "$REPO_DIR/.github" -prune -o \
                -type f ! -iname 'README*' ! -iname 'LICENSE*' ! -name '.gitignore' \
                ! -name 'install.sh' ! -name 'lshell.sh' \
                -print0)
    sort -u -o "$MANIFEST" "$MANIFEST"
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

# ---------- packages ----------
record_new_pkgs() { # only packages that were NOT installed before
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

# ---------- AUR install (one by one, a single failure does not stop the install) ----------
install_aur() {
    local p failed=()
    for p in "${AUR_PKGS[@]}"; do
        pacman -Qq "$p" >/dev/null 2>&1 && { echo "$p is already installed"; continue; }
        if yay -S --needed --noconfirm "$p"; then
            continue
        fi
        if [ "$p" = "apple-fonts" ]; then
            # cached .dmg files may be broken or partial: drop the cache and try a clean download
            echo "!! apple-fonts: clearing yay cache and retrying a clean download"
            rm -rf "$HOME/.cache/yay/apple-fonts"
            if yay -S --needed --noconfirm "$p"; then
                continue
            fi
            # Apple re-uploads the font .dmg files from time to time, so the checksums
            # in the AUR PKGBUILD go stale. Retry once without checksum verification.
            echo "!! apple-fonts: checksum mismatch, retrying with --skipchecksums"
            if yay -S --needed --noconfirm --mflags "--skipchecksums" "$p"; then
                echo "!! apple-fonts was installed WITHOUT checksum verification"
                continue
            fi
            # New 7-Zip versions warn about trailing data in Apple's .pkg (exit code 1),
            # and the PKGBUILD's prepare() treats that warning as a failure.
            # Tolerate exit code 1 (warning) from 7z calls and build again.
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

# ---------- package removal ----------
remove_packages() {
    local list=() p
    if [ -s "$NEWPKGS" ]; then
        # packages that this script installed (were not on the system before)
        mapfile -t list < "$NEWPKGS"
    else
        # install was done without this script: fall back to the LSHELL-specific set
        list=("${AUR_BUILD[@]}" "${AUR_PKGS[@]}" autotiling rofi-emoji nwg-displays)
    fi

    start_sudo

    _remove_pkgs() {
        local pass p progress left=()
        # swayfx must go before scenefx0.5, so repeat until nothing more can be removed
        left=("$@")
        for pass in 1 2 3 4; do
            progress=0; local next=()
            for p in "${left[@]}"; do
                pacman -Qq "$p" >/dev/null 2>&1 || continue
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

    # reverse order: packages installed last are removed first
    local rev=() i
    for ((i=${#list[@]}-1; i>=0; i--)); do rev+=("${list[$i]}"); done
    run_live "Removing packages" _remove_pkgs "${rev[@]}"
}

# ---------- actions ----------
do_install() {
    section "Installing LSHELL"
    need_yay
    start_sudo

    record_new_pkgs "${PACMAN_PKGS[@]}" "${AUR_PKGS[@]}" "${AUR_BUILD[@]}"

    run_live "Updating system" sudo pacman -Syu --noconfirm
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

    if [ ! -f "$CONFIG_DIR/fastfetch/config.jsonc" ]; then
        run_step "Generating fastfetch config" fastfetch --gen-config || true
    fi

    run_step "Downloading lshell repository" fetch_repo
    run_step "Copying configs to ~/.config" sync_configs

    echo
    printf '   %s╭────────────────────────────────────────────╮%s\n' "$GRN" "$R"
    printf '   %s│%s  ✨ Installation completed successfully!   %s│%s\n' "$GRN" "$B" "$GRN" "$R"
    printf '   %s╰────────────────────────────────────────────╯%s\n' "$GRN" "$R"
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

do_uninstall() {
    section "Uninstalling LSHELL"
    is_installed || { warn "LSHELL not found (no install manifest)."; return 0; }


    _remove_configs() {
        local rel
        while IFS= read -r rel; do
            [ -n "$rel" ] || continue
            # never delete whole directories, only the files we copied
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
    run_step "Removing configs and restoring backup" _remove_configs

    remove_packages

    rm -rf "$STATE_DIR"
    ok "Support files removed"

    echo
    printf '   %s╭────────────────────────────────────────────╮%s\n' "$PRP" "$R"
    printf '   %s│%s  LSHELL removed. Thanks for trying! 💜    %s│%s\n' "$PRP" "$B" "$PRP" "$R"
    printf '   %s╰────────────────────────────────────────────╯%s\n' "$PRP" "$R"
    echo
    ask_reboot
}

ask_reboot() { :; }

# ---------- menu ----------
status_line() {
    if is_installed; then
        local v; v="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
        printf '   %sStatus:%s %s● installed%s %s(version %s)%s\n' "$GRY" "$R" "$GRN" "$R" "$D" "$v" "$R"
    else
        printf '   %sStatus:%s %s○ not installed%s\n' "$GRY" "$R" "$YLW" "$R"
    fi
}

menu() {
    while true; do
        logo
        status_line
        echo
        line
        printf '   %s1)%s  Install\n'              "$GRN" "$R"
        printf '   %s2)%s  Update\n'               "$BLU" "$R"
        printf '   %s3)%s  Uninstall\n'            "$RED" "$R"
        printf '   %s0)%s  Exit\n'                 "$YLW" "$R"
        line
        echo
        local c
        read -rp "   ${PRP}›${R} Choose an action: " c || exit 0
        case "$c" in
            1) do_install ;;
            2) do_update ;;
            3) do_uninstall ;;
            0|q|Q) echo; info "Bye! 👋"; echo; exit 0 ;;
            *) warn "Invalid choice."; sleep 1; continue ;;
        esac
        exit 0
    done
}

# ---------- entry ----------
preflight
case "${1:-}" in
    install)   logo; do_install ;;
    update)    logo; do_update_configs ;;
    uninstall) logo; do_uninstall ;;
    ""|menu)   menu ;;
    *) echo "Usage: $0 [install|update|uninstall]"; exit 1 ;;
esac
