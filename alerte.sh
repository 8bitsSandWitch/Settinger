#!/bin/sh
# Lancé par systemd à l'arrêt d'une app : prévient si elle s'est arrêtée sur une erreur.
marque="$XDG_RUNTIME_DIR/settinger/$SETTINGER_ID.arret"
if [ -e "$marque" ]; then
    rm -f "$marque" # arrêt demandé dans Settinger
    exit 0
fi
[ "$SERVICE_RESULT" = success ] && exit 0
command -v notify-send >/dev/null || exit 0
notify-send -a Settinger -i settinger -- "$SETTINGER_NOM s'est arrêtée" "Le journal dans Settinger dit pourquoi."
