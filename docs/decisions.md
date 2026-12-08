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

## ADR-007 : Un client LLM écrit à la main avec httpx (2026-12-08), remplacée par l'ADR-009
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

## ADR-009 : Plusieurs fournisseurs LLM, départagés par un test à l'aveugle (2026-12-08)
- **Contexte :** en décembre 2026, Claude, OpenAI, Gemini et Mistral ont tous un modèle de qualité qui coûterait entre 2 et 6 €/mois pour notre usage. Le prix ne départage donc personne. Le critère décisif, la qualité d'Octavia (naturel, corrections, explications en français), ne se lit pas dans une grille tarifaire. Et comme l'assistant qui développe ce projet est lui-même Claude, il y a un risque de biais.
- **Décision :**
  - une interface de fournisseur à nous, dans `llm/`, avec deux adaptateurs :
    - **Anthropic natif**, via le SDK officiel `anthropic`, pour avoir le cache de prompt ;
    - **compatible OpenAI**, via `httpx`, qui couvre OpenAI, Gemini, Mistral et Groq ;
  - le choix du modèle se fait par configuration et par rôle (`tutor`, `degraded`, `analyst`) ;
  - le modèle d'Octavia est choisi par un **test comparatif à l'aveugle** : mêmes prompt et dialogues de référence, réponses anonymisées, notées par l'utilisateur, puis révélées avec le coût et la latence de chaque modèle.
- **Ce que ça modifie :** l'ADR-007 (un seul client HTTP écrit à la main) est remplacée par cette décision. L'adaptateur compatible OpenAI reste écrit à la main.
- **Alternatives :** choisir un modèle sur la foi des benchmarks publics, ou passer par une passerelle comme LiteLLM ou OpenRouter (une dépendance et un intermédiaire de plus qui voit les données).
- **Conséquences :**
  - on peut changer de modèle sans toucher au code, et profiter des baisses de prix ;
  - il faut une clé API et un plafond de dépense dans la console de chaque fournisseur testé ;
  - l'évaluation devient un outil réutilisable : on relancera ce même test à chaque changement de prompt ou de modèle.

## ADR-010 : Une seule couche de retries par fournisseur (2026-12-08)
- **Contexte :** chaque nouvelle tentative d'appel peut être facturée. Si l'on empile deux couches de retries (3 tentatives × 3 tentatives), un seul appel peut en déclencher jusqu'à 9.
- **Décision :**
  - **Anthropic :** on utilise uniquement les retries intégrés au SDK (`max_retries=2`, soit 3 tentatives au maximum). Ils espacent les tentatives et respectent `retry-after`.
  - **Fournisseurs compatibles OpenAI :** notre fonction `llm/retry.py`, avec 3 tentatives au maximum. Le délai entre deux tentatives double à chaque fois, plafonné à 8 s, et reste aléatoire dans cette limite. Elle respecte `Retry-After` et ne relance que les erreurs passagères (timeout, 429, 5xx).
  - **Pour tous :** un délai maximal absolu de 60 s par appel, retries compris (`asyncio.timeout`).
- **Conséquences :** le nombre de tentatives est borné et prévisible, et l'utilisateur obtient toujours une réponse en moins d'une minute.

## ADR-011 : Modèles et prix dans `config/models.toml` (2026-12-08)
- **Décision :** un fichier TOML versionné décrit les fournisseurs, les modèles (identifiant, prix par million de tokens, paramètres de requête), le modèle attribué à chaque rôle et les candidats du test à l'aveugle. Il est lu avec la librairie standard (`tomllib`) et validé au démarrage. Les clés API restent dans `.env`.
- **Conséquences :** on change de modèle ou de prix sans toucher au code. On peut aussi déclarer deux variantes d'un même modèle (par exemple avec ou sans thinking) comme deux candidats distincts.

