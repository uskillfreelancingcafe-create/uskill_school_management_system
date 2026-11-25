#!/bin/bash
# ==============================================================================
# Automated 1-Click VPS Deployment Script (No Docker Needed!)
# Supported OS: Ubuntu 22.04 / 24.04 LTS, Debian 11 / 12
# ==============================================================================

set -e

echo "=========================================================="
echo "    School Management System - Automated Server Setup     "
echo "=========================================================="
echo ""

# Ensure script is run as root or with sudo
if [ "$EUID" -ne 0 ]; then
  echo "[-] Please run this script with sudo or as root:"
  echo "    sudo bash install_on_server.sh"
  exit 1
fi

APP_DIR="/var/www/school_management_system"
CURRENT_DIR=$(pwd)

# Prompt for Domain or IP
read -p "Enter your Domain Name or Server Public IP (e.g., myschool.edu.bd or 192.168.1.100): " DOMAIN_NAME
if [ -z "$DOMAIN_NAME" ]; then
    DOMAIN_NAME="localhost"
fi

echo "[1/6] Updating system packages and installing prerequisites..."
apt-get update -y
apt-get install -y python3 python3-venv python3-pip python3-dev nginx git ufw

echo "[2/6] Preparing application directory at $APP_DIR..."
mkdir -p "$APP_DIR"
if [ "$CURRENT_DIR" != "$APP_DIR" ]; then
    cp -r . "$APP_DIR/"
fi
cd "$APP_DIR"

echo "[3/6] Creating Python virtual environment and installing dependencies..."
python3 -m venv venv
./venv/bin/pip install --upgrade pip
./venv/bin/pip install -r requirements.txt

echo "[4/6] Creating production configuration (.env)..."
if [ ! -f .env ]; then
    SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_urlsafe(50))")
    cat <<EOF > .env
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=$SECRET_KEY
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,$DOMAIN_NAME
DJANGO_CSRF_TRUSTED_ORIGINS=http://$DOMAIN_NAME,https://$DOMAIN_NAME
DB_ENGINE=sqlite3
TIME_ZONE=Asia/Dhaka
EOF
    echo "[+] Generated new .env file with secure secret key."
fi

echo "[5/6] Running database migrations & collecting static files..."
./venv/bin/python manage.py migrate --noinput
./venv/bin/python manage.py collectstatic --noinput

# Set file permissions for Nginx and Gunicorn
chown -R www-data:www-data "$APP_DIR"
chmod -R 755 "$APP_DIR"

echo "[6/6] Configuring Systemd and Nginx..."
# 1. Systemd Service
cat <<EOF > /etc/systemd/system/school_management.service
[Unit]
Description=School Management System Gunicorn Daemon
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/venv/bin/gunicorn config.wsgi:application --config $APP_DIR/gunicorn.conf.py
Restart=always
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl restart school_management
systemctl enable school_management

# 2. Nginx Site Configuration
cat <<EOF > /etc/nginx/sites-available/school_management
server {
    listen 80;
    server_name $DOMAIN_NAME;

    client_max_body_size 50M;

    location /static/ {
        alias $APP_DIR/staticfiles/;
        expires 30d;
        add_header Cache-Control "public, max-age=2592000";
    }

    location /media/ {
        alias $APP_DIR/media/;
        expires 7d;
        add_header Cache-Control "public, max-age=604800";
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_connect_timeout 120s;
        proxy_read_timeout 120s;
    }
}
EOF

ln -sf /etc/nginx/sites-available/school_management /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl restart nginx

# Firewall setup
if ufw status | grep -q "Status: active"; then
    ufw allow 'Nginx Full'
fi

echo ""
echo "=========================================================="
echo "  🎉 SUCCESS! Your School Management System is LIVE!      "
echo "=========================================================="
echo "  URL: http://$DOMAIN_NAME"
echo ""
echo "  To create your initial administrator account, run:"
echo "    cd $APP_DIR && sudo -u www-data ./venv/bin/python manage.py createsuperuser"
echo ""
echo "  To setup free HTTPS/SSL certificate (if you have a domain):"
echo "    sudo apt install -y certbot python3-certbot-nginx"
echo "    sudo certbot --nginx -d $DOMAIN_NAME"
echo "=========================================================="
