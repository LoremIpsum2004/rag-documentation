# Шаг 1. Скачать документацию Prometheus

По тегу `v3.13.6` из официального репозитория Prometheus скачиваются шесть страниц о PromQL и API. В корпус входят `basics.md`, `operators.md`, `functions.md`, `examples.md`, `api.md` и `remote_read_api.md`. Рядом сохраняется `manifest.json`. В манифесте указаны версия источника, ссылки на оригиналы и SHA-256 каждого файла.

Все команды выполняются на Linux-ВМ из корня репозитория. Для локальной проверки нужен Python 3, для проверки в Kubernetes — запущенный kind-кластер и доступ к нему через `kubectl`.

## 1. Запустить загрузчик на ВМ

```bash
python3 scripts/download.py ./test-output
ls -l ./test-output/prometheus/v3.13.6/
cat ./test-output/prometheus/v3.13.6/manifest.json
```

Аргумент `./test-output` задаёт каталог назначения. Скрипт добавляет к нему имена источника и версии. Он получает файлы из списка `PAGES` по HTTPS, проверяет, что ответ каждого запроса содержит текст, и рассчитывает SHA-256 по исходным байтам. Затем записывает Markdown и манифест. Этот же скрипт запускается в Kubernetes с каталогом назначения `/data`.

## 2. Проверить кластер и создать PVC

Если kubeconfig кластера сохранён в отдельном файле, укажи его в текущей оболочке:

```bash
export KUBECONFIG="$HOME/.kube/rag-kind"
kubectl config current-context
kubectl get nodes
kubectl get storageclass
```

На учебном стенде ожидаем контекст `kind-rag`, одну ноду `rag-control-plane` в статусе `Ready` и StorageClass `standard`. Если используется другой путь к kubeconfig, подставь его в первую команду.

```bash
kubectl create namespace rag --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f k8s/prometheus/prometheus-docs-pvc.yaml
kubectl get pvc -n rag
```

PVC `prometheus-docs` запрашивает `128Mi` в классе `standard`. У этого класса включён `WaitForFirstConsumer`, поэтому новый PVC обычно остаётся в `Pending` до появления пода-потребителя. Затем планировщик выбирает ноду, а `local-path-provisioner` создаёт каталог на ней и регистрирует PV. В этом стенде `128Mi` — заявленная ёмкость PV. Каталог использует свободное место на диске ноды без отдельной квоты.

## 3. Передать скрипт в контейнер и запустить Job

```bash
kubectl create configmap prometheus-docs-script -n rag \
  --from-file=download.py=scripts/download.py --dry-run=client -o yaml |
  kubectl apply -f -

kubectl apply -f k8s/prometheus/prometheus-docs-job.yaml
kubectl wait -n rag --for=condition=complete \
  job/prometheus-docs-download-v4 --timeout=180s
kubectl logs -n rag job/prometheus-docs-download-v4
```

Job использует образ `python:3.13-slim`. Команда `kubectl create configmap` берёт текст файла `scripts/download.py` из репозитория, а `apply` сохраняет его в кластере под ключом `download.py`. При запуске Pod Kubernetes монтирует этот ключ как файл `/scripts/download.py`. Другой том, подключённый из PVC, доступен внутри контейнера по пути `/data`. Поэтому команда `python /scripts/download.py /data` читает код из ConfigMap и пишет результат на постоянный том.

Ожидаем сообщение `Saved 6 documents and manifest to /data/prometheus/v3.13.6`. При первом запуске скачивание образа может занять время. Команда `kubectl get jobs,pods,pvc -n rag` покажет состояние Job, Pod и PVC. После успеха ожидаем `Complete`, `Completed` и `Bound` соответственно.

## 4. Проверить данные и повторить запуск

В kind нода `rag-control-plane` — Docker-контейнер. Следующие команды берут путь из PV и считают SHA-256 непосредственно по сохранённым файлам:

```bash
pv=$(kubectl get pvc prometheus-docs -n rag -o jsonpath='{.spec.volumeName}')
pv_path=$(kubectl get pv "$pv" -o jsonpath='{.spec.hostPath.path}')

docker exec rag-control-plane sh -c '
  cd "$1/prometheus/v3.13.6" &&
  ls -l &&
  sha256sum basics.md operators.md functions.md examples.md api.md remote_read_api.md
' sh "$pv_path"
```

Сравни суммы с записями в локальном `test-output/prometheus/v3.13.6/manifest.json`. Если для работы с Docker на ВМ нужен `sudo`, используй его перед `docker exec`.

Чтобы выполнить тот же Job повторно, создай ещё один Job с новым именем. Команда ниже подставляет `generateName` в копию манифеста, которую сразу передаёт Kubernetes:

```bash
job=$(sed 's/^  name: prometheus-docs-download-v4$/  generateName: prometheus-docs-download-/' \
  k8s/prometheus/prometheus-docs-job.yaml | kubectl create -f - -o name)
kubectl wait -n rag --for=condition=complete "$job" --timeout=180s
kubectl logs -n rag "$job"
```

Повторный запуск записывает файлы в тот же каталог версии. После него контрольные суммы должны совпасть с первым запуском. Завершённые Job можно удалить вместе с их подами. Файлы сохранятся, пока существует PVC и его локальный том. Следующий этап использует этот комплект как вход для [разбиения Markdown](02-chunk-prometheus-markdown.md).
