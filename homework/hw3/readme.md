# Работа 3. Наблюдаемость и алертинг checkout

Основа: собственный форк `dakmaev1440/sre-observability-lab`.
В исходном `backend/internal/obs/business_metrics.go` были метрики склада,
пользователей и отзывов. Счётчика исходов checkout не было.

## Метрики

Добавлены:

- `backend_checkout_attempts_total{result}`;
- `backend_checkout_duration_seconds{result}`.

Схема: `POST /api/orders` → проверка корзины → склад → payment → сохранение
заказа → один `defer` записывает исход, длительность, span и итоговый лог.
Внутренние ретраи не увеличивают число попыток checkout.
`paid` учитывается только после успешного сохранения оплаченного заказа.
Ошибки сохранения попадают в `internal_error`.

| result | Значение |
|---|---|
| paid | Оплаченный заказ сохранён |
| card_declined | Штатный отказ карты |
| payment_error | Технический сбой payment, банка, БД payment, timeout или открытый breaker |
| out_of_stock | Недостаточно товара, HTTP 409 |
| invalid_request | Нет сессии, неверная корзина или товар |
| internal_error | Прочая ошибка backend, включая сохранение заказа |

Технические причины сгруппированы: backend после таймаута или breaker часто
знает только `payment_service_unavailable`. Нельзя достоверно восстановить
конкретную причину из отсутствующего ответа. Детали `issuer_timeout`,
`issuer_unavailable`, `db_unavailable` остаются в логах и трейсах payment.
Здесь один label, шесть значений. ID покупателя, заказа, товара и запроса
в labels не попадают. Все шесть рядов создаются с нулём при старте:
отсутствие первого успеха не превращается в отсутствие метрики.

Бакеты гистограммы: 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10 секунд и +Inf.
Они покрывают быстрый локальный ответ, порог 1 с и таймаут 2 с;
5–10 с оставлены для ретраев и долгого сохранения. Всего 72 временных ряда
на экземпляр для двух новых метрик. Длительность измеряется до завершения
обработчика, отдельно для каждого исхода.

В Grafana добавлен dashboard **Checkout outcomes**: частота исходов,
p95 по исходу и число paid за две минуты.

## Алерты

Полный PromQL: [alerts.yml](../../vmalert/alerts.yml), группа `checkout`.

| Правило | Условие | for | Реакция |
|---|---|---|---|
| CheckoutPaymentsFailing | payment_error / все попытки >20% за 1 мин; минимум 5 попыток | 15s | critical → oncall-webhook |
| CheckoutZeroPurchases | Ни одного paid за 2 мин, но были попытки | 0s | critical → oncall-webhook |
| CheckoutCardsDeclined | card_declined / все попытки >50% за 1 мин; минимум 10 попыток | 1m | warning → ticket-webhook |

20% означает заметную потерю покупок из-за платформы. 15 секунд отсекают
краткий всплеск, но не задерживают реакцию на минуту. Минимум 5 попыток
защищает от единичной ошибки. `clamp_min` защищает знаменатель при тишине.
Числитель технического правила содержит только `result="payment_error"`.

Две минуты уже заложены в окне ZeroPurchases. Дополнительный `for: 2m`
удвоил бы ожидание. После старта backend предусмотрен прогрев 120 секунд.
Оценка правил и scrape идут каждые 5 секунд, поэтому уведомление не является
точным таймером до миллисекунды. При отсутствии попыток правило молчит.
Счётчик измеряет завершённые запросы: зависшие без завершения запросы
нужно искать также через существующие latency/availability-сигналы.

Более половины отказов карт при достаточном трафике в течение минуты
требуют расследования, но не немедленного page. Это штатный ответ банка.
Для него выбран более долгий `for`, чем для технической аварии.
Если продажи совсем остановились, ZeroPurchases всё равно page:
это отдельный симптом, даже когда причина бизнесовая.

В Alertmanager группировка `[alertname, service]`: экземпляры одного
симптома объединяются, разные симптомы сохраняются. Critical маршрутизируется
с `group_wait: 0s`, warning с 10s. Оба учебных receiver пишут в alertreceiver,
поле `receiver` показывает page/ticket. Реальных внешних рассылок нет.
При CheckoutPaymentsFailing подавляется уведомление CheckoutCardsDeclined
для того же сервиса. Само правило продолжает вычисляться.

`BusinessDecline` не требует дополнительного подавления на уровне breaker:
существующий `IsSuccessful` считает его успешным обращением к зависимости,
а retry не повторяет отклонённую карту. Это также проверено Go-тестом.

## Запуск и воспроизведение

Из корня репозитория, Docker запущен:

```bash
docker compose up --build -d
docker compose ps
python3 homework/hw3/experiment.py
```

Все опубликованные порты привязаны к localhost. Витрина: http://localhost:18080
(8080 может быть занят кластером первой работы), Grafana: http://localhost:3000,
vmalert: http://localhost:8880, Alertmanager: http://localhost:9093.

