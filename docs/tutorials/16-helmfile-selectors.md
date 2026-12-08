# Шаг 16. Управлять релизами через Helmfile

После [разделения кластеров](15-split-kind-clusters.md) описали девять действующих релизов в [helmfile.yaml](../../helmfile.yaml). Для каждого релиза указали контекст Kubernetes, namespace, чарт и метки. Traefik использует версию чарта `42.4.3`. Зависимости `needs` задают порядок установки, в том числе между двумя кластерами.

## 1. Подготовить окружение на ВМ

На стенде проверили Helmfile `1.8.7`, helm-diff `3.15.16` и Helm `4.3.2`. Helmfile использует плагин `helm-diff` для команд `diff` и `apply`. Сборки и проверочные файлы доступны в официальных релизах. [Helmfile 1.8.7](https://github.com/helmfile/helmfile/releases/tag/v1.8.7) · [helm-diff 3.15.16](https://github.com/databus23/helm-diff/releases/tag/v3.15.16)

Из корня репозитория:

```bash
export KUBECONFIG="$HOME/.kube/rag-kind:$HOME/.kube/pg-kind"
kubectl config get-contexts
helmfile version
helm diff version
helmfile list
helmfile show-dag
```

В начале графа находятся PostgreSQL, Redis, Traefik и загрузчик документации. Межкластерный Service зависит от PostgreSQL, Keycloak использует этот Service, а FastAPI зависит от Keycloak, Redis и маршрута к базе. Фронтенд зависит от API, Ingress — от фронтенда, Keycloak и Traefik.

## 2. Выбирать релизы по меткам

| Метка | Значения |
| --- | --- |
| `component` | `postgres`, `postgres-link`, `redis`, `keycloak`, `api`, `frontend`, `traefik`, `ingress`, `prometheus-docs` |
| `group` | `database` (PostgreSQL и маршрут к нему), `app` (Redis, Keycloak, FastAPI и фронтенд), `edge` (Traefik и Ingress), `ingestion` (загрузчик) |
| `cluster` | `kind-rag`, `kind-pg` |

```bash
helmfile -l component=redis list
helmfile -l component=redis diff
helmfile -l component=redis apply
helmfile -l group=app diff
helmfile -l cluster=kind-pg list
helmfile -l group=database,cluster=kind-rag list
```

Запятая внутри одного селектора означает «и». Последняя команда выбирает только `rag-postgres-link`. Можно использовать встроенное имя `-l name=rag-redis`. По умолчанию точечный запуск охватывает только выбранные релизы. Чтобы включить API и всю цепочку его зависимостей, передай `--include-transitive-needs`. [Селекторы и зависимости Helmfile](https://helmfile.readthedocs.io/en/latest/releases/#selectors-and-needs)

```bash
helmfile -l component=api diff --include-transitive-needs
```

## 3. Проверить весь стенд

```bash
helmfile diff --detailed-exitcode
helmfile apply
```

На работающем стенде `diff` не нашёл изменений. Выборочный `apply` для Redis и общий `apply` сохранили ревизии релизов, UID подов и привязки PVC.

Helmfile получает IP ноды `pg-control-plane` командой `docker inspect` при обработке [значений межкластерного маршрута](../../helmfile-values/postgres-link.yaml.gotmpl). При необходимости адрес можно передать через `RAG_PG_NODE_IP`. Скрипт загрузчика берётся из `scripts/download.py`. Job по умолчанию выключена, и Helmfile не ждёт привязки её PVC до появления пода.

Для нового стенда заранее установи оператор CloudNativePG и подготовь Secrets, локальные образы, учётную запись Keycloak, туннель к Ollama и индекс документации по предыдущим шагам. `needs` задаёт порядок релизов. На пустом стенде перед запуском Keycloak следует отдельно проверить готовность PostgreSQL и применение его `DatabaseRole` и `Database`. Порядок развёртывания и проверок на чистом стенде описан в [шаге 17](17-clean-deployment.md).
