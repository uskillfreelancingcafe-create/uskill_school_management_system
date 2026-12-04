# 🚀 Production Deployment Guide

This guide details how to deploy and run the **School Management System** in production environments.

---

## 📋 Pre-Deployment Checklist

1. [x] **Environment Variables**: Configure all secrets in `.env` (copy from `.env.example`).
2. [x] **Database**: Set up PostgreSQL (recommended) or SQLite.
3. [x] **Static Assets**: WhiteNoise handles asset caching, brotli/gzip compression, and hash versioning automatically.
4. [x] **Media Directory**: Ensure persistent storage for student avatars and institution logos.
5. [x] **Security**: Enable SSL/HTTPS, verify `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.

---

## Option 1: Docker & Docker Compose (Recommended)

The fastest and most reliable deployment method.

### 1. Configure Environment
```bash
cp .env.example .env
# Edit .env with your production secrets, domain names, and database passwords:
nano .env
```

### 2. Launch the Application & PostgreSQL Database
```bash
docker compose up -d --build
```

### 3. Create Administrator / Superuser
```bash
docker compose exec web python manage.py createsuperuser
```

### 4. (Optional) Seed NCTB Subjects & Initial Curriculum
```bash
docker compose exec web python manage.py seed_nctb_subjects
```

Your application will be live at `http://your-server-ip:8000` or behind your reverse proxy.

---

## Option 2: Linux VPS Deployment (Ubuntu / Debian + Nginx + Gunicorn)

### 1. System Requirements & Dependencies
```bash
sudo apt update && sudo apt install -y python3 python3-venv python3-pip python3-dev \
    libpq-dev postgresql postgresql-contrib nginx certbot python3-certbot-nginx git
```

### 2. Database Setup (PostgreSQL)
```bash
sudo -u postgres psql
CREATE DATABASE school_db;
CREATE USER school_user WITH PASSWORD 'your_secure_password';
ALTER ROLE school_user SET client_encoding TO 'utf8';
ALTER ROLE school_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE school_user SET timezone TO 'Asia/Dhaka';
GRANT ALL PRIVILEGES ON DATABASE school_db TO school_user;
\q
```

### 3. Clone Repository & Setup Virtual Environment
```bash
sudo mkdir -p /var/www/school_management_system
sudo chown -R $USER:$USER /var/www/school_management_system
git clone <repository_url> /var/www/school_management_system
cd /var/www/school_management_system

python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure Production Environment
```bash
cp .env.example .env
nano .env
# Set DJANGO_DEBUG=False, DJANGO_SECRET_KEY, ALLOWED_HOSTS, and PostgreSQL credentials
```

### 5. Run Migrations & Collect Static Files
```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

### 6. Setup Systemd Service (Gunicorn)
```bash
sudo cp school_management.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start school_management
sudo systemctl enable school_management
```

### 7. Setup Nginx & SSL (Let's Encrypt)
```bash
sudo cp nginx.conf.example /etc/nginx/sites-available/school_management
# Edit domain name in /etc/nginx/sites-available/school_management
sudo ln -s /etc/nginx/sites-available/school_management /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx

# Obtain free Let's Encrypt SSL certificate:
sudo certbot --nginx -d myschool.edu.bd -d www.myschool.edu.bd
```

---

## Option 3: Free Cloud Hosting (Render + Neon PostgreSQL)

The repository includes **`render.yaml`**, **`build.sh`**, **`.python-version`**, and **`Procfile`** pre-configured for **Render (Free Web Service)** paired with **Neon (Free PostgreSQL)**.

### Step 1: Create a Free PostgreSQL Database on Neon
1. Sign up / log in at https://neon.tech and create a new project (e.g. `school-management-system`).
2. Copy the **Connection String** (`DATABASE_URL`), which looks like:
   `postgresql://user:password@ep-xxxx.region.aws.neon.tech/neondb?sslmode=require`

### Step 2: Push Code & Deploy on Render
1. Push your repository to GitHub.
2. Log in at https://render.com, click **New + -> Blueprint** (to use `render.yaml` automatically) or **New + -> Web Service** connected to your GitHub repo.
3. If using a Web Service manually:
   - **Runtime**: `Python 3`
   - **Build Command**: `./build.sh`
   - **Start Command**: `gunicorn config.wsgi:application --config gunicorn.conf.py`
4. Set these Environment Variables on Render:
   - `DJANGO_DEBUG`: `False`
   - `DJANGO_SECRET_KEY`: `<generated-50-character-key>`
   - `DATABASE_URL`: `<your Neon PostgreSQL connection string>`
   - `GUNICORN_WORKERS`: `2`
   - `SESSION_COOKIE_SECURE`: `True`
   - `CSRF_COOKIE_SECURE`: `True`
   - `SECURE_SSL_REDIRECT`: `False` *(Render already terminates HTTPS at its proxy)*
   *(Note: `RENDER_EXTERNAL_HOSTNAME` is automatically added to `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`.)*

### Step 3: Initialize Data in Neon (From Your Local Machine)
Because Render's Free tier does not include an interactive web shell, run database commands once from your Mac against your Neon `DATABASE_URL`:
```bash
# Option A: Copy your local db.sqlite3 data (all seeded schools, students, marks) into Neon:
./venv/bin/python manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.Permission -e sessions -e admin.logentry > local_backup.json
DATABASE_URL="YOUR_NEON_CONNECTION_STRING" ./venv/bin/python manage.py migrate --noinput
DATABASE_URL="YOUR_NEON_CONNECTION_STRING" ./venv/bin/python manage.py loaddata local_backup.json

# Option B: Start fresh in Neon and create a superuser:
DATABASE_URL="YOUR_NEON_CONNECTION_STRING" ./venv/bin/python manage.py migrate --noinput
DATABASE_URL="YOUR_NEON_CONNECTION_STRING" ./venv/bin/python manage.py createsuperuser
```
*(Delete `local_backup.json` afterwards so credentials are never committed to Git.)*

---

## 🛠️ Routine Maintenance & Backup Commands

### Database Backup (PostgreSQL):
```bash
pg_dump -U school_user -h localhost school_db > backup_$(date +%Y%m%d).sql
```

### Database Restore:
```bash
psql -U school_user -h localhost -d school_db < backup_file.sql
```

### Application Updates:
```bash
git pull origin main
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
sudo systemctl restart school_management
```
