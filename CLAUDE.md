# Settinger : repères pour Claude

Gestionnaire local d'apps, de services, de ports et de packages. Répondre en français, simplement. Textes de l'interface en français.

- Installation : `./install.sh`. Sous Windows (WSL2) : suivre `docs/WINDOWS.md`, jamais testé en réel ; corriger ce fichier selon ce qui se passe.
- `settinger.py`, `projets.py`, `acces.py`, `conteneurs.py`, `variables.py`, `bases.py`, `partage.py` et `mesures.py` : bibliothèque standard uniquement. Après modification : `systemctl --user restart settinger`.
- `ui/` : après modification, `pnpm build`, et enregistrer `dist/` dans le même commit. Couleurs or et aubergine, composants shadcn/ui.
- Les apps sont des unités systemd utilisateur `settinger-app-<id>`, indépendantes de Settinger : la relancer ne les arrête pas.

Tester sans toucher aux vraies apps, avec une seconde instance :

    SETTINGER_PORT=7171 SETTINGER_CONFIG=/tmp/settinger-test.json SETTINGER_PREFIX=settinger-test- python3 -B settinger.py

À ne pas affaiblir : écoute sur 127.0.0.1 seulement, contrôle de `Host`, en-tête `X-Settinger` et `Origin` sur les POST, liste fermée de services.

Tests : `python3 -B -m unittest discover tests`. Si une dépendance de `ui/` change, mettre à jour `THIRD_PARTY_LICENSES.txt`.

Pièges connus :
- Suppression de fichiers : tout passe par `clean()` et `projets.recreable()`. Ne pas ajouter d'autre chemin, et garder les tests de `tests/test_projets.py`.
- Clés SSH : ne jamais lire ni renvoyer une clé privée. `~/.ssh/config` ne se modifie que par `acces.ecrire_config()`, qui vérifie et sauvegarde.
- Secrets : aucune valeur de `.env` ni variable d'environnement de conteneur ne doit sortir du serveur. Docker : ne pas ajouter de suppression de volume.
- `partage.py` est le seul programme visible du réseau : garder la lecture stricte des requêtes, le code et `BindsTo`. Ne jamais partager un tunnel ni Settinger, ici comme par un tunnel inversé (`check_target`).
- `bases.py` : pour changer la version d'Adminer, changer aussi `EMPREINTE` et refaire un essai avec une vraie base.
- pnpm partage ses fichiers par des liens : la place rendue est plus petite que la taille affichée.
- Lire tous les compteurs du processeur d'un trait, sinon les pourcentages sont faux.
- Les messages de `systemctl` et `snap` peuvent être traduits : ne pas les analyser en anglais.
- Pas testé en réel : carte NVIDIA active, carte AMD, boutons des services système.
