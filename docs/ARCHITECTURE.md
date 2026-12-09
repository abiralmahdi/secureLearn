# Architecture and Security Notes

This document explains how SiliconShare is put together phase by phase, how a
request is authorized, and where the security boundaries really are.

---

## 1. Design goals

1. Users see **only** material explicitly shared with their account.
2. Authorization is enforced on the server for every page and every media byte,
   not just in templates.
3. Uploaded originals and HLS artifacts never receive a public URL.
4. Playback links are short-lived, user-bound and revocable immediately.
5. The UI stays small: topics, content, files, shares, viewers, audit log.
6. The honest limitations are documented rather than hidden behind claims of
   “download-proof” DRM.

Non-goals: quizzes, grading, SCORM, course catalogues, live classes, social
features, multi-tenant organisations.

---

## 2. Phase-by-phase architecture

### Phase 0 — Project foundation

- Django 5.2 project split into focused apps:
  `accounts`, `topics`, `contents`, `sharing`, `secure_links`, `streaming`,
  `activity_logs`, plus `common` for shared helpers.
- `config/settings.py` is environment-driven (`python-dotenv`) and supports
  SQLite in development and PostgreSQL in production.
- Uploads live under `PRIVATE_MEDIA_ROOT` (`private_media/` by default), outside
  `STATIC_ROOT`. `MEDIA_URL` exists but **no URL pattern serves it**.
- Static assets are collected by WhiteNoise in production.
- A strict CSP is emitted by middleware; all player/UI libraries are vendored
  under `static/vendor/`, so no CDN is needed.

Why: keeping private bytes out of the static web root removes the most common
accidental-leak path (`/media/...` served directly by Nginx/Django).

### Phase 1 — Accounts and roles

- Custom `accounts.User` extends `AbstractUser` with `role`, unique email,
  full name and contact number.
- Roles: `admin` and `student`. The `student` value is an internal identifier;
  the interface labels it **User**. Superusers are automatically promoted to
  admin on save. Public registration always produces a user.
- Authentication accepts either username or email through
  `EmailOrUsernameBackend`.
- Administrators are created only by `create_admin`, `createsuperuser`, or the
  Django admin site.
- Login, registration and password-reset endpoints are throttled with a
  cache-backed counter keyed by client IP and submitted identifier.
- `admin_required` / `student_required` decorators centralise role checks.
- `DeactivatedUserMiddleware` logs out an account whose `is_active` flag was
  cleared while a session was still open.
- Password reset uses Django's token flow; the default email backend prints to
  the console until SMTP is configured.
