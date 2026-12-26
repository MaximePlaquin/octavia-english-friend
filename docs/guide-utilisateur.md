# 📱 Guide d'utilisation d'Octavia

Ce guide s'adresse à quelqu'un qui découvre le bot. Pas besoin de savoir coder pour la partie « Utiliser Octavia ». La partie « Installer » demande juste de savoir ouvrir un terminal.

---

## 1. Octavia, c'est quoi ?

Octavia est **une amie new-yorkaise sur Telegram** qui t'aide à parler un anglais américain naturel.
- Tu lui écris (ou tu lui envoies des **notes vocales**) comme à une amie : ta journée, ton boulot, une série, la tech…
- Elle répond **court** (2 à 4 phrases) et pose **une** question pour relancer.
- Elle **se souvient** de toi d'une conversation à l'autre : tes erreurs fréquentes, les expressions qu'elle t'a apprises, ce que tu lui as raconté.
- Elle t'écrit **une fois par jour au maximum**, si tu ne lui as pas parlé, pour garder le rythme.
- Elle peut te faire **travailler ta prononciation** (`/pronounce`).

Ce n'est pas un cours : pas de grammaire, pas d'exercices scolaires. Le but, c'est la **fluidité**.

---

## 2. Installer (une seule fois, ~15 minutes)

