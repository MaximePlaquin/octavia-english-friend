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

## ADR-004 : Planification avec la JobQueue de python-telegram-bot (2026-12-08) — remplacée par l'ADR-015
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

## ADR-015 : Un worker asyncio maison plutôt que la JobQueue (2026-12-08)
- **Contexte :** l'ADR-004 prévoyait la JobQueue de python-telegram-bot (l'extra `job-queue`, donc APScheduler) pour lancer l'analyste en V1b.
- **Décision :** un `AnalysisWorker` d'une soixantaine de lignes (`core/analysis_worker.py`) : une tâche asyncio démarrée dans `post_init` et arrêtée dans `post_shutdown`. Toutes les 60 s, ou tout de suite après `/new`, il ferme les sessions inactives, récupère les analyses interrompues et analyse les sessions closes.
- **Pourquoi :**
  - aucune dépendance en plus ;
  - utilisable depuis `core/` (qui ne connaît pas Telegram) et depuis la CLI ;
  - testable sans attendre, grâce à `sweep_once()` et à l'horloge injectable ;
  - l'état vit dans SQLite (`analyst_runs`), donc rien n'est perdu au redémarrage, alors que les jobs d'APScheduler vivent en mémoire.
- **Conséquences :** en V3, les envois proactifs utiliseront la même boucle (« dû et pas encore envoyé ? » chaque minute, avec `proactive_sends.dedupe_key`). La JobQueue ne sera reconsidérée que si les horaires deviennent complexes.

## ADR-016 : Le contrat de sortie de l'analyste et sa politique d'échec (2026-12-08)
- **Décision :**
  - **Un appel par session**, sur le rôle `analyst` (Sonnet 5.5), en fin de session. Le prompt demande **uniquement du JSON** ; on le parse et on le valide localement avec pydantic, **élément par élément**. Un élément invalide est écarté et compté, il ne coûte jamais un nouvel appel.
  - **Ancrage anti-hallucination :** chaque citation (`original`, `excerpt`) doit vraiment figurer, après normalisation, dans un message du bon interlocuteur (l'apprenant pour les erreurs, Octavia pour les expressions introduites). Sinon, l'élément est écarté.
  - **Une seule réparation :** si la sortie est inutilisable (pas du JSON, mauvaise forme, coupée), un second appel montre au modèle sa sortie et le problème. Encore raté → `analysis_failed`, sortie brute conservée pour comprendre.
  - **Bornes :** au plus 2 appels par tentative et 3 tentatives par session. La ligne `analyst_runs` est écrite **avant** l'appel : même un plantage compte comme une tentative, donc une session « empoisonnée » ne peut pas boucler.
  - **Budget :** l'analyste passe par la passerelle. Dans la zone dégradée (80 % d'un plafond), il **attend** au lieu de dépenser (`deferred`, sans compter de tentative) : la fin du budget est gardée pour la conversation.
  - **Sessions trop courtes** (moins de 3 messages ou de 15 mots de l'apprenant) : aucune analyse, aucun appel.
  - **Délai :** 90 s par tentative et 180 s au total, car le JSON est long (≈ 6 s en pratique).
- **Alternatives :** les *structured outputs* d'Anthropic (forme garantie par le fournisseur). Écartés pour l'instant : propres à un fournisseur, ils n'imposent pas les longueurs, et nos vérifications métier (citations, identifiants connus, dates) restent de toute façon nécessaires.

## ADR-017 : Le modèle de la mémoire (2026-12-08)
- **Décision :**
  - **Des tables d'événements :** `error_occurrences`, `expressions` + `expression_uses`, `personal_facts`, `session_metrics` (migration 0003).
  - **Le score de faiblesse n'est pas stocké :** il est **calculé à la lecture** avec une décroissance exponentielle, `Σ 0,5^(âge en jours / 14)`. Les données sont minuscules, il n'y a pas de cache à tenir à jour, et la demi-vie se règle sans migration.
  - **Le statut d'une expression est dérivé :** `introduced` → `practicing` (réutilisée par l'apprenant) → `acquired` (réutilisée dans 3 sessions différentes).
  - **Ré-analyser est idempotent :** tout ce qu'une session a produit est supprimé puis réinséré dans **une seule transaction**.
  - **Une seconde connexion SQLite** (`bg_db`) pour le travail de fond. Une connexion = une transaction : partager celle des handlers aurait pu valider ou annuler leurs écritures au milieu d'une analyse. On ne garde jamais une transaction ouverte pendant un appel LLM.
  - **Les métriques sont calculées en Python, pas par le LLM :** erreurs pour 100 mots, diversité lexicale (MATTR), part de français (heuristique par mots-outils).
