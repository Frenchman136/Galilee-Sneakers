# Putting Galilee Sneakers on your own VPS

For a fresh **Ubuntu 22.04 or 24.04** server with root access. Copy and paste each command, one step at a time.
Replace `YOURDOMAIN.com` with your real domain everywhere. You need: the VPS (its IP address and root password), a domain name, and about 1 hour.

> I wrote this guide but have not run it on your server. If a step fails, copy the error message and ask for help. Do not skip steps.

## 1. Point your domain at the server
At the company where you bought the domain, add two DNS records: **A** `@` → your VPS IP address, and **A** `www` → the same IP.
It can take from a few minutes to a few hours to start working.

## 2. Log in and make the server safe
From your computer (Windows: PowerShell; Mac: Terminal):
```
ssh root@YOUR_VPS_IP
```
Then on the server:
```
apt update && apt upgrade -y
adduser galilee            # choose a strong password, press Enter for the other questions
usermod -aG sudo galilee
ufw allow OpenSSH && ufw allow 80 && ufw allow 443 && ufw --force enable
```
Open a second terminal and check `ssh galilee@YOUR_VPS_IP` works before you continue. Use this `galilee` user from now on.

## 3. Install the software
```
sudo apt install -y python3-venv python3-dev build-essential libjpeg-dev zlib1g-dev libwebp-dev libpq-dev \
    postgresql nginx certbot python3-certbot-nginx git unzip
```

## 4. Create the database
Pick a long password (letters and numbers only) and use it in place of `YOUR-DB-PASSWORD`:
```
sudo -u postgres psql -c "CREATE USER galilee WITH PASSWORD 'YOUR-DB-PASSWORD';"
sudo -u postgres psql -c "CREATE DATABASE galilee OWNER galilee;"
```

## 5. Put the code on the server
Make the folders:
```
sudo mkdir -p /srv/galilee/media /srv/galilee/backups
sudo chown -R galilee:galilee /srv/galilee
```
Then get the code there, either way:
* **From your computer (zip):** `scp kampala-shoe-shop.zip galilee@YOUR_VPS_IP:/srv/galilee/` and on the server
  `cd /srv/galilee && unzip kampala-shoe-shop.zip && mv kampala-shoe-shop app`
* **From GitHub:** `git clone https://github.com/Frenchman136/Galilee-sneakers.git /srv/galilee/app`
  (for a private repository GitHub asks for a username and a personal access token instead of a password)

The file `manage.py` must end up at `/srv/galilee/app/manage.py`. Check with `ls /srv/galilee/app`.

## 6. Install the project
```
python3 -m venv /srv/galilee/venv
source /srv/galilee/venv/bin/activate
cd /srv/galilee/app
pip install -r requirements.txt
cp deploy/env.production.example .env
chmod 600 .env
nano .env
```
In `nano`, replace every `YOURDOMAIN.com`, the database password, and make three long random values (run `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`
for `SECRET_KEY`, and again for `PAYMENT_WEBHOOK_SECRET`). Change `ADMIN_URL` to a word of your own ending in `/`.
Save with Ctrl+O, Enter, then Ctrl+X.

## 7. Create the tables and the owner login
```
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py setup_roles
python manage.py createsuperuser
```
Use your own username and a strong password. Do **not** run `seed_demo` on the live server.
Then run `python manage.py doctor`. Every line should say OK (a few WARN lines about content are fine for now).

## 8. Start the shop as a service
```
sudo cp deploy/galilee.service /etc/systemd/system/galilee.service
sudo systemctl daemon-reload
sudo systemctl enable --now galilee
sudo systemctl status galilee        # should say "active (running)". Press q to leave.
```

## 9. Connect nginx (the front door)
```
sudo cp deploy/nginx-galilee.conf /etc/nginx/sites-available/galilee
sudo nano /etc/nginx/sites-available/galilee      # replace YOURDOMAIN.com (twice)
sudo ln -s /etc/nginx/sites-available/galilee /etc/nginx/sites-enabled/galilee
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```
Visit `http://YOURDOMAIN.com/ug/`. You should see the shop (without the padlock yet).

## 10. Free https (the padlock)
```
sudo certbot --nginx -d YOURDOMAIN.com -d www.YOURDOMAIN.com
```
Answer the questions (your email, agree, choose to redirect to https). Then in `/srv/galilee/app/.env` set `SECURE_SSL_REDIRECT=True`
and restart: `sudo systemctl restart galilee`. Open `https://YOURDOMAIN.com/ug/`. The certificate renews itself.

## 11. First login and set-up in the admin
Open `https://YOURDOMAIN.com/` + your `ADMIN_URL` and sign in. Then: Site settings (stamp, logo, Instagram/TikTok), Countries (real WhatsApp number,
monthly goal), Delivery areas (real fees), Pages (About, Delivery, Returns, Privacy, Terms), add shoes, enter costs, then **Receive stock**.
Place a test order from your phone and record a test shop sale, then undo it.

## 12. Backups (do not skip)
Test it once:
```
chmod +x /srv/galilee/app/deploy/backup.sh /srv/galilee/app/deploy/update.sh
/srv/galilee/app/deploy/backup.sh
ls -lh /srv/galilee/backups
```
Make it run every night at 02:00:
```
crontab -e          # choose nano; add this line at the bottom:
0 2 * * * /srv/galilee/app/deploy/backup.sh >> /srv/galilee/backups/backup.log 2>&1
```
**Keep a copy off the server**, because a disk failure would take the backups with it. The easy way is `rclone` to Google Drive:
`sudo apt install -y rclone`, then `rclone config`, create a remote named exactly **`backup`** (type: Google Drive). The script copies each night's backup there automatically.
Also download a backup to your own computer once a week.

**To restore** (on a new server after steps 1-7, before step 8):
```
gunzip -c db_YYYY-MM-DD_HHMM.sql.gz | psql "postgres://galilee:YOUR-DB-PASSWORD@localhost:5432/galilee"
tar -xzf photos_YYYY-MM-DD_HHMM.tar.gz -C /srv/galilee/
```

## 13. Updating the shop later
Upload the new code over `/srv/galilee/app` (keep your `.env`), then:
```
bash /srv/galilee/app/deploy/update.sh
```

## Safety extras (recommended)
* Use an SSH key instead of a password, then disable password login.
* `sudo apt install -y unattended-upgrades fail2ban` for automatic security updates and blocking of guessing attacks.
* Never share the `.env` file. Rotate passwords if a staff member leaves.

## When something goes wrong
* The site does not load: `sudo systemctl status galilee` and `sudo journalctl -u galilee -n 50`
* Error 502 from nginx: the service is not running. Start it with `sudo systemctl restart galilee`.
* Photos missing: check `MEDIA_ROOT` in `.env` is `/srv/galilee/media` and `ls -l /srv/galilee/media` is owned by `galilee`.
* "Bad Request (400)": the domain is missing from `ALLOWED_HOSTS` in `.env`.
* Login or forms fail with "CSRF": add `https://YOURDOMAIN.com` to `CSRF_TRUSTED_ORIGINS`, and make sure step 10 is done.
* Anything else: `cd /srv/galilee/app && source /srv/galilee/venv/bin/activate && python manage.py doctor`.
