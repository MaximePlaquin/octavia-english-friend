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
| `status` | `open` → `closed` (puis `analyzed` en V1b) |
| `started_at`, `last_activity_at`, `ended_at` | dates en UTC |

**`llm_calls` :** le registre de chaque appel LLM, réussi ou non. C'est la source de vérité du budget.
| Colonne | Note |
|---|---|
| `purpose` | `tutor`, `analyst`, `bakeoff` ou `smoke` |
| `role` | `tutor`, `degraded` ou `analyst` |
| `status` | `ok`, `truncated` (réponse coupée), `refused` (refus du modèle) ou `error` |
| `input_tokens` | tokens d'entrée **hors cache** |
| `cache_read_tokens`, `cache_write_tokens`, `output_tokens` | les autres types de tokens, chacun facturé à son propre prix |
| `cost_usd_micros`, `usd_to_eur`, `cost_eur_micros` | coût en entiers (voir ADR-012), avec le taux de change appliqué |
| `cost_is_estimate` | 1 = coût estimé de façon pessimiste, pour un appel échoué qui a pu être facturé |
| `prompt_version` | empreinte du fichier de prompt utilisé |
| `latency_ms`, `request_id` | temps de réponse et identifiant de la requête chez le fournisseur |

## Tables prévues

| Table | Rôle | Jalon |
|---|---|---|
| `analyst_runs` | Les exécutions de l'analyste (sortie brute conservée en cas d'échec) | V1b |
| `error_occurrences` | Chaque erreur : catégorie, texte original, correction, explication en français | V1b |
| `weakness_scores` | Score de faiblesse par catégorie, avec une décroissance calculée à la lecture : `score × 0,5^(jours / demi-vie)` | V1b |
| `expressions` + `expression_uses` | Expressions introduites par Octavia ; statut introduced → practicing → acquired | V1b |
| `personal_facts` | Les faits de ta vie à retenir et à relancer | V1b |
| `session_metrics` | Erreurs pour 100 mots, diversité lexicale (MATTR), part de français, expressions réutilisées | V1b |
| `proactive_sends` | Envois proactifs, avec une clé `dedupe_key UNIQUE` (pas de doublon) | V3 |
| `interview_feedback` | Débriefs du mode entretien | V4 |

**Taxonomie d'erreurs (fermée) :** `calque`, `false_friend`, `basic_vocabulary`, `collocation`, `phrasal_idiom`, `tense`, `preposition`, `article`, `naturalness`.
