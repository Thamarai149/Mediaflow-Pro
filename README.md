# MediaFlow Pro — Full-Stack Media Downloader & Converter

**MediaFlow Pro** is a modern, secure, responsive full-stack web application for inspecting, downloading, and converting authorized audio and video media. Built with **FastAPI**, **SQLAlchemy 2.0**, **FFmpeg**, **yt-dlp**, **WebSockets**, and a dark-themed glassmorphism frontend.

> **Authorized Use Notice:** MediaFlow Pro is designed strictly for media you own, created yourself, or have explicit permission to download and convert. It does not bypass DRM, logins, or platform restrictions.

---

## Features

- **Modern SaaS Dark UI** with red accents, glassmorphism cards, responsive navigation, mobile drawer, and **Dark/Light theme switcher**.
- **9 Complete Pages**: Home, Audio Downloader, Video Downloader (+ Batch Queue), Download History, Dashboard Analytics, About, Contact, Settings/Auth, and Admin Control Center.
- **Audio Studio**: MP3, M4A, and lossless WAV conversion with bitrate selection (`128k`, `192k`, `256k`, `320k`).
- **Video Studio**: MP4 output (`360p`, `480p`, `720p`, `1080p` where supported) plus batch processing (up to 10 URLs).
- **Live WebSocket Progress**: Real-time percentage bar, status updates, job cancellation, and automatic polling fallback.
- **Built-in Demo Samples**: Test end-to-end FFmpeg audio/video conversion immediately offline using `sample://demo-video`, `sample://demo-audio`, and `sample://demo-podcast`.
- **QR Code Sharing**: Instant scannable PNG QR codes for media links and completed files.
- **JWT Authentication & Admin Panel**: bcrypt password hashing, role-based access control, disk usage monitoring, manual/automatic cleanup, and user management.
- **Security Hardening**: SSRF protection, private/internal IP blocking, approved domain allowlist, path traversal guard, rate limiting, and zero shell interpolation (`shell=False`).

---

## Technology Stack

| Layer | Technologies |
|-------|-------------|
| **Frontend** | HTML5, CSS3, Vanilla JS, Font Awesome 6, Fetch API, WebSockets |
| **Backend** | Python 3.12+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2.0 |
| **Media Engine** | FFmpeg, yt-dlp (authorized sources only) |
| **Database** | SQLite (local dev), PostgreSQL (production) |
| **Auth & Security** | JWT (`PyJWT`), `bcrypt`, Rate Limiting Middleware, SSRF & Path Guards |
| **Testing & DevOps** | Pytest, HTTPX, Docker, Docker Compose, Redis (production) |

---

## Folder Structure

```text
mediaflow-pro/
├── frontend/
│   ├── index.html          # Home page & quick URL analyzer
│   ├── audio.html          # Audio downloader & converter (MP3/M4A/WAV)
│   ├── video.html          # Video downloader (MP4) & batch queue
│   ├── dashboard.html      # Analytics, charts & job queue monitor
│   ├── history.html        # Searchable download history
│   ├── about.html          # Architecture & security overview
│   ├── contact.html        # Working contact form & FAQ
│   ├── settings.html       # Theme, defaults & JWT login/register
│   ├── admin.html          # Admin dashboard (users, cleanup, jobs)
│   ├── css/style.css       # Dark/light SaaS design system
│   └── js/
│       ├── api.js          # Fetch client, WS watcher, QR modal, toasts
│       └── app.js          # Shared navbar, footer & theme controller
├── backend/
│   ├── main.py             # FastAPI app, WebSocket route, static serving
│   ├── config.py           # Environment settings (Pydantic Settings)
│   ├── database.py         # SQLAlchemy engine & session factory
│   ├── models/entities.py  # 7 ORM tables (Users, Jobs, History, etc.)
│   ├── schemas/schemas.py  # Request/response Pydantic schemas
│   ├── routes/             # media, history, auth, admin API routers
│   ├── services/           # ffmpeg, media, job_manager, ws_manager
│   └── utils/              # security, validators, rate_limiter, helpers
├── downloads/              # Temporary converted files (auto-cleaned)
├── tests/                  # Pytest unit, security & integration suite
├── requirements.txt
├── .env.example
├── Dockerfile
├── docker-compose.yml
└── README.md
```

---

