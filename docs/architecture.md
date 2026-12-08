# Architecture

## Les couches

```
 Telegram ⇄ bot/ (adaptateur : garde-fous, handlers, envoi)
                │  texte en entrée / texte en sortie
                ▼
            core/ (orchestrateur, sessions, budget)        ← V1a
           ╱    │      ╲
     agents/  memory/   llm/ (client HTTP compatible OpenAI)
  (tuteur,   (SQLite,
  analyste)   repos)
                ▲
     scheduler/ (V3) et audio/ (V2) se branchent sur core/
```

**Modèle d'exécution :** un seul process et une seule boucle d'événements asyncio. Les updates sont traitées **séquentiellement**, ce qui convient à un bot mono-utilisateur et évite les conflits sur l'historique.

## État actuel (V0)

| Module | Rôle |
|---|---|
| `main.py` | Point d'assemblage : configuration, puis logs, puis application Telegram |
| `config.py` | `Settings`, validées au démarrage (arrêt immédiat et message clair si invalides) |
| `context.py` | `AppContext` : les dépendances partagées (settings, connexion à la base) |
| `bot/app.py` | Construit l'application, ouvre et migre la base au démarrage, la ferme à l'arrêt |
| `bot/guards.py` | Garde-fous d'entrée (groupe -1) |
| `bot/handlers.py` | `/start`, `/ping`, écho du texte, réponse d'attente aux notes vocales, gestionnaire d'erreurs |
| `memory/db.py` | Connexion et PRAGMAs (WAL, clés étrangères, `busy_timeout`) |
| `memory/migrate.py` | Applique `migrations/NNNN_*.sql` |
| `memory/repo_*.py` | Les seuls fichiers qui contiennent du SQL |

## Le parcours d'un message (cible V1)

1. **Garde-fous** (`bot/guards.py`) : autorisation, puis idempotence, puis plafond de taille.
2. **Handler** : indicateur « en train d'écrire… », puis appel à `core.orchestrator.handle_user_text()`.
3. **Session** : on reprend la session ouverte ou on en crée une, et on enregistre ton message.
4. **Budget** : coût du jour et du mois comparé aux plafonds, avec mode dégradé ou refus poli.
5. **Tuteur** : persona, puis mémoire (V1c), puis historique tronqué, puis ton message, et **un seul** appel LLM, sans outils.
6. **Client LLM** : `max_tokens`, timeout, 3 retries au maximum avec un délai croissant (y compris sur les erreurs 429 et 5xx).
7. **Enregistrement** : l'appel dans `llm_calls` (tokens, €, latence), puis la réponse ; on te l'envoie, découpée au besoin à 4096 caractères.
8. **Si une exception survient** : le gestionnaire d'erreurs la journalise et t'envoie une réponse courte.

**En arrière-plan (V1b) :** toutes les 60 s, on cherche les sessions inactives depuis plus de 20 minutes. Chacune est clôturée et passe par l'**analyste** : JSON, puis validation Pydantic, puis vérifications dans le code, avec une seule réparation possible, puis une transaction en base.

## Carte des garde-fous

| Garde-fou | Où | État |
|---|---|---|
| Liste blanche (ton id) et chat privé uniquement | `bot/guards.py` | ✅ V0 |
| Idempotence sur `update_id` | `bot/guards.py` + `processed_updates` | ✅ V0 |
| Plafond de taille d'entrée | `bot/guards.py` | ✅ V0 |
| Gestionnaire d'erreurs global | `bot/handlers.py` | ✅ V0 |
| Plafonds en € et `max_tokens` | `core/budget.py`, `llm/client.py` | V1a |
| Timeouts et retries bornés | `llm/client.py` | V1a |
| Pas de boucle d'outils | conception (aucun outil) | V1a |
| Envois proactifs dédoublonnés | `proactive_sends.dedupe_key` | V3 |

## Arborescence cible (V1–V4)

Chaque module n'est créé qu'au moment de son jalon.

```
src/octavia/
  core/       orchestrator.py, sessions.py, budget.py, clock.py
  llm/        client.py, types.py, errors.py, pricing.py
  agents/     tutor.py, analyst.py, schemas.py, interviewer.py
  prompts/    tutor_system.md, analyst_system.md, interview_system.md, loader.py
  memory/     repo_learning.py, repo_personal.py, scoring.py, summary.py
  metrics/    text_stats.py, stats.py
  audio/      stt.py, tts.py, convert.py          (V2)
  scheduler/  jobs.py, proactive.py               (V3)
  devcli.py   chat dans le terminal, sans Telegram (V1a)
```
