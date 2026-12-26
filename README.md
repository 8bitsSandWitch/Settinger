# Settinger

[![Tests](https://github.com/8bitsSandWitch/Settinger/actions/workflows/ci.yml/badge.svg)](https://github.com/8bitsSandWitch/Settinger/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-e2bc4a)](LICENSE)

**Tous ses projets de dev sur une seule page locale :** les démarrer, les arrêter, lire leur journal et voir ce qu'ils consomment.

*Settinger is a local dashboard for Linux and WSL2 to start, stop and monitor your dev projects, services, ports, CPU, memory and GPUs. The interface is in French.*

![Liste des apps, avec le journal en direct de l'app choisie](docs/images/apps.png)

## Ce qu'on peut faire

- **Apps :** démarrer, relancer, arrêter, lire le journal, voir la branche git et les modifications.
- **Ajout rapide :** choisir un dossier suffit, Settinger propose le nom, la commande et le port (Node, Python, Flutter, Laravel, Docker Compose).
- **Démarrage groupé :** lancer toute une catégorie, chaque app attendant que ses besoins soient prêts.
- **Alerte :** une notification du bureau quand une app s'arrête sur une erreur.
- **Rangement :** catégories à renommer, ordonner et remplir comme on veut, affichage en liste ou en cartes.
- **Services et ports :** MySQL, PostgreSQL, Docker… et ce qui occupe chaque port.
- **Ressources :** processeur, mémoire et chaque GPU, au total et par programme.
- **Packages :** le poids des dépendances de chaque projet npm, pnpm, Yarn, Bun, Python et Flutter, package par package. En ajouter, en retirer, supprimer celles des projets oubliés et vider les caches.
- **Docker :** les conteneurs, regroupés par projet Compose : démarrer, arrêter, relancer, lire le journal. Le poids des images et du cache, à supprimer quand rien ne les utilise.
- **Fichiers .env :** les variables manquantes, vides ou en trop par rapport au modèle, sans jamais afficher une valeur. Aussi dans la fiche de chaque app. Alerte si un `.env` est suivi par git.
- **Git et SSH :** l'identité qui signe chaque projet, avec une alerte si ce n'est pas la bonne. Créer une clé, copier sa partie publique, gérer les serveurs de `~/.ssh/config`, tester une connexion ou ouvrir un terminal. Des tunnels vers la base ou le site interne d'un serveur, ou dans l'autre sens pour qu'un serveur ouvre une app de ce PC, à démarrer comme une app.

| | |
|---|---|
| ![Conteneurs Docker d'un projet](docs/images/docker.png) **Docker** | ![Variables manquantes d'un fichier .env](docs/images/env.png) **Fichiers .env** |
| ![Identité git de chaque projet](docs/images/git-ssh.png) **Identités git** | ![Tunnels SSH vers un serveur](docs/images/tunnels.png) **Tunnels SSH** |
| ![Poids des dépendances de chaque projet](docs/images/packages.png) **Packages** | ![Consommation de la machine et de chaque programme](docs/images/ressources.png) **Ressources** |

*Captures faites avec des projets de démonstration.*

## Explorer une base, partager une app

- **Explorer** (Services et Tunnels) ouvre les tables d'une base MySQL ou PostgreSQL avec [Adminer](https://www.adminer.org), téléchargé au premier usage. Il faut `php-cli`, avec `php-mysql` ou `php-pgsql`.
- **Partager** (fiche d'une app en marche) rend une app web accessible aux appareils du même réseau ou de Tailscale, sans changer sa configuration : code d'accès, QR code et arrêt automatique. Une page qui appelle son API sur `localhost` ne trouvera pas ses données depuis un autre appareil.

## Comment c'est fait

| Partie | Choix |
|---|---|
| Serveur | Python, bibliothèque standard uniquement : rien à installer |
| Apps | Une unité systemd utilisateur par app : arrêt propre de tous ses processus, et elle survit à un redémarrage de Settinger |
| Mesures | `/proc` et `fdinfo`, sans droits administrateur, en pause quand la page est fermée |
| Interface | React, TypeScript, Tailwind CSS et shadcn/ui |

## Installer

Sous Ubuntu 24.04 (Python 3.11 ou plus, systemd) :

    git clone https://github.com/8bitsSandWitch/Settinger.git
    cd Settinger
    ./install.sh

Puis ouvrir http://localhost:7070.

Sous Windows, Settinger tourne dans WSL2 : suivre [docs/WINDOWS.md](docs/WINDOWS.md).

Node.js n'est pas nécessaire : l'interface compilée est dans `dist/`.

## Utiliser

    systemctl --user start settinger      # démarrer (ou menu des applications : Settinger)
    systemctl --user stop settinger       # arrêter Settinger (les apps lancées continuent)
    systemctl --user restart settinger    # après une modification d'un fichier .py
    systemctl --user enable settinger     # démarrer à l'ouverture de session

## Réglages

`~/.config/settinger/config.json` est propre à chaque PC et n'est pas dans le dépôt. Il est créé au premier ajout d'app. Pour le remplir à la main :

    {
      "packages_project": "~/Documents/GitHub/mes-tp",
      "services": ["mysql", "postgresql", "redis-server", "docker"],
      "apps": []
    }

- `packages_project` : projet Python toujours analysé, même hors des dossiers ci-dessous (facultatif).
- `scan_roots` : dossiers où chercher les projets, `["~/Documents/GitHub"]` par défaut. Réglable depuis la page Packages.
- `alerts` : `false` pour ne plus être prévenu des plantages.
- `services` : services système affichés. Seuls ceux-là peuvent être pilotés.
- `apps` : à remplir depuis la page, avec « Ajouter une app ».

- `categories` : ordre des catégories, réglé depuis la page.

Sans catégorie choisie, une app est rangée d'après son dossier : `~/Documents/GitHub/<catégorie>/<projet>`, sinon le dossier qui contient le projet.

Pour désinstaller :

    systemctl --user disable --now settinger
    rm -f ~/.config/systemd/user/settinger.service ~/.local/share/applications/settinger.desktop
    rm -f ~/.local/share/icons/hicolor/scalable/apps/settinger.svg
    rm -r ~/.config/settinger    # efface aussi la liste des apps

## Sécurité

Settinger exécute des commandes : il est prévu pour un PC personnel, n'écoute que sur 127.0.0.1 et ne doit jamais être exposé sur le réseau. Protections, limites et signalement d'une faille : [SECURITY.md](SECURITY.md).

## État du projet

Utilisé sous Ubuntu 24.04. Pas encore testé en conditions réelles : Windows avec WSL2, cartes AMD, cartes NVIDIA avec pilote actif, boutons des services système.

## Modifier

- `settinger.py` : serveur, bibliothèque standard de Python uniquement.
- `projets.py` : recherche des projets, poids des dépendances, détection des commandes, état git. Lecture seule.
- `acces.py` : identités git, clés SSH et serveurs de `~/.ssh/config`.
- `conteneurs.py` : Docker, avec la commande `docker`.
- `variables.py` : comparaison des fichiers `.env`. Lecture seule.
- `alerte.sh` : notification quand une app s'arrête sur une erreur.
- `mesures.py` : processeur, GPU et mémoire par processus (en pause quand aucune page n'est ouverte). GPU Intel et AMD par `/proc`, NVIDIA par `nvidia-smi`.
- `ui/` : interface React, Tailwind et shadcn/ui. Couleurs dans `ui/src/index.css`.
- `dist/` : interface compilée. À recompiler et à enregistrer dans git avec chaque changement de `ui/`.

Pour l'interface :

    cd ui
    pnpm install
    pnpm dev      # aperçu en direct, Settinger doit tourner
    pnpm build    # met à jour dist/, puis recharger la page

Tests : `python3 -B -m unittest discover tests`. Voir aussi [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[MIT](LICENSE). Bibliothèques et polices incluses dans `dist/` : [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
