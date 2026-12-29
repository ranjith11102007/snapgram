# SNAPGRAM

Photo-centric social media platform — CodeAlpha Full Stack Development, Task 2.

**Current status: Phase 7 — Deployment-ready.** Registration, login/logout, password reset, public profiles, validated avatar uploads, photo posts, the public paginated home feed, follows, likes, comments, case-insensitive user search, and in-app notifications are implemented. Free-tier Render deployment configuration is provided below; no deployment has been executed. All tooling and libraries are free and open-source; no paid APIs or external notification services are used.

## Tech stack

- **Frontend:** HTML5, CSS3, vanilla JavaScript (no build step)
- **Backend:** Python 3.12 + Django 5.2 LTS
- **Database:** PostgreSQL (local, self-hosted in development)
- **Version control:** Git + GitHub

> Compatibility note: Django 5.2 LTS supports Python 3.10–3.13. Use Python **3.12**, not Python 3.14.

## Local setup (Windows / PowerShell)

### 1. Create a Python 3.12 virtual environment

If Python 3.12 is not installed, install it for free with `uv` (`uv python install 3.12`) or from python.org.

```powershell
& (uv python find 3.12) -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt   # optional: local PostgreSQL helper
```

### 2. Create your local `.env`

```powershell
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Paste the generated key into `SECRET_KEY` in `.env`. Never commit `.env`.

### 3. Start a free local PostgreSQL server

**Option A — no admin rights, no cloud account (`pgserver`, bundled PostgreSQL 16):**

```powershell
python -c "import pgserver; from pathlib import Path; s = pgserver.get_server(Path('.pgdata').resolve(), cleanup_mode=None); print(s.get_uri())"
```

The command prints a URI such as `postgresql://postgres:@127.0.0.1:51278/postgres`. Note the port. The server keeps running in the background and its data lives in the gitignored `.pgdata/` directory.

The `pgserver` wheel omits PostgreSQL's timezone files; copy the free `tzdata` zoneinfo files once so Django's `TIME_ZONE = "UTC"` works:

```powershell
Copy-Item -LiteralPath .venv\Lib\site-packages\tzdata\zoneinfo -Destination .venv\Lib\site-packages\pgserver\pginstall\share\postgresql\timezone -Recurse -Force
```

Create the local `snapgram` role and database using the bundled `psql` (replace `<PORT>` with the printed port):

```powershell
& .venv\Lib\site-packages\pgserver\pginstall\bin\psql.exe -h 127.0.0.1 -p <PORT> -U postgres -d postgres -c "CREATE ROLE snapgram LOGIN CREATEDB PASSWORD 'snapgram_dev_local';" -c "CREATE DATABASE snapgram OWNER snapgram;"
```

Set `DB_PORT=<PORT>` in `.env` to match.

**Option B — existing local PostgreSQL installation:** create a `snapgram` database and user, then set `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` in `.env`.

### 4. Run Django

```powershell
python manage.py check
python manage.py migrate
python manage.py runserver
```

Other useful commands:

```powershell
python manage.py test
python manage.py check --settings=config.settings.production --deploy
```

Visit `http://127.0.0.1:8000/health/` - a `{"status": "ok"}` JSON response confirms the app and PostgreSQL connection are working. The Django admin is available at `/django-admin/` once a superuser is created (no accounts or demo data are pre-created), with SNAPGRAM models, user/group management, and a staff-only Reports section with CSV exports.

## Phase 1 features (local inspection)

| Page | URL | Access |
| --- | --- | --- |
| Sign up | `/accounts/register/` | Public |
| Log in | `/accounts/login/` | Public |
| Log out | `/accounts/logout/` (POST only, CSRF-protected) | Authenticated |
| Password reset | `/accounts/password-reset/` | Public (link printed in terminal in dev) |
| Own profile shortcut | `/profile/` | Authenticated (redirects to `/u/<username>/`) |
| Edit profile | `/profile/edit/` | Owner only |
| Public profile | `/u/<username>/` | Public (all v1 profiles are public) |

- Passwords are hashed with Django's default PBKDF2 hasher and validated with Django's built-in validators.
- Every new user automatically gets a `Profile` via a `post_save` signal.
- Profile photos accept JPEG, PNG, or WebP up to 5 MB; content is verified with Pillow, EXIF metadata stripped, and the image center-cropped to a 512×512 WebP stored under `media/avatars/` with a UUID filename.
- Automated tests create a temporary PostgreSQL test database (`test_snapgram`), so the local `snapgram` role needs `CREATEDB` (included in the setup command above). Test uploads go to a temporary directory and are cleaned up.

