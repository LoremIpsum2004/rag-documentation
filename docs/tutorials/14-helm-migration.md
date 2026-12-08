# Шаг 14. Перенести остальные компоненты под управление Helm

> Здесь описано размещение на момент первого переноса в Helm. Текущая топология и межкластерный маршрут к PostgreSQL описаны в [шаге 15](15-split-kind-clusters.md).

После [переноса Redis](13-helm-redis.md) добавили чарты для остальных манифестов проекта. Сохранили имена ресурсов и точки подключения. Исходные YAML в `k8s/` можно использовать для сравнения с предыдущими шагами. Обновления перенесённых ресурсов выполняем через Helm.

| Контекст | Релиз в namespace `rag` | Ресурсы |
| --- | --- | --- |
| `kind-pg` | `rag-postgres` | CloudNativePG Cluster, DatabaseRole и Database для Keycloak |
| `kind-pg` | `rag-keycloak` | Deployment и Service Keycloak |
| `kind-pg` | `rag-redis` | Deployment и Service Redis |
| `kind-pg` | `rag-api` | Deployment, Service и ConfigMap с адресом Ollama |
| `kind-pg` | `rag-frontend` | Deployment и Service Nginx |
| `kind-pg` | `rag-ingress` | Ingress для `/` и `/auth` |
| `kind-rag` | `rag-prometheus-docs` | PVC, ConfigMap со скриптом и опциональная Job |

Traefik уже установлен отдельным релизом с [файлом значений](../../k8s/ingress/traefik-values.yaml). CloudNativePG создаёт под и PVC PostgreSQL по объекту `Cluster`. Установленный оператор CloudNativePG и его CRD остаются инфраструктурой кластера. На новом кластере оператор можно поставить официальным чартом `cnpg/cloudnative-pg` версии `0.29.2`, которая соответствует оператору `1.30.2`. [Официальный чарт CloudNativePG](https://cloudnative-pg.io/charts/)

## 1. Проверить чарты

На ВМ из корня репозитория:

```bash
export KUBECONFIG="$HOME/.kube/rag-kind:$HOME/.kube/pg-kind"

for release in rag-postgres rag-keycloak rag-redis rag-api rag-frontend rag-ingress; do
  helm lint "./charts/$release" || break
done
helm lint ./charts/rag-prometheus-docs \
  --set-file downloadScript=scripts/download.py
```

Для сравнения отдельного релиза с прежним YAML используй `helm template`:

```bash
helm template rag-api ./charts/rag-api --namespace rag
helm template rag-prometheus-docs ./charts/rag-prometheus-docs --namespace rag \
  --set-file downloadScript=scripts/download.py
```

`--set-file` загружает в ConfigMap канонический `scripts/download.py`. Передавай этот аргумент при установке и обновлении чарта документации. По умолчанию `job.enabled=false`, поэтому обычный рендер выводит PVC и ConfigMap.

## 2. Передать существующие ресурсы Helm

Перед выполнением команд проверь, что релизов с этими именами ещё нет и что ни одним ресурсом чарта не управляет другой релиз. На нашем стенде для каждого чарта прошли `helm install --dry-run=server --take-ownership` и серверную проверку отрендеренного YAML. Пример для API:

```bash
helm install rag-api ./charts/rag-api --kube-context kind-pg --namespace rag \
  --take-ownership --dry-run=server
```

Для переноса текущего стенда после успешной проверки использовали:

```bash
(
  set -e
  for release in rag-postgres rag-keycloak rag-api rag-frontend rag-ingress; do
    helm install "$release" "./charts/$release" \
      --kube-context kind-pg --namespace rag \
      --take-ownership --wait --timeout 90s
  done
  helm install rag-prometheus-docs ./charts/rag-prometheus-docs \
    --kube-context kind-rag --namespace rag \
    --take-ownership --wait --timeout 90s \
    --set-file downloadScript=scripts/download.py
)
```

На новом стенде Helm создаст ресурсы без `--take-ownership`. До установки PostgreSQL нужны оператор, CRD и Secret `keycloak-db` из [шага 11](11-keycloak-browser-login.md). Перед запуском Keycloak дождись здорового `rag-postgres` и статуса `Applied` у роли и базы Keycloak. Для Keycloak также нужен `keycloak-admin`, а для Ingress — `rag-test-tls` из [шага 10](10-local-https.md). CNPG создаёт `rag-postgres-app` для API. Локальные образы API и фронтенда нужно загрузить в kind. Настройка realm, туннели Ollama, SQL-схема и индексация выполняются по соответствующим предыдущим шагам.

На новом стенде PVC документации использует `WaitForFirstConsumer`. Включи Job при первой установке или установи чарт без `--wait`, чтобы свободный PVC мог оставаться в `Pending` до появления пода загрузки.

## 3. Проверить релизы и запустить загрузку при необходимости

```bash
helm list --kube-context kind-pg -A
helm list --kube-context kind-rag -A
kubectl --context kind-pg -n rag get pods,ingress,clusters,databases,databaseroles
kubectl --context kind-rag -n rag get pvc,job
```

При переносе UID Deployment, Service, подов и PVC сохранились, PostgreSQL по-прежнему содержал 117 фрагментов, а Job не запускалась. По HTTPS открылись фронтенд и OIDC discovery. Запрос `POST /api/ask` без токена вернул `401`.

Для обновления используй `helm upgrade` с тем же именем релиза. Чтобы запустить загрузку по запросу, включи Job и укажи уникальное имя для этого запуска. Имя нужно менять при повторном запуске, потому что шаблон пода существующей Job неизменяем.

```bash
helm upgrade rag-prometheus-docs ./charts/rag-prometheus-docs \
  --kube-context kind-rag --namespace rag \
  --set-file downloadScript=scripts/download.py \
  --set job.enabled=true --set-string job.name=prometheus-docs-download-v5

kubectl --context kind-rag -n rag wait --for=condition=Complete \
  job/prometheus-docs-download-v5 --timeout=180s
kubectl --context kind-rag -n rag logs job/prometheus-docs-download-v5
```

PVC документации и объекты CNPG помечены `helm.sh/resource-policy: keep`. При удалении релиза эти объекты нужно учитывать отдельно. Один и тот же объект должен обновляться через свой Helm-релиз.
