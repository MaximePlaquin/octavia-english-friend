# Octavia 🗽🇫🇷

Ta prof d'anglais personnelle sur Telegram : une amie new-yorkaise bilingue qui se souvient de tes erreurs,
te fait progresser vers un anglais américain fluide, et te prépare aux entretiens tech.

## Démarrage rapide

Il faut que [uv](https://docs.astral.sh/uv/) soit installé. Ensuite :

```bash
uv sync
cp .env.example .env      # puis remplis TELEGRAM_BOT_TOKEN et ALLOWED_USER_ID
uv run octavia
```

Le guide complet est dans [docs/setup.md](docs/setup.md), et toute la documentation part de [docs/README.md](docs/README.md).