## Phase 2 features (local inspection)

| Page | URL | Access |
| --- | --- | --- |
| Create post | `/posts/new/` | Authenticated |
| Post detail | `/posts/<id>/` | Public |
| Edit post | `/posts/<id>/edit/` | Author only |
| Delete post | `/posts/<id>/delete/` (GET confirms, POST + CSRF deletes) | Author only |
| Posts on profile | `/u/<username>/` | Public (newest first, with empty state) |

- Captions are optional (max 2200 characters); a photo is required on every post.
- Post photos accept JPEG, PNG, or WebP up to 5 MB and at most 6000px per side. Content is checked with Pillow (`verify()` + `load()`), EXIF metadata is stripped, transparent pixels are composited onto white, and images are resized to at most 1600px and saved as WebP under `media/posts/<year>/<month>/` with a UUID filename.
- Replacing or deleting a post photo removes the old file after the database transaction commits.
- All profiles and posts are public in v1; the home feed, likes, comments, follows, and notifications were added in later phases.

## Reels

| Page | URL | Access |
| --- | --- | --- |
| Reels viewer | `/reels/` (latest) and `/reels/<id>/` | Public |
| Create a reel | `/reels/new/` | Authenticated |

- A reel is a `Post` with a video file instead of an image; a database check constraint requires exactly one media file. Likes, comments, saves, mentions, reports, notifications, search, chat sharing, profile grids, and moderation/admin flows treat reels like other posts.
- Reel uploads accept MP4 or WebM up to 50 MB, with the same signature/extension validation as story videos (the same 50 MB limit applies to story video clips). An optional caption (max 2200 characters) is supported and `@username` mentions become profile links. Uploading uses a four-step wizard (Select, Preview, Details, Share) with drag-and-drop selection, client-side file validation and caption counter; with JavaScript disabled the same form falls back to a single server-validated page. Successful uploads redirect to `/reels/<id>/`.
- The Reels viewer shows a large vertical 9:16 reel (`object-fit: contain`, never cropped) filling the browser tab from top to bottom on desktop with no fixed height cap; the page title bar is hidden while a reel is open. The author/caption/time sit bottom-left, the like/comment/share/save/options rail sits to the right, and newer/older arrows sit at the far right; all use SNAPGRAM theme colors. On small screens the video keeps a separate edge-to-edge full-bleed mobile layout with compact overlaid info and action rail, safe-area padding, and no horizontal overflow. Comments start closed: the comment button in the rail opens a third-column panel beside the video on desktop without resizing the video, a right drawer up to 1180px, and a bottom sheet up to 640px, with an X button, backdrop click, and Esc to close. Comments post, edit, and delete through the existing endpoints with JSON responses, while non-JavaScript submissions redirect back to the reel (or the safe `next` URL) and the panel renders inline. Comment counts stay in sync between the rail and panel.
- Reels navigate by swiping up for the next (older) reel and down for the previous (newer) reel using one or two fingers on touch screens, a vertical two-finger trackpad/wheel scroll, the keyboard arrow keys, or arrow clicks. Navigation slides the current reel out upward and the older reel in from below (and downward/newer from above in reverse) with a slide-only animation: the current reel stays still while a gesture is tracked, with no adjacent-reel peek or drag offset. The target viewer is prefetched, the URL is updated in place, browser Back/Forward moves through visited reels with the matching slide direction, and the outgoing video is paused and removed after the slide. Gestures are ignored while comments are open, when starting on controls, or when horizontal/pinch; they use a movement threshold, navigation cooldown, and reduced-motion handling. On mobile, double-tapping the video likes the reel (never unlikes) with a heart burst at the tap point through the existing like endpoint; single taps still toggle play/pause after a short double-tap window, or enable sound when playback started muted. Desktop reel clicks toggle play/pause or enable sound.
- Reel previews in the home feed, reel tiles on profiles, Discover, and Saved, and profile hover-card reel thumbs open a fullscreen overlay with the same large viewer, closed-by-default comments, slide transitions, and up/down reel navigation. The URL updates to `/reels/<id>/`, browser Back and Esc close the overlay without losing feed scroll, and direct visits or failed fetches fall back to the standard `/reels/<id>/` page. The messages drawer and share sheet layer above the overlay.
- The share dialog shows reels in a tall 9:16 muted looping preview beside (or above, on small screens) the recipient list; photo shares keep the compact 52px thumbnail.
- Every reel starts unmuted and attempts to autoplay with sound when visible, pauses off-screen, and provides custom play/pause and mute controls with a native-controls fallback. The speaker button toggles mute for the current reel only; moving to another reel resets sound to on. When a browser blocks audible autoplay (most often on a cold direct load), playback automatically falls back to muted and shows a "Tap to unmute" prompt; the first click/tap on the reel or prompt enables sound. Reels links appear in the desktop sidebar, mobile bottom navigation, home composer, and right-rail shortcuts.
- The sidebar Create button, mobile Create tab, and home composer prompt open a SNAPGRAM-styled chooser dialog first asking Post (`/posts/new/`) or Reel (`/reels/new/`). Without JavaScript, or on direct visits, `/create/` (authenticated) offers the same two links; explicit "New post"/"New reel"/"Add reel" buttons still go straight to their direct forms.
- Reel authors can edit the caption (keeping the uploaded video) or delete the reel; deleting removes the stored video after the transaction commits. Closing, cancelling, or navigating away from the create wizard (or editing a reel caption) with unsaved changes prompts with a "Discard this reel?" confirmation dialog (and a `beforeunload` guard); moving between wizard steps does not prompt.
- Feed photos keep their natural aspect ratio so wide and tall images display fully instead of being cropped.

