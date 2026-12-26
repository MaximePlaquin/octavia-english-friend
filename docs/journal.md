# 📓 Journal de bord

Ce qui a été fait, dans l'ordre, avec le **pourquoi** en une ligne et où trouver le détail.
**Règle :** chaque étape notable (jalon, décision, correctif important) ajoute une entrée en haut de ce fichier, dans le même commit que le code.

Format : `date · jalon · ce qui a changé · décisions (ADR) · ce qui reste`.

---

## 2026-12-26 · Contradictions entre la doc et le code corrigées
- **Bug :** les défis quotidiens n'avaient pas de consigne pour 4 catégories d'erreurs sur 9 (`calque`, `basic_vocabulary`, `phrasal_idiom`, `naturalness`), à cause de noms de catégories périmés. Un test vérifie maintenant que chaque catégorie a la sienne (194 tests).
- **Doc :** exception du dimanche, installation (`setup.md`), mode dégradé, coûts mesurés, licence (ADR-020), connexions SQLite.

## 2026-12-26 · Contexte complété
- [maintenance.md](maintenance.md) §8 et §9 : règles du dépôt public, et ce qui n'est pas sur GitHub (dont la base, à sauvegarder à la main).
- L'hébergement (V4) est reporté : pas nécessaire pour l'instant.

## 2026-12-26 · Le projet devient open source (licence MIT)
- Dépôt passé en **public**. Ajout de `LICENSE` (MIT), et des sections *Contributing* et *License* dans le README.
- **Décisions :** ADR-022 (MIT pour notre code ; `phonemizer` et eSpeak NG restent sous GPL-3.0).
- **Attention :** tout push est désormais visible par tout le monde.
- **Correctif :** `.gitignore` excluait `src/octavia/pronunciation/data/` (règle `data/` trop large), donc `/pronounce` ne marchait pas sur un clone neuf. Règles ancrées à la racine (`/data/`, `/models/`). Trouvé en testant un vrai clone.

## 2026-12-26 · Projet sur GitHub et README de présentation
- Dépôt privé `MaximePlaquin/octavia-english-friend`. Le `README.md` devient la **présentation du projet** (en anglais, pour un recruteur ou un développeur) : fonctionnalités, architecture, choix techniques, résultats mesurés, limites.
- Secrets vérifiés sur tout l'historique poussé : aucun.
- **À tenir à jour :** le nombre de tests, les chiffres de la section *Results* et la section *Limits*.

## 2026-12-08 · Documentation pour reprendre le projet
- Ajout du [guide d'utilisation](guide-utilisateur.md) (non technique), du [guide de maintenance](maintenance.md), de ce journal et du schéma [architecture.excalidraw](architecture.excalidraw).
- **Pourquoi :** pouvoir utiliser le bot sans le connaître, et reprendre le code sans le contexte de la conversation qui l'a créé.

## 2026-12-08 · V3 : Octavia écrit en premier ✅
- Un worker de fond vérifie chaque minute s'il est l'heure (19h par défaut) d'envoyer **un** message par jour, seulement si on n'a pas parlé ce jour-là. Bilan le dimanche. Commande `/nudge`.
- Le sujet est choisi par du code (suivi d'un événement, défi, `/pronounce`, expression), Haiku rédige, modèle de secours sans LLM.
- **Décisions :** ADR-021 (réservation avant envoi = jamais de doublon, backoff si pas de réponse, connexion SQLite dédiée).
- Migration `0006_proactive.sql`. 193 tests.
- **Reste :** test réel côté utilisateur ([setup.md](setup.md) §12).

## 2026-12-08 · V2b : prononciation (`/pronounce`) ✅
- Lecture à voix haute de phrases ciblées ; reconnaissance des **sons** (phonèmes) en local avec wav2vec2, sons attendus via espeak, alignement, liste des confusions typiques des francophones (th, ship/sheep, r…). Retour déterministe, sans LLM, 0 €.
- **Décisions :** ADR-020. Dépendances ajoutées avec accord : kokoro-onnx, onnxruntime, phonemizer, espeakng-loader, numpy.
- Migration `0005_pronunciation.sql`.
- **Reste :** calibrer sur de vrais enregistrements ([setup.md](setup.md) §11, `/attempt` dans `octavia-chat`).

## 2026-12-08 · V2 : la voix ✅
- Notes vocales : Whisper small (texte) → Octavia → Kokoro `af_heart` (voix), tout en local, PyAV pour l'OGG/Opus. ≈ 6 s par tour.
- **Décisions :** ADR-019. Validé sur Telegram par l'utilisateur.

## 2026-12-08 · V1c : la boucle fermée ✅
- La mémoire (erreurs, expressions, faits) est injectée dans le prompt d'Octavia, **figée par session** pour garder le cache de prompt. Commande `/stats`.
- **Décisions :** ADR-018.

## 2026-12-08 · V1b : l'analyste et la mémoire ✅
- En fin de session, Sonnet relit la conversation et en extrait erreurs, expressions et faits. Les citations des erreurs et des expressions sont vérifiées contre le transcript (anti-hallucination) ; les faits ne le sont pas. Tâche de fond toutes les 60 s, ≈ 0,017 €/session.
- **Décisions :** ADR-015 (worker asyncio + état dans SQLite), ADR-016 (JSON validé, une seule réparation), ADR-017 (scores de faiblesse avec demi-vie de 14 jours).
- **Reste :** tests manuels utilisateur ([setup.md](setup.md) §7–8).

## 2026-12-08 · V1a : Octavia parle ✅
- Couche LLM multi-fournisseurs maison (ADR-009 à 012 : retries, `models.toml`, argent en micro-unités), budget en € avec plafonds et mode dégradé, sessions (20 min d'inactivité), chat terminal.
- Comparaison à l'aveugle des modèles → **Haiku 5.5 tutrice, Sonnet 5.5 analyste** (ADR-013). Prompt v3 choisi par A/B à l'aveugle (ADR-014).

## 2026-12-08 · V0 : fondations ✅
- Bot Telegram en écho, garde-fous (toi seul, chat privé, taille max, idempotence `update_id`), SQLite + migrations, config, logs.
- **Décisions :** ADR-001 à ADR-008 (Python 3.12, SQLite brut + migrations maison, Telegram = simple adaptateur, structlog, budget en €…).

---

## Prochaine étape : V4
`/interview` (mode entretien), Docker, VPS, sauvegardes chiffrées. Voir [roadmap.md](roadmap.md).
