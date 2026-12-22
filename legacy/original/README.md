# discord_bot

## Credential setup

Copy `.env.example` to `.env` on your local machine, or set the same variables in your hosting platform's secret manager.

- `TOKEN`: Discord bot token (required).
- `LAVALINK_PASSWORD`: password for the configured Lavalink node (required for music features). If omitted, the bot skips connecting to the music node.

Do not commit a populated `.env` or disclose credentials in logs, screenshots, or issue reports. The repository's `.gitignore` excludes local environment files and birthday data.

If a credential has been exposed, revoke or rotate it in the corresponding service before using a replacement. Keep the bot's environment variables up to date without editing the source code.
