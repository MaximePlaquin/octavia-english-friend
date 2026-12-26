# 💰 Stratégie de coûts

> **Contrainte :** **50 €/mois, c'est le plafond absolu.** L'objectif d'ingénierie est d'avoir une Octavia excellente
> pour **quelques euros par mois** et d'utiliser la marge restante pour la **qualité** plutôt que de la gaspiller.

## 1. Ordre de grandeur (estimation à revérifier en V1a avec les prix réels)

Une séquence de 20 minutes par jour représente environ **30 échanges**. Pour chaque appel :

| Élément | Tokens d'entrée |
|---|---|
| Persona et règles (fixe) | ~1 500 |
| Résumé de la mémoire | ~300 |
| Historique récent (tronqué) | ~1 500 |
| **Total entrée** | **~3 300** |
| Réponse d'Octavia (volontairement courte) | **~200 en sortie** |

Sur un mois, ça fait **~3 M tokens d'entrée et ~0,2 M de sortie**, plus l'analyste (une fois par session, ~0,3 M).

| Gamme de modèle (prix indicatifs) | Coût mensuel estimé |
|---|---|
| Free tier (Groq…) | **0 €**, dans la limite des quotas |
| Modèle « économique » (~0,1–0,5 $ par M en entrée) | **~0,5–2 €** |
| Modèle « premium » (~3 $ par M en entrée, ~15 $ par M en sortie) | **~10–15 €**, et bien moins avec le cache de prompt |

👉 **Conclusion :** ton budget n'est pas un frein. Il permet même un modèle haut de gamme pour Octavia.
Le vrai risque, c'est un **bug** (une boucle, un retry infini, un prompt qui gonfle), d'où des garde-fous **en euros** et pas seulement en tokens.

## 2. Les leviers d'ingénierie

| # | Levier | Effet |
|---|---|---|
| 1 | **Coût calculé et enregistré à chaque appel**, dans la table `llm_calls` (tokens × prix du modèle, prix en config) | On sait exactement ce que coûte chaque jour et chaque fonctionnalité |
| 2 | **Plafonds durs** : quotidien (par ex. 1 €) et mensuel (par ex. 15 €, jamais plus de 50 €), configurables | Un bug ne peut pas vider le budget |
| 3 | **Mode dégradé** : au-delà de 80 % du plafond, l'analyste et la rédaction des messages proactifs s'arrêtent, et la conversation passe au rôle `degraded` (aujourd'hui le même modèle, Haiku, déjà le moins cher : ADR-013) ; à 100 %, Octavia te dit « *I'm all talked out for today* » | Une dégradation progressive au lieu d'une panne |
| 4 | **Modèles par rôle** : le modèle préféré à l'aveugle pour le tuteur (Haiku 5.5), un modèle plus rigoureux pour l'analyste (Sonnet 5.5, une fois par session) | On paie la qualité là où elle compte |
| 5 | **Cache de prompt** : la partie fixe (persona + mémoire, mise à jour une fois par session) est placée **en tête** du prompt, la partie variable à la fin | Réduit fortement le prix des tokens d'entrée répétés chez les fournisseurs qui le proposent |
| 6 | **Historique tronqué** : seuls les derniers messages sont envoyés (environ 1 500 tokens), les plus anciens sont coupés par blocs, sans résumé | L'entrée reste à peu près constante au lieu de croître |
| 7 | **Réponses courtes** (`max_tokens` et une consigne dans le persona) | Moins cher, **et** meilleur pédagogiquement : c'est toi qui dois parler le plus |
| 8 | **Analyste une fois par session**, pas à chaque message | Environ 30 fois moins d'appels d'analyse |
| 9 | **Audio 100 % local** (faster-whisper, Kokoro) | La voix coûte 0 € |
| 10 | **Plafond de taille d'entrée** (déjà en place en V0) | Un long copier-coller ne fait pas exploser la facture |
| 11 | **Aucune boucle d'outils** et des retries bornés (3 au maximum) | Pas de dérive possible |
| 12 | **Fournisseur interchangeable** (API compatible OpenAI, modèle choisi en config) | On profite des free tiers et des baisses de prix sans changer le code |

## 3. Visibilité

- `/stats` affiche le **coût du jour et du mois** à côté de tes progrès en anglais.
- Les logs de chaque appel LLM incluent les tokens, le coût et la latence.

## 4. Comparatif des fournisseurs (relevé du 2026-12-08)

Les prix des fournisseurs autres que Claude viennent de sites tiers : ils sont à revérifier sur les pages officielles.

| Fournisseur | Modèle « qualité » (prix entrée / sortie par M) | Coût mensuel estimé | Modèle économique | Confidentialité (API payante) |
|---|---|---|---|---|
| Anthropic | Claude Sonnet 5.5 (2 $ / 10 $, lecture du cache 0,10 $) | ~5 € | Claude Haiku 5.5 (0,10 $ / 0,50 $) | Pas d'entraînement : inscrit dans les conditions commerciales |
| OpenAI | GPT-6.2 Sol (2 $ / 10 $) | ~5 € | GPT-6 Luna (0,10 $ / 0,50 $) | Pas d'entraînement par défaut sur l'API (à revérifier) |
| Google | Gemini 3.8 Flash (0,75 $ / 3,75 $, puis le double à partir de janvier 2027) | ~2 €, puis ~4 € | — | Free tier exclu (les données servent à améliorer leurs produits) |
| Mistral | Medium 3.5 (1,50 $ / 7,50 $) ou Large 4 (0,70 $ / 2,10 $) | ~2,5 à 6 € | Small 4 (0,15 $ / 0,60 $) | Hébergé dans l'UE ; désactiver l'option d'entraînement sur l'offre de base |
| Groq (gratuit) | Modèles open source | 0 € | — | Quotas gratuits instables, pas d'engagement écrit sur l'entraînement |

**Conclusion :** le coût ne départage pas les fournisseurs, c'est la qualité qui tranche → **test à l'aveugle** (ADR-009).

## 5. Le choix final (ADR-013)
Le test à l'aveugle a désigné **Haiku 5.5** pour Octavia : il est le mieux noté **et** le moins cher (environ **0,11 €/mois** pour 30 réponses par jour, cache non compté). **Sonnet 5.5** sera l'analyste de fin de session (V1b), là où la précision compte, pour quelques centimes par mois de plus. **Mesure réelle de l'analyste (V1b) :** environ **0,017 € par session** (≈ 2 400 tokens d'entrée, ≈ 1 000 de sortie) au premier essai, et **0,024 € en moyenne** sur 4 analyses (relevé du 2026-12-26). À 1 ou 2 sessions par jour, ça fait **0,7 à 1,5 €/mois**. Total prévu : **environ 1 à 2 €/mois**, très loin du plafond de 50 €.
- **Garde-fous de l'analyste :** au plus 2 appels par tentative et 3 tentatives par session ; il ne tourne pas sur les sessions trop courtes ; il attend dès que le budget entre dans la zone dégradée (80 %).

## 6. Les plafonds retenus
- **Plafonds dans le code :** **1 € par jour** et **15 € par mois** (configurables, jamais plus de 50 €). Mode dégradé à 80 %, refus poli à 100 %.
- **Ceinture de sécurité supplémentaire :** une **limite de dépense configurée dans la console de chaque fournisseur**. Même si notre code a un bug, l'API refuse de dépasser ce montant.
