# Шаг 4. Хранить фрагменты и искать их через pgvector

Для этого шага понадобятся три файла `test-output/*.chunks.jsonl` со [шага 2](02-chunk-prometheus-markdown.md) и работающий туннель к `bge-m3` со [шага 3](03-ollama-embeddings.md). Команды выполняются на Linux-ВМ из корня репозитория.

## 1. Подготовить отдельный kind-кластер

Наш `rag` остался стендом для загрузки Markdown. Для PostgreSQL мы создали `pg` на Kubernetes `1.36.4`, который входит в поддерживаемый диапазон CloudNativePG `1.30.x`. Оба кластера используют ресурсы одной ВМ.

Если `pg` ещё не существует, выполни:

```bash
kind create cluster --name pg \
  --image kindest/node:v1.36.4@sha256:099e049362a1526b2db71494e1947aae99bd16290d7c895f2b7ea312e3cbfaed \
  --kubeconfig "$HOME/.kube/pg-kind" --wait 2m
```

```bash
export KUBECONFIG="$HOME/.kube/rag-kind:$HOME/.kube/pg-kind"
kubectl --context kind-pg get nodes
kubectl --context kind-pg get storageclass
```

Ожидаем ноду `pg-control-plane` в состоянии `Ready` и класс хранения `standard`.

## 2. Установить CloudNativePG и создать PostgreSQL

```bash
kubectl --context kind-pg apply --server-side \
  -f https://github.com/cloudnative-pg/cloudnative-pg/releases/download/v1.30.2/cnpg-1.30.2.yaml

kubectl --context kind-pg -n cnpg-system rollout status \
  deployment/cnpg-controller-manager --timeout=180s
kubectl --context kind-pg get crd clusters.postgresql.cnpg.io

kubectl --context kind-pg create namespace rag --dry-run=client -o yaml |
  kubectl --context kind-pg apply -f -
kubectl --context kind-pg apply -f k8s/postgres/cluster.yaml
kubectl --context kind-pg -n rag wait --for=condition=Ready \
  cluster/rag-postgres --timeout=240s
kubectl --context kind-pg -n rag get clusters,pods,pvc,svc
```

CloudNativePG по ресурсу `Cluster` создаёт один экземпляр PostgreSQL, PVC на `1Gi` и сервисы доступа. Временный Pod `initdb` инициализирует базу `rag` и роль `rag`. В конце ждём основной Pod `rag-postgres-1`, PVC в `Bound` и Service `rag-postgres-rw` для подключения к primary. Имя текущего primary видно в выводе `kubectl get clusters`.

Образ в `k8s/postgres/cluster.yaml` содержит библиотеку pgvector. Включить её нужно в самой базе:

```bash
kubectl --context kind-pg -n rag exec -i rag-postgres-1 -c postgres -- \
  psql -U postgres -d rag -v ON_ERROR_STOP=1 --single-transaction \
  -f - -c 'ALTER TABLE public.document_chunks OWNER TO rag;' \
  < db/schema.sql

kubectl --context kind-pg -n rag exec rag-postgres-1 -c postgres -- \
  psql -U postgres -d rag -c '\dx vector' -c '\d+ public.document_chunks'
```

Одна строка `document_chunks` хранит текст, заголовки, ссылку, версию документации, имя модели и `vector(1024)`. Первичный ключ состоит из ссылки и имени модели. Применяем схему с правами `postgres`, чтобы включить расширение, а владельцем таблицы делаем роль `rag` для загрузки данных.

## 3. Загрузить фрагменты с Linux-ВМ

На ВМ нужны `python3-psycopg` и клиент `psql`. Если их нет, установи:

```bash
sudo apt install python3-psycopg postgresql-client
```

В отдельном терминале на ВМ подними проброс PostgreSQL:

```bash
kubectl --context kind-pg -n rag port-forward \
  --address 127.0.0.1 svc/rag-postgres-rw 15432:5432
```

В другом терминале запусти загрузчик:

```bash
PGHOST=127.0.0.1 PGPORT=15432 PGDATABASE=rag PGUSER=rag \
PGPASSWORD="$(kubectl --context kind-pg -n rag get secret rag-postgres-app \
  -o jsonpath='{.data.password}' | base64 --decode)" \
python3 scripts/index_chunks.py test-output/{basics,operators,functions}.chunks.jsonl
```

Пароль берётся из Secret CNPG и передаётся только текущему процессу через `PGPASSWORD`. Скрипт запрашивает эмбеддинги партиями по 16, затем фиксирует все записи в одной транзакции. При повторном запуске `ON CONFLICT` обновит строки с теми же ключами.

Сверь количество строк непосредственно в поде PostgreSQL:

```bash
kubectl --context kind-pg -n rag exec rag-postgres-1 -c postgres -- \
  psql -U postgres -d rag -c '
    SELECT source_file, count(*)
    FROM public.document_chunks
    GROUP BY source_file
    ORDER BY source_file;
  '
```

Ожидаем 22 записи из `basics.md`, 70 из `functions.md` и 25 из `operators.md`.

## 4. Проверить поиск в базе

На нашем стенде `kubectl port-forward` может завершиться, когда клиент PostgreSQL закрывает соединение. Перед новым запуском проверь окно проброса. Если там `lost connection to pod` и процесс завершился, запусти проброс из предыдущего пункта заново.

```bash
PGHOST=127.0.0.1 PGPORT=15432 PGDATABASE=rag PGUSER=rag \
PGPASSWORD="$(kubectl --context kind-pg -n rag get secret rag-postgres-app \
  -o jsonpath='{.data.password}' | base64 --decode)" \
python3 scripts/search_chunks.py "Чем rate() отличается от irate() в Prometheus?"
```

Скрипт получает только вектор вопроса. PostgreSQL вычисляет косинусное расстояние оператором `<=>` и возвращает до шести ближайших фрагментов. В выводе скрипт показывает `1 - distance`, чтобы результат можно было сравнить с прежней косинусной близостью. В нашем прогоне `irate()` занял первое место, а `rate()` — шестое. Дальше эти фрагменты можно [передать генеративной модели](05-fastapi-answers.md).
