# Справочник PromQL

Демонстрационный проект по DevOps и RAG. Он показывает, как развернуть в Kubernetes справочник по документации Prometheus, который отвечает на вопросы на русском и ссылается на конкретные строки исходных файлов.

![Интерфейс справочника PromQL с запросом за пять минут, ответом и ссылками на документацию](docs/images/promql-answer.png)

На скриншоте справочник показывает, как выбрать ряд `http_requests_total` по меткам `job` и `handler` за последние пять минут. Под ответом перечислены источники. Каждая ссылка открывает конкретный диапазон строк исходного Markdown на GitHub. Например, [строки 9–33 в examples.md](https://github.com/prometheus/prometheus/blob/v3.13.6/docs/querying/examples.md#L9-L33) содержат пример с этими метками и интервалом.

Kubernetes Job скачивает шесть страниц Prometheus `v3.13.6`. Скрипты разбивают Markdown на фрагменты и сохраняют эмбеддинги `bge-m3` в PostgreSQL с pgvector. Пользователь входит через Keycloak, а FastAPI ищет подходящие фрагменты и передаёт их модели `qwen2.5:7b`. Redis кэширует готовые ответы на пять минут.

## Архитектура

![Архитектура справочника PromQL в двух кластерах kind](docs/architecture.svg)

В `kind-rag` работают Traefik, Nginx, FastAPI, Keycloak, Redis и загрузчик документации. В `kind-pg` работает PostgreSQL под управлением CloudNativePG. Приложение обращается к базе через общую Docker-сеть kind, а к Ollama на Windows — через обратный SSH-туннель. Helmfile задаёт порядок развёртывания релизов в обоих кластерах.

## Технологии и практики

- **Kubernetes, kind и Docker** — два кластера, отдельные Deployment и Service для компонентов, Job для загрузки документации, ConfigMap для скрипта и PVC для хранения Markdown.
- **Helm и Helmfile** — собственные чарты, общий порядок развёртывания через `needs`, выборочные обновления по меткам `component`, `group` и `cluster`.
- **CloudNativePG** — оператор управляет PostgreSQL, а ресурсы `Cluster`, `Database` и `DatabaseRole` описывают инстанс, базу и роль Keycloak.
- **Сеть и входящий трафик** — межкластерный доступ к PostgreSQL через Service, EndpointSlice и NodePort. Traefik завершает TLS и маршрутизирует запросы к Nginx и Keycloak.
- **Keycloak, OIDC и PKCE** — вход для браузерного клиента. FastAPI проверяет подпись JWT по JWKS, срок действия, издателя и аудиторию.
- **Redis** — кэш ответов с TTL и заголовком `X-Rag-Cache` для проверки попаданий.
- **Python, FastAPI, pgvector и Ollama** — разбиение Markdown, построение эмбеддингов, поиск по косинусному расстоянию и локальная генерация ответа со ссылками на исходные строки.

## Результаты демонстрации

- **Развёртывание с нуля.** В двух чистых кластерах установили девять релизов и проиндексировали **191 фрагмент** документации. По завершении `helmfile diff` не показал расхождений. [Руководство по развёртыванию](docs/tutorials/17-clean-deployment.md)
- **Вход и проверка токена.** Запрос после входа через Keycloak вернул `200` и ответ со ссылками. Прямой запрос без токена вернул `401`. [Проверка access token в FastAPI](docs/tutorials/12-fastapi-access-token.md)
- **Кэширование.** Первый запрос вернул `X-Rag-Cache: MISS`, повторный — `X-Rag-Cache: HIT`. [Проверка Redis](docs/tutorials/09-redis-answer-cache.md)

[Все учебные материалы](docs/tutorials) · [Селекторы Helmfile](docs/tutorials/16-helmfile-selectors.md)
