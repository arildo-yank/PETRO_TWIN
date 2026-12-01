# Deploy PETRO_TWIN

For a local run, follow the project README. For a self-hosted deployment, set
your DNS name in a local copy of .env.example and point its DNS to your server.
Use the init-letsencrypt.sh helper with docker-compose.yml for a host that can
bind ports 80 and 443. The optional docker-compose.proxy.yml is for an existing
reverse proxy with TLS. Configure WebSocket forwarding and use HTTPS for Copilot.

Keep local .env files, certificates and saved sessions out of source control.
The GitHub repository stores the code. The app also needs a running FastAPI backend.
