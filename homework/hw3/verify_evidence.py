"""Verify saved live evidence and export representative Tempo traces."""
import json
from pathlib import Path
from urllib.request import Request, urlopen

root = Path('homework/hw3/evidence')
rows = [json.loads(line) for line in (root / 'requests.jsonl').read_text().splitlines()]
assert all(sum(r['delta'].values()) == 1 for r in rows)
logs = {}
for service in ['backend', 'payment', 'alertreceiver']:
    logs[service] = []
    for line in (root / (service + '.log')).read_text().splitlines():
        if line.startswith('{'):
            logs[service].append(json.loads(line))

notifications = [r for r in logs['alertreceiver'] if r.get('alertname', '').startswith('Checkout')]
expected = {'CheckoutPaymentsFailing': 'oncall-webhook',
            'CheckoutZeroPurchases': 'oncall-webhook', 'CheckoutCardsDeclined': 'ticket-webhook'}
for name, receiver in expected.items():
    for status in ['firing', 'resolved']:
        assert any(r.get('alertname') == name and r.get('status') == status and
                   r.get('receiver') == receiver for r in notifications), (name, status, receiver)

for stage in ['normal-end', 'quiet-end', 'single-decline-recovery-end', 'final']:
    groups = json.loads((root / (stage + '-rules.json')).read_text())
    assert all(r['state'] == 'inactive' for g in groups for r in g['rules']), stage

business = json.loads((root / 'business-end-rules.json').read_text())[0]['rules']
assert next(r for r in business if r['name'] == 'CheckoutPaymentsFailing')['state'] == 'inactive'
metrics = (root / 'business-end-metrics.txt').read_text()
assert 'backend_payment_circuit_breaker_state 0' in metrics

examples = []
for stage, result in [('normal', 'paid'), ('technical', 'payment_error'), ('business', 'card_declined')]:
    row = next(r for r in rows if r['request_id'].startswith('hw3-' + stage + '-') and result in r['delta'])
    rid = row['request_id']
    backend = [r for r in logs['backend'] if r.get('request_id') == rid]
    payment = [r for r in logs['payment'] if r.get('request_id') == rid]
    assert backend and payment, rid
    trace = next(r['trace_id'] for r in backend if r.get('msg') == 'checkout completed')
    assert any(r.get('trace_id') == trace for r in payment), rid
    if stage == 'business':
        assert any(r.get('status') == 200 and r.get('path') == '/payments/charge' for r in payment)
        assert row['http_status'] == 402
    req = Request('http://127.0.0.1:3200/api/traces/' + trace, headers={'Accept': 'application/json'})
    with urlopen(req, timeout=20) as response:
        data = response.read().decode()
    (root / (stage + '-trace.json')).write_text(data)
    assert all(name in data for name in ['checkout.process', 'payment.request', 'bank.authorize'])
    examples.append({'stage': stage, 'request': row, 'trace_id': trace, 'backend': backend, 'payment': payment})
(root / 'examples.json').write_text(json.dumps(examples, indent=2))
(root / 'notifications.json').write_text(json.dumps(notifications, indent=2))
summary = {'requests': len(rows), 'exactly_one_increment_per_request': True,
           'verified': ['three firing/resolved routes', 'quiet period', 'single decline',
                        'business decline does not open breaker', 'shared request_id and trace_id',
                        'payment HTTP 200 on business decline', 'three exported traces']}
(root / 'verification.json').write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
