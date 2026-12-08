# UMS BPO Employee Chat

A self-hosted employee chat starter for approximately 200 staff members. It uses FastAPI, PostgreSQL, Docker Compose, and a browser-based chat UI.

## Included
- Employee registration with company email domain restriction and pending admin approval
- Admin bootstrap account from environment variables
- JWT login and password hashing
- Private direct conversations and group conversations
- Live message updates over WebSockets (single application process)
- Edit messages; delete for yourself or for everyone
- Read receipts, online presence, typing indicator
- File/image upload and download behind authentication
- Employee directory and admin user approval
- Search messages
- Docker Compose deployment with PostgreSQL and persistent upload volume

## Important deployment note
Run **one Uvicorn worker** for this initial release because live presence and WebSocket fan-out are held in process memory. This is suitable as a first deployment for a team of around 200, subject to server capacity and load testing. For multi-worker/high-availability deployment, add Redis Pub/Sub and shared presence before increasing worker count.

## 1. Server requirements
- Ubuntu 22.04/24.04 VPS or equivalent Linux server
- Docker Engine and Docker Compose plugin
- A domain/subdomain, for example `chat.company.com`
- Reverse proxy with HTTPS (Nginx/Caddy/Traefik)

## 2. Configure
```bash
cp .env.example .env
nano .env
```
Set at minimum:
- `SECRET_KEY`: generate with `openssl rand -hex 32`
- `POSTGRES_PASSWORD`: strong unique password
- `ADMIN_EMAIL`: your administrator email
- `ADMIN_PASSWORD`: strong initial password
- `ALLOWED_EMAIL_DOMAINS`: company domain(s), comma-separated, e.g. `company.com,umsbpo.com`
- `PUBLIC_BASE_URL`: `https://chat.company.com`

Do not commit `.env` to GitHub.

### Prepared production template
For the planned hostname `chat.umsbpo.com`, copy `.env.production.example` to `.env` on the Ubuntu server and replace every password/secret placeholder with a newly generated production value. The checked-in template intentionally contains no usable credentials.

The matching Nginx virtual host is at `deploy/nginx/chat.umsbpo.com.conf`. It proxies both normal HTTP traffic and WebSocket upgrades to the loopback-only FastAPI port. Install it under `/etc/nginx/sites-available/`, enable it, validate with `nginx -t`, then obtain a TLS certificate after DNS points `chat.umsbpo.com` at the server.

## 3. Start
```bash
docker compose up -d --build
docker compose logs -f app
```
Open `https://chat.company.com` after configuring your reverse proxy.

## 4. Nginx reverse proxy example
Replace `chat.company.com` with your real hostname. The app listens on port 8000 on the server.
```nginx
server {
    listen 80;
    server_name chat.company.com;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 3600;
    }
}
```
Then enable HTTPS using Certbot or your existing proxy/certificate manager.

## 5. First login
The administrator is created automatically on first startup from `ADMIN_EMAIL` and `ADMIN_PASSWORD`. Sign in and approve employee registrations from **Admin**.

## 6. Backups
Back up PostgreSQL and the `chat_uploads` Docker volume. Example database backup:
```bash
docker compose exec -T db pg_dump -U chat chatdb > chatdb-backup.sql
```
Restore only after taking a fresh backup and testing the restore process.

## 7. Useful commands
```bash
docker compose ps
docker compose logs -f app
docker compose restart app
docker compose down                 # keeps named volumes
docker compose down -v              # DELETES database and uploads; avoid unless intentional
```

## Security / production checklist
- Use HTTPS only; do not expose PostgreSQL publicly.
- Use a long random `SECRET_KEY` and strong admin/database passwords.
- Restrict allowed email domains.
- Set firewall rules to allow only SSH, HTTP, and HTTPS.
- Keep Docker images and dependencies updated.
- Configure server-side backups and test restores.
- Set `MAX_UPLOAD_MB` according to company policy.
- Do not place sensitive employee data in public object storage.
- Perform a security review and load test before company-wide production use.

## Current limitations
This is a deployable first release, not a fully audited enterprise messaging platform. Email verification/OTP, SSO/LDAP, antivirus scanning, external object storage, message retention policies, multi-device push notifications, and Redis-backed multi-worker WebSocket scaling are not included. Registration is domain-restricted and admin-approved, but email ownership is not independently verified in this release.
