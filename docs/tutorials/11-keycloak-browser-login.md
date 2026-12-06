# Шаг 11. Добавить вход через Keycloak

На этом шаге браузер проходит вход в realm `rag` и передаёт access token в `Authorization: Bearer …`. Для запуска нужен [HTTPS на rag.test](10-local-https.md). Используем существующий PostgreSQL `rag-postgres` в namespace `rag`.

## 1. Подготовить PostgreSQL и создать Secret администратора

Создай отдельный пароль для роли базы. Он генерируется и передаётся через стандартный ввод:

```bash
python3 -c 'import secrets, sys; sys.stdout.write(secrets.token_hex(24))' |
  kubectl --context kind-pg -n rag create secret generic keycloak-db \
    --type=kubernetes.io/basic-auth \
    --from-literal=username=keycloak \
    --from-file=password=/dev/stdin

kubectl --context kind-pg -n rag label secret keycloak-db cnpg.io/reload=true

kubectl --context kind-pg apply -f k8s/keycloak/role.yaml
kubectl --context kind-pg -n rag wait --for=jsonpath='{.status.applied}'=true \
  databaserole/keycloak --timeout=90s

kubectl --context kind-pg apply -f k8s/keycloak/database.yaml
kubectl --context kind-pg -n rag wait --for=jsonpath='{.status.applied}'=true \
  database/keycloak --timeout=90s
```

CloudNativePG сначала создаёт роль `keycloak`, затем одноимённую базу. База `rag` по-прежнему хранит фрагменты RAG. Пароль первоначального администратора Keycloak задаётся отдельно. Команда скрывает ввод:

```bash
(
  set -e -o pipefail
  read -rsp 'Пароль администратора Keycloak: ' admin_password
  printf '\n'
  test -n "$admin_password"
  printf '%s' "$admin_password" |
    kubectl --context kind-pg -n rag create secret generic keycloak-admin \
      --from-literal=username=admin \
      --from-file=password=/dev/stdin
)
```

## 2. Запустить Keycloak и проверить issuer

```bash
kubectl --context kind-pg apply -f k8s/keycloak/keycloak.yaml
kubectl --context kind-pg -n rag rollout status deployment/keycloak --timeout=360s
kubectl --context kind-pg -n rag get pods -l app=keycloak
```

Контейнер запускается в учебном режиме `start-dev` и подключается к PostgreSQL через `rag-postgres-rw`. Ingress передаёт путь `/auth` на `keycloak:8080`. `KC_HOSTNAME` закрепляет внешний адрес `https://rag.test:18443/auth`, а `KC_PROXY_HEADERS=xforwarded` позволяет учитывать заголовки Traefik.

На Windows проверь адрес из OIDC discovery:

```powershell
(Invoke-RestMethod "https://rag.test:18443/auth/realms/master/.well-known/openid-configuration").issuer
```

Ожидаем `https://rag.test:18443/auth/realms/master`. Войди в [админ-консоль](https://rag.test:18443/auth/admin/) под `admin` с паролем из первого шага.

## 3. Настроить realm и клиент

Для нового стенда в репозитории есть заготовка `k8s/keycloak/realm-rag.json`. Её можно выбрать в **Create realm → Resource file**. Она описывает realm и публичный клиент. При проверке текущего стенда мы создали их через интерфейс:

1. Создай realm `rag`. `master` используется для администрирования.
2. Создай OpenID Connect client с Client ID `rag-front`.
3. Отключи **Client authentication**, **Direct access grants** и **Implicit flow**. Включи **Standard flow** и установи **PKCE method** в `S256`.
4. Укажи адреса:

| Поле | Значение |
| --- | --- |
| Valid redirect URIs | `https://rag.test:18443/` |
| Valid post logout redirect URIs | `https://rag.test:18443/` |
| Web origins | `https://rag.test:18443` |

Создай тестового пользователя `rag-user` через **Users → Add user**. Задай ему пароль в **Credentials → Set password**. Для учебной проверки можно выключить **Temporary**. Пользователи, пароли и ключи в заготовку realm не включены.

```powershell
(Invoke-RestMethod "https://rag.test:18443/auth/realms/rag/.well-known/openid-configuration").issuer
```

Ожидаем `https://rag.test:18443/auth/realms/rag`.

## 4. Проверить вход во фронтенд

```bash
docker build -t rag-front:oidc-v1 ./frontend &&
  kind load docker-image rag-front:oidc-v1 --name pg &&
  kubectl --context kind-pg apply -f k8s/frontend/frontend.yaml &&
  kubectl --context kind-pg -n rag rollout status deployment/rag-front --timeout=120s
```

Dockerfile скачивает фиксированную версию `keycloak-js` при сборке, Nginx отдаёт её вместе со страницей. После входа адаптер держит токен в памяти вкладки и обновляет его перед отправкой вопроса.

Открой [справочник](https://rag.test:18443/) в приватном окне. Ожидаем переадресацию в Keycloak, возврат после входа `rag-user` и ответ со ссылками. Если переадресации нет, проверь, что под фронтенда использует `rag-front:oidc-v1`.

На этом этапе проверен вход в браузере и передача токена. FastAPI ещё принимает прямой запрос без токена. Обязательная серверная проверка подписи, `issuer` и `audience` предстоит отдельным шагом.
