# Шаг 15. Разнести приложение и PostgreSQL по двум кластерам kind

После [переноса в Helm](14-helm-migration.md) перенесли приложение в `kind-rag`. PostgreSQL, его оператор и PVC остались в `kind-pg`. FastAPI продолжает использовать базу `rag`, а Keycloak — базу `keycloak` на том же PostgreSQL.

| Контекст | Релизы и инфраструктура |
| --- | --- |
| `kind-rag` | Traefik, Ingress, фронтенд, FastAPI, Redis, Keycloak, загрузчик Prometheus и `rag-postgres-link` |
| `kind-pg` | `rag-postgres` и оператор CloudNativePG |

## 1. Подключить приложение к primary PostgreSQL

Чарт `rag-postgres` настраивает дополнительный Service CNPG `rag-postgres-cross-cluster`. `selectorType: rw` направляет трафик на текущий primary. NodePort `30432` доступен через общую Docker-сеть kind.

Чарт `rag-postgres-link` создаёт в `kind-rag` Service `rag-postgres-remote:5432` и EndpointSlice. EndpointSlice указывает на IP ноды `pg-control-plane` и порт `30432`. FastAPI и Keycloak используют постоянное имя `rag-postgres-remote`.

```bash
export KUBECONFIG="$HOME/.kube/rag-kind:$HOME/.kube/pg-kind"
pg_ip=$(docker inspect pg-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}')

helm upgrade --install rag-postgres ./charts/rag-postgres \
  --kube-context kind-pg --namespace rag --wait --timeout 90s
kubectl --context kind-pg -n rag wait --for=create \
  svc/rag-postgres-cross-cluster --timeout=60s
helm upgrade --install rag-postgres-link ./charts/rag-postgres-link \
  --kube-context kind-rag --namespace rag --set-string nodeAddress="$pg_ip"
```

Если после перезапуска ВМ меняется IP `pg-control-plane`, повтори вычисление `pg_ip` и обновление `rag-postgres-link`.

## 2. Подготовить приложение и переключить Keycloak

Передали Secrets напрямую между Kubernetes API. В исходном кластере CNPG по-прежнему использует `keycloak-db` и `rag-postgres-app`. При смене паролей обнови копии в кластере приложения.

```bash
(
  set -euo pipefail
  for secret in rag-postgres-app keycloak-db keycloak-admin rag-test-tls; do
    kubectl --context kind-pg -n rag get secret "$secret" -o json |
      jq -c '{
        apiVersion: "v1",
        kind: "Secret",
        metadata: {name: .metadata.name, namespace: "rag"},
        type: .type,
        data: (if .metadata.name == "rag-postgres-app"
               then (.data | {username, password})
               else .data end)
      }' |
      kubectl --context kind-rag -n rag create -f -
  done
)
kind load docker-image rag-api:oidc-v1 rag-front:oidc-v1 --name rag
```

Установили Redis, FastAPI, фронтенд и Ingress с `--kube-context kind-rag`. Traefik поставили в `kind-rag` тем же чартом версии `42.4.3` и с тем же [файлом значений](../../k8s/ingress/traefik-values.yaml).

Перед переключением проверили подключение нового API и число строк в `document_chunks`. Затем остановили старый Keycloak, дождались удаления его пода и установили Keycloak в `kind-rag`. Новый под использует прежнюю базу и продолжает обслуживать realm `rag`. После проверки нового маршрута удалили старые релизы приложения и Traefik из `kind-pg`.

## 3. Переключить туннель и проверить

На ВМ узнай IP ноды приложения:

```bash
docker inspect rag-control-plane \
  --format '{{(index .NetworkSettings.Networks "kind").IPAddress}}'
```

На Windows подставь этот IP в прямой SSH-туннель. При переносе это был `172.18.0.2`:

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:18443:172.18.0.2:30443 -R 127.0.0.1:11435:127.0.0.1:11434 lessons@192.168.223.131
```

При переносе запустили SSH на Windows в фоновом режиме. Параметр `-L` ведёт от браузера к Traefik, а `-R` и [мост socat](06-deploy-fastapi-to-kind.md) соединяют API с Ollama на Windows. Оба проброса работают, пока открыта SSH-сессия. Подключение API и Keycloak к PostgreSQL идёт через Docker-сеть kind и от этой сессии не зависит.

```powershell
(Invoke-RestMethod "https://rag.test:18443/auth/realms/rag/.well-known/openid-configuration").issuer
```

Ожидаемый issuer — `https://rag.test:18443/auth/realms/rag`. В [справочнике](https://rag.test:18443/) можно проверить вход и ответ со ссылками. Прямой запрос без токена должен возвращать `401`.

При переносе PVC и все 117 фрагментов PostgreSQL сохранились. Поиск и генерацию с Ollama проверили из пода API в `kind-rag`, а HTTPS и issuer — из Windows.

Выбор релизов и обновление обоих кластеров через Helmfile описаны в [шаге 16](16-helmfile-selectors.md).
