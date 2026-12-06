# Шаг 7. Развернуть веб-интерфейс PromQL

Этот шаг использует версию до входа через Keycloak. Для повторения команд с тегом `rag-front:dev` возьми снимок `55d8d0e`. Сборка текущего фронтенда описана в [шаге 11](11-keycloak-browser-login.md).

На [шаге 6](06-deploy-fastapi-to-kind.md) мы запустили `rag-api` в `kind-pg`. Теперь добавим страницу с формой, ответом и ссылками на документацию. Фронтенд работает в том же namespace `rag`, что и API.

## 1. Разобрать файлы фронтенда

| Файл | Назначение |
| --- | --- |
| `frontend/index.html` | Страница, стили и JavaScript для отправки вопроса |
| `frontend/nginx.conf` | Раздача HTML и проксирование запроса к FastAPI |
| `frontend/Dockerfile` | Сборка образа Nginx с нашей страницей и конфигурацией |
| `k8s/frontend/frontend.yaml` | Deployment и Service фронтенда в Kubernetes |

JavaScript отправляет JSON с полем `question` на `POST /api/ask`. Браузер использует тот же адрес, с которого открыл страницу. Nginx передаёт запрос на `http://rag-api:8000/ask`. Имя `rag-api` разрешается в кластере через Kubernetes DNS. Из ответа страница показывает поле `answer` и список `sources`. Номера в тексте соответствуют номерам ссылок на исходные строки Markdown.

## 2. Собрать, проверить и загрузить образ

На Linux-ВМ из корня репозитория выполни:

```bash
docker build -t rag-front:dev ./frontend &&
  docker run --rm --add-host rag-api:127.0.0.1 rag-front:dev nginx -t &&
  kind load docker-image rag-front:dev --name pg
```

Каталог `./frontend` — контекст сборки. В Dockerfile исходный файл называется `nginx.conf`, а в контейнер он копируется как `/etc/nginx/conf.d/default.conf`. Если Docker сообщает `/default.conf: not found`, сверь имя слева в `COPY` с именем файла внутри контекста.

`nginx -t` проверяет конфигурацию. Временная запись `--add-host` помогает разрешить имя `rag-api` вне Kubernetes. Доступ к API проверим уже после развёртывания.

## 3. Запустить фронтенд в Kubernetes

```bash
export KUBECONFIG="$HOME/.kube/rag-kind:$HOME/.kube/pg-kind"

kubectl --context kind-pg apply -f k8s/frontend/frontend.yaml
kubectl --context kind-pg -n rag rollout status deployment/rag-front --timeout=120s
kubectl --context kind-pg -n rag get deployments,svc
```

У `rag-front` ожидаем `1/1` готовых реплик. Service связывает порт `80` со слушателем Nginx в поде. Проверка готовности запрашивает `/`, то есть загрузку страницы.

## 4. Открыть страницу до настройки Ingress

Для первой проверки на ВМ подними проброс и оставь терминал открытым:

```bash
kubectl --context kind-pg -n rag port-forward \
  --address 127.0.0.1 svc/rag-front 18080:80
```

В другом терминале на ВМ можно проверить страницу и отправку вопроса:

```bash
curl -fsS http://127.0.0.1:18080/ | grep '<title>'
curl -fsS --max-time 180 http://127.0.0.1:18080/api/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Чем rate() отличается от irate() в Prometheus?"}'
```

Чтобы открыть эту же страницу на Windows, запусти в отдельном PowerShell:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18080:127.0.0.1:18080 lessons@192.168.223.131
```

Открой в браузере [http://127.0.0.1:18080/](http://127.0.0.1:18080/) и отправь вопрос через форму. Ожидаем ответ и две кликабельные ссылки на разделы `rate()` и `irate()`. Для генерации должны работать Ollama на Windows, [обратный туннель](03-ollama-embeddings.md) и [socat на ВМ](06-deploy-fastapi-to-kind.md).

На [следующем шаге](08-traefik-ingress.md) дадим странице адрес `rag.test`. Запросы будут входить через Traefik и NodePort.
