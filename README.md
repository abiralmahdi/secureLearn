# SiliconShare — Private Video & Document Sharing

A small Django platform for sharing training material with named users. An
administrator uploads topics, content items, videos and PDFs; users only see
items that have been explicitly shared with them. Video is delivered as
short-lived, token-authorized HLS with AES-128 segment encryption, and PDFs are
rendered through a restricted PDF.js canvas viewer.

This is intentionally **not** a full LMS. There are two roles, one content
library, explicit sharing, secure playback and a minimal audit trail.

---

## Contents

1. [What it does](#what-it-does)
2. [Honest security limits](#honest-security-limits)
3. [Tech stack](#tech-stack)
4. [Quick start (development)](#quick-start-development)
5. [FFmpeg and HLS packaging](#ffmpeg-and-hls-packaging)
6. [Everyday admin workflow](#everyday-admin-workflow)
7. [Tests](#tests)
8. [Configuration reference](#configuration-reference)
9. [Production deployment](#production-deployment)
10. [Deploying on Namecheap](#deploying-on-namecheap)
11. [Project layout](#project-layout)
12. [Troubleshooting](#troubleshooting)

---

## What it does

### Roles

| Role | How it is created | Can do |
|---|---|---|
| Administrator | `create_admin` management command, Django superuser, or Django admin | Manage topics, content, files, users, sharing, secure links, activity |
| User | Public registration form only | View only content explicitly shared with them |

Public registration always creates a **user**. There is no public path to an
administrator account.

### Content management

- Topics (subjects) with optional thumbnails and active/inactive state.
- Content items belong to a topic and have draft / published / archived states.
- Multiple videos and PDFs per content item.
- Upload several files at once, replace a file, remove a file, and reorder files.
- Opaque, non-guessable storage paths; original filenames are display-only.
- Upload validation: extension allow-list, magic-byte sniffing, per-type size
  caps, and bounded filenames.

### Sharing

- One explicit `ContentShare` row per content item and user.
- Share with one user or many at once; live type-ahead user search.
- Revoke individually or in bulk. Revocation is immediate: existing playback
  sessions are closed and every media request re-checks the active share.
- Reactivating a previously revoked share reuses the same row and keeps the
  unique `(content, student)` invariant.
- Users see the shared date and the administrator who shared the item.

### Secure playback

- FFmpeg packages each uploaded video into HLS with **AES-128 encrypted
  segments**. The key lives outside the static web root.
- Playlist, key and segment URLs are rewritten to carry a short-lived signed
  token bound to the user, file, content item and playback session.
- Every playlist/segment/key request re-checks the active share, the playback
  session and the token expiry.
- A concurrency limit (default 2 live streams per user) closes the oldest
  session when exceeded.
- Account deactivation and share revocation revoke live playback sessions.
- Account watermark and timestamp are overlaid on the player.
- The player uses Shaka Player for HLS plus local custom controls: visible
  play/pause, back/forward 10 seconds, a draggable seek bar, time display,
  mute/volume, playback speed and fullscreen.

### PDF viewing

- PDF.js renders pages to a `<canvas>`; the browser's native PDF viewer is not
  used, so there is no built-in download/print toolbar.
- Page navigation, zoom, fit-width and lazy page rendering are provided.
- A per-user watermark is overlaid on every page.
- Right-click, drag, and Ctrl/Cmd+S / Ctrl/Cmd+P are intercepted as a casual
  deterrent.
- The PDF bytes are delivered only through a permission-checked, signed,
  time-limited endpoint.

### Secure links to external destinations

- An administrator creates a **secure link** with any web destination URL, an
  expiry time and a list of recipients.
- Only `http://` and `https://` destinations are accepted. Hosts are not
  restricted, so any kind of link can be shared; blocking other schemes keeps
  `javascript:` or `data:` values out of the redirect.
- Recipients receive only the masked `/s/<token>/` URL. The real destination is
  stored server-side and is never rendered into a page, copied to the clipboard
  or sent to the browser before the redirect.
- Each recipient gets an independent grant (`MaskedLinkAccess`). A link can be
  **one-time** (each selected user opens it once) or **reusable** (opened
  repeatedly until it expires).
- Open counts and last-opened times are tracked per recipient.
- The resolve view checks the signed-in user, grant, active state and expiry
  before answering with a `302` to the recording. Ungranted users receive `404`;
  used, expired and revoked links render a `410` page.
- Administrators can revoke, reactivate or add recipients later from the link
  detail page.

### Hardening and operations

- Private media directory is outside `STATIC_ROOT`; `MEDIA_URL` is deliberately
  not routed.
- CSRF protection, secure/HttpOnly/SameSite session cookies, clickjacking
  protection, HSTS/SSL settings for production.
- Strict self-only Content-Security-Policy; Bootstrap, Bootstrap Icons, Shaka
  Player and PDF.js are vendored under `static/vendor/`.
- Cache-backed throttling for login, registration and password reset.
- Minimal activity log: login, failed login, logout, registration, content view,
  video play, PDF view, share grant/revoke, secure-link create/revoke/open,
  content/file/topic changes, user activation/deactivation.
- Deactivated users are signed out on their next request.

---

## Honest security limits

No browser-based system can make content impossible to copy. This project raises
the bar for casual sharing and enforces authorization on the server, but it does
**not** provide studio-grade DRM.

- **HLS AES-128 is not Widevine/PlayReady/FairPlay.** An authorized player must
  receive the decryption key, so a determined user can retrieve it and the
  segments from their own session. Real DRM needs a commercial key server and
  licence infrastructure.
- **Screen recording and screenshots are always possible.** Watermarks make
  leaked copies traceable to an account, but they do not prevent capture.
- **PDF.js canvas is a deterrent, not DRM.** An authorized browser session can
  still inspect network traffic or use developer tools. Hiding the native PDF
  toolbar prevents accidental downloads, not deliberate extraction.
- **Tokens in URLs** can appear in server/proxy logs. Responses are
  `private, no-store`, the referrer policy is `same-origin`, and tokens are
  short-lived and session-bound, but avoid logging full query strings.
- **Rate limiting uses Django's cache.** The default `LocMemCache` only throttles
  within one worker process. Use Redis/Memcached when running multiple workers.
- **Magic-byte validation is not antivirus scanning.** Add a malware scanner if
  uploads come from untrusted administrators or external sources.
- **Public registration is open by design.** If you need invitation-only
  onboarding, add an invite token or email-verification step.
- **Passwords are stored in readable form** in `User.plain_password` so
  administrators can view them. Anyone with database access can read every
  password; restrict database and backup access accordingly. Passwords set before
  this feature was enabled cannot be recovered.
- **TLS is mandatory in production.** Without HTTPS, tokens and credentials can
  be intercepted.

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the threat model and the
full request flow.

---

## Tech stack

- Python 3.12, Django 5.2
- SQLite for development, PostgreSQL for production
- Bootstrap 5 and Bootstrap Icons (vendored)
- Shaka Player (vendored) for HLS playback
- PDF.js (vendored) for canvas-based PDF rendering
- WhiteNoise for static files
- FFmpeg / FFprobe for HLS packaging
- Pillow for image fields
- Gunicorn + Nginx (recommended production setup)

---

## Quick start (development)

### 1. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Create your environment file

```bash
copy .env.example .env        # Windows
cp .env.example .env          # Linux/macOS
```

For local development the defaults work. Set a real `DJANGO_SECRET_KEY` before
sharing the machine or deploying.

### 4. Apply migrations

```bash
python manage.py migrate
```

### 5. Create an administrator

Administrators are never created through the public site:

```bash
python manage.py create_admin \
  --username admin \
  --email admin@example.com \
  --full-name "Site Administrator" \
  --django-admin
```

`--django-admin` also grants Django admin access. Omit `--password` to be
prompted securely, or set `DJANGO_ADMIN_PASSWORD` for automated setup.

### 6. Run the development server

```bash
python manage.py runserver 127.0.0.1:8000
```

Open <http://127.0.0.1:8000/>.

> **Local demo data.** This workspace's `db.sqlite3` contains sample data:
> `admin / AdminPass!2345`, `student1 / StudentPass!2345` and
> `student2 / StudentPass!2345`. These are development-only credentials. Change
> or delete them before any real deployment.

---

## FFmpeg and HLS packaging

FFmpeg and FFprobe must be installed and discoverable.

```bash
ffmpeg -version
ffprobe -version
```

If they are not on `PATH`, set explicit paths in `.env`:

```dotenv
FFMPEG_BINARY=C:\ffmpeg\bin\ffmpeg.exe
FFPROBE_BINARY=C:\ffmpeg\bin\ffprobe.exe
```

When `HLS_AUTO_BUILD=True`, uploading a video starts packaging in a daemon
thread. For reliable production packaging, set `HLS_AUTO_BUILD=False` and run
the command from cron/systemd/Celery:

```bash
python manage.py build_hls --pending
python manage.py build_hls --failed
python manage.py build_hls --file <content-file-uuid> --force
python manage.py build_hls --all
```

A build that dies mid-way can leave a video in `processing`. After
`HLS_STALE_MINUTES` (default 60) it can be retried with `--force`. A video is
playable only when its status is `ready`. If it fails and
`ALLOW_RAW_VIDEO_FALLBACK=True`, the original is streamed through a
permission-checked endpoint as a compatibility fallback. When the fallback is
disabled, no original bytes are ever served.

---

## Everyday admin workflow

1. Sign in as an administrator.
2. Create a **topic** (subject).
3. Create a **content item**, choose the topic, add a description/thumbnail, and
   leave it as **draft** while uploading files.
4. Upload one or more videos/PDFs, reorder them, replace or remove as needed.
5. Wait for each video's HLS status to become **ready** (or run `build_hls`).
6. Set the content item to **published**.
7. Open the item and use **Share** to search for users and grant access.
8. Use the shared-user list to revoke access; playback sessions close
   immediately.
9. To share an external link, open **Secure links**, paste the destination URL,
   choose recipients and an expiry, then share the masked `/s/<token>/` URL.
   Choose one-time or reusable access for the selected users.
10. Deactivate a user account from **Users** if they should lose access
    entirely.
11. Open a user's profile to view their stored password, or click **Edit user**
    to change their name, username, email, contact number or password.

Users only see published content in active topics that are explicitly shared
with their account.

---

## Tests

The project ships with 98 automated tests covering authentication, role access,
registration uniqueness, upload validation, content visibility, annotation
regressions, sharing, revocation, secure-link grants/expiry/single-use and
reusable access
redirects, token expiry/tampering, playback sessions, concurrency limits, HLS
playlist rewriting, PDF delivery and audit logging.

```bash
python manage.py test
```

Expected result:

```text
Ran 98 tests in ~1.2s

OK
```

The suite uses an in-memory SQLite database and a disposable media directory, so
it does not touch `db.sqlite3` or `private_media/`.

---

## Configuration reference

All settings are environment-driven; see `.env.example` for the complete list.

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_SECRET_KEY` | dev-only key | Required when `DEBUG=False` |
| `DJANGO_DEBUG` | `True` | Must be `False` in production |
| `DJANGO_ALLOWED_HOSTS` | localhost values | Comma-separated hostnames |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Comma-separated `https://` origins |
| `SITE_NAME` | `SiliconShare` | Shown in templates |
| `DB_ENGINE` | SQLite | Set `postgresql` for PostgreSQL |
| `PRIVATE_MEDIA_DIR` | `private_media` | Must stay outside the static root |
| `FFMPEG_BINARY` / `FFPROBE_BINARY` | `ffmpeg` / `ffprobe` | Full paths if not on `PATH` |
| `HLS_AUTO_BUILD` | `True` | Disable in production and use `build_hls` |
| `HLS_SEGMENT_SECONDS` | `6` | Segment length |
| `HLS_FFMPEG_TIMEOUT` | `7200` | Seconds |
| `HLS_STALE_MINUTES` | `60` | Retry window for stuck builds |
| `STREAM_TOKEN_TTL_SECONDS` | `7200` | Video token lifetime |
| `PDF_TOKEN_TTL_SECONDS` | `3600` | PDF token lifetime |
| `MAX_CONCURRENT_STREAMS` | `2` | Per-student live sessions |
| `PLAYBACK_SESSION_IDLE_SECONDS` | `900` | Idle session cutoff |
| `ALLOW_RAW_VIDEO_FALLBACK` | `True` | Serve original if HLS fails |
| `MAX_VIDEO_UPLOAD_MB` | `2048` | |
| `MAX_PDF_UPLOAD_MB` | `100` | |
| `MAX_IMAGE_UPLOAD_MB` | `5` | Thumbnails |
| `LOGIN_RATE_LIMIT_ATTEMPTS` | `5` | Per IP/identifier |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `300` | |
| `LOGIN_RATE_LIMIT_LOCKOUT_SECONDS` | `900` | |
| `REGISTER_RATE_LIMIT_ATTEMPTS` | `10` | Per IP |
| `REGISTER_RATE_LIMIT_WINDOW_SECONDS` | `3600` | |
| `EMAIL_BACKEND` | console | Configure SMTP for password reset |
| `DJANGO_SECURE_SSL_REDIRECT` | `True` when not debug | |
| `DJANGO_SECURE_HSTS_SECONDS` | `31536000` when not debug | |

---

## Production deployment

The recommended shape is Nginx → Gunicorn → Django, with PostgreSQL, FFmpeg and
a private media directory on persistent disk.

### 1. Server packages

On Ubuntu/Debian:

```bash
sudo apt update
sudo apt install python3-venv python3-pip postgresql nginx ffmpeg
```

### 2. Database

```sql
CREATE USER securelearn WITH PASSWORD 'change-me';
CREATE DATABASE securelearn OWNER securelearn;
```

### 3. Application

```bash
git clone <your-repo> /srv/securelearn
cd /srv/securelearn
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-prod.txt
cp .env.example .env
```

Production `.env` essentials:

```dotenv
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<long-random-value>
DJANGO_ALLOWED_HOSTS=training.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://training.example.com
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_TRUST_X_FORWARDED_PROTO=True

DB_ENGINE=postgresql
DB_NAME=securelearn
DB_USER=securelearn
DB_PASSWORD=change-me
DB_HOST=127.0.0.1
DB_PORT=5432

PRIVATE_MEDIA_DIR=/srv/securelearn/private_media
HLS_AUTO_BUILD=False

EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.example.com
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL=no-reply@example.com
```

Then:

```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py create_admin --username admin --email admin@example.com --full-name "Site Admin" --django-admin
```

Permissions: the service user must be able to write `private_media/` and read
the HLS key files. Do **not** expose `private_media/` through Nginx.

### 4. Gunicorn

`/etc/systemd/system/securelearn.service`:

```ini
[Unit]
Description=SiliconShare Django application
After=network.target postgresql.service

[Service]
User=www-data
Group=www-data
WorkingDirectory=/srv/securelearn
EnvironmentFile=/srv/securelearn/.env
ExecStart=/srv/securelearn/.venv/bin/gunicorn config.wsgi:application \
    --bind 127.0.0.1:8000 --workers 3 --timeout 120
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now securelearn
```

### 5. HLS worker

With `HLS_AUTO_BUILD=False`, run packaging on a timer:

`/etc/systemd/system/securelearn-hls.service`:

```ini
[Unit]
Description=Build pending SiliconShare HLS videos

[Service]
User=www-data
Group=www-data
WorkingDirectory=/srv/securelearn
EnvironmentFile=/srv/securelearn/.env
ExecStart=/srv/securelearn/.venv/bin/python manage.py build_hls --pending
```

`/etc/systemd/system/securelearn-hls.timer`:

```ini
[Unit]
Description=Run SiliconShare HLS builder every 2 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=2min

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl enable --now securelearn-hls.timer
```

For higher volume, replace the timer with Celery/RQ and a dedicated worker.

### 6. Nginx

```nginx
server {
    listen 80;
    server_name training.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name training.example.com;

    ssl_certificate     /etc/letsencrypt/live/training.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/training.example.com/privkey.pem;

    client_max_body_size 2200m;   # match MAX_VIDEO_UPLOAD_MB
    proxy_read_timeout 300s;
    proxy_send_timeout 300s;

    location /static/ {
        alias /srv/securelearn/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Never add a location for /private-media/ or the private media directory.
}
```

Media is streamed through Django so authorization is checked on every request.
If you later add `X-Accel-Redirect`, keep the permission check in Django and use
an `internal` Nginx location.

### 7. Backups

Back up both the database and `private_media/` (originals, HLS playlists,
segments and keys). A database-only backup cannot restore playable media.

---

## Deploying on Namecheap

Namecheap sells both shared/cPanel hosting and VPS products. Choose based on
what the app needs:

- **Namecheap VPS (recommended).** Full root access, so you can run PostgreSQL,
  Nginx, Gunicorn, systemd timers and FFmpeg exactly as described above.
- **Shared/cPanel hosting.** Usually the wrong fit: FFmpeg may be unavailable,
  long-running Gunicorn/background workers are restricted, and process/memory
  limits can kill video packaging. If you must use it, confirm with support that
  Python WSGI/Passenger and FFmpeg are available. Otherwise use a VPS.

### VPS outline (Ubuntu)

1. Create the VPS and point your domain's A record at it.
2. SSH in, install packages, create the database.
3. Clone the project to `/srv/securelearn`, create the venv, install
   `requirements-prod.txt`.
4. Configure `.env` with `DEBUG=False`, PostgreSQL, your domain, SMTP and
   `PRIVATE_MEDIA_DIR`.
5. `migrate`, `collectstatic`, `create_admin`.
6. Configure Gunicorn + the HLS timer with systemd.
7. Configure Nginx and obtain a certificate:

   ```bash
   sudo apt install certbot python3-certbot-nginx
   sudo certbot --nginx -d training.example.com
   ```

8. Verify `https://training.example.com/`, upload a short video, run
   `build_hls --pending`, and confirm playback and PDF viewing.

Do not place `private_media/` under `public_html` or any Nginx-served root, and
do not add a `static(settings.MEDIA_URL, ...)` route.

---

## Project layout

```text
.
├── apps/
│   ├── accounts/        # custom user, auth, roles, throttling, user admin
│   ├── activity_logs/   # audit trail model, writer and admin list
│   ├── common/          # shared utilities and test helpers
│   ├── contents/        # topics' content items, files, upload/replace/reorder
│   ├── sharing/         # ContentShare, grant/revoke services, user search
│   ├── secure_links/    # masked expiring links to external destinations
│   ├── streaming/       # tokens, playback sessions, HLS packaging, PDF/video
│   └── topics/          # subject/topic management and guarded thumbnails
├── config/              # settings, root URLs, WSGI/ASGI
├── docs/                # architecture notes
├── static/              # app CSS/JS, custom player and vendored libraries
├── templates/           # admin, user, auth and viewer templates
├── private_media/       # uploads + HLS output (never served directly)
├── manage.py
├── requirements.txt
├── requirements-prod.txt
└── .env.example
```

### Main URL groups

| Prefix | Purpose |
|---|---|
| `/login/`, `/register/`, `/password-reset/` | Authentication |
| `/dashboard/` | Administrator area |
| `/dashboard/topics/` | Topic management |
| `/dashboard/content/` | Content and file management |
| `/dashboard/sharing/` | User search and share/revoke endpoints |
| `/dashboard/users/` | User list, detail, activate/deactivate |
| `/dashboard/links/` | Secure-link management |
| `/dashboard/activity/` | Audit log |
| `/library/` | User dashboard and materials |
| `/library/links/` | User secure links |
| `/s/<token>/` | Single-use masked redirect |
| `/watch/video/<uuid>/`, `/watch/pdf/<uuid>/` | Protected viewers |
| `/stream/hls/...`, `/stream/pdf/...` | Token-checked media endpoints |
| `/django-admin/` | Break-glass Django admin |

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Video says “Preparing secure playback” forever | FFmpeg missing, build still running, or a dead worker. Check `hls_status`/`hls_error`, then run `python manage.py build_hls --file <uuid> --force`. |
| `FFmpeg binary not found` | Install FFmpeg or set `FFMPEG_BINARY` / `FFPROBE_BINARY` to full paths. |
| Playback 403 | Share revoked, token expired, session ended, or concurrency limit exceeded. Reload the watch page. |
| PDF viewer blank | Check the browser console and CSP; confirm PDF.js assets exist under `static/vendor/pdfjs/`, and reopen the page for a fresh 1-hour token. |
| Password reset email not received | Default backend prints to the console. Configure SMTP in `.env`. |
| `No directory at .../staticfiles/` | Run `python manage.py collectstatic` for production. It is harmless in development. |
| Upload rejected | Check extension, real file signature (magic bytes), and the configured size caps. |
| Deactivated user still has a tab open | The next request signs them out and all playback sessions are already revoked. |

---

## License / usage

This is a private training project. Review the security limitations above before
using it for sensitive or commercially valuable media.
#   s e c u r e L e a r n  
 