- **Limite :** quand une session met à jour un fait plus ancien, l'ancienne version n'est pas historisée.

## ADR-018 : La mémoire injectée dans le prompt, figée par session (2026-12-08)
- **Décision :**
  - Au premier message d'une session, on calcule un bloc « *What you remember about them* » (date du jour, points faibles, expressions à réutiliser, faits, avec « *due now* » ou « *coming up* » pour les relances). On le stocke dans `sessions.memory_block` (migration 0004).
  - Le bloc est envoyé comme `system_volatile`, **après** le point de cache du persona : le persona (~2 000 tokens) reste en cache, et le bloc (~200 tokens) ne change pas pendant la session, donc l'historique se met lui aussi en cache.
  - Le calcul des relances (« dû maintenant » ou « bientôt ») est fait en Python, pas par le LLM : c'est déterministe et testable.
  - Le prompt tuteur gagne deux sections : « *Your memory of them* » (une seule référence par réponse, ne jamais réciter) et « *Voice messages* » (ne jamais corriger une erreur de transcription). L'ancienne version est gelée dans `tutor_system_v3.md` pour les A/B.
  - `MEMORY_ENABLED=false` coupe l'injection (utile pour comparer).
- **Pourquoi figé :** recalculer à chaque message casserait le cache et ferait « bouger » Octavia au milieu d'une conversation. Une analyse finie pendant la session sera prise en compte à la session suivante.
- **Alternatives :** une recherche sémantique (RAG). Écartée : la mémoire tient en 200 tokens, il n'y a rien à chercher.