> Prérequis : un Mac (ou Linux) avec [uv](https://docs.astral.sh/uv/) installé, et un compte Telegram.

1. **Créer ton bot Telegram**
   - Dans Telegram, ouvre **@BotFather** et envoie `/newbot`.
   - Choisis un nom (ex. « Octavia ») et un identifiant qui finit par `bot`.
   - BotFather te donne un **token** (une longue chaîne `123456:ABC…`). Garde-le secret.
2. **Trouver ton identifiant Telegram**
   - Envoie un message à ton bot, puis ouvre `https://api.telegram.org/bot<TON_TOKEN>/getUpdates` dans un navigateur.
   - Repère `"from":{"id": 123456789…}` : c'est ton **id**. Le bot ne répondra **qu'à ce compte**.
3. **Récupérer une clé API Anthropic**
   - Sur la console Anthropic, crée une clé et **mets une limite de dépense mensuelle** (ex. 15 €).
4. **Configurer**
   ```bash
   uv sync
   cp .env.example .env
   ```
   Ouvre `.env` et remplis au minimum `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_ID` et `ANTHROPIC_API_KEY`.
5. **Télécharger les modèles de voix** (≈ 1 Go, une seule fois, tout tourne en local et gratuitement) :
   ```bash
   uv run octavia-voice setup
   uv run octavia-voice check
   ```
6. **Lancer le bot**
   ```bash
   uv run octavia
   ```
   Laisse le terminal ouvert : tant qu'il tourne, Octavia répond. `Ctrl+C` pour l'arrêter.

Dans Telegram, ouvre ton bot et envoie `/start`. C'est parti 🎉

Plus de détails et le dépannage : [setup.md](setup.md).

---

## 3. Utiliser Octavia au quotidien

### Écrire
Écris simplement, en anglais, comme tu parlerais. Fais des fautes, c'est fait pour ça.

### Parler (notes vocales) 🎙️
Maintiens le micro dans Telegram et parle en anglais (2 minutes max).
Octavia te répond **par une note vocale**, suivie du texte :
```
🎙️ You said: <ce qu'elle a compris>

<sa réponse>
```
La ligne « You said » te permet de vérifier comment ta phrase a été comprise.

### Comment elle te corrige
- **En silence, la plupart du temps** : elle reprend ta phrase avec la bonne forme dans sa réponse, sans le signaler. Lis-la attentivement, c'est là que tu apprends.
  > Toi : *I work here since two years.*
  > Octavia : *Two years already, so you know all the office drama!…*
- **Rarement, une astuce 💡** quand l'erreur compte vraiment (calque du français, faux ami, temps de base…) :
  > 💡 A native would say: "I've been working here for two years." With a length of time, use "for."
- Elle ne corrige **jamais** les fautes de frappe, ni les petites erreurs de transcription des notes vocales.

### Si tu bloques
Écris en français, ou « je comprends pas », « hein ? ». Elle t'explique **brièvement en français**, puis repasse à l'anglais.

### Pratiquer un entretien tech
Demande-lui : *« Can we practice a job interview for a backend role? »*. Elle joue la recruteuse et te donne **un** conseil précis à chaque réponse. (Un mode dédié, avec un bilan à la fin, est prévu en V4.)

---

## 4. Les commandes

Tape `/` dans Telegram pour voir le menu.

| Commande | À quoi ça sert |
|---|---|
| `/start` | Message d'accueil |
| `/new` | Commencer une **nouvelle conversation** (l'ancienne est analysée pour nourrir sa mémoire) |
| `/stats` | Tes **progrès** : erreurs fréquentes, expressions apprises, sons de prononciation, budget |
| `/pronounce` | Lancer un **exercice de prononciation** (voir ci-dessous) |
| `/nudge` | Régler le **message quotidien** : `/nudge off`, `/nudge on`, `/nudge 18:30` |
| `/ping` | Vérifier que le bot tourne, et voir les dépenses du jour et du mois |

> Pas besoin de `/new` en temps normal : après **20 minutes sans message**, la conversation suivante démarre toute seule.

---

## 5. La prononciation (`/pronounce`) 🗣️

1. Envoie `/pronounce`. Octavia choisit un son sur lequel tu as du mal (ou un son au hasard au début).
2. Elle t'envoie une **phrase à lire** + une note vocale pour l'entendre.
3. Tu réponds avec **une note vocale** où tu lis la phrase.
4. Elle te dit ce qui était bien et **le son à corriger**, avec un exemple (`Like in "think" (not "sink")`).

Options :
- `/pronounce th` : choisir un son. Sons disponibles : `th`, `this`, `ship`, `sheep`, `full`, `r`, `cat`, `cup`, `h`, `ed`, `ng`, `final`.
- `/pronounce skip` : passer à une autre phrase.
- `/pronounce stop` : arrêter l'exercice.

Si tu envoies une note vocale qui n'a rien à voir avec la phrase, Octavia comprend que tu as changé de sujet et reprend la conversation normale. L'exercice s'arrête aussi tout seul après 15 minutes.

---

## 6. Les messages qu'Octavia t'envoie d'elle-même ⏰

- **Une fois par jour maximum**, vers **19h** (réglable avec `/nudge 18:30`), et **seulement si vous n'avez pas encore parlé ce jour-là**.
- C'est un petit message pour relancer : prendre des nouvelles d'un événement que tu lui avais raconté, un mini-défi, une expression à placer, une invitation à `/pronounce`…
- **Le dimanche**, c'est un petit **bilan de la semaine**. Il arrive même si vous avez déjà parlé ce jour-là.
- Si tu ne réponds pas plusieurs jours de suite, elle écrit moins souvent. `/nudge off` pour arrêter complètement.

---

## 7. Sa mémoire 🧠

À la fin de chaque conversation, un second modèle relit vos échanges et note :
- tes **erreurs récurrentes** (par catégorie),
- les **expressions** qu'elle t'a apprises (et si tu les réutilises),
- les **faits** importants de ta vie (« entretien chez X jeudi »).

Ensuite, elle s'en sert naturellement : elle te demandera comment s'est passé l'entretien, réutilisera une expression, ou t'amènera à pratiquer ton point faible. `/stats` te montre ce qu'elle a retenu.

---

## 8. Combien ça coûte ? 💶

- La voix et la prononciation tournent **sur ton ordinateur** : **0 €**.
- Chaque réponse d'Octavia coûte environ **0,0001 €**, l'analyse d'une conversation ≈ **0,02 €**.
- Des **plafonds** sont intégrés (par défaut 1 €/jour et 15 €/mois, jamais plus de 50 €). À 80 % du plafond, le bot met en pause l'analyse des conversations pour garder le reste du budget à la discussion ; au plafond, il s'arrête poliment jusqu'au lendemain.
- `/ping` ou `/stats` affichent les dépenses.

---

## 9. Mode terminal (sans Telegram)

Pratique pour tester :
```bash
uv run octavia-chat
```
Mêmes commandes (`/stats`, `/pronounce`, `/nudge`, `/new`…) plus quelques outils (`/debug`, `/cost`, `/memory`, `/attempt <fichier audio>` pour tester la prononciation avec un enregistrement). `/help` pour la liste, `/quit` pour sortir.

---

## 10. Problèmes fréquents

| Symptôme | Solution |
|---|---|
| Le bot ne répond pas | Le terminal avec `uv run octavia` est-il ouvert ? Ton `ALLOWED_USER_ID` est-il le bon ? Le bot ignore tout autre compte et les groupes. |
| « I can't listen right now » sur une note vocale | Les modèles de voix ne sont pas installés : `uv run octavia-voice setup`. |
| Première note vocale lente (~15 s) | Normal : les modèles se chargent au démarrage. Ensuite ≈ 6 s. |
| Message trop long refusé | Limite de 2 000 caractères par message (et 2 min par note vocale). |
| Octavia ne m'écrit jamais en premier | `/nudge` pour voir l'état. Elle n'écrit pas si vous avez déjà parlé aujourd'hui (sauf le bilan du dimanche), ni hors de 7h–23h. |
| « I'm all talked out for today 😅 » | Le plafond du jour est atteint : ça repart demain. Ajustable dans `.env` (`BUDGET_DAILY_EUR`). |

Pour aller plus loin côté technique : [architecture.md](architecture.md) et le schéma [architecture.excalidraw](architecture.excalidraw).