## Phase 3 features (local inspection)

| Page | URL | Access |
| --- | --- | --- |
| Home feed | `/` | Public (all posts, newest first, 10 per page) |
| Public profile + posts | `/u/<username>/` | Public (newest first, 10 per page) |

- The home feed shows posts from all users (`select_related("author__profile")`, no N+1 queries) with author avatars and names linked to public profiles and each post linked to its detail page.
- Empty feed and empty profile states guide visitors to sign up or create their first post.
- Successful login and registration redirect to `/`; the header brand and "Home" link point to `/`.
- All profiles and posts remain public in v1.

## Phase 4 features (local inspection)

| Page | URL | Access |
| --- | --- | --- |
| Public profile + follow toggle | `/u/<username>/` | Public; follow requires login (POST + CSRF) |
| Followers list | `/u/<username>/followers/` | Public, paginated |
| Following list | `/u/<username>/following/` | Public, paginated |

## Phase 5 features (local inspection)

| Action | URL | Access |
| --- | --- | --- |
| Like / unlike | `/posts/<id>/like/` (POST + CSRF) | Authenticated |
| Add a comment | `/posts/<id>/comment/` (POST + CSRF) | Authenticated |
| Edit / delete a comment | `/posts/<id>/comment/<comment_id>/edit/`, `/delete/` (POST + CSRF) | Comment author only |

- Likes are idempotent and unique per `(user, post)`; users can like their own posts (no self-notification is created).
- Comments accept 1–1000 characters, show newest first, and can only be edited or deleted by their author.

## Phase 6 features (local inspection)

| Page / action | URL | Access |
| --- | --- | --- |
| Discover people | `/u/discover/?q=<query>` | Public, paginated; case-insensitive username/display-name search |
| Notifications | `/notifications/` | Authenticated, paginated |
| Mark one notification as read | `/notifications/<id>/read/` (POST + CSRF) | Recipient only |
| Mark all notifications as read | `/notifications/read-all/` (POST + CSRF) | Authenticated |

- In-app notifications are created for follows, likes on your posts, and comments on your posts; users are never notified about their own actions, and duplicate notifications for the same action are prevented by database constraints.
- Notification history is kept when a like is removed, a comment or post is deleted, or a user unfollows; unread counts appear in the navigation bar.
- No external notification services, paid APIs, or sample data are used.

## Project layout

```text
config/settings/{base,dev,production}.py   Django settings (split by environment)
config/{urls,wsgi,asgi}.py                 Root URLConf and server entry points
apps/{core,accounts,posts,social,notifications}/   Domain applications
templates/base.html                        Shared HTML shell (original SNAPGRAM branding)
templates/accounts/, templates/registration/ Account and auth page templates
templates/posts/                           Post card, detail, form, and delete templates
static/css/base.css                        Original responsive stylesheet
media/                                     Local development uploads (gitignored)
.env.example                               Safe environment-variable template
requirements.txt                           Runtime dependencies (pinned)
requirements-dev.txt                       Development-only local PostgreSQL helper
```

