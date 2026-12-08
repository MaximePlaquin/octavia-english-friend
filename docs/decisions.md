# Journal des décisions (ADR)

Format : contexte, décision, alternatives écartées, conséquences.

---

## ADR-001 : Python 3.12, épinglé (2026-12-08)
- **Contexte :** le Mac a Python 3.13, mais Kokoro (TTS, en V2) et ses dépendances ne supportent pas encore 3.13.
- **Décision :** `.python-version` = 3.12, avec `requires-python = ">=3.12,<3.13"`. uv télécharge cette version sans toucher au Python du système.
- **Alternatives :** rester en 3.13 et migrer en V2, ce qui obligerait à reconstruire l'environnement.
- **Conséquences :** on revérifie en V2 et on remonte de version si c'est possible.

## ADR-002 : SQLite via aiosqlite, SQL brut et migrations maison (2026-12-08)
- **Contexte :** un seul utilisateur, peu de données, et l'objectif d'apprendre.
- **Décision :**
  - aiosqlite (qui ne bloque pas la boucle asyncio) et du SQL écrit à la main dans `memory/repo_*.py` ;
  - des migrations sous forme de fichiers `.sql` numérotés, avec `PRAGMA user_version` comme numéro de version.
- **Alternatives :** SQLAlchemy et Alembic (puissants mais opaques et trop lourds ici), ou Postgres (inutile).
- **Conséquences :** un schéma lisible et zéro serveur. Les sauvegardes se font par simple copie avec `sqlite3 .backup`.

## ADR-003 : Telegram n'est qu'un adaptateur (2026-12-08)
- **Décision :** `core/` reçoit du texte et renvoie du texte, sans rien connaître de Telegram.
- **Conséquences :** le même pipeline sert au vocal, au planificateur, au mode entretien et à la CLI de dev.

## ADR-004 : Planification avec la JobQueue de python-telegram-bot (2026-12-08)
- **Décision :** utiliser l'extra `job-queue` de python-telegram-bot (APScheduler sous le capot), introduit en V1b.
- **Conséquences :** les jobs tournent dans la même boucle d'événements que le bot, sans process séparé.

## ADR-005 : Logs structurés avec structlog (2026-12-08)
- **Décision :** des logs `clé=valeur`, lisibles en dev (`console`) et en JSON en prod (`json`). Le contenu des messages n'apparaît qu'en DEBUG.
- **Conséquences :** des logs filtrables, et ta vie privée reste hors des logs. Le logger `httpx` est réglé sur WARNING, car il affiche sinon les URL Telegram, qui contiennent le token du bot.

## ADR-006 : Livraison « au plus une fois » (at-most-once) (2026-12-08)
- **Décision :** l'`update_id` est enregistré **avant** le traitement. Un message déjà vu est ignoré.
- **Alternatives :** « au moins une fois » (at-least-once), où l'on enregistre après le traitement. On ne perd alors jamais un message, mais on risque des doublons.
- **Conséquences :** si le bot plante en plein traitement, ce message reste sans réponse, et on préfère ça à une double réponse.

## ADR-007 : Un client LLM écrit à la main avec httpx (2026-12-08, appliqué en V1a)
- **Décision :** environ 30 lignes autour de `/v1/chat/completions` (format compatible OpenAI), avec timeouts et retries codés explicitement.
- **Alternatives :** les SDK des fournisseurs (un par fournisseur), LiteLLM ou LangChain (des boîtes noires).
- **Conséquences :** on peut changer de fournisseur en modifiant la config, et tu comprends tout le code.

## ADR-008 : Budget piloté en euros (2026-12-08, appliqué en V1a)
- **Contexte :** 50 €/mois au maximum absolu, avec un objectif de quelques euros.
- **Décision :**
  - chaque appel LLM enregistre son coût ;
  - des plafonds quotidien et mensuel en euros, avec un mode dégradé ;
  - un modèle différent selon le rôle ;
  - un prompt ordonné pour profiter du cache.
  Détails dans [cost-strategy.md](cost-strategy.md).
- **Conséquences :** un bug ne peut pas coûter plus que le plafond, et la qualité reste élevée là où elle compte.
