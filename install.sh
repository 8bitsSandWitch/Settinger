#!/bin/bash
# Installe Settinger pour l'utilisateur courant (sans sudo). Peut être relancé sans risque,
# par exemple après avoir déplacé le dossier.
set -euo pipefail
dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
erreur() { echo "Erreur : $*" >&2; exit 1; }
wsl=; grep -qi microsoft /proc/version && wsl=1

[ "$(id -u)" != 0 ] || erreur "lance ce script sans sudo."
[[ "$dir" != *[[:space:]%\"\\]* ]] || erreur "le chemin du dossier ne doit pas contenir d'espace ni de caractère spécial : $dir"
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || erreur "il faut Python 3.11 ou plus (Ubuntu 24.04 convient)."
command -v ss >/dev/null || erreur "il manque « ss » : sudo apt install iproute2"
systemctl --user show-environment >/dev/null 2>&1 || erreur "systemd n'est pas actif.${wsl:+ Voir docs/WINDOWS.md, étape 2.}"
[ -f "$dir/dist/index.html" ] || erreur "interface absente : cd ui && pnpm install && pnpm build"

mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/settinger.service <<U
[Unit]
Description=Settinger, gestion des apps locales

[Service]
ExecStart=/usr/bin/python3 -B $dir/settinger.py
Restart=on-failure

[Install]
WantedBy=default.target
U
systemctl --user daemon-reload
systemctl --user restart settinger

if [ -n "$wsl" ]; then
    systemctl --user enable settinger 2>/dev/null
else
    icons=~/.local/share/icons/hicolor/scalable/apps
    mkdir -p "$icons" ~/.local/share/applications
    cp "$dir/ui/public/favicon.svg" "$icons/settinger.svg"
    cat > ~/.local/share/applications/settinger.desktop <<U
[Desktop Entry]
Type=Application
Name=Settinger
Comment=Gérer les apps locales et les packages des TP
Exec=sh -c "systemctl --user start settinger && sleep 2 && xdg-open http://localhost:7070"
Icon=$icons/settinger.svg
Categories=Development;
U
fi

for _ in {1..20}; do
    if (exec 3<>/dev/tcp/127.0.0.1/7070) 2>/dev/null; then
        echo "Settinger est prête : http://localhost:7070"; exit 0
    fi
    sleep 0.5
done
erreur "Settinger ne répond pas. Journal : journalctl _SYSTEMD_USER_UNIT=settinger.service -n 30"
