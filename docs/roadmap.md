# Roadmap

## ✅ V0 : les fondations
- **Livré :**
  - un bot Telegram qui ne répond qu'à toi ;
  - une configuration validée au démarrage et des logs structurés ;
  - SQLite avec un système de migrations ;
  - l'idempotence des messages et un plafond de taille d'entrée ;
  - les réponses `/start`, `/ping` et l'écho ;
  - des tests et du lint.
- **Terminé quand :** les 7 étapes de test manuel de [setup.md](setup.md) passent. ✅ Validé avec un vrai bot le 2026-12-08.

## ✅ V1a : Octavia parle
- **Contenu :**
  - une couche LLM multi-fournisseurs (SDK Anthropic et adaptateur compatible OpenAI écrit à la main), avec timeouts, retries et comptage des tokens et du coût ;
  - un test à l'aveugle pour choisir le modèle d'Octavia ;
  - le prompt du persona ;
  - les sessions et un historique compact ;
  - un **budget en euros** (plafond par jour et par mois, mode dégradé) ;
  - une CLI de dev pour discuter avec Octavia dans le terminal.
- **État :**
  - ✅ le code est terminé : passerelle, deux adaptateurs, plafonds en €, sessions, CLI, Telegram et outil de test à l'aveugle, avec 66 tests.
  - ✅ clés API créées ; test à l'aveugle fait : **Haiku 5.5** pour Octavia, **Sonnet 5.5** pour l'analyste ([ADR-013](decisions.md)).
  - ⏳ reste à faire : les tests manuels ([setup.md](setup.md) §7) et une limite de dépense dans la console de chaque fournisseur.

## ✅ V1b : l'analyste et la mémoire (code terminé le 2026-12-08)
À la fin de chaque session (après 20 minutes d'inactivité, ou tout de suite avec `/new`), un seul appel LLM (Sonnet 5.5) produit un JSON validé avec :
- les erreurs, classées dans une taxonomie fermée ;
- les expressions introduites par Octavia ;
- les faits personnels à retenir ;
- les métriques de la session.

- **État :** worker de fond, validation stricte du JSON, mémoire idempotente, métriques locales, commandes `/analyze`, `/memory`, `/forget` dans la CLI ; 120 tests. Essai réel : 7 erreurs, 4 expressions et 3 faits relevés sur une session de 4 messages, pour 0,017 €. Décisions : ADR-015 à ADR-017.
- **À faire de ton côté :** les tests manuels de [setup.md](setup.md) §8.
- **Plus tard (optionnel) :** une petite évaluation automatique de l'analyste (scénarios avec erreurs connues, rappel et précision), utile le jour où l'on retouchera son prompt.

## ✅ V1c : la boucle fermée (2026-12-08)
- Un résumé de ta mémoire (environ 200 tokens) est injecté dans le prompt d'Octavia, figé pour toute la session (ADR-018).
- Elle réutilise les expressions en cours d'acquisition et te demande des nouvelles de tes événements (« *due now* »).
- La commande `/stats` (Telegram et terminal) affiche tes indicateurs et le budget.
- Trois scénarios « mémoire » dans le bake-off (`evals/tutor_scenarios.toml`).

## ✅ V2 : la voix (2026-12-08)
- **Chaîne :** ta note vocale passe par `faster-whisper` small (en local), puis par Octavia, puis par Kokoro `af_heart` (en local). Tu reçois une note vocale, puis le texte (« 🎙️ You said: … » et la réponse avec le 💡).
- **Mesures :** environ 6 s de bout en bout pour une note de 7 s, et 0 € pour l'audio (ADR-019).
- **Prérequis :** aucun outil système (PyAV embarque ffmpeg). Il suffit de `uv run octavia-voice setup` une fois.

## ✅ V2b : la prononciation (2026-12-08)
- **`/pronounce` :** des exercices de lecture à voix haute, analysés son par son en local (wav2vec2 + espeak), à 0 € (ADR-020).
- **Les sons suivis :** les confusions typiques des francophones (*th*, *ship/sheep*, *full/fool*, *r*, *h*, *-ed*…). Le retour est fiable, sans LLM, et Octavia prononce lentement le mot à corriger.
- **Tes sons faibles** apparaissent dans `/stats` et orientent les phrases suivantes.
- **À faire :**
  - calibrer les seuils sur tes propres enregistrements (`/attempt` dans le terminal) ;
  - plus tard, l'accent tonique et l'intonation.

## ✅ V3 : la proactivité (2026-12-08)
- **Octavia t'écrit en premier** chaque soir (19 h par défaut, réglable avec `/nudge`), seulement les jours où vous n'avez pas encore parlé.
- **Le sujet est choisi** parmi :
  - une relance sur un événement de ta vie (« *how did it go?* ») ;
  - un mini-défi sur ton point faible ;
  - une invitation à `/pronounce` ;
  - une expression à réutiliser ;
  - une ouverture légère.
- **Le dimanche,** un bilan de ta semaine.
- **Garde-fous :** au plus un message par jour, réservé avant l'envoi (jamais de doublon), pas la nuit, espacement si tu ne réponds pas, et pause automatique si tu bloques le bot (ADR-021).

## V4 : le mode entretien et la production (pas commencé)
Pas urgent : le bot est utilisable tel quel sur le Mac, l'hébergement peut attendre (décidé le 2026-12-26).
- Le mode `/interview` (recruteuse américaine, puis débrief).
- Docker et déploiement sur le VPS.
- Des sauvegardes chiffrées de la base.
