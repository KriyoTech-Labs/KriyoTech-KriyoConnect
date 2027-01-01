import uuid


def attachment_path(instance, filename):
    from partners.context import current_schema
    schema = current_schema()
    prefix = '' if schema == 'public' else f'resellers/{schema}/'
    return f'{prefix}{instance.ticket.tenant_id}/{instance.ticket_id}/{uuid.uuid4().hex}.{filename.rsplit(".", 1)[-1].lower()}'
