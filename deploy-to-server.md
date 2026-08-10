# Deploy to /var/www/infinet.services/templater

Run these from your **local machine** (replace `user` and `host` with your SSH details).

## 1. Sync files to server

```bash
cd /Users/amirov/Desktop/contract
rsync -avz --exclude 'venv' --exclude '__pycache__' --exclude '.env' --exclude 'uploads/*' --exclude 'outputs/*' . user@your-server:/var/www/infinet.services/templater/
```

Or with `scp` (copy the whole folder then clean on server):

```bash
cd /Users/amirov/Desktop/contract
scp -r app.py ai_detector.py replacement.py requirements.txt templates static wsgi.py deploy-to-server.md .env.example user@your-server:/var/www/infinet.services/templater/
```

## 2. On the server: create `.env` with API keys

SSH into the server, then:

```bash
cd /var/www/infinet.services/templater
nano .env
```

Paste (replace with your keys if different):

```
OPENAI_API_KEY=sk-proj-...
```

Save (Ctrl+O, Enter, Ctrl+X).

## 3. On the server: venv and restart

```bash
cd /var/www/infinet.services/templater
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
# Restart your app (gunicorn/uWSGI/systemd — use the command you normally use)
sudo systemctl restart templater
# or: pkill -f gunicorn; gunicorn -w 4 -b 127.0.0.1:5000 wsgi:app
```

Done. The app will read keys from `.env`; do not commit `.env` to git.
