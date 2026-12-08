# Шаг 17. Проверить развёртывание на чистом стенде

Развернули два новых кластера kind рядом с остановленным рабочим стендом. Для тестовой пары использовали отдельный kubeconfig и те же имена контекстов, которые ожидает [Helmfile](16-helmfile-selectors.md). Контейнеры тестовых нод назывались `rag-clean-control-plane` и `pg-clean-control-plane`.

## 1. Подготовить базу

В чистом `kind-pg` установи официальный чарт оператора CloudNativePG `0.29.2`. Создай namespace `rag` и Secret `keycloak-db` по [шагу 11](11-keycloak-browser-login.md). Затем установи только базу и дождись роли и базы Keycloak:

```bash
helmfile -l component=postgres apply
kubectl --context kind-pg -n rag wait \
  --for=jsonpath='{.status.readyInstances}'=1 cluster/rag-postgres --timeout=300s
kubectl --context kind-pg -n rag wait \
  --for=jsonpath='{.status.applied}'=true \
  databaserole/keycloak database/keycloak --timeout=180s

kubectl --context kind-pg -n rag exec -i rag-postgres-1 -c postgres -- \
  psql -U postgres -d rag -v ON_ERROR_STOP=1 --single-transaction \
  -f - -c 'ALTER TABLE public.document_chunks OWNER TO rag;' < db/schema.sql
```

Укажи IP тестовой ноды, чтобы EndpointSlice в кластере приложения направлял запросы на нужную базу:

```bash
export RAG_PG_NODE_IP=$(docker inspect pg-clean-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}')
helmfile -l component=postgres-link apply
```

## 2. Развернуть приложение

Из чистого `kind-pg` перенеси учётные данные `rag-postgres-app` и `keycloak-db` в namespace `rag` чистого `kind-rag`. Для копирования используй конвейер из [шага 15](15-split-kind-clusters.md), ограничив список двумя Secrets. `keycloak-admin` и `rag-test-tls` создай отдельно в `kind-rag` по [шагам про Keycloak](11-keycloak-browser-login.md) и [TLS](10-local-https.md), указав контекст `kind-rag`.

```bash
kind load docker-image rag-api:oidc-v1 rag-front:oidc-v1 --name rag-clean
helmfile apply
kubectl --context kind-rag -n rag get pods,ingress
```

Keycloak использует пустую базу. Импортируй `k8s/keycloak/realm-rag.json` и создай пользователя для проверки. Импорт создаёт публичный клиент с PKCE и mapper `rag-api-audience`. Для браузера направь прямой SSH-туннель на IP `rag-clean-control-plane`. Восстанови обратный туннель Ollama и мост `socat` по [шагу 15](15-split-kind-clusters.md).

## 3. Заполнить пустой индекс

Из корня проекта запусти Job через селектор:

```bash
helmfile -l component=prometheus-docs apply \
  --set job.enabled=true --set job.name=prometheus-docs-download-clean
kubectl --context kind-rag -n rag wait --for=condition=Complete \
  job/prometheus-docs-download-clean --timeout=180s
kubectl --context kind-rag -n rag logs job/prometheus-docs-download-clean
```

Забери файлы с PVC `prometheus-docs`. На этом стенде использовали путь HostPath на ноде kind:

```bash
validation_dir=$(mktemp -d "$HOME/rag-clean-validation.XXXXXX")
pv=$(kubectl --context kind-rag -n rag get pvc prometheus-docs \
  -o jsonpath='{.spec.volumeName}')
pv_path=$(kubectl --context kind-rag get pv "$pv" \
  -o jsonpath='{.spec.hostPath.path}')

docker exec rag-clean-control-plane tar -C "$pv_path" -cf - prometheus |
  tar -xf - -C "$validation_dir"

docs_dir="$validation_dir/prometheus/v3.13.6"
jq -r '.documents[].file' "$docs_dir/manifest.json" |
  while IFS= read -r file; do
    python3 scripts/chunk_markdown.py "$docs_dir/$file" \
      > "$validation_dir/${file%.md}.chunks.jsonl" || exit
  done
wc -l "$validation_dir/"*.chunks.jsonl
```

На ВМ сохрани указанные параметры только в подпроцессе. Скрипт использует обратный туннель `127.0.0.1:11435` для эмбеддингов и NodePort `30432` для PostgreSQL.

```bash
(
  set -euo pipefail
  export PGHOST="$RAG_PG_NODE_IP" PGPORT=30432 PGUSER=rag PGDATABASE=rag
  PGPASSWORD=$(kubectl --context kind-rag -n rag get secret rag-postgres-app \
    -o jsonpath='{.data.password}' | base64 --decode)
  export PGPASSWORD

  python3 scripts/index_chunks.py "$validation_dir/"*.chunks.jsonl
  psql -Atc 'SELECT count(*) FROM public.document_chunks;'
)
helmfile -l component=prometheus-docs apply
```

Ожидаем `191` строку для текущего набора из шести страниц. Первый прогон на трёх страницах дал `117` строк. Последний `apply` возвращает `job.enabled=false` и удаляет завершённую Job. Скачанные файлы остаются в PVC.

## 4. Проверить доступ и кэш

Проверь вход через Keycloak, ответ `200` и ссылки на источники. Повтори тот же вопрос в течение пяти минут. Первый запрос должен дать `X-RAG-Cache: MISS`, второй — `HIT`. Запрос без токена должен вернуть `401`.

Во время чистого прогона 20-гигабайтный системный диск заполнился из-за одновременного хранения двух пар нод. Добавили отдельный диск Docker и перенесли туда `/var/lib/docker`, сохранив Kubernetes-тома. После старта Docker все четыре ноды запустились одновременно. Проверили рабочий PostgreSQL и снова остановили рабочую пару, чтобы закончить тест на чистых кластерах. Релиз Keycloak, прерванный нехваткой места и таймаутами, восстановили через `helmfile -l component=keycloak sync`, затем повторили общий `helmfile apply`.
