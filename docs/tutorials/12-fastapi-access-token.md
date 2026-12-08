# Шаг 12. Проверять access token в FastAPI

После [настройки входа в браузере](11-keycloak-browser-login.md) защищаем `POST /ask` на стороне API. FastAPI проверяет токен до чтения из Redis, поиска в PostgreSQL и вызова Ollama. `GET /healthz` остаётся доступным для readiness probe Kubernetes.

## 1. Добавить audience в Keycloak

В [админ-консоли](https://rag.test:18443/auth/admin/) выбери realm `rag` и открой **Clients → rag-front → Client scopes → rag-front-dedicated → Mappers**. Выбери **Add mapper → By configuration → Audience**.

| Поле | Значение |
| --- | --- |
| Name | `rag-api-audience` |
| Included Custom Audience | `rag-api` |
| Add to access token | On |
| Add to ID token | Off |

В **Clients → rag-front → Client scopes → Evaluate** выбери `rag-user` и открой **Generated access token**. В поле `aud` ожидаем `rag-api`. На нашем стенде получили `["rag-api", "account"]`. Остальные значения допустимы. Для действующей сессии заново войди в браузере, чтобы получить новый токен. [Параметры Audience mapper](https://www.keycloak.org/admin-api/protocol-mappers#oidc-audience-mapper)

При создании нового realm этот mapper уже задан в [realm-rag.json](../../k8s/keycloak/realm-rag.json). На рабочем стенде мы добавили его через интерфейс Keycloak.

## 2. Подключить проверку в API

В `app/auth.py` FastAPI получает токен из `Authorization: Bearer …`. `PyJWKClient` выбирает публичный ключ по `kid` в заголовке токена и кэширует набор ключей. PyJWT проверяет подпись `RS256`, срок действия `exp`, издателя `iss` и наличие `rag-api` в `aud`. В `app/main.py` проверка подключена как зависимость маршрута `POST /ask`. [Справочник PyJWT](https://pyjwt.readthedocs.io/en/2.10.1/api.html)

В `k8s/api/deployment.yaml` используются три переменные:

| Переменная | Значение | Назначение |
| --- | --- | --- |
| `OIDC_ISSUER` | `https://rag.test:18443/auth/realms/rag` | Внешний адрес издателя из токена |
| `OIDC_AUDIENCE` | `rag-api` | Получатель токена |
| `OIDC_JWKS_URL` | `http://keycloak:8080/auth/realms/rag/protocol/openid-connect/certs` | Адрес публичных ключей внутри кластера |

`Dockerfile` устанавливает `python3-jwt` и `python3-cryptography` и копирует `app/auth.py` в образ. Собери и разверни его на ВМ из корня репозитория:

```bash
docker build -t rag-api:oidc-v1 . &&
  kind load docker-image rag-api:oidc-v1 --name pg &&
  kubectl --context kind-pg apply -f k8s/api/deployment.yaml &&
  kubectl --context kind-pg -n rag rollout status deployment/rag-api --timeout=120s
```

## 3. Проверить, что защита работает

На Windows открой [справочник](https://rag.test:18443/) в приватном окне, войди как `rag-user` и задай вопрос. В сетевой вкладке браузера ожидаем `200` для `/api/ask`, на странице появится ответ с источниками.

Для проверки самого API выполни на ВМ запросы через внутренний Service. Python внутри пода уже установлен. Команда использует заведомо некорректную строку для одного из запросов и печатает только HTTP-статусы и заголовок ответа.

```bash
kubectl --context kind-pg -n rag exec -i deploy/rag-api -- python3 - <<'PY'
from urllib.error import HTTPError
from urllib.request import Request, urlopen

base_url = "http://rag-api:8000"

with urlopen(f"{base_url}/healthz", timeout=5) as response:
    print("GET /healthz:", response.status)
    assert response.status == 200

for label, authorization in (
    ("without token", None),
    ("invalid token", "Bearer invalid-token"),
):
    headers = {"Content-Type": "application/json"}
    if authorization is not None:
        headers["Authorization"] = authorization

    request = Request(
        f"{base_url}/ask",
        data=b'{"question":"What is PromQL?"}',
        headers=headers,
    )
    try:
        with urlopen(request, timeout=10) as response:
            raise AssertionError(f"{label}: expected 401, got {response.status}")
    except HTTPError as error:
        challenge = error.headers.get("WWW-Authenticate")
        print(f"POST /ask, {label}: {error.code}, WWW-Authenticate: {challenge}")
        assert error.code == 401 and challenge == "Bearer"
PY
```

На стенде `/healthz` вернул `200`, оба запроса без действительного токена вернули `401` с `WWW-Authenticate: Bearer`, а запрос после входа в браузере получил ответ. Если браузер получает `401` после обновления настроек, проверь `aud` в **Evaluate** и повтори вход. Если API возвращает `503` из-за недоступности ключей, проверь доступность `OIDC_JWKS_URL` из пода.
