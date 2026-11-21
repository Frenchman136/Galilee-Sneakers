#!/usr/bin/env bash
# Run on the server after you upload new code:   bash /srv/galilee/app/deploy/update.sh
set -euo pipefail
cd /srv/galilee/app
source /srv/galilee/venv/bin/activate
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py setup_roles
sudo systemctl restart galilee
python manage.py doctor || true
