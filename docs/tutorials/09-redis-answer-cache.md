# Шаг 9. Кэшировать ответы в Redis

> Сборка с тегом `rag-api:redis-v1` и HTTP-проверка ниже относятся к снимку `049e23f`. HTTPS-проверку напрямую из PowerShell можно повторить на снимке `ecc6948`. С текущей версией API пройди [вход и проверку токена](12-fastapi-access-token.md), затем дважды отправь вопрос из браузера и сравни заголовок ответа `X-RAG-Cache` в сетевой вкладке.

После [настройки Ingress](08-traefik-ingress.md) добавляем кэш в FastAPI. Первый запрос вычисляет эмбеддинг, выполняет поиск и вызывает генеративную модель. Повторный запрос с тем же текстом может получить готовый ответ и ссылки из Redis.

Перенос существующего Redis под управление Helm описан в [шаге 13](13-helm-redis.md).

## 1. Развернуть Redis и обновить API

На ВМ из корня репозитория:

```bash
kubectl --context kind-pg apply -f k8s/redis/redis.yaml
kubectl --context kind-pg -n rag rollout status deployment/rag-redis --timeout=120s
kubectl --context kind-pg -n rag exec deploy/rag-redis -- redis-cli ping
```

`PONG` подтверждает, что Redis принимает команды. Используем один экземпляр, внутренний Service `rag-redis:6379` и вытеснение `allkeys-lru`. Сохранение на диск отключено, поэтому после перезапуска кэш заполняется заново.

`Dockerfile` устанавливает `python3-redis`, а Deployment API передаёт `REDIS_URL=redis://rag-redis:6379/0`. Для запуска API с нуля понадобится также `rag-api-config` из [шага 6](06-deploy-fastapi-to-kind.md).

```bash
docker build -t rag-api:redis-v1 . &&
  kind load docker-image rag-api:redis-v1 --name pg &&
  kubectl --context kind-pg apply -f k8s/api/deployment.yaml &&
  kubectl --context kind-pg -n rag rollout status deployment/rag-api --timeout=120s
```

В Redis записываются поля `answer` и `sources` на 300 секунд. Ключ включает версию кэша и корпуса, имена моделей и SHA-256 вопроса. При изменении корпуса, поиска или инструкции генерации меняем соответствующий компонент ключа. Если Redis недоступен, API формирует ответ обычным путём через PostgreSQL и Ollama.

## 2. Проверить MISS и HIT

Дважды отправь одинаковый вопрос. На этапе HTTP мы проверяли с ВМ:

```bash
node_ip=$(docker inspect pg-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}')

for attempt in 1 2; do
  curl -fsS --max-time 180 -D - -o /dev/null \
    "http://$node_ip:30080/api/ask" \
    -H 'Host: rag.test' \
    -H 'Content-Type: application/json' \
    -d '{"question":"Как Prometheus обрабатывает сброс счётчика в rate()?"}' |
    grep -i '^x-rag-cache:'
done
```

После [перехода на HTTPS](10-local-https.md) проверку можно выполнить на Windows с открытым SSH-туннелем на `18443`:

```powershell
$body = @{question = "How does rate() handle counter resets in Prometheus?"} | ConvertTo-Json -Compress
1..2 | ForEach-Object {
    $response = Invoke-WebRequest -Uri "https://rag.test:18443/api/ask" -Method Post -ContentType "application/json" -Body $body
    $response.Headers["X-RAG-Cache"]
}
```

Для нового вопроса ожидаем сначала `MISS`, затем `HIT`. `MISS` означает, что ответ вычислен и записан в кэш. `HIT` означает, что API вернул готовый ответ. `BYPASS` означает, что ответ сформирован без кэша. Если оба запроса дали `HIT`, измени вопрос или дождись истечения TTL.
