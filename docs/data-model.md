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

## Tables prévues

| Table | Rôle | Jalon |
|---|---|---|
| `sessions` | Session de conversation : mode (chat ou interview) et statut (open → closed → analyzed ou analysis_failed) | V1a |
| `llm_calls` | Chaque appel LLM : usage, fournisseur, modèle, tokens, **coût en €**, latence, statut | V1a |
| `analyst_runs` | Les exécutions de l'analyste (sortie brute conservée en cas d'échec) | V1b |
| `error_occurrences` | Chaque erreur : catégorie, texte original, correction, explication en français | V1b |
| `weakness_scores` | Score de faiblesse par catégorie, avec une décroissance calculée à la lecture : `score × 0,5^(jours / demi-vie)` | V1b |
| `expressions` + `expression_uses` | Expressions introduites par Octavia ; statut introduced → practicing → acquired | V1b |
| `personal_facts` | Les faits de ta vie à retenir et à relancer | V1b |
| `session_metrics` | Erreurs pour 100 mots, diversité lexicale (MATTR), part de français, expressions réutilisées | V1b |
| `proactive_sends` | Envois proactifs, avec une clé `dedupe_key UNIQUE` (pas de doublon) | V3 |
| `interview_feedback` | Débriefs du mode entretien | V4 |

**Taxonomie d'erreurs (fermée) :** `calque`, `false_friend`, `basic_vocabulary`, `collocation`, `phrasal_idiom`, `tense`, `preposition`, `article`, `naturalness`.
