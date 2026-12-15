# httpbin-gateway

Невеликий async-шлюз до [httpbin](https://httpbin.org) на FastAPI + httpx (Python 3.12).

| Ендпоінт | Що робить |
|---|---|
| `GET /get?…` | `{UPSTREAM}/get` з тими самими query-параметрами → JSON відповіді + `"patched": true` |
| `POST /post` | довільний JSON → `{UPSTREAM}/post` → `{"form": <надіслане тіло>, "origin": "…"}` |
| `GET /html` | `{UPSTREAM}/html`, кожне слово `so` → `#so#`, `text/html` |
| `GET /stream/{n}` | потоково проксує `{UPSTREAM}/stream-bytes/{n}` (1 ≤ n ≤ 102400) без буферизації |
| `GET /healthcheck` | liveness |

Документація OpenAPI: http://localhost:8000/docs

## Запуск

```bash
docker compose up --build        # або: make up
```

Піднімає шлюз на `http://localhost:8000` і локальний httpbin (`kennethreitz/httpbin`).
Адреса upstream задається через `UPSTREAM__BASE_URL` (за замовчуванням `http://httpbin:80`).
Образ httpbin є тільки для amd64: на Apple Silicon перший старт через емуляцію займає кілька
секунд, і поки httpbin не відповідає, шлюз повертає 503.

Локально без Docker:

```bash
poetry install --with dev        # make install
cp .env.example .env             # UPSTREAM__BASE_URL=https://httpbin.org або свій httpbin
poetry run web                   # make run
```

## Тести та лінтер

```bash
make test          # poetry run pytest
make lint          # ruff check . && ruff format --check .
make coverage
```

Upstream у тестах замокано через `httpx.MockTransport`. Окремо перевіряються недоступний upstream
(включно зі справжнім закритим портом), таймаут, 5xx, неочікуваний payload, а також стрімінг:
перший чанк іде клієнту раніше, ніж upstream закінчить відповідь; при розриві клієнтом
з'єднання з upstream закривається; при обриві upstream посеред тіла відповідь теж обривається.

## Приклади curl

```bash
curl -s 'http://localhost:8000/get?foo=bar&foo=baz'

curl -s -X POST http://localhost:8000/post \
  -H 'Content-Type: application/json' \
  -d '{"name": "gateway", "items": [1, 2, 3]}'

curl -s http://localhost:8000/html | grep -o '.\{15\}#so#.\{15\}'

curl -sN http://localhost:8000/stream/1024 | wc -c          # 1024
curl -sN http://localhost:8000/stream/102400 -o /dev/null -w '%{size_download}\n'

# request-id: передається далі, повертається у відповіді та в traceId помилок
curl -si http://localhost:8000/get -H 'X-Request-ID: demo-1' | grep -i x-request-id
```

## Помилки

Усі помилки мають єдиний формат:

```json
{"error": {"errorCode": "UPSTREAM_UNAVAILABLE", "errorMessage": "Upstream is unavailable",
           "errorDetails": null, "traceId": "<X-Request-ID>", "timestamp": "…"}}
```

| Ситуація | Статус | `errorCode` |
|---|---|---|
| upstream недоступний / розірвав з'єднання | 503 | `UPSTREAM_UNAVAILABLE` |
| таймаут upstream | 504 | `UPSTREAM_TIMEOUT` |
| upstream повернув не-2xx | 502 | `UPSTREAM_BAD_STATUS` |
| upstream повернув неочікуване тіло | 502 | `UPSTREAM_INVALID_PAYLOAD` |
| невалідний запит (`n`, тіло) | 422 | `REQUEST_VALIDATION_ERROR` |
| помилка в самому шлюзі | 500 | `INTERNAL_ERROR` |

## Налаштування

| Змінна | За замовчуванням |
|---|---|
| `UPSTREAM__BASE_URL` | `http://httpbin:80` |
| `UPSTREAM__CONNECT_TIMEOUT_S` | `3.0` |
| `UPSTREAM__REQUEST_TIMEOUT_S` | `10.0` (read/write/pool; для стріму — пауза між чанками) |
| `WEB__HOST` / `WEB__PORT` / `WEB__ROOT_PATH` | `0.0.0.0` / `8000` / `""` |
| `LOG__LEVEL` / `LOG__RENDER_JSON` | `INFO` / `true` |

## Структура

```
httpbin_gateway/
  settings.py, exceptions.py, logging.py, schemas.py
  httpbin/          клієнт upstream (httpx) і моделі його відповідей
  services/         логіка ендпоінтів (gateway.py) і заміна слів у HTML (html.py)
  apps/web/         FastAPI: app factory, middleware, обробники помилок, роути
tests/unit, tests/integration
```
