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
     audio/ (V2) : stt (Whisper) · tts (Kokoro) · codec (PyAV) ← core/voice
     audio/phonemes + g2p + pronunciation/ (V2b) ← core/drill
```

**Modèle d'exécution :** un seul process et une seule boucle d'événements asyncio. Les updates sont traitées **séquentiellement**.

**Ports et adaptateurs :**
- **Le port :** `core/` ne connaît que *notre* interface `LLMProvider`, définie dans `llm/providers/base.py`, et nos propres types (`llm/types.py`).
- **Les adaptateurs :** chaque fournisseur est un adaptateur interchangeable.
- **Le choix du modèle :** il dépend de `config/models.toml`, avec un modèle par rôle (`tutor`, `degraded`, puis `analyst`).

## Les modules

| Module | Rôle |
|---|---|
| `main.py` | Lance le bot Telegram |
| `bootstrap.py` | Construit l'`AppContext` (registre des modèles, adaptateurs, base, passerelle). Partagé par le bot, la CLI et le test à l'aveugle |
| `config.py` | `Settings` : clés API, plafonds, réglages LLM, validés au démarrage |
| `context.py` | `AppContext` : settings, base, passerelle, horloge |
| `bot/` | Garde-fous, handlers (`/start`, `/ping`, `/new`, `/stats`, `/pronounce`, `/nudge`, texte, voix), `send.py` (découpage à 4096 caractères, indicateur « en train d'écrire ») |
| `core/orchestrator.py` | `handle_user_text()` : session, historique, requête, passerelle, gestion de la raison d'arrêt, enregistrement |
| `core/llm_gateway.py` | Vérification du budget, bascule éventuelle sur le modèle dégradé, appel avec délai maximal, calcul du coût, une ligne dans `llm_calls` (même en cas d'échec) |
| `core/budget.py` | Règle pure : *dépensé + pire cas ≤ plafond* ; bornes du jour et du mois en heure de Paris |
| `core/history.py`, `core/tokens.py` | Estimation des tokens ; troncature de l'historique **par paliers** pour garder le cache |
| `core/sessions.py`, `core/clock.py` | Cycle de vie des sessions ; horloge injectable dans les tests |
| `agents/tutor.py` + `prompts/tutor_system.md` | La requête d'Octavia : persona stable en tête (pour le cache), historique, puis ton message |
| `llm/` | Types, erreurs, registre (`models.toml`), calcul des prix, retries, adaptateurs |
| `evals/bakeoff.py` | Le test à l'aveugle (`ping`, `run`, `score`, `reveal`) |
| `devcli.py` | `uv run octavia-chat` (+ `/analyze`, `/memory`, `/forget` en V1b, `/stats` en V1c) |
| `agents/analyst.py` + `prompts/analyst_system.md` | La requête de l'analyste (transcription numérotée L1/O1…) et la validation de son JSON (V1b) |
| `core/analysis.py` | `analyze_session()` : la machine à états d'une analyse (V1b) |
| `core/analysis_worker.py` | Le worker asyncio de fond : ferme les sessions inactives et les analyse (V1b) |
| `core/memory_view.py` | Les vues de la mémoire : rapport détaillé, bloc injecté dans le prompt (V1c, ADR-018) et `/stats` |
| `core/voice.py` | `handle_user_voice()` : transcription → `handle_user_text` → synthèse du corps sans le 💡 (V2, ADR-019) |
| `audio/` | `types.py` (les ports `SpeechToText`/`TextToSpeech`), `stt.py` (faster-whisper), `tts.py` (Kokoro), `codec.py` (OGG/Opus avec PyAV), `text.py` (nettoyage pour la voix, choix de langue), `models.py` + `cli.py` (`octavia-voice setup|check`), `fake.py` (tests) |
| `core/drill.py` | `/pronounce` : l'exercice de lecture (état en base, TTL, routage des notes vocales, retour) (V2b, ADR-020) |
| `pronunciation/` | Logique pure de la prononciation : `phones` (classes IPA), `align` (Needleman-Wunsch), `assess` (confusions connues), `feedback`, `bank` + `select` (phrases), `data/*.toml` |
| `audio/phonemes.py`, `audio/ctc.py`, `audio/g2p.py` | Le reconnaisseur de phonèmes wav2vec2 (ONNX), le décodage CTC et espeak (sons attendus) |
| `metrics/` | Métriques locales : MATTR, part de français, score de faiblesse avec décroissance |
| `memory/` | Connexion, migrations, repositories (seuls endroits où il y a du SQL) |

## Le parcours d'un message

1. **Garde-fous** : autorisation, idempotence, plafond de taille.
2. **Handler** : l'indicateur « en train d'écrire… » reste affiché, puis on appelle `handle_user_text(ctx, texte, "telegram")`.
3. **Session** : on reprend la session ouverte, ou on en ouvre une nouvelle si plus de 20 minutes se sont écoulées. On lit l'historique, puis on enregistre ton message.
4. **Tuteur** : persona + historique tronqué + ton message, le tout formant une `ChatRequest`.
5. **Passerelle** :
   - si la dépense déjà faite plus le pire cas de cet appel dépasse un plafond → refus poli, **aucun appel** ;
   - au-delà de 80 % d'un plafond → bascule sur le modèle `degraded` (aujourd'hui le même, Haiku : ADR-013) ;
   - sinon → appel au fournisseur, limité à 60 s, retries compris.
6. **Comptabilité** : tokens (hors cache, lus en cache, écrits en cache, sortie), coût en µ€, latence → `llm_calls`.
7. **Raison d'arrêt** :
   - `end` → la réponse est envoyée ;
   - `max_tokens` → coupée à la dernière phrase complète ;
   - `refusal` → phrase prévue à l'avance, dans le ton d'Octavia ;
   - erreur → message d'excuse.
8. **Réponse** : seules les vraies réponses du modèle sont enregistrées dans l'historique. On t'envoie le texte, découpé à 4096 caractères au besoin.

## En arrière-plan : l'analyste (V1b)

1. Le **worker** (une tâche asyncio, démarrée avec le bot) se réveille toutes les 60 s, ou tout de suite après `/new`.
2. Il **ferme** les sessions inactives depuis plus de 21 minutes (20 + 1 de marge, pour ne jamais fermer une session qu'un handler est en train de reprendre).
3. Pour chaque session close, `analyze_session()` :
   - **réserve** la session (une ligne `analyst_runs` `running`, protégée par un index unique) ;
   - **saute** les sessions trop courtes (pas d'appel) ;
   - construit la transcription numérotée (`[L3] LEARNER`, `[O2] OCTAVIA`), avec les faits connus et les expressions suivies ;
   - **appelle Sonnet** via la passerelle (budget, délai de 180 s) ;
   - **valide** le JSON élément par élément et vérifie que chaque citation existe vraiment ;
   - **écrit** toute la mémoire de la session dans **une seule transaction**.

**Trois connexions SQLite :** `ctx.db` pour les handlers et la passerelle, `ctx.bg_db` pour l'analyste, et une troisième pour le `ProactiveWorker` (V3). Une connexion SQLite = une transaction : si l'analyste partageait celle des handlers, un `commit` ou un `rollback` de l'un emporterait les écritures de l'autre. Règle : jamais de transaction ouverte pendant un appel LLM.

## En arrière-plan : Octavia écrit en premier (V3)

1. Le **`ProactiveWorker`** (sa propre connexion SQLite) appelle `run_proactive_once()` chaque minute.
2. `due_job()` (pure) décide : bonne fenêtre horaire ? rien d'envoyé aujourd'hui ? pas encore pratiqué ? pas en train d'espacer ?
3. **Réservation** de la journée (`proactive_sends`), **puis** rédaction : `select_brief()` (le sujet), Haiku (le texte) ou un modèle de repli.
4. **Dernière vérification :** si tu as écrit entre-temps, on n'envoie rien. Sinon, envoi via le port `Sender` (`TelegramSender`), puis enregistrement du message sans session.
5. **Quand tu réponds,** `handle_user_text` rattache ce message comme premier tour de la nouvelle session.

| Module | Rôle |
|---|---|
| `core/proactive.py` | Pur : `due_job`, `select_brief`, consignes, modèles de texte, validation, bilan hebdo |
| `core/proactive_worker.py` | `compose`, `run_proactive_once`, `nudge_command`, `ProactiveWorker`, le port `Sender` |
| `memory/repo_proactive.py` | `proactive_sends`, `app_prefs`, dernière pratique, rattachement du message d'ouverture |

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
| Envois proactifs sans doublon (réservés avant envoi, au plus 1 par jour) | `proactive_sends` (`dedupe_key`, `local_date` uniques) | ✅ V3 |
| Une seule couche de retries, bornée, et un délai maximal absolu | SDK / `llm/retry.py`, `asyncio.timeout` | ✅ V1a |
| Coût pessimiste enregistré pour les appels échoués | `core/llm_gateway.py` | ✅ V1a |
| Pas de boucle d'outils | conception (aucun outil) | ✅ V1a |
| Limite de dépense dans la console de chaque fournisseur | à faire par toi | 📋 |
| Analyste : au plus 2 appels par tentative, 3 tentatives par session, tentative enregistrée avant l'appel | `core/analysis.py`, `analyst_runs` | ✅ V1b |
| Analyste en attente dans la zone dégradée (budget gardé pour la conversation) | `core/llm_gateway.py` (`DEFER_ON_DEGRADE`) | ✅ V1b |
| Sessions trop courtes ignorées (aucun appel) | `core/analysis.py` | ✅ V1b |
| Citations vérifiées dans la transcription (anti-hallucination) | `agents/analyst.py` | ✅ V1b |
| Délai par requête (90 s) et délai maximal (180 s) pour l'analyste | `ChatRequest.timeout_s`, passerelle | ✅ V1b |
