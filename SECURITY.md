# Sécurité

Settinger exécute des commandes avec les droits de la personne qui l'utilise. C'est un outil **local, pour un seul utilisateur**, sans compte ni mot de passe.

## Signaler une faille

Ne pas ouvrir d'issue publique. Utiliser le signalement privé de GitHub : onglet **Security**, puis **Report a vulnerability**. Indiquer la version (commit), les étapes et l'effet possible.

*Please report vulnerabilities privately through the Security tab, not in a public issue.*

Projet personnel : les réponses se font selon disponibilité. Seule la dernière version de `main` est corrigée.

## Protections en place

- Écoute sur `127.0.0.1` uniquement.
- En-tête `Host` contrôlé, contre le « DNS rebinding ».
- Actions acceptées seulement avec un en-tête spécial et une origine locale, pour qu'un autre site ouvert dans le navigateur ne puisse rien déclencher.
- Politique de contenu stricte (CSP), affichage dans une autre page interdit.
- Services système limités à la liste des réglages. Les droits administrateur sont demandés par le système, jamais par Settinger.
- Nettoyage limité aux dossiers de dépendances et de compilation trouvés par l'analyse. Refusé s'ils sont enregistrés dans git, utilisés par un programme, ou impossibles à recréer.
- Aucune donnée envoyée à l'extérieur, aucune mesure d'audience. Seuls l'installation de packages et le test d'un serveur SSH, à la demande, utilisent le réseau.
- Clés SSH : le contenu d'une clé privée n'est jamais lu ni affiché. La phrase secrète d'une nouvelle clé n'est ni gardée ni visible dans la liste des processus.
- `~/.ssh/config` : champs contrôlés, nouveau fichier validé par `ssh` avant remplacement, ancien fichier copié dans `~/.ssh/settinger-sauvegardes` (20 dernières versions).
- Le test d'une connexion et les tunnels n'acceptent jamais un serveur inconnu.
- Un tunnel SSH n'écoute que sur `127.0.0.1`. Tant qu'il est ouvert, tout programme de ce PC peut l'utiliser.
- Fichiers `.env` : le serveur n'envoie à la page que le nom des variables et leur état, jamais une valeur.
- Docker : les variables d'environnement des conteneurs ne sont pas lues. Un volume n'est jamais supprimé, une image utilisée non plus.

## Limites connues

- Tout programme qui tourne déjà sur le PC peut appeler Settinger, y compris depuis un autre compte de la même machine : **ne pas l'installer sur un serveur ou un PC partagé.**
- Ne jamais l'exposer par un tunnel, un proxy ou une redirection de port.
- Les commandes des apps sont exécutées telles quelles : n'ajouter que des projets de confiance.
- Installer des dépendances (`npm install`, `uv`) peut exécuter du code tiers.
