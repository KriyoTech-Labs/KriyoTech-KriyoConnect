from unittest.mock import patch

import pytest
from django.test import SimpleTestCase
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError

from .invitation_delivery import queue_delivery


class InvitationQueueTests(SimpleTestCase):
    def test_publish_does_not_use_result_store_or_retry_in_request(self):
        with patch('admin_console.invitation_delivery.transaction.on_commit', side_effect=lambda callback: callback()):
            with patch('admin_console.tasks.deliver_invitation.apply_async') as publish:
                queue_delivery('delivery-id')
        publish.assert_called_once_with(args=['delivery-id'], ignore_result=True, retry=False)

    def test_broker_outage_keeps_delivery_queued(self):
        for error in (OperationalError('broker unavailable'), RedisConnectionError('redis unavailable'), OSError('connection refused')):
            with self.subTest(error=type(error).__name__):
                with patch('admin_console.invitation_delivery.transaction.on_commit', side_effect=lambda callback: callback()):
                    with patch('admin_console.tasks.deliver_invitation.apply_async', side_effect=error):
                        with self.assertLogs('admin_console.invitation_delivery', level='WARNING'):
                            queue_delivery('delivery-id')

    def test_unexpected_errors_are_not_hidden(self):
        with patch('admin_console.invitation_delivery.transaction.on_commit', side_effect=lambda callback: callback()):
            with patch('admin_console.tasks.deliver_invitation.apply_async', side_effect=ValueError('invalid task')):
                with pytest.raises(ValueError, match='invalid task'):
                    queue_delivery('delivery-id')
