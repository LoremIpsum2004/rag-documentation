# Шаг 10. Включить локальный HTTPS для rag.test

Добавим локальный сертификат, чтобы Windows доверяла HTTPS. По тому же адресу дальше будет доступен Keycloak.

## 1. Выпустить сертификат на Windows

Если `mkcert` ещё не установлен, выполни `winget install -e --id FiloSottile.mkcert` и при необходимости открой новый PowerShell. Затем:

```powershell
$ragTlsDir = Join-Path $env:TEMP "rag-tls"
New-Item -ItemType Directory -Force -Path $ragTlsDir | Out-Null

mkcert -install
mkcert -cert-file "$ragTlsDir\rag.test.pem" -key-file "$ragTlsDir\rag.test-key.pem" rag.test
Get-Item "$ragTlsDir\rag.test.pem", "$ragTlsDir\rag.test-key.pem"

ssh lessons@192.168.223.131 "install -d -m 700 ~/rag-tls"
scp "$ragTlsDir\rag.test.pem" "$ragTlsDir\rag.test-key.pem" lessons@192.168.223.131:rag-tls/
```

`mkcert -install` добавляет на Windows доверие к локальному центру сертификации. На ВМ передаём только сертификат `rag.test` и его ключ. Их каталог находится вне Git-репозитория. Ключ центра сертификации остаётся на Windows.

## 2. Создать TLS Secret и обновить Traefik

На Linux-ВМ:

```bash
chmod 600 "$HOME/rag-tls/rag.test-key.pem"
kubectl --context kind-pg -n rag create secret tls rag-test-tls \
  --cert="$HOME/rag-tls/rag.test.pem" \
  --key="$HOME/rag-tls/rag.test-key.pem"

helm upgrade traefik traefik/traefik \
  --version 42.4.3 \
  --kube-context kind-pg \
  --namespace traefik \
  -f k8s/ingress/traefik-values.yaml

kubectl --context kind-pg -n traefik rollout status deployment/traefik --timeout=180s
kubectl --context kind-pg -n traefik get svc traefik
kubectl --context kind-pg apply -f k8s/ingress/rag-ingress.yaml
```

Traefik установлен на [шаге 8](08-traefik-ingress.md). Теперь его Service должен показать `443:30443/TCP`. Ingress использует точку входа `websecure` и сертификат из Secret `rag-test-tls`. Путь `/` идёт во фронтенд, а `/auth` — в Keycloak после его [развёртывания](11-keycloak-browser-login.md).

## 3. Проверить браузер

Узнай текущий IP ноды на ВМ:

```bash
docker inspect pg-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}'
```

На Windows в файле `C:\Windows\System32\drivers\etc\hosts` должна быть строка `127.0.0.1 rag.test`. Открой прямой SSH-туннель. В примере указан `172.18.0.2`, подставь фактический IP ноды:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18443:172.18.0.2:30443 lessons@192.168.223.131
```

Открой [https://rag.test:18443/](https://rag.test:18443/). Ожидаем страницу без предупреждения о сертификате. Если браузер сообщает о сбросе соединения, сравни назначение SSH-туннеля с текущим IP ноды. На нашем стенде IP изменился после перезапуска ВМ, и обновление команды SSH восстановило доступ.

Если страница работает, но `/api/ask` возвращает `502`, проверь [обратный туннель к Ollama и socat](08-traefik-ingress.md#4-восстановить-доступ-к-ollama-после-перезапуска-вм).
