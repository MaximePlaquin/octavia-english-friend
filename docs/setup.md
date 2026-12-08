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
Remplis `TELEGRAM_BOT_TOKEN` et `ALLOWED_USER_ID` dans `.env`, puis lance le bot :
```bash
uv run octavia
```
Tu dois voir dans les logs `octavia.ready bot=<ton_bot> schema_version=1`.

## 4. Tests manuels de la V0
1. `/start` : Octavia te salue.
2. `/ping` : tu obtiens « pong » avec la version, le schéma, le nombre de messages et l'uptime.
3. Un texte quelconque : il te revient précédé de `(echo)`.
4. **Autorisation :** mets un `ALLOWED_USER_ID` faux, relance, écris au bot. Il ne doit **rien** répondre et un log `guard.unauthorized` doit apparaître. Remets ensuite la bonne valeur.
5. **Hors ligne :** coupe le bot (Ctrl+C), envoie 2 messages, relance. Les 2 sont traités **une seule fois**. Relance encore : aucun doublon.
6. **Taille :** colle un texte de plus de 2000 caractères. Octavia te demande de le découper.
7. **Base de données :** `sqlite3 data/octavia.db "select role, content from messages;"`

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
