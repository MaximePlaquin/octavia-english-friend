# Installation et test

## 1. Créer le bot sur Telegram
1. Dans Telegram, ouvre **@BotFather** et envoie `/newbot`.
2. Nom affiché : `Octavia`. Identifiant : par exemple `octavia_dev_xxx_bot` (il doit finir par `bot`).
3. Copie le **token** et ne le partage jamais : c'est la clé de ton bot.
4. Envoie `/setjoingroups`, choisis ton bot, puis **Disable** : il ne pourra pas être ajouté à des groupes.
5. *(Optionnel)* `/setuserpic` pour une photo, `/setdescription` pour une description.

> 💡 **Crée deux bots :** `…_dev_bot` pour ton Mac et le « vrai » pour le VPS (V4). Deux process qui interrogent Telegram avec le même token se marchent dessus (erreur `409 Conflict`).

## 2. Trouver ton identifiant Telegram
1. Envoie n'importe quel message à ton nouveau bot.
2. Ouvre dans ton navigateur `https://api.telegram.org/bot<TON_TOKEN>/getUpdates`.
3. Repère `"from":{"id": 123456789, …}`. Ce nombre est ton `ALLOWED_USER_ID`.

## 3. Configurer et lancer
```bash
uv sync
cp .env.example .env
```
Remplis `TELEGRAM_BOT_TOKEN`, `ALLOWED_USER_ID` et `ANTHROPIC_API_KEY` dans `.env` (pour créer la clé : voir le §5), puis lance le bot :
```bash
uv run octavia
```
Tu dois voir dans les logs `context.ready` (avec `schema_version=6`), puis `octavia.ready` avec le nom de ton bot. Sans clé Anthropic, le bot démarre mais Octavia ne peut pas répondre (log `llm.role_without_key`).

## 4. Tests manuels de base
1. `/start` : Octavia te salue.
2. `/ping` : tu obtiens « pong » avec la version, le schéma, le nombre de messages et l'uptime.
3. Un texte quelconque en anglais : Octavia te répond.
4. **Autorisation :** mets un `ALLOWED_USER_ID` faux, relance, écris au bot. Il ne doit **rien** répondre et un log `guard.unauthorized` doit apparaître. Remets ensuite la bonne valeur.
5. **Hors ligne :** coupe le bot (Ctrl+C), envoie 2 messages, relance. Les 2 sont traités **une seule fois**. Relance encore : aucun doublon.
6. **Taille :** colle un texte de plus de 2000 caractères. Octavia te demande de le découper.
7. **Base de données :** `sqlite3 data/octavia.db "select role, content from messages;"`

## 5. Clés API des LLM (V1a)

