# Шаг 6. Развернуть FastAPI в kind

Этот шаг использует версию до Redis. Для повторения команд с тегом `rag-api:dev` возьми снимок `55d8d0e`. Сборка текущего API с Redis описана в [шаге 9](09-redis-answer-cache.md).

На [предыдущем шаге](05-fastapi-answers.md) API работал из оболочки ВМ. Теперь запустим его в Kubernetes. API и PostgreSQL будут в `kind-pg` и namespace `rag`, а Ollama останется на Windows. Понадобятся заполненная таблица `document_chunks` и обе модели в Ollama.

## 1. Собрать образ и загрузить в kind

Из корня репозитория на Linux-ВМ выполни:

```bash
docker build -t rag-api:dev .
docker run --rm rag-api:dev python3 -B -c \
  'from app.main import app; print(app.title); print(sorted(r.path for r in app.routes if r.path in {"/ask", "/healthz"}))'
kind load docker-image rag-api:dev --name pg
```

`Dockerfile` устанавливает зависимости и копирует код API и скриптов. Проверочная команда импортирует приложение и печатает зарегистрированные маршруты. Соединение с базой открывается при старте Uvicorn, поэтому для проверки импорта проброс базы не нужен. `kind load` копирует образ во внутреннее хранилище ноды. Deployment использует `imagePullPolicy: Never` и ожидает, что образ там уже есть.

## 2. Сделать Ollama доступной поду

Внутри пода `127.0.0.1` указывает на сам под. Вход обратного SSH-туннеля `127.0.0.1:11435` находится в сетевом пространстве самой ВМ. Мы соединяем их через адрес Docker-моста, к которому подключена нода kind.

Убедись, что SSH-туннель со [шага 3](03-ollama-embeddings.md) активен. Затем на ВМ установи и запусти `socat`:

```bash
sudo apt install socat
kind_gateway=$(docker inspect pg-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").Gateway}}')
printf 'Шлюз Docker-моста: %s\n' "$kind_gateway"
socat "TCP4-LISTEN:11436,bind=$kind_gateway,reuseaddr,fork" \
  TCP4:127.0.0.1:11435
```

На нашем стенде шлюз — `172.18.0.1`. `socat` слушает порт `11436` на этом адресе и пересылает соединения во вход SSH-туннеля. Оставь окно с `socat` открытым на время проверки.

## 3. Подключить конфигурацию и запустить API

В другом терминале на ВМ, из корня репозитория:

```bash
kind_gateway=$(docker inspect pg-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").Gateway}}')

kubectl --context kind-pg -n rag create configmap rag-api-config \
  --from-literal="OLLAMA_URL=http://$kind_gateway:11436" \
  --dry-run=client -o yaml |
  kubectl --context kind-pg apply -f -

kubectl --context kind-pg apply -f k8s/api/
kubectl --context kind-pg -n rag rollout status deployment/rag-api --timeout=120s
kubectl --context kind-pg -n rag get deployment rag-api
kubectl --context kind-pg -n rag get svc rag-api
```

В Deployment адрес Ollama берётся из ConfigMap `rag-api-config`. Для PostgreSQL приложение использует `PGHOST=rag-postgres-rw` и учётные данные из Secret CNPG `rag-postgres-app`. Они находятся в том же namespace. Проброс PostgreSQL на порту `15432` для пода не нужен. Готовность пода проверяется по `/healthz` после запуска FastAPI и подключения к базе.

Проверь доступность Ollama прямо из пода:

```bash
kubectl --context kind-pg -n rag exec deploy/rag-api -- \
  python3 -c 'import os; from urllib.request import urlopen; print(urlopen(os.environ["OLLAMA_URL"] + "/api/version", timeout=5).read().decode())'
```

Ожидаем JSON с версией Ollama. Если адрес моста меняется, обнови ConfigMap и перезапусти Deployment, чтобы новый Pod получил переменную окружения:

```bash
kubectl --context kind-pg -n rag rollout restart deployment/rag-api
kubectl --context kind-pg -n rag rollout status deployment/rag-api --timeout=120s
```

## 4. Вызвать API через Service

Подними проброс только для HTTP API и оставь его в отдельном терминале:

```bash
kubectl --context kind-pg -n rag port-forward \
  --address 127.0.0.1 svc/rag-api 18000:8000
```

В другом терминале отправь один из [проверочных вопросов](../answer-checks.md):

```bash
curl -fsS --max-time 180 http://127.0.0.1:18000/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"Чем rate() отличается от irate() в Prometheus?"}'
```

В ответе должны быть поля `answer` и `sources` со ссылками на обе функции. Такой запрос проверяет цепочку целиком: оболочка ВМ → Service `rag-api` → Pod FastAPI → PostgreSQL и Ollama → ответ клиенту. Для стенда сохраняем три разные точки доступа: `11435` — SSH-туннель на ВМ, `11436` — вход в него со стороны Docker-моста, `18000` — локальный доступ к API через Service.
