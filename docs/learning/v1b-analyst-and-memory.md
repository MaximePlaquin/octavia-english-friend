# 🎓 V1b : l'analyste et la mémoire, concepts clés

## 1. Une tâche de fond avec asyncio (sans dépendance)
Le bot tourne dans **une seule boucle d'événements**. Pour faire un travail périodique, il suffit d'y lancer une tâche qui boucle :
```python
self._task = asyncio.create_task(self._run())   # garder la référence !
await asyncio.wait_for(self._wake.wait(), 60)   # dort 60 s… ou moins si on la réveille
```
- **Garder une référence à la tâche :** asyncio ne garde qu'une référence faible. Sans `self._task`, une tâche peut disparaître en plein travail.
- **Un `Event` pour réveiller la tâche :** `kick()` appelle `self._wake.set()`, et la tâche se réveille sans attendre la fin des 60 s. C'est ce qui permet d'analyser tout de suite après `/new`.
- **Une boucle qui ne meurt jamais :** chaque tour est protégé par `try/except Exception`. Une erreur est loggée, et le tour suivant repart.
- **Un arrêt propre :** `stop()` demande l'arrêt, attend 5 s, puis annule la tâche. Si une analyse est coupée, sa ligne `running` sera marquée `abandoned` au prochain démarrage.
- **Pourquoi pas la JobQueue :** elle ajoutait une dépendance (APScheduler) et ne marchait pas hors de Telegram. Notre état vit dans SQLite, donc il survit aux redémarrages (ADR-015).
- **Dans le code :** `core/analysis_worker.py`.

## 2. Une connexion SQLite = une transaction
Sur **une** connexion, il n'y a qu'**une** transaction à la fois. Si l'analyste et un handler partagent la même connexion :
- le `commit()` du handler peut valider la moitié des écritures de l'analyste ;
- le `rollback()` de l'analyste peut annuler le message que tu viens d'envoyer.

**La solution :** une seconde connexion (`ctx.bg_db`) réservée au travail de fond. Avec le mode WAL, les lectures ne bloquent pas l'écriture, et `busy_timeout` fait patienter au lieu d'échouer.

**La règle d'or :** une transaction doit être courte. On ne la garde **jamais** ouverte pendant un appel LLM de plusieurs secondes, sinon le bot serait bloqué.
- **Dans le code :** `memory/db.py` (`transaction()`, avec `BEGIN IMMEDIATE`).

## 3. Obtenir du JSON fiable d'un LLM
Un LLM ne garantit rien. On empile donc trois protections :
1. **Le prompt** décrit la forme exacte du JSON et se termine par une checklist.
2. **Le parsing tolérant :** on enlève les balises ```` ``` ````, puis on prend le texte entre le premier `{` et le dernier `}`.
3. **La validation élément par élément** (pydantic) : une erreur classée dans une catégorie inconnue est **écartée et comptée**, mais elle ne fait pas échouer toute l'analyse.

Si la sortie entière est inutilisable, on fait **un seul** appel de réparation : on montre au modèle sa réponse et ce qui cloche. Jamais plus d'un, car un échec qui se répète à l'identique ne doit pas coûter en boucle.
- **Les structured outputs :** certains fournisseurs peuvent garantir la forme du JSON. On ne s'en sert pas encore, car nos vérifications métier restent de toute façon nécessaires (ADR-016).

## 4. L'anti-hallucination par citation
On demande au modèle de **citer mot pour mot** la phrase fautive, avec l'identifiant du message (`L3`). On vérifie ensuite que cette citation existe vraiment dans **un message de toi** (et pas d'Octavia).
- **La normalisation :** majuscules, apostrophes courbes et espaces sont uniformisés avant la comparaison.
- **Ce que ça empêche :** des erreurs inventées, ou des « erreurs » tirées des phrases d'Octavia.
- **Dans le code :** `TranscriptIndex.find()` dans `agents/analyst.py`.

## 5. L'idempotence
Une opération est **idempotente** si la relancer donne le même résultat. Ré-analyser une session ne doit pas doubler tes erreurs.
- **Supprimer puis réinsérer**, dans une seule transaction : tout ou rien.
- **Des clés uniques :** `expressions.norm` et `UNIQUE (expression_id, session_id, kind)`.
- **Un index unique partiel comme verrou :** `UNIQUE (session_id) WHERE status = 'running'`. Deux process (le bot et la CLI) ne peuvent pas analyser la même session en même temps.

## 6. Le « message empoisonné »
Une session qui fait planter l'analyste à chaque fois ne doit pas être retentée à l'infini.
- **L'astuce :** la tentative est enregistrée **avant** l'appel. Même un plantage en plein milieu compte.
- **Les bornes :** au bout de 3 tentatives, `analysis_failed`. Un refus du budget, lui, ne compte pas : ce n'est pas la faute de la session.

## 7. La décroissance exponentielle et la demi-vie
Une erreur d'aujourd'hui pèse 1, la même il y a 14 jours pèse 0,5, il y a 28 jours 0,25…
```
score(catégorie) = Σ 0,5 ^ (âge en jours / 14)
```
- **Pourquoi :** tes points faibles **actuels** remontent, et ceux que tu as corrigés s'effacent tout seuls.
- **Calculé à la lecture :** rien n'est stocké, donc on peut changer la demi-vie sans migration (ADR-017).

## 8. MATTR plutôt que le simple ratio de mots différents
Le *type-token ratio* (mots différents ÷ mots total) baisse mécaniquement quand le texte s'allonge, car on répète « the », « I »… Le **MATTR** fait la moyenne de ce ratio sur des fenêtres glissantes de 50 mots, ce qui permet de comparer une session courte et une longue.

## 9. Une heuristique simple pour la langue
Pour savoir si tu as écrit en français, pas besoin de bibliothèque : on compte les **mots-outils** français (*je, pas, ça, c'est*…) et anglais (*the, is, you*…), plus les accents. Les mots ambigus (*a, on, me, car*) sont ignorés. Ce n'est pas parfait, mais c'est suffisant pour suivre une tendance.

## Pour aller plus loin
- **Lire dans cet ordre :** `core/analysis_worker.py`, `core/analysis.py`, `agents/analyst.py`, `memory/repo_memory.py`.
- **Exercice :** ajoute à `/memory` le nombre de sessions analysées et le coût total de l'analyste (indice : `analyst_runs`).
