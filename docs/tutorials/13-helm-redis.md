# Шаг 13. Перенести Redis под управление Helm

На [шаге 9](09-redis-answer-cache.md) мы развернули Redis через `kubectl apply`. Теперь передадим существующие Deployment и Service релизу Helm `rag-redis` в namespace `rag` кластера `kind-pg`. FastAPI продолжит обращаться к Redis по адресу `rag-redis:6379`.

## 1. Разобрать чарт и проверить шаблон

Чарт находится в `charts/rag-redis`:

| Файл | Назначение |
| --- | --- |
| [Chart.yaml](../../charts/rag-redis/Chart.yaml) | Имя, тип и версия чарта |
| [values.yaml](../../charts/rag-redis/values.yaml) | Число реплик, имя и тег образа |
| [templates/redis.yaml](../../charts/rag-redis/templates/redis.yaml) | Шаблон Deployment и Service |

Взяли [исходный манифест](../../k8s/redis/redis.yaml) и вынесли число реплик и образ в `.Values`. Namespace подставляется из `.Release.Namespace`.

На ВМ из корня репозитория:

```bash
helm lint ./charts/rag-redis
helm template rag-redis ./charts/rag-redis --namespace rag
```

`helm template` печатает YAML локально. При проверке сравнили оба отрендеренных объекта с исходным манифестом целиком. Порядок документов может отличаться. Также проверили, что Helm подставляет другой namespace, число реплик и тег образа при переопределении значений. [Документация helm template](https://helm.sh/docs/helm/helm_template/)

## 2. Передать существующие ресурсы Helm

Перед переносом проверь, что в `rag` ещё нет релиза `rag-redis`, а у Deployment и Service нет метки `app.kubernetes.io/managed-by` и аннотаций `meta.helm.sh/release-name` и `meta.helm.sh/release-namespace`. Команды ниже выводят UID, владельца и счётчик перезапусков для сравнения после установки:

```bash
export KUBECONFIG="$HOME/.kube/pg-kind"
helm list --kube-context kind-pg --namespace rag

redis_state() {
  kubectl --context kind-pg -n rag get deployment/rag-redis service/rag-redis -o json |
    jq -r '.items[] | [.kind, .metadata.uid,
      (.metadata.labels["app.kubernetes.io/managed-by"] // "-"),
      (.metadata.annotations["meta.helm.sh/release-name"] // "-"),
      (.metadata.annotations["meta.helm.sh/release-namespace"] // "-")] | @tsv'
  kubectl --context kind-pg -n rag get pods -l app=rag-redis -o json |
    jq -r '.items[] | [.metadata.name, .metadata.uid,
      .status.containerStatuses[0].restartCount] | @tsv'
}

redis_state
```

Сначала запусти пробную установку с подключением к API кластера:

```bash
helm install rag-redis ./charts/rag-redis \
  --kube-context kind-pg --namespace rag \
  --take-ownership --dry-run=server
```

После `Dry run complete` выполни установку. Флаг `--take-ownership` позволяет Helm взять под управление существующие ресурсы, созданные через `kubectl apply`. На новом стенде без этих ресурсов выполни установку без этого флага. [Документация helm install](https://helm.sh/docs/helm/helm_install/)

```bash
helm install rag-redis ./charts/rag-redis \
  --kube-context kind-pg --namespace rag \
  --take-ownership --wait --timeout 90s
```

## 3. Проверить результат

```bash
helm status rag-redis --kube-context kind-pg --namespace rag
kubectl --context kind-pg -n rag rollout status deployment/rag-redis --timeout=30s
redis_state
kubectl --context kind-pg -n rag exec deploy/rag-redis -- redis-cli -h rag-redis ping
```

На стенде релиз получил статус `deployed` и ревизию `1`. Helm добавил метку владельца и аннотации релиза к Deployment и Service. UID обоих ресурсов и пода совпали до и после установки, счётчик перезапусков пода не изменился. Redis ответил `PONG` через Service.

Для последующих изменений обновляй шаблон или `values.yaml` и применяй их через `helm upgrade`. Команда `helm uninstall rag-redis` удалит управляемые релизом Deployment и Service.