Для этого прогона используется минимальный стенд: API, PostgreSQL,
VictoriaMetrics, vmalert, Alertmanager, alertreceiver, Mailpit и Tempo.
Из-за медленной загрузки больших образов frontend, Grafana, Vector и
Collector не запускаются. Логи выгружаются из stdout, трейсы отправляются
прямо в Tempo. Dashboard добавлен в проект, но его UI в этом прогоне
не проверяется.

Воспроизвести этот вариант (нужен установленный Go):

```bash
sh homework/hw3/build-local.sh
docker compose -p sre-hw3 -f docker-compose.yml \
  -f homework/hw3/compose.local.yml up --no-build --no-deps -d \
  postgres backend payment recommendations victoriametrics vmalert \
  alertmanager alertreceiver mailpit tempo
COMPOSE_PROJECT_NAME=sre-hw3 python3 homework/hw3/experiment.py
python3 homework/hw3/verify_evidence.py
```

`build-local.sh` собирает те же исходники в статические Linux-бинарники
и локальные scratch-образы. Это обход загрузки Go builder для локальной
проверки. Обычный запуск через исходные Dockerfile остаётся доступен.

Скрипт входит тестовым admin, добавляет 1000 единиц товара №1, переключает
chaos и отправляет одну покупку примерно раз в три секунды. Нагрузка маленькая,
данные учебные. При завершении и исключении chaos выключается через `finally`.
Перед повтором перенести старую папку evidence, чтобы сохранить исходные улики.

Ручной сценарий:

```bash
TOKEN=$(curl -s http://127.0.0.1:8081/api/session \
  -H 'Content-Type: application/json' -d '{"name":"admin"}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')

curl -s http://127.0.0.1:8081/api/orders \
  -H "X-Session-Token: $TOKEN" -H 'X-Request-ID: hw3-manual' \
  -H 'Content-Type: application/json' \
  -d '{"items":[{"product_id":1,"quantity":1}]}'

curl -s http://127.0.0.1:8083/admin/chaos \
  -H 'Content-Type: application/json' \
  -d '{"stage":"bank","fail_rate":1,"fail_kind":"issuer_timeout"}'
# Повторить покупку. Для бизнес-отказа заменить issuer_timeout на card_declined.

curl -s http://127.0.0.1:8081/metrics | grep backend_checkout_
curl -s http://127.0.0.1:8880/api/v1/rules
curl -s http://127.0.0.1:8083/admin/chaos \
  -H 'Content-Type: application/json' -d '{"fail_rate":0,"latency_ms":0}'
```

В `backend/internal/payment/payment.go` добавлена передача `X-Request-ID`.
Trace context уже передавался через OpenTelemetry transport.
Найти логи одного запроса:

```bash
docker compose logs --no-log-prefix backend payment | grep hw3-manual
# В JSON взять trace_id:
curl -s -H 'Accept: application/json' http://127.0.0.1:3200/api/traces/TRACE_ID
# В Grafana Explore → VictoriaLogs:
# request_id:"hw3-manual"
```

Путь трейса: `checkout.process` → `payment.request` → HTTP payment →
`bank.authorize`. При открытом breaker банковского span не будет:
запрос до банка не дошёл. Для первого отказа нужно брать трейс до открытия.

## Проверки и улики

Результаты живого эксперимента будут записаны после завершения запуска.
Go-тесты: [go-tests.log](evidence/go-tests.log).
Первые HTTP-проверки: [preflight.json](evidence/preflight.json) (401, 400,
409, paid и card_declined; в каждом случае ровно один инкремент).
[Первый CI-прогон](https://github.com/yourjulno/sre-observability-lab/actions/runs/49637001798) прошёл: тесты и сборка backend, тесты alertreceiver,
проверки PromQL и конфигурации Alertmanager.
Автопроверки:

```bash
(cd backend && go test ./...)
(cd alertreceiver && go test ./...)
promtool test rules homework/hw3/alerts.test.yml
```

## SLI и вывод

Технический SLI оплаты: `(paid + card_declined) / (paid + card_declined + payment_error)`.
Штатный отказ карты означает, что зависимость корректно обработала запрос.
Конверсия в покупку: `paid / все попытки checkout`. Это другой показатель;
он падает и из-за карт, и из-за склада, и из-за неверной корзины.
При нулевом знаменателе SLI не определён, это не 100% доступности.

Payment отвечает HTTP 200 при `card_declined`, backend сохраняет неуспешный
заказ и отвечает HTTP 402. Поэтому HTTP 200/UP недостаточно для оценки продаж.
Технический отказ также может привести к 402 backend: различать причины
нужно по исходу, логам и трейсу.

[Runbook](runbook.md). Семантика `for` и счётчиков:
[Prometheus alerting rules](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/),
[increase](https://prometheus.io/docs/prometheus/latest/querying/functions/#increase).
