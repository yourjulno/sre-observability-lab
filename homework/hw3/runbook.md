# Checkout: короткий runbook

1. Открыть правило в http://localhost:8880 и распределение
   `sum by (result) (rate(backend_checkout_attempts_total[1m]))`.
   Проверить `up`, наличие трафика, остатки и последние изменения.
2. `payment_error`: найти `checkout completed` по request_id,
   взять trace_id, открыть Tempo. Проверить `payment.request`,
   `bank.authorize`, `payment.persist` и лог `payment_bank_rejected`.
   Причины банка/БД искать в payment, а не только в HTTP-коде backend.
3. `card_declined`: проверить платёжный контракт и тестовый трафик.
   Это ticket, единичный отказ не требует вызова дежурного.
   При отсутствии всех покупок две минуты отдельный ZeroPurchases всё же
   вызывает дежурного: это уже остановка продаж, независимо от причины.
4. В учебном стенде выключить chaos:
   `curl -s http://127.0.0.1:8083/admin/chaos -H 'Content-Type: application/json' -d '{"fail_rate":0,"latency_ms":0}'`.
   Дождаться пробного запроса breaker, проверить новый paid и resolved.
   В реальной системе согласовать откат последнего изменения, проверить
   состояние платёжного провайдера; эскалировать владельцу payment/DB.
5. Не повторять списания вслепую, не очищать таблицу платежей,
   не отключать breaker ради зелёного графика. При неоднозначной оплате
   сверить payment_id с провайдером перед повтором или возвратом.

Page: CheckoutPaymentsFailing, CheckoutZeroPurchases → oncall-webhook.
Ticket: CheckoutCardsDeclined → ticket-webhook.
В лаборатории оба receiver пишут в stdout alertreceiver; поле receiver
сохраняет выбранный маршрут. Реальные сообщения людям не отправляются.
