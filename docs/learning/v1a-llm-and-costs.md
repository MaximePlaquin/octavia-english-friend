# 🎓 V1a : Octavia parle, concepts clés

## 1. Ports et adaptateurs (architecture hexagonale)
Le cœur de l'application (`core/`) ne parle jamais directement à Anthropic ou OpenAI. Il parle à **notre** interface,
`LLMProvider` (le *port*). Chaque fournisseur est un *adaptateur* qui traduit nos types (`ChatRequest`, `ChatResponse`)
dans son format.
- **Ce que ça apporte :** on change de modèle en modifiant une ligne de config, on teste tout avec un `FakeProvider`, et le test à l'aveugle compare les modèles sur un pied d'égalité.
- **Dans le code :** `llm/providers/base.py`, `anthropic.py`, `openai_compat.py`, `fake.py`.

## 2. Le cache de prompt fonctionne par préfixe
Le fournisseur garde en mémoire, pendant environ 5 minutes, le **début exact** de ta requête. Si la requête suivante commence
par les mêmes octets, cette partie est facturée environ 20 fois moins cher (0,10 $ au lieu de 2 $ par million de tokens sur Sonnet 5.5).
- **Ce qui est stable va au début :** la persona, puis l'historique.
- **Ce qui change va à la fin :** ton nouveau message.
- **Le piège :** un seul caractère différent dans le préfixe (une date, un identifiant…) invalide tout ce qui suit. C'est pourquoi un test vérifie que le prompt système ne contient aucune date.
- **Pour vérifier :** `cache_read_tokens` dans `/debug` ou `llm_calls`.
- **Dans le code :** `build_params` (`cache_control`) dans `llm/providers/anthropic.py`.

## 3. Budget de tokens et troncature par paliers
On ne peut pas envoyer tout l'historique éternellement : ça coûterait de plus en plus cher. On estime les tokens
sans tokenizer (caractères ÷ 3, une estimation volontairement **pessimiste**), puis on garde la fin de la conversation.
**L'astuce :** on coupe par blocs de 6 messages, et non pas un message par tour. Si on retirait un message à chaque tour, le début
de l'historique changerait à chaque tour et le cache ne servirait jamais.
- **Dans le code :** `core/history.py`, et le test `test_trim_history_cuts_in_steps_so_the_prefix_is_stable`.

## 4. La comptabilité des coûts
- **La formule :** coût = Σ tokens × prix, avec un prix différent pour l'entrée hors cache, la lecture du cache, l'écriture du cache et la sortie.
- **L'astuce des micro-unités :** les prix étant exprimés par million de tokens, *tokens × prix* donne directement des **micro-dollars**. On stocke donc des entiers, sans `float` ni erreurs d'arrondi qui s'accumulent.
- **La règle des plafonds :** un appel n'est autorisé que si *déjà dépensé + pire cas de cet appel* (toute l'entrée hors cache + `max_tokens` en sortie) reste sous le plafond. Le plafond ne peut donc **jamais** être dépassé.
- **Dans le code :** `llm/pricing.py`, `core/budget.py`, `core/llm_gateway.py`.

## 5. L'évaluation à l'aveugle
Les benchmarks publics ne disent pas quel modèle fait la meilleure Octavia **pour toi**. On compare donc sur nos propres scénarios,
avec le même prompt et le même contexte pour tous :
- **Ce qui rend le test équitable :** les modèles sont anonymisés et les lettres mélangées différemment à chaque scénario, ce qui supprime le biais de marque, y compris celui de l'assistant qui code ce projet.
- **Ce qui structure la décision :** la notation porte sur plusieurs critères, et le coût et la latence ne sont révélés **qu'après**. On sépare ainsi « lequel est meilleur » de « lequel vaut son prix ».
- **La limite :** 6 scénarios, c'est peu. Le résultat est un bon guide, pas une preuve statistique.
- **Dans le code :** `evals/bakeoff.py` et `evals/tutor_scenarios.toml`.

## 6. Retries, délai d'attente et facturation
- **Ce qu'on relance :** seulement les erreurs **passagères** (timeout, 429 « trop de requêtes », 5xx). Une erreur 400 échouera de la même façon à chaque fois.
- **Le délai entre deux tentatives :** il double à chaque fois, avec une part d'aléatoire pour que plusieurs clients ne relancent pas tous en même temps. Si le serveur envoie un en-tête `Retry-After`, c'est lui qui décide.
- **Le piège :** un appel LLM qui échoue sur un timeout **peut quand même être facturé**. On borne donc les tentatives (une seule couche de retries, 3 tentatives au maximum) et on enregistre un coût **estimé de façon pessimiste** pour les échecs.
- **Dans le code :** `llm/retry.py`, `core/llm_gateway.py`.

## 7. Les raisons d'arrêt (stop reasons)
Une réponse n'est vraiment valable que si le modèle a **terminé** (`end_turn` chez Anthropic, `stop` chez OpenAI).

| Raison d'arrêt | Signification | Ce qu'on fait |
|---|---|---|
| `end_turn` / `stop` | Le modèle a terminé | On envoie la réponse |
| `max_tokens` / `length` | La réponse a été coupée | On la tronque à la dernière phrase complète |
| `refusal` / `content_filter` | Le modèle a refusé de répondre | Phrase prévue à l'avance, dans le ton d'Octavia |

Chaque fournisseur a son vocabulaire, que l'adaptateur **normalise**.

## 8. Écrire un prompt pour un petit modèle
Un petit modèle comme Haiku suit bien les règles **nettes et peu nombreuses**, et moins bien les nuances (« *sometimes*, *not every message* »).
- **Les règles importantes au début, une checklist à la fin :** les modèles prêtent plus d'attention au début et à la fin d'un long prompt.
- **Des exemples, bons et mauvais :** un « mauvais exemple » avec l'explication de ce qui cloche (« *it points out the mistake, asks two questions* ») est souvent plus parlant qu'une règle abstraite.
- **Des limites chiffrées :** « moins de 60 mots », « 10 mots maximum » marchent mieux que « court ».
- **Ne jamais copier les scénarios de test dans le prompt :** sinon on mesure la mémoire du modèle, pas sa compétence. C'était le cas de la v1.
- **Savoir s'arrêter :** de v2 à v3, le gain était faible. Au-delà, c'est la limite du modèle, pas du prompt.

## 9. L'A/B de prompt : ne changer qu'une seule variable
- **Même modèle, mêmes scénarios, un seul changement :** le prompt. Sinon on ne sait pas ce qui explique la différence.
- **Une version de référence figée :** `tutor_system_v1.md` est une copie exacte, vérifiée par un test sur son empreinte (`b4a4fec02ed3`).
- **Des mesures objectives en plus des notes :** taux de 💡, questions multiples… Elles se calculent sans humain et révèlent les régressions.
- **Plusieurs tirages :** un modèle ne répond pas deux fois pareil. Deux tirages ont montré que v3 posait parfois deux questions, ce qu'un seul n'aurait pas révélé.
- **Dans le code :** `reply_checks` et `parse_prompt_variants` dans `evals/bakeoff.py`.

## Pour aller plus loin
- **Lire dans cet ordre :** `llm/types.py`, `core/llm_gateway.py`, `llm/providers/anthropic.py`, `core/orchestrator.py`.
- **Exercice :** ajoute une commande `/model` à la CLI de dev, qui affiche le modèle et le rôle du dernier appel.
