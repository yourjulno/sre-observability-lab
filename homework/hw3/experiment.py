"""Local lab only. Run from repository root; changes payment chaos and test stock."""
import datetime
import json
import pathlib
import re
import subprocess
import time
import urllib.request
import urllib.error

OUT = pathlib.Path('homework/hw3/evidence')
OUT.mkdir(parents=True, exist_ok=True)
TOKEN = ''

def request(port, path, body=None, rid=None):
    headers = {'Content-Type': 'application/json'}
    if TOKEN:
        headers['X-Session-Token'] = TOKEN
    if rid:
        headers['X-Request-ID'] = rid
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}',
        data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        response = urllib.request.urlopen(req, timeout=15)
    except urllib.error.HTTPError as err:
        response = err
    return response.status, response.read().decode()

def save(name, data):
    (OUT / name).write_text(data if isinstance(data, str) else json.dumps(data, indent=2))

def snapshot(name):
    save(name + '-metrics.txt', '\n'.join(line for line in request(8081, '/metrics')[1].splitlines() if 'backend_checkout_' in line or 'backend_payment_circuit_breaker_state' in line))
    save(name + '-rules.json', [g for g in json.loads(request(8880, '/api/v1/rules')[1])['data']['groups'] if g['name'] == 'checkout'])
    save(name + '-alerts.json', [a for a in json.loads(request(9093, '/api/v2/alerts')[1]) if a['labels']['alertname'].startswith('Checkout')])

def chaos(kind=None):
    request(8083, '/admin/chaos', {'stage': 'bank', 'fail_rate': 1 if kind else 0,
        'fail_kind': kind or 'card_declined', 'latency_ms': 0})

def purchase(rid, items=None):
    before = counts()
    code, body = request(8081, '/api/orders', {'items': items or [{'product_id': 1, 'quantity': 1}]}, rid)
    after = counts()
    delta = {k: after[k]-before[k] for k in after if after[k] != before[k]}
    assert sum(delta.values()) == 1, delta
    row = {'time': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'request_id': rid, 'http_status': code, 'response': body, 'delta': delta}
    with (OUT / 'requests.jsonl').open('a') as f:
        f.write(json.dumps(row) + '\n')
    return row

def counts():
    return {k: float(v) for k, v in re.findall(
        r'^backend_checkout_attempts_total\{result="([^"]+)"\} (\S+)', request(8081, '/metrics')[1], re.M)}

def phase(name, seconds, traffic=True):
    print(name, 'started', flush=True)
    until = time.monotonic() + seconds
    n = 0
    while time.monotonic() < until:
        if traffic:
            purchase(f'hw3-{name}-{n}')
        if n % 5 == 0:
            snapshot(f'{name}-{n}')
        n += 1
        time.sleep(3)
    snapshot(name + '-end')
    print(name, 'finished', flush=True)

if __name__ == '__main__':
    if (OUT / 'requests.jsonl').exists():
        raise SystemExit('Move previous evidence before repeating the experiment')
    for attempt in range(60):
        try:
            if request(8081, '/healthz')[0] == 200 and request(8880, '/api/v1/rules')[0] == 200:
                break
        except (OSError, ValueError):
            pass
        time.sleep(2)
    else:
        raise SystemExit('Backend or vmalert not ready after 120 seconds')
    TOKEN = json.loads(request(8081, '/api/session', {'name': 'admin'})[1])['token']
    request(8081, '/admin/products/1/restock', {'qty': 1000})
    try:
        chaos()
        snapshot('before')
        phase('normal', 30)
        # Warm-up also covers a complete 2 minute quiet observation window.
        phase('quiet', 135, False)
        purchase('hw3-pre-technical-paid')
        time.sleep(10)
        chaos('issuer_timeout')
        phase('technical', 150)
        chaos()
        phase('recovery', 90)
        chaos('card_declined')
        # One decline with purchases around it must not page.
        purchase('hw3-single-decline')
        chaos()
        phase('single-decline-recovery', 75)
        chaos('card_declined')
        phase('business', 105)
        chaos()
        phase('final-recovery', 90)
    finally:
        chaos()
        snapshot('final')
        for service in ['backend', 'payment', 'alertreceiver']:
            result = subprocess.run(['docker', 'compose', 'logs', '--no-log-prefix', service], capture_output=True, text=True)
            save(service + '.log', result.stdout)
