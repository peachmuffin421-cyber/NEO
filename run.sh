#!/usr/bin/env bash

# -. Build deps for Python 3.11.9
sudo apt update && sudo apt install -y \
  make build-essential libssl-dev zlib1g-dev \
  libbz2-dev libreadline-dev libsqlite3-dev curl git \
  libncursesw5-dev xz-utils tk-dev libxml2-dev \
  libxmlsec1-dev libffi-dev liblzma-dev

# 0. Install pyenv
curl https://pyenv.run | bash

# 1. Get out of the old .venv first
deactivate

# 2. Make sure you are in the right project
cd ~/Neo/ # One
pwd
ls -d .venv
# should show: .venv

# 3. Delete it
rm -rf .venv
ls -d .venv
# should now say: No such file or directory — good, it's gone

# 4. pyenv for THIS shell only — no bashrc
export PYENV_ROOT="$HOME/.pyenv"
export PATH="$PYENV_ROOT/bin:$PYENV_ROOT/shims:$PATH"

pyenv install -s 3.11.9
pyenv local 3.11.9
python --version # should be 3.11.9

# 5. Make new .venv
python -m venv .venv

# 6. Activate new .venv
source .venv/bin/activate

# 7. Prove it's the new one
which python
# should be: .../aei-seed-backend/.venv/bin/python
python --version

# 8. Reinstall deps
pip install --upgrade pip
pip install -r requirements.txt

# 9. Set Env. Vars.
read -p "TELEGRAM_CHAT_ID: " TELEGRAM_CHAT_ID
read -s -p "TELEGRAM_BOT_TOKEN: " TELEGRAM_BOT_TOKEN
echo ""

cat > .env << EOF
TELEGRAM_BOT_TOKEN=$TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID=$TELEGRAM_CHAT_ID
SYMBOL=BTC-USD
UPDATE_INTERVAL=30
PUSH_ON_SIGNAL=1
PUSH_ON_EXECUTION=1
PUSH_ON_FVG=1
PUSH_ON_CLOSE=1
PUSH_DEDUP_WINDOW_MS=5000
ARC_PROJECTION_HORIZON=30
ARC_PROJECTION_STEP=1
ARC_PROJECTION_DAMPING=0.94
ENABLE_DASHBOARD=0
DASHBOARD_PORT=8080
ENABLE_DASHBOARD_CONTROLS=0
DASHBOARD_TOKEN=
EOF

chmod 600 .env
unset TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID
echo ".env written"

# Launch App...
python3 main.py
