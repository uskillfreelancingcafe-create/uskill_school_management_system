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

## Option 3: Cloud PaaS (Render / Railway / Heroku / DigitalOcean)

The repository includes a ready-to-use **`Procfile`**:
```procfile
web: gunicorn config.wsgi:application --config gunicorn.conf.py
```

### Environment Variables to set on PaaS dashboard:
- `DJANGO_DEBUG`: `False`
- `DJANGO_SECRET_KEY`: `<generated-50-character-key>`
- `DJANGO_ALLOWED_HOSTS`: `.onrender.com,.railway.app,yourcustomdomain.com`
- `DJANGO_CSRF_TRUSTED_ORIGINS`: `https://your-service.onrender.com,https://yourcustomdomain.com`
- `DATABASE_URL`: Linked from managed PostgreSQL service
- `DB_ENGINE`: `postgresql`

### Build Command:
```bash
pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --noinput
```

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
