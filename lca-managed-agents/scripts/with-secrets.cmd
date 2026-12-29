@echo off
rem Run a command with this project's secrets, e.g.  scripts\with-secrets.cmd docker compose -f selfhost/docker-compose.yml up -d
uv run --quiet "%~dp0keychain.py" run -- %*
