# 🎓 V1c : la boucle fermée, concepts clés

## 1. Fermer la boucle
- **V1b :** l'analyste *écrit* dans la mémoire.
- **V1c :** Octavia la *lit*.

La boucle complète :
1. tu parles ;
2. l'analyste note tes erreurs ;
3. Octavia oriente la conversation vers tes points faibles ;
4. tu progresses ;
5. les scores décroissent.

C'est ça, un système qui apprend de son usage, sans entraîner aucun modèle.

## 2. Stable d'abord, volatile ensuite (le cache)
Le prompt est découpé en trois parties :
```
[persona ~2000 tokens]  ← cache_control (servi depuis le cache, ~10 % du prix)
[mémoire ~200 tokens]   ← system_volatile
[historique…]
```
- **Pourquoi cet ordre :** le cache d'Anthropic fonctionne par **préfixe**. Tout ce qui précède le point de cache doit être identique au caractère près d'un appel à l'autre.
- **Où va la mémoire :** elle change d'une session à l'autre, donc elle va **après** le persona.
- **Pourquoi la figer pour la session :** elle reste constante d'un message à l'autre, donc l'historique qui la suit reste lui aussi réutilisable.
- **Dans le code :** `session_memory()` dans `core/orchestrator.py`.

## 3. Faire le calcul en Python, pas dans le LLM
Pour « *est-ce que la relance est due ?* », on ne demande pas au modèle de comparer des dates : il se tromperait parfois. Python calcule `(due now: ask how it went)` et le modèle n'a plus qu'à suivre l'étiquette.
- **Règle générale :** ce qui est déterministe se calcule dans le code, et le LLM ne fait que ce qui demande du langage.

## 4. Mémoire « d'ami », pas « de fichier »
Une mémoire mal utilisée est pire que pas de mémoire (« *As I noted, you have 3 tense errors…* »). Le prompt impose donc :
- au plus une référence par réponse ;
- ne jamais réciter ;
- croire ce que tu dis maintenant plutôt que les notes.

Les trois scénarios `memory_*` du bake-off vérifient ce comportement.

## 5. Un interrupteur pour mesurer
`MEMORY_ENABLED=false` permet de comparer avec et sans mémoire. Garder un moyen de désactiver une fonctionnalité, c'est ce qui permet de mesurer ce qu'elle apporte.

## Pour aller plus loin
- **Lire :** `render_session_memory()` et `render_stats()` dans `core/memory_view.py`.
- **Exercice :** lance `uv run octavia-bakeoff run --prompts v3,current` sur les scénarios `memory_*` et compare.
