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
| 3 | **Mode dégradé** : au-delà de 80 % du plafond, on bascule sur le modèle économique ; à 100 %, Octavia te dit « *talk tomorrow!* » | Une dégradation progressive au lieu d'une panne |
| 4 | **Modèles par rôle** : le meilleur modèle pour le tuteur (c'est la qualité perçue), un modèle économique ou un free tier pour l'analyste (traitement en lot, JSON validé) | On paie la qualité là où elle se voit |
| 5 | **Cache de prompt** : la partie fixe (persona + mémoire, mise à jour une fois par session) est placée **en tête** du prompt, la partie variable à la fin | Réduit fortement le prix des tokens d'entrée répétés chez les fournisseurs qui le proposent |
| 6 | **Historique tronqué et résumé** : seuls les N derniers tours sont envoyés, le reste est résumé | L'entrée reste à peu près constante au lieu de croître |
| 7 | **Réponses courtes** (`max_tokens` et une consigne dans le persona) | Moins cher, **et** meilleur pédagogiquement : c'est toi qui dois parler le plus |
| 8 | **Analyste une fois par session**, pas à chaque message | Environ 30 fois moins d'appels d'analyse |
| 9 | **Audio 100 % local** (faster-whisper, Kokoro) | La voix coûte 0 € |
| 10 | **Plafond de taille d'entrée** (déjà en place en V0) | Un long copier-coller ne fait pas exploser la facture |
| 11 | **Aucune boucle d'outils** et des retries bornés (3 au maximum) | Pas de dérive possible |
| 12 | **Fournisseur interchangeable** (API compatible OpenAI, modèle choisi en config) | On profite des free tiers et des baisses de prix sans changer le code |

## 3. Visibilité

- `/stats` (V1c) affichera le **coût du jour et du mois** à côté de tes progrès en anglais.
- Les logs de chaque appel LLM incluent les tokens, le coût et la latence.

## 4. À décider au début de la V1a
- **Choisir les modèles :** vérifier les prix, les quotas gratuits, la politique de données (pas d'entraînement sur tes données) et la qualité, en testant les dialogues de référence de [persona.md](persona.md).
- **Fixer les plafonds :** quotidien et mensuel.
