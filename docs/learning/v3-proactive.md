# 🎓 V3 : Octavia écrit en premier, concepts clés

## 1. Un planificateur, c'est juste « est-ce dû, et pas encore fait ? »
Pas besoin de cron ni d'APScheduler. Chaque minute, le worker pose la question à une fonction **pure** :
```python
due_job(now, last_practice_at, recent_sends, config) -> Decision(job | None, reason)
```
- **Tout l'état est en base** (`proactive_sends`), donc un redémarrage ne perd rien et ne double rien.
- **Une fonction pure se teste sans attendre :** on lui donne « 18 h 59 », « 19 h 00 », « 22 h 00 », un jour de changement d'heure, et on vérifie sa réponse.
- **La raison** (`"practiced today"`, `"backing off"`…) est affichée par `/nudge due` : on comprend toujours pourquoi rien n'est parti.

## 2. Les fuseaux horaires et le changement d'heure
- **On stocke en UTC** et on raisonne en heure locale : `datetime.combine(jour, 19:00, tzinfo=ZoneInfo("Europe/Paris"))`.
- **zoneinfo applique le bon décalage** pour chaque date : 19 h à Paris correspond à 18 h UTC en hiver et à 17 h UTC en été.
- **Les heures piégées :** le changement d'heure a lieu entre 2 h et 3 h du matin, où certaines heures n'existent pas ou existent deux fois. En limitant les messages à 07 h–23 h, on évite le problème au lieu de le gérer.

## 3. « Au plus une fois » ou « au moins une fois » ?
Un message peut partir puis le programme planter avant de noter qu'il est parti. Il faut choisir :
- **au moins une fois :** on renvoie dans le doute, au risque d'un doublon ;
- **au plus une fois :** on note d'abord, puis on envoie, au risque d'en perdre un.

Pour un message d'ami, un doublon fait robot, alors qu'un message perdu passe inaperçu. On **réserve donc la journée avant d'envoyer** (`INSERT … ON CONFLICT DO NOTHING RETURNING id`). La clé unique `daily:2026-12-09` est une **clé d'idempotence** : rejouer l'opération ne fait rien de plus.

## 4. Python choisit le sujet, le LLM l'écrit
- **Le « quoi »** (relance due ? point faible ? son à travailler ?) est une décision métier : elle est codée en Python, déterministe et testée.
- **Le « comment »** (une phrase naturelle, dans la voix d'Octavia) est confié au LLM, là où il est bon.
- **La validation** vérifie la sortie (longueur, une seule question, pas de « *my notes* »). En cas d'échec, on utilise un **modèle de texte de secours**. Un système robuste ne dépend jamais d'une sortie de LLM parfaite.
- **Ce qu'on a appris en vrai :** Haiku posait presque toujours deux questions. Plutôt que de tout jeter, on coupe après la première : la réparation est déterministe et le texte reste naturel.

## 5. Les ports, une troisième fois
`core/` ne connaît que le protocole `Sender`, avec `send_text(text) -> id`. `TelegramSender` (dans `bot/`) l'implémente et traduit les erreurs Telegram en erreurs du cœur (`SendBlocked`, `SendFailed`). Dans les tests, un `FakeSender` enregistre les textes ou simule un blocage.

## 6. Une connexion SQLite par tâche de fond
Une connexion SQLite porte **une seule** transaction. Si l'analyste et le worker proactif partageaient la même, le `commit` de l'un pourrait valider la moitié du travail de l'autre. Chaque tâche de fond a donc sa propre connexion (le mode WAL permet de lire pendant qu'une autre écrit).

## 7. Ne pas devenir un spam
Plusieurs règles se cumulent :
- rien si tu as déjà pratiqué aujourd'hui ;
- au plus un message par jour ;
- jamais le même type deux jours de suite ;
- espacement après 3 messages sans réponse ;
- `/nudge off` en un mot ;
- pause automatique si tu bloques le bot.

Un bot proactif qui sait se taire reste agréable.

## Pour aller plus loin
- **Lire dans cet ordre :** `core/proactive.py` (`due_job`, `select_brief`), puis `core/proactive_worker.py` (`run_proactive_once`).
- **Exercice :** ajoute un type `idiom_of_the_day` dans `select_brief` et dans les modèles de texte, avec un test.
