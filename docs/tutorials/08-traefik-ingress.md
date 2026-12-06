# Шаг 8. Настроить вход через Traefik Ingress

HTTP-маршрут на этом шаге проверяли со снимком `55d8d0e`. Настройка текущего маршрута через `websecure` описана в [шаге 10](10-local-https.md).

На [предыдущем шаге](07-deploy-web-frontend.md) мы проверили страницу через проброс Service `rag-front`. Теперь хотим открывать её по имени `rag.test` через Ingress. Traefik читает правило Ingress и направляет HTTP-запросы в `rag-front:80`. Nginx внутри фронтенда по-прежнему отвечает за проксирование `/api/ask` в FastAPI.

## 1. Установить Helm и Traefik

На Linux-ВМ проверь `helm version`. Если Helm ещё не установлен, на нашем стенде с Linux amd64 использовали Helm `v4.3.2`:

```bash
(
  set -e
  cd "$(mktemp -d)"
  curl -fsSLO https://get.helm.sh/helm-v4.3.2-linux-amd64.tar.gz
  curl -fsSLO https://get.helm.sh/helm-v4.3.2-linux-amd64.tar.gz.sha256sum
  sha256sum -c helm-v4.3.2-linux-amd64.tar.gz.sha256sum
  tar -xzf helm-v4.3.2-linux-amd64.tar.gz
  sudo install -m 0755 linux-amd64/helm /usr/local/bin/helm
)
helm version
```

Затем из корня репозитория установи контроллер в `kind-pg`:

```bash
export KUBECONFIG="$HOME/.kube/rag-kind:$HOME/.kube/pg-kind"

helm repo add traefik https://traefik.github.io/charts
helm repo update traefik
helm upgrade --install traefik traefik/traefik \
  --version 42.4.3 \
  --kube-context kind-pg \
  --namespace traefik --create-namespace \
  -f k8s/ingress/traefik-values.yaml

kubectl --context kind-pg -n traefik rollout status deployment/traefik --timeout=180s
kubectl --context kind-pg -n traefik get svc traefik
kubectl --context kind-pg get ingressclass
```

Ожидаем класс `traefik` и Service типа `NodePort` с HTTP-портом `80:30080/TCP`. В выбранной версии Helm-чарта тип Service задаёт `service.spec.type`, а конкретный NodePort — `ports.web.nodePort`. Ошибка схемы `additional properties 'type' not allowed` означает, что `type` оказался прямо внутри `service`.

## 2. Применить правило и проверить маршрут с ВМ

```bash
kubectl --context kind-pg apply -f k8s/ingress/rag-ingress.yaml
kubectl --context kind-pg -n rag get ingress

node_ip=$(docker inspect pg-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}')
printf 'IP ноды pg: %s\n' "$node_ip"

curl -fsS -H 'Host: rag.test' "http://$node_ip:30080/" | grep '<title>'
curl -fsS --max-time 180 "http://$node_ip:30080/api/ask" \
  -H 'Host: rag.test' \
  -H 'Content-Type: application/json' \
  -d '{"question":"Чем rate() отличается от irate() в Prometheus?"}'
```

В правиле указан `ingressClassName: traefik`, имя `rag.test` и путь `/` с типом `Prefix`. Поэтому и страница, и `/api/ask` идут в Service `rag-front`. Заголовок `Host` нужен, потому что запрос отправляется на IP ноды. Пустая колонка `ADDRESS` у Ingress ожидаема в нашей конфигурации с NodePort. Фактическую доступность подтверждают ответы `curl`.

## 3. Открыть rag.test на Windows

В PowerShell открой прямой SSH-туннель на NodePort. В примере нода `pg-control-plane` имеет адрес `172.18.0.3`. Подставь адрес из предыдущего шага, если он отличается:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18081:172.18.0.3:30080 lessons@192.168.223.131
```

Открой `C:\Windows\System32\drivers\etc\hosts` в редакторе от имени администратора и добавь строку:

```text
127.0.0.1 rag.test
```

Перейди на [http://rag.test:18081/](http://rag.test:18081/) и отправь вопрос. Браузер добавит `rag.test` в HTTP-заголовок `Host`, а SSH передаст соединение на NodePort Traefik. Для этого маршрута `kubectl port-forward` не требуется.

## 4. Восстановить доступ к Ollama после перезапуска ВМ

Если страница открывается, а `/api/ask` возвращает `502`, проверь цепочку от FastAPI к Ollama. В нашем прогоне после перезапуска ВМ Kubernetes-поды восстановились, а временные SSH-туннель и процесс `socat` перестали слушать свои порты.

Убедись, что Ollama запущена на Windows. Затем восстанови [обратный SSH-туннель](03-ollama-embeddings.md) к порту `11435` и запусти [socat на адресе Docker-моста](06-deploy-fastapi-to-kind.md) для порта `11436`. На ВМ можно проверить оба слушателя, а затем доступ из пода:

```bash
ss -ltn '( sport = :11435 or sport = :11436 )'
kubectl --context kind-pg -n rag exec deploy/rag-api -- \
  python3 -c 'import os; from urllib.request import urlopen; print(urlopen(os.environ["OLLAMA_URL"] + "/api/version", timeout=5).read().decode())'
```

Если под видит версию Ollama, повтори вопрос через `rag.test`. Для браузера также нужно заново открыть прямой SSH-туннель на порт `18081`, если он завершился. Два SSH-туннеля решают разные задачи: прямой ведёт от браузера к Traefik, обратный — от FastAPI к Ollama.
