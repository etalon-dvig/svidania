"""Проверка выбора прокси для запросов к Bot API."""
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from support.telegram import telegram_proxies


class TelegramProxyTests(SimpleTestCase):
    @override_settings(TELEGRAM_PROXY_URL='http://proxy.local:7890')
    def test_explicit_url(self):
        self.assertEqual(
            telegram_proxies(),
            {
                'http': 'http://proxy.local:7890',
                'https': 'http://proxy.local:7890',
            },
        )

    @override_settings(TELEGRAM_PROXY_URL='')
    @patch('os.path.exists', return_value=True)
    @patch('support.telegram._default_gateway', return_value='172.18.0.1')
    def test_docker_gateway_fallback(self, _gateway, _exists):
        self.assertEqual(
            telegram_proxies(),
            {
                'http': 'http://172.18.0.1:7890',
                'https': 'http://172.18.0.1:7890',
            },
        )

    @override_settings(TELEGRAM_PROXY_URL='')
    @patch('os.path.exists', return_value=False)
    def test_no_proxy_outside_docker(self, _exists):
        self.assertIsNone(telegram_proxies())
