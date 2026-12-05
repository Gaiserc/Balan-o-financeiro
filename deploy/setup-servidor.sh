#!/usr/bin/env bash
# Configura o servidor Ubuntu (Oracle Cloud ARM64) do zero: Docker, firewall, codigo, .env e containers.
# Uso (no servidor, via SSH):
#   curl -fsSL https://raw.githubusercontent.com/Gaiserc/Balan-o-financeiro/main/deploy/setup-servidor.sh | bash
# Pode ser executado de novo a qualquer momento: ele so atualiza o que faltar.
set -euo pipefail

REPO_URL="https://github.com/Gaiserc/Balan-o-financeiro.git"
APP_DIR="$HOME/Balan-o-financeiro"
DOMINIO="147-15-39-52.sslip.io"

say() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }

# 1) Docker -----------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  say "Instalando Docker"
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo usermod -aG docker "$USER" || true
# na primeira execucao o grupo "docker" ainda nao vale nesta sessao: usa sudo
if docker info >/dev/null 2>&1; then DOCKER="docker"; else DOCKER="sudo docker"; fi

# 2) Firewall do Ubuntu (portas 80 e 443) -----------------------------------
say "Liberando portas 80 e 443 no firewall do Ubuntu"
for porta in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$porta" -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 1 -p tcp --dport "$porta" -j ACCEPT
done
if ! dpkg -s iptables-persistent >/dev/null 2>&1; then
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent >/dev/null
fi
sudo netfilter-persistent save >/dev/null

# 3) Codigo -----------------------------------------------------------------
say "Baixando o codigo"
if ! command -v git >/dev/null 2>&1; then sudo apt-get install -y git >/dev/null; fi
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only
else
  git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
mkdir -p data

# 4) .env (segredos) --------------------------------------------------------
if [ ! -f .env ]; then
  say "Criando .env"
  gerar() { python3 -c "import secrets; print(secrets.token_urlsafe($1))"; }
  APP_USER_VAL="erick"
  APP_PASS_VAL="$(gerar 12)"
  JWT_VAL="$(gerar 48)"
  cat > .env <<EOF
APP_USER=$APP_USER_VAL
APP_PASSWORD=$APP_PASS_VAL
JWT_SECRET=$JWT_VAL
EOF
  chmod 600 .env
  SENHA_GERADA="$APP_PASS_VAL"
else
  say ".env ja existe: mantido"
  SENHA_GERADA=""
fi

# 5) Chave de deploy para o GitHub Actions (SSH) ----------------------------
CHAVE="$HOME/.ssh/github_deploy"
CHAVE_NOVA=""
if [ ! -f "$CHAVE" ]; then
  say "Gerando chave SSH de deploy"
  mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
  ssh-keygen -t ed25519 -N "" -C "github-actions-deploy" -f "$CHAVE" >/dev/null
  cat "$CHAVE.pub" >> "$HOME/.ssh/authorized_keys"
  chmod 600 "$HOME/.ssh/authorized_keys"
  CHAVE_NOVA="sim"
fi

# 6) Sobe os containers -----------------------------------------------------
say "Subindo containers (a primeira vez demora alguns minutos)"
$DOCKER compose up -d --build

say "Aguardando a API ficar saudavel"
for _ in $(seq 1 30); do
  estado="$($DOCKER inspect -f '{{.State.Health.Status}}' balanco-app 2>/dev/null || echo starting)"
  [ "$estado" = "healthy" ] && break
  sleep 3
done
echo "Estado da API: $estado"

IP_PUBLICO="$(curl -fsS https://api.ipify.org || echo '?')"

cat <<EOF

=====================================================================
 PRONTO!  Acesse: https://$DOMINIO
 (o 1o acesso pode levar ~30s enquanto o certificado HTTPS e emitido)

 IP publico desta maquina: $IP_PUBLICO   (o dominio acima aponta para 147.15.39.52)
EOF

if [ -n "$SENHA_GERADA" ]; then
cat <<EOF

 LOGIN DO APP
   usuario: erick
   senha:   $SENHA_GERADA      <- anote! (fica em $APP_DIR/.env)
EOF
fi

if [ -n "$CHAVE_NOVA" ]; then
cat <<EOF

 DEPLOY AUTOMATICO PELO GITHUB (crie 3 secrets em
 GitHub > Settings > Secrets and variables > Actions):
   SSH_HOST = $IP_PUBLICO
   SSH_USER = $USER
   SSH_KEY  = (copie TUDO abaixo, incluindo as linhas BEGIN/END)

$(cat "$CHAVE")
EOF
fi

cat <<EOF

 LEMBRETE: no painel da Oracle (Networking > VCN > Security List) as portas
 TCP 80 e 443 precisam estar liberadas para 0.0.0.0/0.
=====================================================================
EOF
