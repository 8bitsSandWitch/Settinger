# Contribuer

Bugs et idées : ouvrir une issue. Pour une faille, voir [SECURITY.md](SECURITY.md). Pour un changement important, en parler dans une issue avant de coder.

## Tester sans toucher à ses vraies apps

    SETTINGER_PORT=7171 SETTINGER_CONFIG=/tmp/settinger-test.json SETTINGER_PREFIX=settinger-test- python3 -B settinger.py

## Avant une pull request

    python3 -B -m unittest discover tests
    cd ui && pnpm install && pnpm build

- Le serveur n'utilise que la bibliothèque standard de Python.
- L'interface compilée (`dist/`) est enregistrée dans git : l'inclure quand `ui/` change.
- Les textes de l'interface sont en français, simples et directs.
- Ne pas affaiblir les protections décrites dans `SECURITY.md`.

Les contributions sont publiées sous la licence MIT du projet.
