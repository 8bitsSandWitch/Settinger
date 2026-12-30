# Sécurité

Settinger exécute des commandes avec les droits de la personne qui l'utilise. C'est un outil **local, pour un seul utilisateur**, sans compte ni mot de passe.

## Signaler une faille

Ne pas ouvrir d'issue publique. Utiliser le signalement privé de GitHub : onglet **Security**, puis **Report a vulnerability**. Indiquer la version (commit), les étapes et l'effet possible.

*Please report vulnerabilities privately through the Security tab, not in a public issue.*

Projet personnel : les réponses se font selon disponibilité. Seule la dernière version de `main` est corrigée.

## Protections en place

- Écoute sur `127.0.0.1` uniquement. Seule exception, à la demande : le partage d'une app, décrit plus bas.
- En-tête `Host` contrôlé, contre le « DNS rebinding ».
- Actions acceptées seulement avec un en-tête spécial et une origine locale, pour qu'un autre site ouvert dans le navigateur ne puisse rien déclencher.
- Politique de contenu stricte (CSP), affichage dans une autre page interdit.
- Services système limités à la liste des réglages. Les droits administrateur sont demandés par le système, jamais par Settinger.
- Nettoyage limité aux dossiers de dépendances et de compilation trouvés par l'analyse. Refusé s'ils sont enregistrés dans git, utilisés par un programme, ou impossibles à recréer.
- Aucune donnée envoyée à l'extérieur, aucune mesure d'audience. Seuls l'installation de packages, le test d'un serveur SSH et le téléchargement d'Adminer, à la demande, utilisent le réseau.
- Clés SSH : le contenu d'une clé privée n'est jamais lu ni affiché. La phrase secrète d'une nouvelle clé n'est ni gardée ni visible dans la liste des processus.
- `~/.ssh/config` : champs contrôlés, nouveau fichier validé par `ssh` avant remplacement, ancien fichier copié dans `~/.ssh/settinger-sauvegardes` (20 dernières versions).
- Le test d'une connexion et les tunnels n'acceptent jamais un serveur inconnu.
- Un tunnel SSH n'écoute que sur `127.0.0.1`. Tant qu'il est ouvert, tout programme de ce PC peut l'utiliser.
- Un tunnel inversé demande au serveur de n'écouter que sur son `127.0.0.1`, et se coupe quand l'app s'arrête. Au démarrage, Settinger vérifie que c'est bien l'app choisie qui répond sur ce port, et refuse les tunnels et elle-même. Tout compte du serveur peut alors ouvrir l'app, sans code. Si l'administrateur a réglé `GatewayPorts yes`, le serveur ignore cette demande et ouvre le port à tout son réseau.
- Fichiers `.env` : le serveur n'envoie à la page que le nom des variables et leur état, jamais une valeur.
- Docker : les variables d'environnement des conteneurs ne sont pas lues. Un volume n'est jamais supprimé, une image utilisée non plus.
- Partage d'une app : même vérification que pour un tunnel inversé. Un programme séparé écoute sur une seule adresse, pour une durée limitée, et s'arrête avec l'app. Il demande un code à 6 chiffres et se coupe après 10 erreurs. Les tunnels et Settinger elle-même ne se partagent pas.
- Adminer : version fixe, vérifiée par son empreinte SHA-256, accessible seulement depuis ce PC et par le bouton « Explorer ». Settinger ne voit ni ne garde les mots de passe des bases.

## Limites connues

- Un partage sur le réseau local passe en `http`, sans chiffrement : quelqu'un qui écoute ce réseau peut voir les échanges et l'accès. Préférer Tailscale. Toute personne qui a le code a les mêmes droits dans l'app que sur ce PC.
- Tout programme qui tourne déjà sur le PC peut appeler Settinger, y compris depuis un autre compte de la même machine : **ne pas l'installer sur un serveur ou un PC partagé.**
- Ne jamais l'exposer par un tunnel, un proxy ou une redirection de port.
- Les commandes des apps sont exécutées telles quelles : n'ajouter que des projets de confiance.
- Installer des dépendances (`npm install`, `uv`) peut exécuter du code tiers.