Pour chaque fournisseur que tu veux utiliser (2 ou 3 suffisent pour le test à l'aveugle) :

| Fournisseur | Console | Variable dans `.env` |
|---|---|---|
| Anthropic (Claude) | console.anthropic.com | `ANTHROPIC_API_KEY` |
| OpenAI | platform.openai.com | `OPENAI_API_KEY` |
| Mistral | console.mistral.ai | `MISTRAL_API_KEY` (désactive l'option « anonymous improvement data ») |
| Google Gemini | aistudio.google.com | `GEMINI_API_KEY` (**offre payante uniquement**) |

Pour chacun :
1. Crée un compte et charge **quelques euros** de crédit prépayé.
2. ⚠️ Règle une **limite de dépense mensuelle** dans la console. C'est la ceinture de sécurité qui reste valable même si notre code a un bug.
3. Crée une clé API et colle-la dans `.env`. Ne la colle jamais dans le code ni dans une conversation.
4. Vérifie l'identifiant du modèle et son prix dans `config/models.toml` (les lignes marquées `TO VERIFY`).

## 6. Le test à l'aveugle (choix du modèle d'Octavia)

1. Vérifie que chaque clé fonctionne et que le cache est actif :
```bash
uv run octavia-bakeoff ping
```
2. Génère les réponses. Le coût estimé s'affiche et une confirmation t'est demandée (moins de 0,10 €) :
```bash
uv run octavia-bakeoff run
```
3. Note les réponses à l'aveugle (le nom du dossier est affiché à l'étape 2) :
```bash
uv run octavia-bakeoff score <dossier>
```
4. Révèle les résultats, ce qui génère un rapport dans `docs/evals/` :
```bash
uv run octavia-bakeoff reveal <dossier>
```
5. Mets le modèle gagnant dans `[roles] tutor = "…"` du fichier `config/models.toml`.

**Comparer deux versions du prompt** (même modèle, à l'aveugle) : fige l'ancienne version dans `src/octavia/prompts/tutor_system_vN.md`, modifie `tutor_system.md`, puis :
```bash
uv run octavia-bakeoff run --prompts vN,current
```
Le rapport ajoute des mesures automatiques (phrases, taux de 💡, 💡 sans faute, questions multiples). `--model` choisit le modèle (par défaut : celui du rôle `tutor`).

## 7. Tests manuels de la V1a

1. **Discuter dans le terminal :**
```bash
uv run octavia-chat
```
   - Les réponses font 2 à 4 phrases, en anglais américain, avec des corrections discrètes.
   - « *Yesterday I have go to a meetup* » → la bonne forme est reprise dans sa réponse, avec au plus un encart 💡.
   - « je comprends pas » → courte explication en français, puis retour à l'anglais.
   - « *i is good* » → la bonne forme est reprise sans être signalée ; un message sans faute ne reçoit aucun 💡 ; une seule question par réponse.
2. **Commandes de la CLI :**
   - `/debug` : tokens, cache et coût du dernier appel. À partir du 2e message, `cache_read` doit être supérieur à 0.
   - `/cost` : dépense du jour et du mois.
   - `/new` : démarre une nouvelle session.
3. **Mode dégradé :** relance avec `BUDGET_DAILY_EUR=0.01`. Après quelques messages, le log `budget.degraded` apparaît (le modèle reste Haiku, déjà le moins cher), puis Octavia répond « *I'm all talked out for today* » sans faire de nouvel appel.
4. **Telegram :**
   - `uv run octavia`, puis écris au bot : l'indicateur « en train d'écrire… » s'affiche, puis la réponse arrive.
   - `/ping` affiche la dépense du jour et du mois.
   - `/new` démarre une nouvelle session.
5. **Sessions :** relance avec `SESSION_IDLE_MINUTES=1`, attends plus d'une minute et réécris. Vérifie avec :
```bash
sqlite3 data/octavia.db "select * from sessions"
```
6. **Erreur :** mets une clé API invalide. Octavia doit répondre par un message d'excuse, une ligne `status='error'` doit apparaître dans `llm_calls`, et le bot doit continuer de tourner.

## 8. Tests manuels de la V1b (l'analyste et la mémoire)

1. **Dans le terminal :** `uv run octavia-chat`, écris 4 ou 5 messages avec quelques fautes typiques (*I am agree*, *since 3 years*, *actually* au sens de « actuellement »…), puis :
   - `/new` : la session est analysée tout de suite, une ligne résume le nombre d'erreurs, d'expressions et de faits, et le coût (environ 0,02 €) ;
   - `/memory` : tes points faibles avec un exemple, les expressions d'Octavia, les faits retenus, les métriques, et le résumé que la V1c mettra dans le prompt.
2. **Ré-analyse :** `/analyze <id>` donne le même résultat, sans doublon dans `/memory`.
3. **Session trop courte :** un seul message puis `/new` → `skipped (too_short)`, 0 €.
4. **Oublier :** `/forget <id>` efface ce que la session a appris (utile pour les sessions de test).
5. **Telegram :** relance avec `SESSION_IDLE_MINUTES=1`, écris 3 messages, attends environ 2 minutes : le log `analyst.done` apparaît.
6. **Budget :** avec `BUDGET_DAILY_EUR=0.01`, le log `budget.deferred` apparaît et la session reste `closed` ; elle sera analysée plus tard, quand le budget le permettra.
7. **Base :** `sqlite3 data/octavia.db "select session_id, status, reason, call_count, cost_eur_micros from analyst_runs"`.

## 9. Tests manuels de la V1c (la mémoire dans la conversation)

1. Fais une session avec un fait daté (« *I have a job interview on Friday* »), puis `/new` pour l'analyser.
2. Ouvre une nouvelle session : Octavia doit s'en souvenir naturellement, sans réciter de liste, et réutiliser une expression qu'elle t'a apprise.
3. `/stats` (Telegram ou terminal) : points faibles, expressions, tendance des erreurs, part de français, budget.
4. Comparer sans mémoire : `MEMORY_ENABLED=false uv run octavia-chat`.
5. Voir le bloc envoyé : `sqlite3 data/octavia.db "select id, memory_block from sessions order by id desc limit 1"`.

## 10. La voix (V2)

1. **Les modèles** (une seule fois, environ 800 Mo dans `models/`) :
```bash
uv run octavia-voice setup
```
2. **Vérifier**, sans Telegram et sans LLM : Kokoro dit une phrase, Whisper la retranscrit.
```bash
uv run octavia-voice check
```
3. **Lancer le bot** (`uv run octavia`) : le log `voice.ready` apparaît environ 1 s après `octavia.ready`.
4. **Dans Telegram,** maintiens le micro et parle en anglais. Tu reçois :
   - la note vocale d'Octavia ;
   - puis un texte « 🎙️ You said: … » (ce que Whisper a compris), suivi de sa réponse et d'un 💡 éventuel.
5. **Les cas limites :**
   - une note silencieuse → « *I couldn't catch anything* » (aucun appel LLM) ;
   - une note de plus de 2 minutes → refusée poliment ;
   - avec `VOICE_ENABLED=false` → « *text me instead* ».
6. **Les logs utiles :**
   - `stt.done` : durée, langue choisie, `p_en`/`p_fr`, temps de calcul ;
   - `tts.done` ;
   - `voice.replied`.
7. **Plus de précision :** si Whisper comprend mal ton accent, essaie `STT_MODEL=medium` (environ 1,5 Go, plus lent). Il faut relancer `octavia-voice setup`.

## 11. La prononciation (`/pronounce`)

1. **Le modèle de phonèmes** (318 Mo) s'installe avec `uv run octavia-voice setup`.
2. **L'auto-test :** `uv run octavia-voice check` doit finir par `✅ Pronunciation self-test OK`. Kokoro y lit des phrases propres, puis avec un faux accent français.
3. **Dans Telegram,** tape `/pronounce`. Tu reçois une phrase et la voix d'Octavia, puis tu réponds par une note vocale en lisant la phrase. Variantes :
   - `/pronounce th` (ou `ship`, `full`, `r`, `h`, `ed`, `cat`, `cup`, `ng`, `final`, `this`, `sheep`) : cible un son ;
   - `/pronounce` pendant un exercice : renvoie la phrase ;
   - `/pronounce skip` : phrase suivante ;
   - `/pronounce stop`, ou `/new` : arrête l'exercice.
4. **Les cas à vérifier :**
   - **lecture propre** → « *Nailed it* » et la phrase suivante ;
   - **un *th* prononcé *s*** → le retour 🎯, puis une note vocale lente ; au deuxième essai raté, on passe à la suite ;
   - **tu lis autre chose** → « *I think you read something else* » ;
   - **un vrai message vocal** (« *Hey, guess what happened today…* ») → Octavia répond normalement, avec « *Drill paused* » ;
   - **plus de 15 minutes sans rien** → l'exercice expire, et la note suivante va dans la conversation ;
   - `/stats` → les lignes « 🗣️ *Pronunciation* » et « *Sounds to work on* ».
5. **Calibrer avec de vrais enregistrements :** enregistre des phrases avec Dictaphone (fichier m4a), puis dans `uv run octavia-chat` :
   - `/pronounce` ;
   - `/attempt ~/Desktop/essai.m4a` : affiche le retour, et les phonèmes attendus et entendus.

## 12. Octavia écrit en premier (V3)

1. **L'aperçu dans le terminal** (`uv run octavia-chat`) :
   - `/nudge due` : dit si un message serait envoyé maintenant, et pourquoi ;
   - `/nudge preview` : rédige un message du jour sans l'envoyer (environ 0,0001 €) ;
   - `/nudge weekly` : montre le bilan de la semaine.
2. **Un vrai envoi :** mets `NUDGE_TIME` 2 minutes plus tard dans `.env` (par exemple `NUDGE_TIME=16:42`), relance `uv run octavia` et n'écris rien. Le message arrive dans la minute qui suit l'heure, et le log `proactive.sent` apparaît.
3. **Pas de doublon :** relance le bot, aucun second message n'arrive. Vérifie avec `sqlite3 data/octavia.db "select local_date, status, content_kind, text_source from proactive_sends"`.
4. **La continuité :** réponds au message, même une heure plus tard. Octavia enchaîne sur ce qu'elle t'a écrit, sans te re-saluer.
5. **Le silence :** si tu as déjà parlé à Octavia dans la journée, elle ne t'écrit pas. Exception : le bilan du dimanche.
6. **Dans Telegram :** `/nudge` (l'état), `/nudge 18:30`, `/nudge off`, `/nudge on`.
7. **Remets ensuite ton heure** dans `.env` (19:00 par défaut, ou supprime la ligne).

## Tests automatiques
```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

## Dépannage

| Symptôme | Cause et solution |
|---|---|
| `❌ Invalid configuration` | Une variable manque ou est invalide dans `.env` : le message dit laquelle |
| `409 Conflict` | Un autre process tourne avec le même token : arrête-le |
| Le bot ne répond pas | Vérifie `ALLOWED_USER_ID` et cherche `guard.unauthorized` dans les logs |
| Token compromis | Dans @BotFather, `/revoke`, puis mets le nouveau token dans `.env` |
| Octavia répond « *my phone is acting up* » | Erreur LLM : regarde le log `llm.call_failed` ou `orchestrator.llm_error` (clé manquante, mauvais identifiant de modèle, quota épuisé) |
| `skipping …: no API key` | Normal : ce candidat n'a pas de clé dans `.env` |
| `cache_read` toujours à 0 | Le préfixe est trop court pour ce modèle, ou quelque chose change dans le prompt système |
