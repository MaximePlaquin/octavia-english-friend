# Architecture

## Les couches

```
 Telegram ⇄ bot/ (adaptateur : garde-fous, handlers, envoi)      devcli.py (terminal)   evals/bakeoff.py
                └──────────────── texte en entrée / texte en sortie ───────┴──────────────────┘
                                             ▼
                     core/orchestrator ── core/sessions ── agents/tutor (+ prompts/)
                                             │
                                   core/llm_gateway  ← le SEUL point de passage vers un LLM
                          (budget € · mode dégradé · délai max · registre des coûts)
                                             │
                     llm/providers : anthropic (SDK) · openai_compat (httpx) · fake (tests)
                                             │
                     memory/ (SQLite : messages, sessions, llm_calls)
         scheduler/ (V3) et audio/ (V2) se brancheront sur core/
```

**Modèle d'exécution :** un seul process et une seule boucle d'événements asyncio. Les updates sont traitées **séquentiellement**.

**Ports et adaptateurs :**
- **Le port :** `core/` ne connaît que *notre* interface `LLMProvider`, définie dans `llm/providers/base.py`, et nos propres types (`llm/types.py`).
- **Les adaptateurs :** chaque fournisseur est un adaptateur interchangeable.
- **Le choix du modèle :** il dépend de `config/models.toml`, avec un modèle par rôle (`tutor`, `degraded`, puis `analyst`).

## Les modules (V1a)

| Module | Rôle |
|---|---|
| `main.py` | Lance le bot Telegram |
| `bootstrap.py` | Construit l'`AppContext` (registre des modèles, adaptateurs, base, passerelle). Partagé par le bot, la CLI et le test à l'aveugle |
| `config.py` | `Settings` : clés API, plafonds, réglages LLM, validés au démarrage |
| `context.py` | `AppContext` : settings, base, passerelle, horloge |
| `bot/` | Garde-fous, handlers (`/start`, `/ping`, `/new`, texte), `send.py` (découpage à 4096 caractères, indicateur « en train d'écrire ») |
| `core/orchestrator.py` | `handle_user_text()` : session, historique, requête, passerelle, gestion de la raison d'arrêt, enregistrement |
| `core/llm_gateway.py` | Vérification du budget, bascule éventuelle sur le modèle dégradé, appel avec délai maximal, calcul du coût, une ligne dans `llm_calls` (même en cas d'échec) |
| `core/budget.py` | Règle pure : *dépensé + pire cas ≤ plafond* ; bornes du jour et du mois en heure de Paris |
| `core/history.py`, `core/tokens.py` | Estimation des tokens ; troncature de l'historique **par paliers** pour garder le cache |
| `core/sessions.py`, `core/clock.py` | Cycle de vie des sessions ; horloge injectable dans les tests |
| `agents/tutor.py` + `prompts/tutor_system.md` | La requête d'Octavia : persona stable en tête (pour le cache), historique, puis ton message |
| `llm/` | Types, erreurs, registre (`models.toml`), calcul des prix, retries, adaptateurs |
| `evals/bakeoff.py` | Le test à l'aveugle (`ping`, `run`, `score`, `reveal`) |
| `devcli.py` | `uv run octavia-chat` |
| `memory/` | Connexion, migrations, repositories (seuls endroits où il y a du SQL) |

## Le parcours d'un message

1. **Garde-fous** : autorisation, idempotence, plafond de taille.
2. **Handler** : l'indicateur « en train d'écrire… » reste affiché, puis on appelle `handle_user_text(ctx, texte, "telegram")`.
3. **Session** : on reprend la session ouverte, ou on en ouvre une nouvelle si plus de 20 minutes se sont écoulées. On lit l'historique, puis on enregistre ton message.
4. **Tuteur** : persona + historique tronqué + ton message, le tout formant une `ChatRequest`.
5. **Passerelle** :
   - si la dépense déjà faite plus le pire cas de cet appel dépasse un plafond → refus poli, **aucun appel** ;
   - au-delà de 80 % d'un plafond → bascule sur le modèle `degraded` ;
   - sinon → appel au fournisseur, limité à 60 s, retries compris.
6. **Comptabilité** : tokens (hors cache, lus en cache, écrits en cache, sortie), coût en µ€, latence → `llm_calls`.
7. **Raison d'arrêt** :
   - `end` → la réponse est envoyée ;
   - `max_tokens` → coupée à la dernière phrase complète ;
   - `refusal` → phrase prévue à l'avance, dans le ton d'Octavia ;
   - erreur → message d'excuse.
8. **Réponse** : seules les vraies réponses du modèle sont enregistrées dans l'historique. On t'envoie le texte, découpé à 4096 caractères au besoin.

**En arrière-plan (V1b) :** les sessions closes passeront par l'**analyste**.

## Carte des garde-fous

| Garde-fou | Où | État |
|---|---|---|
| Liste blanche (ton id) et chat privé uniquement | `bot/guards.py` | ✅ V0 |
| Idempotence sur `update_id` | `bot/guards.py` + `processed_updates` | ✅ V0 |
| Plafond de taille d'entrée | `bot/guards.py` | ✅ V0 |
| Gestionnaire d'erreurs global | `bot/handlers.py` | ✅ V0 |
| Plafonds en € (jour et mois), vérifiés **avant** l'appel sur le pire cas | `core/budget.py`, `core/llm_gateway.py` | ✅ V1a |
| Mode dégradé à 80 % | `core/llm_gateway.py` | ✅ V1a |
| `max_tokens` par appel | `TUTOR_MAX_TOKENS` | ✅ V1a |
| Une seule couche de retries, bornée, et un délai maximal absolu | SDK / `llm/retry.py`, `asyncio.timeout` | ✅ V1a |
| Coût pessimiste enregistré pour les appels échoués | `core/llm_gateway.py` | ✅ V1a |
| Pas de boucle d'outils | conception (aucun outil) | ✅ V1a |
| Limite de dépense dans la console de chaque fournisseur | à faire par toi | 📋 |
| Envois proactifs dédoublonnés | `proactive_sends.dedupe_key` | V3 |
