# Copilot instructions

- The React, TypeScript, and Vite application is in `frontend/`; FastAPI services and the MQTT simulator are in `backend/`.
- The AWS `test` stack is defined in `docker-compose.test.yml`. Compose reads interpolation values from root `.env`, while the backend and simulator load `.env.test`; keep MQTT and PostgreSQL credentials aligned in both files.
- Create `.env` and `.env.test` from `.env.example` as needed, and never commit environment files or real credentials.
- Backend configuration is environment-driven through `backend/app/core/config.py`. Keep local, test, and production values out of source code.
- Mosquitto requires `MQTT_USERNAME` and `MQTT_PASSWORD`; keep anonymous access disabled in deployment environments.
- Valid MQTT telemetry is cached, persisted to TimescaleDB, and broadcast to matching WebSocket clients.
- Critical overcurrent notifications are sent asynchronously to the configured `N8N_WEBHOOK_URL`, with a per-asset cooldown.
- Run frontend package scripts from `frontend/` (`npm run dev`, `npm run build`, and `npm run lint`).
- Preserve `import type` for TypeScript type-only imports because `verbatimModuleSyntax` is enabled.
