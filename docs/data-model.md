# Modèle de données (SQLite)

**Conventions :**
- les dates sont du texte au format ISO-8601 en **UTC** ;
- les booléens sont des `INTEGER` 0 ou 1 ;
- les énumérations sont imposées par des contraintes `CHECK`.

**Versionnage :** le numéro de version du schéma est stocké dans `PRAGMA user_version`. Les migrations sont dans `src/octavia/memory/migrations/`.

## Historique des migrations

| Version | Fichier | Contenu |
|---|---|---|
| 1 | `0001_init.sql` | `processed_updates`, `messages` |
| 2 | `0002_sessions_llm_calls.sql` | `sessions`, `llm_calls`, colonne `messages.session_id` |
| 3 | `0003_memory.sql` | `analyst_runs`, `error_occurrences`, `expressions`, `expression_uses`, `personal_facts`, `session_metrics` |
| 4 | `0004_session_memory_block.sql` | colonne `sessions.memory_block` (le résumé de mémoire figé pour la session, ADR-018) |
| 5 | `0005_pronunciation.sql` | `pronunciation_drills`, `pronunciation_attempts`, `pronunciation_sound_results` (ADR-020) |
| 6 | `0006_proactive.sql` | `proactive_sends`, `app_prefs`, `llm_calls` reconstruite (purpose `proactive`) |

## Tables existantes (V0)

**`processed_updates` :** garde-fou d'idempotence.
| Colonne | Type | Note |
|---|---|---|
| `update_id` | INTEGER PK | identifiant de l'update Telegram |
| `received_at` | TEXT | |

**`messages` :** tous les messages échangés.
| Colonne | Type | Note |
|---|---|---|
| `id` | INTEGER PK | |
| `role` | TEXT | `user` ou `assistant` |
| `content` | TEXT | |
| `input_type` | TEXT | `text` ou `voice` |
| `telegram_message_id` | INTEGER | |
| `word_count` | INTEGER | sert aux métriques (erreurs pour 100 mots) |
| `created_at` | TEXT | indexé |

## Tables ajoutées en V1a

**`sessions` :** une plage de conversation. Une nouvelle commence après `SESSION_IDLE_MINUTES` minutes de silence ; l'ancienne est alors fermée au message suivant.
| Colonne | Note |
|---|---|
| `channel` | `telegram` ou `cli` : les conversations ne se mélangent pas, mais le budget est commun |
| `mode` | `chat` (et `interview` en V4) |
| `status` | `open` → `closed` → `analyzed` ou `analysis_failed` (V1b) |
| `started_at`, `last_activity_at`, `ended_at` | dates en UTC |

**`llm_calls` :** le registre de chaque appel LLM, réussi ou non. C'est la source de vérité du budget.
| Colonne | Note |
|---|---|
| `purpose` | `tutor`, `analyst`, `proactive`, `bakeoff` ou `smoke` |
| `role` | `tutor`, `degraded` ou `analyst` |
| `status` | `ok`, `truncated` (réponse coupée), `refused` (refus du modèle) ou `error` |
| `input_tokens` | tokens d'entrée **hors cache** |
| `cache_read_tokens`, `cache_write_tokens`, `output_tokens` | les autres types de tokens, chacun facturé à son propre prix |
| `cost_usd_micros`, `usd_to_eur`, `cost_eur_micros` | coût en entiers (voir ADR-012), avec le taux de change appliqué |
| `cost_is_estimate` | 1 = coût estimé de façon pessimiste, pour un appel échoué qui a pu être facturé |
| `prompt_version` | empreinte du fichier de prompt utilisé |
| `latency_ms`, `request_id` | temps de réponse et identifiant de la requête chez le fournisseur |

## Tables ajoutées en V1b (la mémoire)

| Table | Rôle |
|---|---|
| `analyst_runs` | Une ligne par tentative d'analyse, écrite **avant** l'appel (c'est aussi le verrou : un index unique partiel interdit deux analyses `running` de la même session). `status` : `running` → `ok`, `skipped` (`too_short`, `too_old`, `forgotten`), `deferred` (`budget`) ou `failed` (`invalid_output`, `refused`, `llm_error`, `abandoned`, `internal`). Coût, nombre d'appels, éléments gardés/écartés, sortie brute (20 000 caractères max) |
| `error_occurrences` | Chaque erreur : catégorie (taxonomie fermée, contrainte `CHECK`), extrait original, correction, explication en français, date du message (horloge de la décroissance) |
| `expressions` | Expressions introduites par Octavia, dédoublonnées par `norm` ; `status` dérivé des usages : `introduced` → `practicing` → `acquired` (réutilisée dans 3 sessions) |
| `expression_uses` | Chaque usage : `introduced` (par Octavia) ou `reused` (par toi) |
| `personal_facts` | Les faits de ta vie : `active` ou `retired`, avec une date de relance `follow_up_on` (V3) |
| `session_metrics` | Calculées en Python : mots, erreurs pour 100 mots, MATTR, part de français, expressions introduites et réutilisées |

**Le score de faiblesse n'est pas une table :** il est calculé à la lecture depuis `error_occurrences`, avec `Σ 0,5^(âge en jours / WEAKNESS_HALF_LIFE_DAYS)` (ADR-017).

**Ré-analyser une session** supprime puis réinsère tout ce qu'elle a produit, dans une seule transaction : pas de doublon.

## Tables ajoutées en V2b (la prononciation)

| Table | Rôle |
|---|---|
| `pronunciation_drills` | Un exercice : phrase courante, numéro dans la série, essais. Un index unique partiel empêche d'avoir deux exercices `active` en même temps. Il passe ensuite à `done`, `stopped` ou `expired` (TTL de 15 min) |
| `pronunciation_attempts` | Chaque essai : score, réussi ou non, ressemblance avec la phrase (Whisper), phonèmes attendus et entendus (pour calibrer plus tard), durée, modèle |
| `pronunciation_sound_results` | Chaque occasion de prononcer un son suivi : réussi ou raté, signalé ou non. C'est la source du taux d'erreur par son, avec décroissance, calculé à la lecture |

Les phrases lues ne vont **jamais** dans `messages` : l'analyste ne doit pas les prendre pour tes propres phrases.

## Tables ajoutées en V3 (Octavia écrit en premier)

| Table | Rôle |
|---|---|
| `proactive_sends` | Un message proactif par jour au plus : `dedupe_key` (`daily:2026-12-09`) et `local_date` uniques. La ligne est **réservée avant** l'envoi. Statut `pending` → `sent`, `failed` (`blocked`, `network`, `user_active`, `internal`) ou `abandoned`. Contient aussi le sujet (`content_kind`, `target`), l'origine du texte (`llm` ou `template`), le message enregistré, et la session à laquelle ta réponse l'a rattaché |
| `app_prefs` | Les réglages changés depuis le chat (`/nudge`) : `nudge_enabled`, `nudge_time`, `nudge_paused_reason`. Ils l'emportent sur `.env` |

## Tables prévues

| Table | Rôle | Jalon |
|---|---|---|
| `interview_feedback` | Débriefs du mode entretien | V4 |

**Taxonomie d'erreurs (fermée) :** `calque`, `false_friend`, `basic_vocabulary`, `collocation`, `phrasal_idiom`, `tense`, `preposition`, `article`, `naturalness`.
