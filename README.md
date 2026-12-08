# Справочник PromQL

Учебный RAG-сервис по документации Prometheus. Он принимает вопросы на русском, ищет подходящие фрагменты документации и формирует ответ со ссылками на строки исходного Markdown. Модели работают локально через Ollama на Windows, приложение развёрнуто в Kubernetes на Linux-ВМ.

## Как это работает

1. Kubernetes Job скачивает Markdown по фиксированному тегу Prometheus `v3.13.6`. Скрипты разбивают документы на фрагменты, строят эмбеддинги через `bge-m3` и сохраняют текст, ссылки и векторы в PostgreSQL с pgvector.
2. Браузер выполняет вход через Keycloak по OIDC с PKCE. FastAPI проверяет подпись токена, издателя, срок действия и аудиторию `rag-api` перед обработкой вопроса.
3. FastAPI ищет фрагменты по косинусному расстоянию. По умолчанию поиск возвращает до шести кандидатов. `qwen2.5:7b` формирует ответ по выбранным источникам. Redis кэширует готовые ответы на пять минут.

## Архитектура

![Архитектура справочника PromQL в двух кластерах kind](docs/architecture.svg)

- **`kind-rag`** — Traefik, фронтенд на Nginx, FastAPI, Redis, Keycloak и загрузчик документации.
- **`kind-pg`** — PostgreSQL с pgvector и оператор CloudNativePG. FastAPI и Keycloak подключаются к primary через отдельный Service и общую Docker-сеть kind.
- **Windows** — браузер подключается по HTTPS через прямой SSH-туннель. FastAPI обращается к Ollama через обратный SSH-туннель и `socat` на ВМ.

## Развёртывание и проверка

Начни с [руководства по развёртыванию с нуля](docs/tutorials/17-clean-deployment.md). В нём описаны два кластера, подготовка базы и Secrets, настройка Keycloak, загрузка документации и проверка ответа. Порядок и зависимости релизов заданы в [Helmfile](helmfile.yaml).

В терминале с kubeconfig обоих кластеров можно посмотреть конфигурацию и предстоящие изменения:

```bash
helmfile list
helmfile show-dag
helmfile diff
helmfile -l component=redis diff
```

После настройки HTTPS и туннелей справочник доступен на Windows по адресу `https://rag.test:18443/`. Пример вопроса — «Чем `rate()` отличается от `irate()` в Prometheus?».

На чистом стенде установились все девять релизов, загрузились три документа Prometheus и проиндексировались **117 фрагментов**. Запрос после входа вернул ответ с источниками, повторный запрос дал `X-RAG-Cache: HIT`, а запрос без токена — `401`.

## Учебные материалы

- [Загрузка документации Prometheus](docs/tutorials/01-download-prometheus.md) и [разбиение Markdown](docs/tutorials/02-chunk-prometheus-markdown.md).
- [Эмбеддинги через Ollama](docs/tutorials/03-ollama-embeddings.md) и [база PostgreSQL с pgvector](docs/tutorials/04-postgresql-pgvector.md).
- [Генерация ответов через FastAPI](docs/tutorials/05-fastapi-answers.md) и [кэш Redis](docs/tutorials/09-redis-answer-cache.md).
- [Вход через Keycloak](docs/tutorials/11-keycloak-browser-login.md) и [проверка токена в API](docs/tutorials/12-fastapi-access-token.md).
- [Разделение приложения и базы по кластерам](docs/tutorials/15-split-kind-clusters.md) и [селекторы Helmfile](docs/tutorials/16-helmfile-selectors.md).
- [Все учебные шаги](docs/tutorials).
