@echo off
rem Manage this project's secrets in Windows Credential Manager: status, migrate, set, rotate, rotate-due, rotate-langfuse
uv run --quiet "%~dp0keychain.py" %*
