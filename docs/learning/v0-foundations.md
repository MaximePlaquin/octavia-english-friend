# 🎓 V0 : les fondations, concepts clés

## 1. La boucle d'événements asynchrone (`asyncio`)
Le bot tourne sur **un seul thread** qui jongle entre les tâches. Chaque `await` est un point où il peut
passer à autre chose pendant qu'une opération lente (réseau, disque) se termine.
**Le piège :** un appel *bloquant* (`time.sleep`, `sqlite3` classique, transcription audio) **fige tout le bot**.
- **Dans le code :** on utilise `aiosqlite` (`memory/db.py`), qui exécute SQLite dans un thread à part.
  En V2, la transcription passera par `asyncio.to_thread`.

## 2. Long polling ou webhook
- **Webhook :** Telegram *appelle* ton serveur. Il faut une URL publique en HTTPS.
- **Long polling :** ton bot *demande* « du nouveau ? » et la requête reste ouverte jusqu'à ce qu'il y ait quelque chose.
  Ça ne demande aucune URL publique et fonctionne sur ton Mac comme sur le VPS.
- **Dans le code :** `application.run_polling(...)` dans `main.py`.

## 3. Une configuration par variables d'environnement (méthodologie « 12-factor »)
Le code ne contient **aucun secret** et ne dépend d'aucune machine. Tout passe par les variables d'environnement
ou le fichier `.env`, **validées une seule fois au démarrage** par Pydantic. Si quelque chose est faux, le bot s'arrête
immédiatement avec un message clair, plutôt que de planter trois heures plus tard.
- **Dans le code :** `config.py`. Le token est un `SecretStr`, donc jamais affiché par accident.

## 4. L'idempotence et les garanties de livraison
Une opération est **idempotente** si l'exécuter deux fois a le même effet qu'une seule fois.
Telegram peut renvoyer une même update (après un redémarrage, un timeout…).
- **La solution :** enregistrer `update_id` *avant* de traiter (`INSERT OR IGNORE`). Si la ligne existait déjà, on ignore l'update.
- **Le compromis assumé :** c'est la livraison « au plus une fois » (at-most-once). Si le bot plante en plein traitement, ce message reste sans réponse,
  et on préfère ça à une double réponse. L'inverse s'appelle « au moins une fois » (at-least-once).
- **Dans le code :** `bot/guards.py` et `memory/repo_updates.py`.

## 5. Les migrations de schéma
La base va évoluer (sessions, mémoire, métriques…) **sans perdre tes données**. Chaque changement est un fichier
SQL numéroté. La base retient le dernier numéro appliqué (`PRAGMA user_version`), et au démarrage on applique les suivants,
**chacun dans une transaction** : soit tout passe, soit rien.
- **La règle d'or :** on ne modifie **jamais** une migration déjà appliquée, on en ajoute une nouvelle.
- **Dans le code :** `memory/migrate.py`. Le test `test_failed_migration_is_rolled_back` prouve l'atomicité.

## 6. Les logs structurés
- **Plutôt que** `print("message reçu de 42")`, on écrit `log.info("message.received", chars=57)`.
- **Chaque log est un événement** avec des champs, qu'on peut filtrer et chercher (et lire en JSON sur le VPS).
- **Corrélation :** `update_id` est attaché automatiquement à tous les logs d'une update grâce aux *contextvars*.
- **Vie privée :** le contenu de tes messages n'apparaît qu'en `DEBUG`.
- **Dans le code :** `logging_setup.py`, et `bind_contextvars` dans `guards.py`.

## Bonus : les garde-fous en couches
Les handlers Telegram sont organisés en **groupes**. Le groupe `-1` (les garde-fous) passe avant le groupe `0`
(la logique). `ApplicationHandlerStop` arrête la chaîne : un inconnu ne va jamais plus loin que la porte d'entrée.
La logique de décision (`is_authorized`, `is_too_long`) est faite de **fonctions pures**, testables sans Telegram.

## Pour aller plus loin
- **Lire le code dans cet ordre :** `main.py`, `bot/app.py`, `bot/guards.py`, `bot/handlers.py`, `memory/`.
- **Exercice :** ajoute une commande `/count` qui renvoie le nombre de messages que *tu* as envoyés
  (indice : nouvelle fonction dans `repo_messages.py`, avec `WHERE role = 'user'`).
