# Реальные проверки кода, 2026-12-15

Это результаты локальной проверки PR, **не** доказательства живого инцидента.
Окружение: macOS arm64, `go version go1.26.4 darwin/arm64`.

## Тесты

Команда из `backend/`:

```bash
GOPROXY=https://proxy.golang.org,direct go test ./...
```

Результат (строки загрузки зависимостей опущены):

```text
ok  sre-lab/backend                      1.169s
ok  sre-lab/backend/internal/breaker     2.752s
ok  sre-lab/backend/internal/obs         1.557s
ok  sre-lab/backend/internal/payment     0.659s
ok  sre-lab/backend/internal/resilience  0.820s
?   sre-lab/backend/internal/store       [no test files]
```

Exit code: 0. Первая попытка остановилась на загрузке модулей с сетевой
ошибкой EOF; повторная успешно скачала зависимости и выполнила тесты.
Версии зависимостей не менялись.

## Сборка и формат

`go build ./...` из `backend/` — exit code 0.
`gofmt -l backend/main.go` и `git diff --check` из корня — без замечаний.

## Проверка изменения по коду

- Ошибка `CreateOrder`: записывается exception/Error у save span до End;
  корневой span получает Error; лог содержит payment_id/payment_status;
  HTTP-обработчик возвращает 500 до блока success.
- Успешный `CreateOrder`, статус paid: success-лог содержит сохраненный order_id.
- Сохраненный failed-заказ: ответ остается 402, success-лог не пишется.

Существующий suite проверяет логику backend, но не является отдельным
интеграционным тестом этих трех ветвей логирования. Полный Store и цепочка
Grafana/Tempo/Alertmanager локально не запускались. Живой прогон выделен
в action item A4; tabletop не выдается за такой прогон.