## Windows Setup Guide (CMD)

1. **Navigate to the project folder:**
   ```cmd
   cd c:\youtube\mediaflow-pro
   ```

2. **Create and activate a Python 3.12 virtual environment:**
   ```cmd
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. **Install dependencies:**
   ```cmd
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Create your `.env` file from the template:**
   ```cmd
   copy .env.example .env
   ```

5. **Verify FFmpeg is installed:**
   ```cmd
   ffmpeg -version
   ```
   *(If missing, install via `winget install Gyan.FFmpeg` and restart CMD.)*

6. **Run the application:**
   ```cmd
   uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
   ```

7. **Open in your browser:**
   - Web App: `http://127.0.0.1:8000`
   - Interactive API Docs (Swagger): `http://127.0.0.1:8000/docs`
   - Health Check: `http://127.0.0.1:8000/api/health`

**Default Admin Login (seeded automatically on first run):**
- Username: `admin`
- Password: `Admin@12345` *(Change `DEFAULT_ADMIN_PASSWORD` and `SECRET_KEY` in `.env` for production!)*

---

## Core REST API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Service, database, FFmpeg & yt-dlp status |
| `POST` | `/api/media/info` | Validate URL and fetch media metadata |
| `POST` | `/api/download` | Queue an authorized audio/video job |
| `POST` | `/api/download/batch` | Queue up to 10 authorized URLs |
| `GET` | `/api/download/{job_id}` | Check job progress and status |
| `GET` | `/api/download/{job_id}/file` | Download completed output file |
| `POST` | `/api/download/{job_id}/cancel` | Cancel an active/queued job |
| `WS` | `/ws/jobs/{job_id}` | Real-time WebSocket progress stream |
| `GET` | `/api/history` | Search & filter download history |
| `DELETE` | `/api/history/{id}` | Delete a history entry |
| `GET` | `/api/stats` | Dashboard analytics & 7-day breakdown |
| `POST` | `/api/qr` | Generate PNG QR code data URL |
| `POST` | `/api/auth/register` | Register user & get JWT token |
| `POST` | `/api/auth/login` | Sign in & get JWT token |
| `GET` | `/api/auth/me` | Current user profile |
| `PUT` | `/api/auth/profile` | Update user preferences |
| `GET` | `/api/admin/overview` | Admin analytics & disk usage |
| `GET` | `/api/admin/users` | List users (Admin only) |
| `POST` | `/api/admin/cleanup` | Clean expired temporary files (Admin only) |
| `POST` | `/api/contact` | Submit contact form inquiry |

---

## Running Tests

```cmd
pytest -v
```

---

## Docker & Render.com Deployment

### Local Docker Compose
```cmd
docker compose up --build -d
```

### Deploy to Render.com (Free Docker Hosting — No Card Required)
1. Push this repository to **GitHub** (`.gitignore` already excludes `.env` and `mediaflow.db`).
2. Go to **https://render.com** → sign in with GitHub → **New + → Web Service** (or **Blueprint** using `render.yaml`).
3. Select **Docker** runtime and **Free** plan.
4. Set these **Environment Variables**:
   - `APP_ENV=production`
   - `DEBUG=false`
   - `DOWNLOAD_DIR=/app/downloads`
   - `SECRET_KEY` (auto-generated or 64-char random hex)
   - `GOOGLE_CLIENT_ID` (your Google OAuth 2.0 Web Client ID)
   - `DEFAULT_ADMIN_USERNAME=admin`
   - `DEFAULT_ADMIN_EMAIL=mediaflow@admin.com`
   - `DEFAULT_ADMIN_PASSWORD` (your strong admin password)
   - `CORS_ORIGINS=https://your-app.onrender.com`
5. Once live, add `https://your-app.onrender.com` to **Authorized JavaScript origins** in Google Cloud Console → **Credentials → OAuth 2.0 Client ID** so **Sign in with Google** works on your live URL.

> **Security Note:** Never commit `.env` or `mediaflow.db` to Git or Docker images (`.dockerignore` blocks them automatically). In `APP_ENV=production`, MediaFlow Pro enforces strong `SECRET_KEY` and `DEFAULT_ADMIN_PASSWORD` values, disables `/docs`, adds OWASP security headers (CSP, HSTS, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`), and rate-limits auth endpoints.