## ADR-019 : La voix en local, Whisper small + Kokoro, via PyAV (2026-12-08)
- **Décision :**
  - **STT :** `faster-whisper` taille `small`, `int8` sur le CPU (≈ 2 s pour une note de 5 s, chargement < 1 s).
  - **TTS :** Kokoro (`kokoro-onnx`), voix `af_heart`, en-US, 24 kHz.
  - **Coût :** 0 € par usage, et l'audio ne quitte jamais la machine.
  - **Codec :** PyAV, qui embarque les bibliothèques de ffmpeg (libopus compris), donc pas de `brew install ffmpeg`. On décode nous-mêmes l'OGG/Opus de Telegram (le décodeur de faster-whisper est incompatible avec PyAV 19) et on encode la réponse en OGG/Opus 48 kHz, le format des notes vocales Telegram. Tout reste en mémoire, rien n'est écrit sur le disque.
  - **Langue :** Whisper détecte la langue, mais on ne transcrit en français que si `p(fr) ≥ 0,6` et `p(fr) > p(en)`. Un accent français en anglais fait souvent hésiter Whisper, et l'anglais est le cas normal.
  - **Le parcours :** `core/voice.py` transcrit, appelle **le même** `handle_user_text` que le texte (le message est stocké avec `input_type='voice'`, donc l'analyste le voit), puis synthétise le corps de la réponse **sans** la ligne 💡.
  - **Ce que tu reçois :** une note vocale, puis un texte « 🎙️ You said: … » suivi de la réponse avec le 💡. Tu vois ainsi ce que Whisper a compris.
  - **Dégradation étage par étage :**
    - modèles absents → réponse « texte-moi plutôt » ;
    - silence → « je n'ai rien entendu », sans appel LLM ;
    - TTS en échec → la réponse part en texte seul.
  - **Chargement :** paresseux, protégé par un `asyncio.Lock`, avec un préchauffage en tâche de fond au démarrage du bot. Le calcul tourne dans `asyncio.to_thread`.
  - **Garde-fous :** 120 s et 5 Mo maximum par note.
  - **Les modèles :** dans `models/` (ignoré par git), installés avec `uv run octavia-voice setup` et vérifiés avec `octavia-voice check`.
- **Alternatives :**
  - une API de transcription (payante, et l'audio sortirait de la machine) ;
  - Whisper `medium` (plus précis mais environ 3 fois plus lent) ;
  - le MPS d'Apple (non portable vers le VPS Linux de la V4).
- **Conséquences :** ADR-001 est confirmée (Python 3.12 reste nécessaire pour Kokoro). Sur le VPS, il faudra environ 1 Go de RAM de plus.

## ADR-020 : La prononciation par exercices de lecture, analysée en local (2026-12-08)
- **Contexte :** Whisper est entraîné pour comprendre *malgré* l'accent. En conversation libre, il écrit le mot voulu et masque l'erreur ; de plus, on ne sait pas quel mot tu voulais dire.
- **Décision :**
  - **Un mode à part,** `/pronounce [son]`. Octavia envoie une phrase connue qui cible un son difficile, avec sa lecture par Kokoro, et ta note vocale suivante est un essai.
  - **Les sons attendus** viennent d'espeak-ng, déjà présent avec Kokoro. On réutilise le verrou espeak de Kokoro (`kokoro-onnx` épinglé en `<0.7`).
  - **Les sons entendus** viennent de wav2vec2 `lv-60-espeak-cv-ft`, une version ONNX int8 de 318 Mo (Apache-2.0) qui tourne avec `onnxruntime`. Il donne la suite de phonèmes réellement prononcés (décodage CTC glouton), en environ 70 ms pour une phrase.
  - **L'alignement :** Needleman-Wunsch semi-global, avec des classes canoniques et des équivalences (*flap*, schwa…).
  - **Ce qui est signalé :** **uniquement** les confusions de `confusions.toml`, typiques des francophones (*th*, *ship/sheep*, *full/fool*, *r* français, *h* oublié ou ajouté, *-ed*, consonne finale, *ng*, *cat*, *cup*). Les voyelles ne comptent que si elles sont accentuées. On ignore les phonèmes dont le modèle n'est pas sûr et les mots sautés. On signale au plus 2 erreurs, un seul par son.
  - **Le retour est déterministe, sans LLM :** des modèles de texte (repère en anglais, astuce en français, paire minimale), plus la démonstration lente par Kokoro. C'est juste par construction et gratuit.
  - **Whisper sert de garde :** si ta note ne ressemble pas à la phrase, c'est « relis » ; si c'est clairement autre chose, l'exercice se met en pause et la note part dans la conversation avec la même transcription. Whisper ne sert **pas** à filtrer les erreurs, puisqu'il écrit « sink » quand tu dis « sink ».
  - **Le stockage :** tables à part (migration 0005), jamais `messages`, pour que l'analyste ne voie pas les phrases lues. Le taux d'erreur par son est calculé à la lecture, avec la même décroissance qu'ADR-017. La phrase suivante cible ton son le plus faible, avec 25 % d'exploration.
  - **La mémoire vive :** le modèle n'est chargé qu'au premier `/pronounce`, en tâche de fond, pendant que tu écoutes et enregistres. Il prend environ 400 à 600 Mo de RAM, ce qui compte pour le VPS (V4).
- **Alternatives :**
  - Azure Pronunciation Assessment (plus fin, mais payant et ta voix sort de la machine) ;
  - un LLM pour le retour (il invente des explications phonétiques) ;
  - Whisper seul (il masque les accents) ;
  - l'alignement forcé MFA (lourd).
- **Auto-test :** `octavia-voice check` fait lire à Kokoro des phrases propres (0 erreur attendue) puis avec un faux accent français écrit en IPA (chaque erreur doit être trouvée).
- **Limites :**
  - Kokoro est « trop parfait » : le vrai calibrage se fera sur tes enregistrements. Les phonèmes sont gardés à chaque essai pour ajuster les seuils plus tard.
  - L'accent tonique et l'intonation ne sont pas évalués.
  - espeak-ng est sous GPL-3 : sans conséquence pour lancer le bot chez soi. Depuis que le dépôt est public, voir l'[ADR-022](#adr-022--licence-mit-2026-12-26) pour la redistribution.

## ADR-021 : Octavia écrit en premier, au plus une fois par jour (2026-12-08)
- **Décision :**
  - **Un `ProactiveWorker` asyncio** (comme l'ADR-015) se pose chaque minute une seule question : « un message est-il dû, et pas encore envoyé ? ». Il a sa propre connexion SQLite.
  - **Quand :**
    - à 19 h (heure de Paris) par défaut, avec une fenêtre de rattrapage jusqu'à 22 h si le bot était éteint, et jamais la nuit (de 07 h à 23 h uniquement, donc jamais sur un changement d'heure) ;
    - **pas** si tu as déjà pratiqué sur Telegram aujourd'hui (message ou exercice de prononciation), sauf le dimanche : le bilan part quand même ;
    - pas en pleine conversation ;
    - après 3 messages sans réponse, il espace à un message tous les 3 jours.
  - **Au plus une fois (ADR-006) :**
    - la journée est **réservée** en base (`proactive_sends`, `dedupe_key` et `local_date` uniques) **avant** la rédaction et l'envoi ;
    - un plantage entre les deux laisse une ligne `pending`, qui devient `abandoned` ;
    - un échec n'est pas retenté (un délai dépassé est ambigu, le message est peut-être arrivé) ;
    - mieux vaut perdre un message qu'en envoyer deux.
  - **Quoi :** c'est Python qui décide du sujet, de façon déterministe et testable :
    - une relance due (« *How did the interview go?* ») passe en premier, une seule fois par fait ;
    - sinon on alterne, jamais le même type deux jours de suite : mini-défi sur ton point faible, invitation à `/pronounce`, expression à réutiliser, ou ouverture légère.
  - **Comment :** Haiku rédige, avec le persona en cache (même texte que `tutor_system.md`), la mémoire, `prompts/nudge_system.md` et la consigne du jour. Le texte est validé (moins de 45 mots, pas de 💡, pas de fuite du type « *my notes* »). S'il pose plusieurs questions, on coupe après la première.
  - **La solution de repli :** un modèle de texte écrit à l'avance, en cas d'erreur, de refus du budget, de zone dégradée (`defer_on_degrade`) ou de sortie invalide. Le message ne disparaît donc jamais en silence.
  - **Coût :** environ 0,0001 € par message, soit environ 0,003 € par mois.
  - **Le bilan du dimanche** remplace le message du jour. Il est fait de modèles de texte uniquement : les chiffres viennent de Python, ils ne peuvent pas être inventés.
  - **La continuité :** le message d'Octavia est stocké sans session. Quand tu réponds (jusqu'à 12 h plus tard), il devient le premier tour de la nouvelle session, précédé d'une note `(You texted me first…)`, car une conversation doit commencer par un tour utilisateur. Le prompt tuteur gagne une ligne : « ne pas re-saluer ». L'ancienne version est gelée dans `tutor_system_v4.md`.
  - **`/nudge` :** `on`, `off` ou `HH:MM`, stocké dans `app_prefs`, qui l'emporte sur `.env`. Si tu bloques le bot (erreur 403), les messages sont mis en pause automatiquement.
  - **Le port `Sender` :** `core/` reste sans `telegram`, et `TelegramSender` vit dans `bot/send.py`.
  - **`llm_calls`** est reconstruite (migration 0006) pour accepter `purpose='proactive'` : SQLite ne sait pas modifier une contrainte `CHECK`.
- **Alternatives :**
  - APScheduler ou la JobQueue (une dépendance, et un état en mémoire) ;
  - ouvrir une session au moment de l'envoi (elle serait fermée au bout de 20 min, et l'analyste verrait une session sans message de ta part) ;
  - des modèles de texte seulement (répétitifs en 2 semaines, et c'est la répétition qui donne l'impression de spam).

## ADR-022 : Licence MIT (2026-12-26)
- **Contexte :** le dépôt est public, et le but est que chacun puisse cloner, utiliser et modifier le projet. Sans licence, tous les droits restent réservés par défaut.
- **Décision :** le code du dépôt est sous licence MIT, la plus simple : on peut tout faire, à condition de garder la mention de copyright.
- **Conséquence :** `phonemizer` et eSpeak NG sont sous GPL-3.0. Lancer le bot chez soi ne pose pas de problème, mais **redistribuer** l'application avec ces dépendances (une image Docker publiée en V4, par exemple) impose de respecter la GPL.
- **Alternative :** GPL-3.0, plus cohérente avec ces dépendances, mais qui oblige à publier sous GPL toute version modifiée que l'on distribue.
