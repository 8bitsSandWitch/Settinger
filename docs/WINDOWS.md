# Settinger sous Windows

Settinger s'appuie sur Linux (systemd, `/proc`, `ss`). Sous Windows, elle tourne dans **WSL2**, l'Ubuntu intégré à Windows. La page s'ouvre dans le navigateur Windows.

> Ces étapes n'ont pas encore été testées sur un PC Windows. Corrections bienvenues.

## Installer

**1. Ubuntu.** Dans PowerShell en administrateur, puis redémarrer le PC si demandé :

    wsl --install -d Ubuntu-24.04

**2. systemd.** Dans le terminal Ubuntu :

    ps -p 1 -o comm=

Si la réponse n'est pas `systemd`, ajouter ces deux lignes à `/etc/wsl.conf` (`sudo nano /etc/wsl.conf`) :

    [boot]
    systemd=true

puis, dans PowerShell, `wsl --shutdown`, et rouvrir Ubuntu.

**3. Settinger.** Dans Ubuntu :

    sudo apt update && sudo apt install -y git iproute2 pciutils
    mkdir -p ~/Documents/GitHub && cd ~/Documents/GitHub
    git clone https://github.com/8bitsSandWitch/Settinger.git
    cd Settinger && ./install.sh

**4. Ouvrir** http://localhost:7070 dans le navigateur Windows.

## Ajouter ses projets

- Cloner les projets **dans Ubuntu** (`~/Documents/GitHub/`), pas dans `/mnt/c/` : les fichiers Windows y sont lents, et la détection des changements des serveurs de dev y marche mal.
- Installer dans Ubuntu ce dont ils ont besoin (Node.js, pnpm, bases de données). Les versions installées dans Windows ne comptent pas.
- Ne pas copier `node_modules` ni `.venv` d'un autre PC : les réinstaller.
- Pour les modifier avec VS Code : extension « WSL », puis `code .` depuis le dossier.
- Packages Python : installer `uv` (https://docs.astral.sh/uv/), copier le projet (`pyproject.toml` et `uv.lock`), puis régler `packages_project` (voir README).

## Limites dans WSL

- **Garder un terminal Ubuntu ouvert.** systemd ne suffit pas à maintenir WSL actif : sans terminal, Windows peut arrêter Ubuntu, et Settinger et les apps avec.
- **Seul Ubuntu est visible :** ni les programmes Windows, ni leurs ports, ni leur consommation. Processeur et mémoire sont ceux de la machine WSL.
- **Disque :** la taille affichée est celle du disque virtuel, pas l'espace libre réel de Windows.
- **GPU :** l'usage ne sera sans doute pas affiché, les cartes n'apparaissant pas comme sur un vrai PC Linux. Elles peuvent quand même servir aux calculs (PyTorch avec CUDA sur NVIDIA).
- **Alertes de plantage :** pas de notification du bureau sans `notify-send` configuré ; l'état « Arrêtée sur une erreur » s'affiche quand même.
- **Services système :** les boutons ont besoin d'une fenêtre de mot de passe, absente de WSL. Utiliser `sudo systemctl start mysql` dans le terminal.

## En cas de problème

| Symptôme | À faire |
|---|---|
| `systemd n'est pas actif` | Étape 2 |
| La page ne s'ouvre pas | `systemctl --user status settinger` dans Ubuntu ; ouvrir un terminal Ubuntu s'il n'y en a pas |
| Elle s'ouvre dans Ubuntu (`curl localhost:7070`) mais pas dans Windows | `wsl --shutdown`, rouvrir Ubuntu ; vérifier que `localhostForwarding=false` n'est pas dans `%UserProfile%\.wslconfig` |
| `bad interpreter: ^M` | Le dépôt a été cloné depuis Windows : le recloner dans Ubuntu |

## Si un jour il faut une version sans WSL

À réécrire, en gardant les mêmes réponses JSON pour ne pas toucher à l'interface :

| Partie | Linux | Windows |
|---|---|---|
| `launch`, `stop`, `units`, `install` | `systemd-run`, `systemctl --user` | `subprocess` et un Job Object par app |
| `logs` | `journalctl` | un fichier journal par app |
| `processes`, `listeners`, `uptime`, `machine`, `kill_tree` | `/proc`, `ss`, signaux | `psutil` |
| `service_action` | `systemctl` | services Windows, droits administrateur |
| `mesures.py` | `/proc`, `fdinfo`, `/sys` | `psutil`, compteurs « GPU Engine », `nvidia-smi` |
| `login_path`, `launch` | `bash` | PATH de l'utilisateur, `cmd` ou PowerShell |
| `install.sh` | service et `.desktop` | tâche planifiée et raccourci |
