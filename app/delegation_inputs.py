"""Resolve visible task inputs against the server's current choices."""
from datetime import datetime, timezone


def resolve(task, body):
    schema = task.get('delegation_form')
    context = body.get('context', '')
    if not isinstance(context, str) or len(context) > 1600:
        raise ValueError('Keep extra context within 1,600 characters.')
    submitted = body.get('inputs', {})
    if not isinstance(submitted, dict):
        raise ValueError('Provide the displayed task choices.')
    if not schema:
        if submitted:
            raise ValueError('This task has no additional required choices.')
        return context.strip(), None, {}
    if schema.get('blocker'):
        raise ValueError(schema['blocker'])
    if schema['revision'] != body.get('input_revision'):
        raise ValueError('The available choices changed. Reopen the dialog and choose again.')
    fields = {field['key']: field for field in schema['fields']}
    if set(submitted) - fields.keys():
        raise ValueError('Choose only the options shown on the task.')
    answer = {}
    for key, field in fields.items():
        value = submitted.get(key, '')
        if not isinstance(value, str):
            raise ValueError('Invalid task choice.')
        value = value.strip()
        if field['type'] == 'choice':
            selected = next((choice for choice in field['options'] if choice['value'] == value), None)
            if not selected and field.get('required'):
                raise ValueError(f'{field["label"]} before queuing.')
            if not selected and value:
                raise ValueError('That option is no longer available.')
            answer[key] = selected
        elif field['type'] == 'text':
            if len(value) > field['max_length'] or (not value and field.get('required')):
                raise ValueError(f'Review {field["label"].lower()}.')
            answer[key] = value
    action = None
    if schema['action'] == 'calendar_invite':
        slot = answer['slot']
        if datetime.fromisoformat(slot['start']) <= datetime.now(timezone.utc):
            raise ValueError('Choose a future time from the refreshed availability.')
        action = {'type': 'calendar_invite', 'attendee': schema['attendee'],
                  'email': schema['email'], 'title': schema['title'],
                  'start': slot['start'], 'end': slot['end'], 'timezone': schema['timezone'],
                  'organizer': schema['organizer'],
                  'note': answer.get('note', ''), 'approved_at': datetime.now(timezone.utc).isoformat()}
        if schema.get('outreach'):
            action['slack'] = {'email': schema['outreach']['email'], 'workspace': schema['outreach']['workspace'],
                               'body': answer['slack']}
    return context.strip(), action, answer
