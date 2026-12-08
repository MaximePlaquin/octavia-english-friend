# Roadmap

## ✅ V0 : les fondations
- **Livré :**
  - un bot Telegram qui ne répond qu'à toi ;
  - une configuration validée au démarrage et des logs structurés ;
  - SQLite avec un système de migrations ;
  - l'idempotence des messages et un plafond de taille d'entrée ;
  - les réponses `/start`, `/ping` et l'écho ;
  - des tests et du lint.
- **Terminé quand :** les 7 étapes de test manuel de [setup.md](setup.md) passent. ⏳ C'est ton test avec un vrai bot qui reste à faire.

## V1a : Octavia parle
- **Contenu :**
  - un client LLM écrit à la main (timeouts, retries, comptage des tokens et du coût) ;
  - le prompt du persona ;
  - les sessions et un historique compact ;
  - un **budget en euros** (plafond par jour et par mois, mode dégradé) ;
  - une CLI de dev pour discuter avec Octavia dans le terminal.
- **Première tâche :** vérifier les prix, quotas et politiques de données des fournisseurs, puis choisir les modèles (voir [cost-strategy.md](cost-strategy.md)).

## V1b : l'analyste et la mémoire
À la fin de chaque session (après 20 minutes d'inactivité), un seul appel LLM produit un JSON validé avec :
- les erreurs, classées dans une taxonomie fermée ;
- les expressions introduites par Octavia ;
- les faits personnels à retenir ;
- les métriques de la session.

## V1c : la boucle fermée
- Un résumé de ta mémoire (environ 200 tokens) est injecté dans le prompt d'Octavia.
- Elle réutilise les expressions en cours d'acquisition.
- La commande `/stats` affiche tes indicateurs.

## V2 : la voix
- **Chaîne :** ta note vocale passe par `faster-whisper` (en local), puis par Octavia, puis par Kokoro `af_heart` (en local), et tu reçois une note vocale avec le texte.
- **Prérequis :** `brew install ffmpeg`.

## V3 : la proactivité
- **Contenu :**
  - un défi quotidien ciblé sur tes erreurs ;
  - des relances personnelles (« *how did it go?* ») ;
  - un bilan hebdomadaire.
- **Garde-fou :** aucun envoi en double.

## V4 : le mode entretien et la production
- Le mode `/interview` (recruteuse américaine, puis débrief).
- Docker et déploiement sur le VPS.
- Des sauvegardes chiffrées de la base.
