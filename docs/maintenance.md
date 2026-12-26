# 🔧 Guide de maintenance

À lire **en premier** si tu reprends le projet sans contexte (humain ou IA).
Objectif : en 10 minutes, savoir où est quoi, comment le faire tourner, et comment changer les choses courantes sans rien casser.

Pour l'historique de ce qui a été fait et pourquoi : [journal.md](journal.md). Pour les décisions détaillées : [decisions.md](decisions.md) (ADR).

---

## 1. Le projet en 5 lignes

- Un bot Telegram **mono-utilisateur** (Python 3.12, `uv`) : Octavia, une tutrice d'anglais américain.
- **Un seul process** (`uv run octavia`) : le bot + deux tâches de fond (analyste, messages proactifs), dans une seule boucle `asyncio`.
- **LLM** : Anthropic (Haiku 5.5 tutrice, Sonnet 5.5 analyste), toujours via `core/llm_gateway.py` qui applique le budget.
- **Voix et prononciation** : 100 % locales (Whisper, Kokoro, wav2vec2, espeak), modèles dans `models/`.
- **État** : un seul fichier SQLite, `data/octavia.db`. Tout ce qui doit survivre à un redémarrage y est.

Schéma : [architecture.excalidraw](architecture.excalidraw) (à ouvrir sur [excalidraw.com](https://excalidraw.com) : menu → Ouvrir). Détail des couches : [architecture.md](architecture.md).

---

## 2. Où vit quoi

| Quoi | Où | Commité ? |
|---|---|---|
| Code | `src/octavia/` | oui |
| Tests | `tests/` (pytest, sans réseau, base temporaire) | oui |
| Secrets (tokens, clés API) | `.env` (modèle : `.env.example`) | **jamais** |
| Réglages | `.env`, lus **uniquement** par `config.py` (`Settings`) | `.env.example` oui |
| Modèles LLM, prix, rôles | `config/models.toml` | oui |
| Prompts | `src/octavia/prompts/*.md` | oui |
| Données de prononciation | `src/octavia/pronunciation/data/*.toml` | oui |
| Base de données | `data/octavia.db` | **jamais** |
| Modèles audio (~1 Go) | `models/` (téléchargés par `octavia-voice setup`) | **jamais** |

### Le code, couche par couche
```
bot/            Telegram uniquement (guards, handlers, envoi). Seul endroit qui importe `telegram`.
core/           la logique : orchestrator (conversation), voice, drill, proactive(+_worker),
                analysis(+_worker), llm_gateway (budget), sessions, memory_view (/stats)
agents/         fabrique les requêtes LLM (tutor, analyst) et valide les réponses
prompts/        les textes des prompts (.md) + loader (version = hash du contenu)
llm/            fournisseurs (anthropic, openai_compat, fake), prix, retry
audio/          moteurs locaux : stt (Whisper), tts (Kokoro), phonemes (wav2vec2), g2p (espeak), codec
pronunciation/  logique pure : alignement, confusions, feedback, choix des phrases
memory/         SQLite : db.py, migrations/NNNN_*.sql, repo_*.py (tout le SQL est ici)
metrics/        métriques locales (MATTR, part de français, scores de faiblesse)
devcli.py       chat dans le terminal (`octavia-chat`), même logique que le bot
bootstrap.py    construit l'AppContext partagé (bot, devcli, bakeoff)
```

---

## 3. Commandes de tous les jours

```bash
uv sync                                  # installer / mettre à jour les dépendances
uv run octavia                           # lancer le bot
uv run octavia-chat                      # tester dans le terminal (même base, même budget)
uv run octavia-voice setup               # télécharger les modèles audio
uv run octavia-voice check               # vérifier voix + prononciation (auto-test)
uv run pytest                            # tests (doivent tous passer avant un commit)
uv run ruff check --fix . && uv run ruff format .
sqlite3 data/octavia.db                  # inspecter la base
```

Requêtes SQLite utiles :
```sql
SELECT date(created_at), round(sum(cost_eur_micros)/1e6, 4) FROM llm_calls GROUP BY 1 ORDER BY 1 DESC LIMIT 7;  -- coût par jour
PRAGMA user_version;                                   -- numéro de la dernière migration appliquée
SELECT id, channel, status, started_at FROM sessions ORDER BY id DESC LIMIT 5;  -- open / analyzed…
SELECT * FROM proactive_sends ORDER BY id DESC LIMIT 5; -- messages envoyés en premier
```

---

## 4. Les règles à ne pas casser

Ce sont elles qui gardent le projet sûr, pas cher et lisible.

1. **`core/` n'importe jamais `telegram`.** Telegram est un adaptateur ; le terminal utilise la même logique.
2. **Tout appel LLM passe par `core/llm_gateway.py`** : il vérifie le budget **avant** l'appel (pire cas) et enregistre chaque appel dans `llm_calls`.
3. **Le SQL n'existe que dans `memory/repo_*.py`.**
4. **On ne modifie jamais une migration déjà appliquée** : on en ajoute une nouvelle.
5. **Config uniquement via `Settings`** (`config.py`), jamais `os.getenv` ailleurs.
6. **Pas de contenu de message dans les logs au-dessus de DEBUG** (vie privée).
7. **Argent en micro-unités entières** (`cost_eur_micros`), dates en texte ISO-8601 UTC.
8. **Prompts : partie stable d'abord, partie variable à la fin, pas d'horodatage** dans le prompt système (sinon le cache de prompt ne marche plus et ça coûte plus cher).
9. **Pas de nouvelle dépendance sans en discuter** (`pyproject.toml`).
10. **Budget plafond : 50 €/mois**, ne jamais le relever dans le code.

---

## 5. Recettes : changer les choses courantes

### Modifier le comportement d'Octavia (le prompt)
1. Édite `src/octavia/prompts/tutor_system.md`. La version est calculée automatiquement (hash du contenu) et enregistrée dans chaque `llm_calls.prompt_version`.
2. Changement important ? Fige l'ancienne version en `tutor_system_vN.md` (copie) et compare-les à l'aveugle :
   ```bash
   uv run octavia-bakeoff run --prompts v4,current
   ```
3. Note le choix dans un ADR ([decisions.md](decisions.md)).

### Changer de modèle LLM
- Dans `config/models.toml`, section `[roles]` : `tutor`, `degraded` (utilisé près du plafond), `analyst`.
- Un nouveau modèle = une section `[models.xxx]` avec ses **prix vérifiés** (sinon le budget est faux).
- Uniquement des fournisseurs qui **n'entraînent pas** sur nos données.

### Changer le budget
`.env` : `BUDGET_DAILY_EUR`, `BUDGET_MONTHLY_EUR` (max 50, imposé par `config.py`). Mets aussi une limite chez le fournisseur.

### Changer le schéma de la base
1. Crée `src/octavia/memory/migrations/00NN_description.sql` (numéro suivant).
2. Elle s'applique toute seule au démarrage (`memory/migrate.py`), dans une transaction ; le numéro appliqué est dans `PRAGMA user_version`.
3. Ajoute les requêtes dans le `repo_*.py` concerné, un test, et mets à jour [data-model.md](data-model.md).
4. SQLite ne sait pas modifier une contrainte `CHECK` : il faut recréer la table (exemple dans `0006_proactive.sql`).

### Ajouter une commande Telegram
1. La logique dans `core/` (une fonction qui prend `ctx` et renvoie du texte), testable sans Telegram.
2. Un handler fin dans `bot/handlers.py`, enregistré dans `bot/app.py` (`CommandHandler` + `BotCommand` pour le menu).
3. Si utile, la même commande dans `devcli.py`.

### Prononciation : ajouter une phrase ou un son
- Phrases : `pronunciation/data/sentences.toml` (texte + sons ciblés).
- Sons / confusions des francophones : `pronunciation/data/confusions.toml` ; raccourci pour `/pronounce xx` dans `ALIASES` (`pronunciation/confusions.py`).
- Vérifier : `uv run pytest tests/test_pronunciation.py` puis `uv run octavia-voice check`.

### Messages proactifs (« Octavia écrit en premier »)
- Quand : `core/proactive.py` (`due_job`, fonction pure, facile à tester). Heure par défaut `NUDGE_TIME`, modifiable par l'utilisateur avec `/nudge HH:MM` (stocké dans `app_prefs`).
- Quoi : `select_brief` choisit le sujet, Haiku le rédige (`prompts/nudge_system.md`), avec un modèle de secours sans LLM (`TEMPLATES`).
- Jamais deux fois : la ligne `proactive_sends` est **réservée avant l'envoi** (clé unique par jour).
- Tester sans attendre : `uv run octavia-chat` puis `/nudge due`, `/nudge preview`, `/nudge weekly`.

---

## 6. Diagnostiquer un problème

| Symptôme | Où regarder |
|---|---|
| Le bot ne répond pas | Le process tourne ? Logs du terminal. `ALLOWED_USER_ID` correct ? Erreur `409 Conflict` = deux process avec le même token. |
| Réponse « my phone is acting up » | Erreur LLM : `SELECT * FROM llm_calls ORDER BY id DESC LIMIT 3;` (colonnes `status`, `error_type`). Clé API ? Réseau ? |
| Réponse « all talked out for today » | Plafond du jour atteint : coûts dans `llm_calls`, plafonds dans `.env`. |
| Notes vocales refusées | `uv run octavia-voice check` ; modèles manquants → `octavia-voice setup`. |
| Mémoire vide dans `/stats` | Les sessions sont-elles analysées ? `SELECT * FROM analyst_runs ORDER BY id DESC LIMIT 5;` `ANALYST_ENABLED=true` ? Les sessions trop courtes sont ignorées. |
| Pas de message proactif | `octavia-chat` → `/nudge due` affiche la raison (déjà parlé aujourd'hui, hors fenêtre, désactivé…). |
| Plus de détails | `LOG_LEVEL=DEBUG` dans `.env` (affiche aussi le contenu des messages : seulement en local). |

---

## 7. Avant chaque commit

1. `uv run pytest` : tout vert.
2. `uv run ruff check --fix . && uv run ruff format .`
3. Docs à jour **dans le même commit** : ADR si décision, [data-model.md](data-model.md) si schéma, [journal.md](journal.md) pour toute étape notable, statut dans `CLAUDE.md`.
4. Jamais `.env`, `data/`, `models/`, ni fichier audio.

---

## 8. Le dépôt GitHub est public

- Dépôt : `https://github.com/MaximePlaquin/octavia-english-friend`, licence MIT ([ADR-022](decisions.md)).
- **Tout push est visible par tout le monde.** Une clé poussée par erreur doit être **révoquée tout de suite** chez le fournisseur : l'effacer du dépôt ne suffit pas.
- **Adresse des commits :** GitHub refuse un push qui expose l'adresse privée. Le réglage est propre à chaque clone, donc à refaire sur une nouvelle machine (adresse affichée dans GitHub → Settings → Emails) :
  ```bash
  git config --local user.email "<id>+<login>@users.noreply.github.com"
  ```
- **Fichier ajouté mais absent de GitHub ?** Vérifie avec `git status --ignored`. Pour être sûr que le projet marche chez les autres, teste sur un clone neuf.

## 9. Ce qui n'est PAS sur GitHub

| Quoi | Si on le perd |
|---|---|
| `data/octavia.db` | Toute la mémoire d'Octavia est perdue (conversations, erreurs, progrès). **Pas de sauvegarde automatique avant la V4.** |
| `.env` | À recréer depuis `.env.example`, avec de nouvelles clés. |
| `models/` | Rien de grave : `uv run octavia-voice setup` les retélécharge. |

Sauvegarder la base, même si le bot tourne (la copie contient tes conversations : garde-la en lieu sûr) :
```bash
sqlite3 data/octavia.db ".backup 'data/octavia-backup.db'"
```
Copie ensuite ce fichier **hors du Mac**.