## ADR-012 : L'argent en micro-unités entières (2026-12-08)
- **Décision :** les coûts sont stockés en entiers : `cost_usd_micros` et `cost_eur_micros` (1 µ€ = 0,000001 €), avec le taux de change appliqué noté sur chaque ligne. Comme les prix sont exprimés par million de tokens, *tokens × prix* donne directement des micro-dollars. Les montants sont arrondis à l'unité supérieure.
- **Alternatives :** des `float` (qui accumulent des erreurs d'arrondi) ou des `Decimal` (inutilement lourds ici).
- **Conséquences :** les sommes sont exactes et les plafonds sont comparés à des entiers.

## ADR-013 : Haiku 5.5 pour Octavia, Sonnet 5.5 comme analyste (2026-12-08)
- **Contexte :** le test à l'aveugle (ADR-009) a comparé Sonnet 5.5, GPT-6.2 Sol et Haiku 5.5 sur 6 scénarios, avec le même prompt (`b4a4fec02ed3`). Rapport complet : [evals/2026-12-08-tutor-bakeoff.md](evals/2026-12-08-tutor-bakeoff.md).

  | Modèle | Note /5 | ❤️ | Latence p50 | € / mois (estimé) |
  |---|---|---|---|---|
  | Haiku 5.5 | 4,10 | 4 | 1,4 s | 0,11 |
  | Sonnet 5.5 | 3,53 | 1 | 2,1 s | 1,97 |
  | GPT-6.2 Sol | 2,57 | 0 | 3,6 s | 2,35 |

- **Décision :**
  - `tutor = "haiku55"` : il gagne sur tous les critères, à l'aveugle, et c'est le plus rapide ;
  - `analyst = "sonnet55"` (V1b) : repérer et classer les erreurs demande plus de rigueur que converser, et l'appel n'a lieu qu'une fois par session, donc le surcoût est négligeable ;
  - `degraded = "haiku55"` : le mode dégradé ne change plus de modèle, car Haiku est déjà le moins cher. Le refus à 100 % du plafond reste actif.
- **Alternatives :** Sonnet pour le tuteur (environ 2 € de plus par mois, mais moins bien noté à l'aveugle) ; un mini-test de précision des corrections avant de trancher (jugé inutile par l'utilisateur).
- **Limites :**
  - 6 scénarios d'un seul tour, c'est peu. Le choix sera réévalué si Octavia rate trop d'erreurs ou perd sa personnalité dans les longues conversations ; repasser sur Sonnet ne demande qu'une ligne dans `config/models.toml` ;
  - tous les modèles dépassent la cible de longueur (4,7 phrases en moyenne pour Haiku, contre 2 à 4 visées) : c'est à corriger dans le prompt → fait dans l'ADR-014.

## ADR-014 : Prompt tuteur v3 et A/B de prompts à l'aveugle (2026-12-08)
- **Contexte :** avec le prompt de l'ADR-013 (v1), Haiku corrigeait **deux fois** (dans le message, puis dans le 💡), mettait un 💡 dans presque chaque réponse, avec un « pourquoi » long et parfois faux, et posait souvent deux questions.
- **Décision :**
  - le prompt `tutor_system.md` est réécrit pour un petit modèle : **cinq règles strictes en tête** (court, une question, jamais de faute signalée dans le message, 💡 rare, texte simple), un **format de 💡 fixe** (une phrase citée + 10 mots maximum), des **exemples bons et mauvais** qui ne reprennent aucun scénario de test, et une **checklist finale** ;
  - le bake-off sait comparer deux **prompts** sur un même modèle (`run --prompts v1,current`), toujours à l'aveugle, avec des **mesures automatiques** (phrases, taux de 💡, 💡 sans faute, questions multiples, longueur du « pourquoi ») ;
  - les anciennes versions restent figées dans `prompts/tutor_system_vN.md`, pour l'évaluation uniquement : la production ne charge que `tutor_system.md`.
- **Résultats (Haiku 5.5, 9 scénarios, 2 tirages par comparaison, ~0,01 € au total) :**

  | Version | Phrases (corps) | 💡 | 💡 sans faute | > 1 question | « Pourquoi » (mots) |
  |---|---|---|---|---|---|
  | v1 (ADR-013) | 3,7 | 78–89 % | 2 | 33–44 % | 22–33 |
  | v2 | 3,2–3,6 | 44 % | 0 | 0 % | 7–9 |
  | **v3 (retenue)** | 3,2–3,9 | 44 % | 0 | 0–22 % | 7–9 |

  v3 = v2 + un plafond de 60 mots, la question en dernière phrase, l'explication en français qui se termine en anglais, et un seul correctif en mode entretien. Elle est plus courte que v2 (~50 mots contre 54–61 en moyenne), mais a produit une réponse à deux questions sur 18.
- **Limites :**
  - les mesures automatiques sont des heuristiques, et 2 tirages restent un petit échantillon ;
  - certaines limites viennent du modèle, pas du prompt : un « pourquoi » parfois approximatif, une coquille en français, le retour à l'anglais pas toujours respecté. L'analyste (V1b, Sonnet) rattrapera les erreurs non relevées en conversation.
- **Rapports :** `docs/evals/*-tutor-prompt_ab.md`.