- Passwords are also stored as raw text in `User.plain_password` (at the product
  owner's request) so administrators can view them. Django's hashed `password`
  field remains the authentication source. Passwords set before this feature was
  enabled have no readable copy.

Why: a single custom user model avoids a later migration from the built-in
user, and server-side decorators make role checks consistent across views.

### Phase 2 — Topics, content and files

Models:

- `Topic`: name, description, optional thumbnail, `active` / `inactive`.
- `Content`: topic, title, description, optional thumbnail,
  `draft` / `published` / `archived`, creator, timestamps.
- `ContentFile`: UUID, content, private file, `video` / `pdf`, original filename,
  size, MIME type, duration, display order, HLS status/error/start time.

Lifecycle rules:

- Draft and archived content is never visible to users.
- Content in an inactive topic is never visible to users.
- Files are stored under opaque paths (`content_files/<content-id>/<uuid>.ext`);
  the original filename is display metadata only.
- Upload validation runs in the form and again in the service:
  - extension allow-list (`mp4`, `m4v`, `mov`, `webm`, `mkv`, `pdf`),
  - size caps by type,
  - magic-byte sniffing (`%PDF-`, ISO `ftyp`, EBML) so a renamed archive fails,
  - bounded, printable display filenames.
- Replace keeps the file-type invariant, deletes the old object, resets HLS
  state and rebuilds video artifacts.
- Reorder swaps `display_order` values and normalises the sequence.
- Deleting a file or content removes the physical file and HLS directory through
  `post_delete` signals.

Why: content-level authorization is simpler to reason about than per-file ACLs,
while individual files still receive opaque identifiers.

### Phase 3 — Sharing and authorization

`ContentShare` is one row per `(content, student)` with a database unique
constraint. Fields: `shared_by`, `shared_at`, `is_active`, `revoked_at`,
`revoked_by`.

Services (`apps/sharing/services.py`):

- `share_content(content, students, actor)` creates a row or reactivates a
  revoked one in place. It returns `(newly_granted, already_shared)`.
- `revoke_share(share, actor)` marks the row inactive, timestamps the revocation,
  and revokes every live playback session for that user and content.
- `revoke_shares(content, student_ids, actor)` handles bulk revocation.

Authorization helpers (`apps/contents/permissions.py`) are the single source of
truth:

```python
can_access_content(user, content):
    admin        -> True
    student      -> content published
                    and topic active
                    and an active ContentShare exists
    anyone else  -> False
```

Templates may hide links, but every view and media endpoint calls these helpers.
Unshared content returns **404**, not 403, so identifiers are not confirmed.

Why: reactivating in place keeps the unique constraint simple and preserves the
original row identity for audit purposes. Immediate session revocation makes
“revoke” mean revoke now, not “after the token expires”.

### Phase 4 — Secure streaming

Components:

- `apps/streaming/tokens.py` — signed, purpose-bound tokens.
- `apps/streaming/services.py` — playback-session lifecycle and validation.
- `apps/streaming/hls.py` — FFmpeg packaging and AES-128 encryption.
- `apps/streaming/http.py` — private file responses with single-range support.
- `apps/streaming/views.py` — watch pages and media endpoints.
- `static/js/video_player.js` — Shaka core plus custom HTML/CSS player controls.

The player deliberately does not use Shaka UI: the vendored UI layer depends on
remote fonts blocked by the self-only CSP and its CastProxy initialisation is
fragile. The custom control bar provides visible play/pause, 10-second skip
buttons, a draggable seek bar, current/duration time, mute/volume, playback
speed and fullscreen, while Shaka handles HLS parsing and decryption.

#### HLS packaging

For each uploaded video:

1. `hls_status` becomes `processing`.
2. A random 16-byte AES key and IV are generated.
3. A temporary `key_info.txt` points FFmpeg at the key file and IV.
4. FFmpeg first tries stream-copy (`-c:v copy`) into HLS; if that fails, it
   transcodes to H.264/AAC.
5. Output: `index.m3u8`, `seg_00000.ts`, … and `key.bin`.
6. The key-info file is deleted; status becomes `ready`.
7. `key.bin` remains outside the static root.

The HLS directory lives at `PRIVATE_MEDIA_ROOT/hls/<file-uuid>/`.

Every request that accepts a token re-checks all of the following:

- signature and token age,
- token purpose (`stream` vs `pdf`),
- token user == request user,
- token file == requested file,
- token content == file content,
- active share and visible content (`can_access_file`),
- live, non-revoked playback session,
- for users, the session's share row is still the active share.

Only then does the playlist get rewritten: the `#EXT-X-KEY` URI and every
segment URL are replaced with absolute app URLs carrying the same token. No
static HLS path is exposed.

#### Playback sessions and concurrency

- Opening a watch page creates a `PlaybackSession` and a token with a session id.
- Reloading the same file replaces the user's previous session for that file,
  so reloads do not trip the concurrency limit.
- For users, if live sessions exceed `MAX_CONCURRENT_STREAMS`, the oldest
  sessions are revoked with reason `concurrency_limit`.
- Administrators are exempt from the concurrency limit.
- Sessions expire after `STREAM_TOKEN_TTL_SECONDS` and are refreshed lazily via
  `last_seen`.
- Share revocation and account deactivation revoke sessions immediately.
- The player sends a best-effort `sendBeacon` to the session-end endpoint on
  unload.

Why: a signed URL alone is a bearer credential. Binding it to a server-side
session and re-checking the share closes the gap between “token issued” and
“access revoked”.

#### Byte ranges

`private_file_response` supports a single `Range` request, which is what HTML5
media and PDF.js need. It accepts Django `FieldFile` objects and plain
`Path.open()` handles (used for HLS segments). Range responses wrap the file in
a limited reader so the advertised `Content-Length` and the body cannot drift.

### Phase 5 — Restricted PDF viewer

- `watch_pdf` checks access, issues a short-lived `pdf` token and renders a
  PDF.js viewer template.
- `pdf_data` re-validates the token, user, file, content and active share, then
  serves the PDF inline with a generic `document.pdf` filename.
- PDF.js fetches the file with credentials, renders each page to a `<canvas>`,
  and never creates the browser's native PDF viewer.
- Page navigation, zoom, fit-width and lazy rendering are implemented in
  `static/js/pdf_viewer.js`.
- A per-user watermark with a timestamp is overlaid on every page.
- Context menus, drag and Ctrl/Cmd+S / Ctrl/Cmd+P are intercepted inside viewer
  pages.

Why: the native viewer exposes download/print controls that cannot be removed
reliably. A canvas viewer makes casual saving less obvious. It does **not**
prevent a determined user from reading the authorized network response.

### Phase 5b — Masked secure links

External destinations (any web link) are shared through a masked redirector
rather than pasted into a page.

Models (`apps/secure_links/models.py`):

- `MaskedLink`: unguessable `token`, title, server-side `destination_url`,
  `expires_at`, active/revoked state, creator, notes.
- `MaskedLinkAccess`: one row per `(link, user)` with `used_at`, `open_count`
  and `last_opened_at`. Single-use is enforced **per recipient**, not globally;
  reusable links can be opened repeatedly until they expire.

Flow:

```text
Admin creates link
  -> destination validated as an http(s) URL (any host)
  -> recipients receive /s/<token>/ only

GET /s/<token>/
  -> login_required
  -> MaskedLinkAccess(link, request.user) must exist, otherwise 404
  -> consume_masked_link() in a transaction with select_for_update()
       checks active state, expiry, and (for single-use links) used_at
       updates open_count / last_opened_at, writes MASKED_LINK_OPEN activity
  -> 302 to the stored destination
  -> used (single-use) / expired / revoked => 410 unavailable page
```

The destination is never rendered in a template, copied to the clipboard, or
included in the user secure-link page. Only `http://` and `https://` schemes are
accepted; hosts are unrestricted so administrators can share any kind of link,
while blocking other schemes stops `javascript:` or `data:` values from reaching
the redirect. Administrators can revoke, reactivate and add recipients later.
An administrator who opens the masked URL is previewing the destination; this
does not consume a recipient grant.

### Phase 6 — Hardening, audit and UI

- Security headers middleware adds CSP, `Permissions-Policy`,
  `Cross-Origin-Opener-Policy`, and `no-store` for authenticated responses.
- CSP is self-only (`default-src 'self'`, `object-src 'none'`,
  `frame-ancestors 'none'`); Shaka core, the custom player and PDF.js are local
  assets.
- CSRF middleware protects every state-changing form.
- Sessions are HttpOnly, SameSite=Lax, and Secure when `DEBUG=False`.
- Production settings enable SSL redirect, HSTS, HSTS preload/subdomains and
  `X-Forwarded-Proto` trust when requested.
- Rate limits cover login, registration and password reset.
- Activity log records security-relevant events without player telemetry,
  keystroke tracking or geolocation.
- Admin and user layouts share Bootstrap components but have separate
  navigation and density.

### Phase 7 — Tests and deployment

- 98 automated tests cover auth/roles, registration uniqueness, upload
  sniffing, visibility rules, annotation regressions, sharing/revocation,
  secure-link expiry/single-use and reusable access/redirect controls, token tampering/expiry,
  session replacement/concurrency, HLS rewriting, range responses, PDF
  delivery and audit logging.
- The test suite uses an in-memory database and a disposable media directory.
- Deployment guidance covers PostgreSQL, Gunicorn, systemd, Nginx, HTTPS,
  FFmpeg and a periodic HLS builder.

---

## 3. Data model

```text
User (custom)
  role: admin | student
  email (unique), full_name, contact_number
        │
        │ created_by
        ▼
Topic ──< Content ──< ContentFile
  status     status       file_type: video | pdf
  active     draft        hls_status
  inactive   published    storage path (opaque)
             archived     uuid
        │
        │ shares
        ▼
ContentShare (unique content+student)
  shared_by, shared_at
  is_active, revoked_at, revoked_by
        │
        │ optional link
        ▼
PlaybackSession
  user, content_file, share
  expires_at, last_seen, revoked_at, revoked_reason

MaskedLink
  token, title, destination_url (server-side only)
  expires_at, single_use, is_active, revoked_at, revoked_by
        │
        ▼
MaskedLinkAccess (unique link+user)
  granted_by, granted_at, used_at, open_count, last_opened_at

ActivityLog
  user, content, content_title, activity_type, metadata, ip_address
```

Key invariants:

- A user can have at most one share row per content item.
- A share may be revoked and reactivated without creating a duplicate.
- A playback session belongs to one user and one file.
- Revoked sessions are never resurrected; a new watch page creates a new one.

---

## 4. Authorization matrix

| Actor / state | User dashboard | Shared published content | Unshared / draft / archived | Watch video / PDF | Admin dashboard | Media endpoints |
|---|---|---|---|---|---|---|
| Anonymous | Redirect to login | — | — | Redirect to login | Redirect to login | Redirect to login |
| User, active share | 200 | 200 | 404 | 200 | 403 | Token + live session required |
| User, no share | 200 (empty) | — | 404 | 403 | 403 | 403 |
| User, revoked share | 200 (item gone) | — | 404 | 403 | 403 | 403 even with old token |
| User, deactivated | Signed out | — | — | — | — | Sessions revoked |
| Admin | Redirect to admin | 200 | 200 | 200 | 200 | Token required; admin session |

Content visibility is a conjunction:

```text
visible_to_student =
    content.status == published
    AND topic.status == active
    AND ContentShare(student, content, is_active=True).exists()
```

Masked links are authorized separately: `/s/<token>/` requires an
authenticated user with a matching `MaskedLinkAccess`, an active link and a
future expiry. Ungranted users receive `404`; used, expired and revoked links
receive `410`.

---

## 5. Request flows

### 5.1 User opens a video

```text
GET /library/content/1/
  -> can_access_content(user, content)
  -> render file list with /watch/video/<uuid>/

GET /watch/video/<uuid>/
  -> login_required
  -> can_access_file(user, file)
  -> active_share_for(user, content)
  -> PlaybackSession created
  -> stream token issued (user, file, content, session, TTL)
  -> render <div data-source="/stream/hls/<uuid>/playlist.m3u8?t=...">

Shaka GET /stream/hls/<uuid>/playlist.m3u8?t=...
  -> require_valid_token(stream)
     signature, purpose, user, file, content, active share, live session
  -> read private playlist
  -> rewrite key URI and segment URLs with the same token
  -> 200, private/no-store

Shaka GET /stream/hls/<uuid>/key?t=...
Shaka GET /stream/hls/<uuid>/segment/seg_00000.ts?t=...
  -> the same validation on every request
  -> key bytes or segment bytes, with range support
```

### 5.2 Revoking access

```text
POST /dashboard/sharing/<content-id>/revoke/
  -> admin_required, POST only
  -> revoke_share(share, actor)
       is_active = False
       revoked_at = now
       PlaybackSession(user, content).revoked_at = now
       ActivityLog(SHARE_REVOKE)
  -> redirect back

The user's next playlist/segment/key request:
  -> can_access_file fails or session is revoked
  -> 403
```

### 5.3 Opening a PDF

```text
GET /watch/pdf/<uuid>/
  -> can_access_file
  -> pdf token issued (user, file, content, TTL)
  -> render data-url="/stream/pdf/<uuid>/?t=..."

PDF.js GET /stream/pdf/<uuid>/?t=...
  -> require_valid_token(pdf)
  -> active share re-checked
  -> inline application/pdf, filename="document.pdf"
  -> PDF.js renders pages to canvas with watermark
```

### 5.4 Uploading a video

```text
POST /dashboard/content/<id>/files/upload/
  -> admin_required
  -> form validation (extension, size, magic bytes)
  -> add_files_to_content()
       service validates again
       ContentFile saved to opaque private path
       hls_status = pending
       ActivityLog(FILE_UPLOAD)
       on_commit: enqueue HLS build (dev) or leave for build_hls (prod)
```

### 5.5 Opening a masked secure link

```text
GET /s/<token>/
  -> login_required
  -> MaskedLinkAccess(link=token.link, user=request.user) exists?
       no -> 404 (do not confirm the link)
  -> consume_masked_link(link, user)
       transaction.atomic + select_for_update
       rejected if inactive, expired or already used -> 410 page
       otherwise used_at/open_count updated, ActivityLog(MASKED_LINK_OPEN)
  -> 302 Location: <stored destination_url>
```

The redirect target is never part of the rendered user page. After the
redirect the browser shows the destination host (for example `example.com`); this is
inherent to any HTTP redirect and is documented as a residual risk.

---

## 6. Token and session lifecycle

Token payload:

```json
{
  "v": 1,
  "p": "stream" | "pdf",
  "u": 42,
  "f": "<content-file-uuid>",
  "c": 7,
  "iat": 1760000000,
  "sid": "<playback-session-uuid or empty>"
}
```

- Signed with Django's `SECRET_KEY` and a dedicated salt.
- Compressed, URL-safe, short-lived.
- `load_token` enforces the signature, maximum age, purpose and payload shape.
- `require_valid_token` enforces identity, file/content binding, active share and
  live session.
- PDF tokens do not need a session row but still re-check the active share.
- A token is a bearer credential, but it only works for the user it names, and
  that user must still be logged in.

Session lifecycle:

```text
created  -> live
reload   -> previous session for the same file revoked ("replaced")
limit    -> oldest session revoked ("concurrency_limit")
share    -> all sessions for that user/content revoked ("share_revoked")
account  -> all sessions revoked ("account_deactivated")
client   -> ("client_ended")
expiry   -> `expires_at` in the past; token/endpoint checks fail
```

---

## 7. Security controls and residual risk

| Threat | Control | Residual risk |
|---|---|---|
| Guess content IDs | Unshared content returns 404; UUIDs for files | IDs are still sequential for content pages; authorization is the real control |
| Bypass sharing | Server-side `can_access_file` on every page and media request | None known in the implemented paths |
| Tamper with media URL | Signed token + user/file/content binding | A leaked valid token can be replayed by the same logged-in user until expiry/revocation |
| Share revoked but token still valid | Live session and share re-checked per request; sessions revoked | In-flight bytes already delivered cannot be recalled |
| Concurrent account sharing | Per-user live-session cap; oldest revoked | Determined users can rotate sessions; watermark/audit is the deterrent |
| Bulk download | No public URLs, no download buttons, tokenized HLS, canvas PDF | Authorized browser sessions can still capture bytes; screen recording is possible |
| Upload malware | Extension + magic-byte checks, size caps | Not an antivirus scanner |
| Path traversal | Opaque generated paths; segment name regex; resolved path containment | Filesystem permissions still matter |
| CSRF | Django CSRF middleware and template tokens | None known |
| XSS | Autoescaping, strict CSP, no inline scripts | Third-party vendored code must be kept updated |
| Clickjacking | `X-Frame-Options: DENY`, `frame-ancestors 'none'` | None known |
| Brute force | Cache-backed login/registration/reset throttling | LocMem is per-process; use shared cache |
| Admin escalation | Public registration forces the user role; admin creation is CLI-only | Protect CLI/server access |
| Media leakage via web server | Private media outside static root; media URL not routed | Misconfigured Nginx alias could expose it; keep it out of web roots |
| Session theft | HttpOnly/SameSite/Secure cookies, TLS in production | XSS or device compromise remains a risk |
| Token leakage in logs | Short TTL, `no-store`, same-origin referrer, no query logging recommended | Proxies may log query strings; configure them carefully |
| Open redirect through secure links | Only http(s) schemes allowed; server-side redirect only; browser shows the destination after redirect | Hosts are unrestricted by design, so a link can point anywhere |
| Secure-link destination leakage | Destination never rendered, copied or sent before redirect; server-side storage | The destination becomes visible once the browser follows the redirect |

### What this is not

- Not Widevine/FairPlay/PlayReady. No commercial key server, licence challenge or
  hardware-backed content protection.
- Not a guarantee against screen recording, screenshots, or an authorized user
  with developer tools.
- Not a replacement for legal/contractual controls on sensitive material.

If true DRM is required, the upgrade path is: package CMAF/CENC, integrate a DRM
provider (e.g. Axinom, BuyDRM, PallyCon, AWS SPEKE + a licence server), use
Shaka with EME, and keep the same Django authorization layer for licence
requests. That is a different infrastructure class from AES-128 HLS.

---

## 8. Key design decisions and trade-offs

| Decision | Reason | Trade-off |
|---|---|---|
| Private filesystem storage | Simple, works on a VPS, no public media URL | Not horizontally scalable without shared/object storage |
| Content-level ACL | Easy to reason about and audit | Cannot grant a single file without granting the content item |
| One share row per content+student | Database-enforced uniqueness; simple revoke/reactivate | Requires in-place reactivation logic |
| AES-128 HLS | Deployable on ordinary hosting | Not DRM; key reaches authorized clients |
| Server-side playback sessions | Immediate revocation and concurrency control | Extra DB row and checks per segment request |
| Canvas PDF viewer | Removes native download/print controls | Accessibility and text selection are reduced; not extraction-proof |
| Vendored JS/CSS | Strict self-only CSP, no CDN dependency | Manual dependency updates |
| In-process HLS thread by default | Zero extra infrastructure for small installs | Worker restarts can kill a build; production should use the CLI/queue |
| LocMem rate-limit cache | No Redis required in development | Per-process limits in multi-worker deployments |
| 404 for unshared content | Does not confirm that an ID exists | Slightly less informative for support |
| Masked expiring links | Hides the external destination and limits exposure per recipient | The destination is visible after the redirect; link previews (or reusable links) expand exposure |

---

## 9. Scaling and production notes

- **Database:** SQLite is fine for a single small instance; use PostgreSQL for
  concurrency, backups and multiple workers.
- **Shared cache:** replace LocMem with Redis/Memcached so login throttling is
  global across workers.
- **HLS packaging:** run `build_hls` from a systemd timer, cron, Celery or RQ.
  Avoid relying on a request worker’s daemon thread for important uploads.
- **Object storage:** if media outgrows one disk, move originals to S3-compatible
  storage and keep HLS artifacts in a private bucket. Authorization stays in
  Django; delivery can use short-lived presigned URLs only if the same
  session/share checks are preserved.
- **Logging:** configure the reverse proxy not to log query strings, or redact
  `t=` parameters, because tokens appear in media URLs.
- **Backups:** database + `private_media/` (originals, HLS playlists, segments,
  keys). Losing `key.bin` makes existing HLS output unplayable.
- **Monitoring:** alert on `hls_status=failed`, growing `processing` age, 403
  spikes on media endpoints, and disk usage.

---

## 10. Test coverage map

| Area | Examples |
|---|---|
| Accounts | Registration creates a user, duplicate username/email, email login, admin redirect, lockout, role guards, deactivation signs out |
| Contents | Magic-byte rejection, size cap, shared/unshared/draft/archived visibility, annotation regressions, file order/replace/delete |
| Sharing | Create/idempotency/uniqueness, revoke, reactivate, bulk revoke, user search, share/revoke endpoints |
| Secure links | Expiry, single-use and reusable modes, ungranted 404, used/expired/revoked 410, admin preview, successful 302, destination never rendered, http(s)-only validation |
| Streaming | Watch access, playlist rewriting, key/segment delivery, range requests, tampered/missing tokens, cross-user replay, post-revocation 403 |
| PDF | Inline delivery, safe filename, cross-user token rejection, missing token |
| Sessions | Same-file replacement, concurrency cap, admin exemption, client-end endpoint |
| Topics | Delete blocked with content, empty delete, role guard |
| Audit | Content view, PDF view, video play, admin-only activity list |

Run with:

```bash
python manage.py test
```

---

## 11. Future improvements

1. Replace the in-process HLS thread with Celery/RQ and progress reporting.
2. Add S3-compatible private storage and optional `X-Accel-Redirect` delivery.
3. Add invitation/email-verification for registration.
4. Add per-content expiry dates and download-disable policies.
5. Add an admin dashboard widget for failed/stuck HLS builds.
6. Add structured, token-redacting logs and Sentry-style error reporting.
7. Add optional DRM (CENC + EME + licence server) for high-value media.
8. Add accessibility review for the canvas PDF viewer (text layer or a
   screen-reader-friendly alternative where appropriate).
