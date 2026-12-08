"""Keep attempted payloads exact and coalesce unsent snapshots by reporting week."""
from datetime import timedelta

from operations import clock, digest


def pending(delivery):
    return bool(delivery.get('pending') or delivery.get('queued'))


def destination_matches(delivery, config):
    expected = digest(config)
    entries = list(delivery.get('queued', {}).values())
    if delivery.get('pending'):
        entries.append(delivery['pending'])
    return all(entry['destination_digest'] == expected for entry in entries)


def enqueue(delivery, entry):
    report = entry['envelope']['report']
    week = report.get('week') or report['usage']['week']
    observed = clock(report['observed_at'])
    queue = delivery.setdefault('queued', {})
    current = queue.get(week)
    if current and clock(current['envelope']['report']['observed_at']) >= observed:
        return False
    queue[week] = entry
    delivery['last_capture_at'] = report['observed_at']
    if not delivery.get('pending'):
        delivery['state'] = 'queued'
    return True


def take(delivery):
    if not delivery.get('pending'):
        queue = delivery['queued']
        delivery['pending'] = queue.pop(min(queue))
    return delivery['pending']


def capture_due(delivery, observed, *, after_run=False):
    if after_run:
        return True
    if not pending(delivery):
        due = delivery.get('next_send_at')
        return not due or observed >= clock(due)
    attempted = delivery.get('pending')
    last = delivery.get('last_capture_at')
    if not last and attempted:
        last = attempted['envelope']['report']['observed_at']
    return bool(last and observed >= clock(last) + timedelta(hours=1))


def settled(delivery, receipt, observed, *, interval=None):
    entry = delivery['pending']
    delivery.update(state='accepted', last_sent_at=observed.isoformat(),
                    last_report_id=receipt['report_id'], pending=None)
    delivery.pop('retry_after', None)
    if interval:
        delivery['next_send_at'] = (observed + interval).isoformat()
    if 'terminal_marker' in entry:
        delivery['last_terminal_marker'] = entry['terminal_marker']
