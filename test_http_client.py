from __future__ import annotations

import ssl
import unittest
from unittest.mock import Mock, patch

from helper import http_client


class HttpClientTests(unittest.TestCase):
    def setUp(self) -> None:
        http_client._reset_for_tests()

    def tearDown(self) -> None:
        http_client._reset_for_tests()

    def test_system_and_certifi_trust_are_merged_and_cached(self) -> None:
        context = Mock()
        context.cert_store_stats.side_effect = [
            {"x509_ca": 72},
            {"x509_ca": 179},
        ]

        with (
            patch.object(http_client.ssl, "create_default_context", return_value=context) as create,
            patch.object(http_client.certifi, "where", return_value="C:/bundle/cacert.pem"),
        ):
            first = http_client.get_ssl_context()
            second = http_client.get_ssl_context()

        self.assertIs(first, context)
        self.assertIs(second, context)
        create.assert_called_once_with()
        context.load_verify_locations.assert_called_once()
        self.assertTrue(
            context.load_verify_locations.call_args.kwargs["cafile"].endswith("bundle\\cacert.pem")
        )

    def test_certifi_load_failure_keeps_system_verification_context(self) -> None:
        context = Mock()
        context.cert_store_stats.return_value = {"x509_ca": 72}
        context.load_verify_locations.side_effect = ssl.SSLError("broken bundle")

        with (
            patch.object(http_client.ssl, "create_default_context", return_value=context),
            patch.object(http_client.certifi, "where", return_value="C:/bundle/cacert.pem"),
        ):
            result = http_client.get_ssl_context()

        self.assertIs(result, context)
        context.load_verify_locations.assert_called_once()

    def test_real_context_keeps_hostname_and_certificate_verification(self) -> None:
        context = http_client.get_ssl_context()

        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertGreater(context.cert_store_stats().get("x509_ca", 0), 0)


if __name__ == "__main__":
    unittest.main()