## Phase 7: Render deployment (free tier)

`render.yaml` sets `PYTHON_VERSION=3.12.13` and `.python-version` pins **3.12.13** (Render ignores `runtime.txt`). Production settings live in `config/settings/production.py`; `wsgi.py`/`asgi.py` default to production so the app fails closed if `DJANGO_SETTINGS_MODULE` is unset. A custom system check (`config/checks.py`, enabled only under production settings) fails fast when `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SECRET_KEY`, persistent `STORAGE_BACKEND`, or SMTP `EMAIL_BACKEND` are misconfigured. `build.sh` runs `python manage.py check --settings=config.settings.production --deploy` as a pre-deploy gate; the only expected warnings are `security.W005`/`security.W021` for HSTS subdomains/preload, which are intentionally off on shared domains.

**Build command:**
```bash
bash build.sh
```

**Start command:**
```bash
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile -
```

**Health check path:** `/health/`

**Database:** settings accept either `DATABASE_URL` (a free external PostgreSQL such as Supabase/Neon) or explicit `DB_*` variables. External hosts use `sslmode=require` by default. With Supabase, use the **Session pooler** connection string from Dashboard → Connect (`postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`) for IPv4 compatibility. Note that **Render's own free PostgreSQL expires after 30 days** and requires a paid upgrade to keep data.

**Media:** Render's free web service has an ephemeral filesystem and Django does not serve `/media/` with `DEBUG=False`. Provision a free S3-compatible bucket — e.g. **Supabase Storage** (public bucket `snapgram-media`, S3 access keys from Project Settings → Storage → S3 Access Keys) with `AWS_S3_ENDPOINT_URL=https://<project-ref>.supabase.co/storage/v1/s3`, `AWS_S3_REGION_NAME=us-east-1`, `AWS_S3_ADDRESSING_STYLE=path` — and set `STORAGE_BACKEND=storages.backends.s3.S3Storage` plus the `AWS_*` credentials. The S3 backend is automatically mapped to `config.storage.SupabaseS3Storage`, which returns public `/storage/v1/object/public/<bucket>/...` URLs for public Supabase buckets and keeps normal S3/R2/B2 behaviour. For a private bucket, set `AWS_QUERYSTRING_AUTH=True`. `django-storages[s3]` and `boto3` are already installed.

**Email:** Supabase does not provide outbound SMTP for application email. Configure a free SMTP service (e.g. Brevo ~300 emails/day or a Gmail app password) with `EMAIL_BACKEND`, `EMAIL_*`, and `DEFAULT_FROM_EMAIL`; the console backend is development-only.

**Required environment variables:** `DJANGO_SETTINGS_MODULE=config.settings.production`, `SECRET_KEY` (50+ random characters), `DEBUG=False`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DATABASE_URL` (or `DB_*`), `STORAGE_BACKEND`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_ENDPOINT_URL`, `AWS_S3_REGION_NAME`, `AWS_S3_ADDRESSING_STYLE`, `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`. Django admin at `/django-admin/` is opt-in: set `ENABLE_DJANGO_ADMIN=True` in the Render dashboard (`sync: false` in `render.yaml` so Blueprint syncs preserve it), then run `python manage.py createsuperuser` locally against the production database. Admin reports and CSV exports are available to staff users at `/django-admin/reports/`.

**Migration strategy:** `build.sh` runs `collectstatic`, the production deploy check, and `python manage.py migrate --noinput --settings=config.settings.production` during every build. Render Free has no Shell and no pre-deploy command, so migrations must happen in the build. To run `migrate` manually from a local machine against an external PostgreSQL when local `.env` defines `DB_*`, set `DB_SSLMODE=require` alongside the `DB_*` overrides (PowerShell deletes an env var when assigned `''`, so don't rely on an empty `DB_HOST`).

**Free-tier limits:** Render free web services sleep after ~15 minutes of inactivity (cold starts take ~30–60s), provide ~750 instance-hours/month, 512 MB RAM, 0.1 CPU, and no persistent disk. HSTS `includeSubDomains`/`preload` default to `False` to avoid affecting other subdomains on shared/custom domains; enable only once verified.

## Roadmap

See the approved `PROJECT_PLAN.md` for the full architecture, schema, security requirements, deployment plan, and Phase 0–7 roadmap. All v1 profiles are public; private accounts and follow requests are future enhancements.

No paid services are connected. Brute-force/rate-limit protection for login and registration is recommended before high-traffic public launch.
