import unittest
from unittest.mock import patch

import app


class MemoryStoreWrapperIntegrationTests(unittest.TestCase):
    @patch("app.save_memory_to_store")
    def test_save_memory_uses_extracted_service_and_app_configuration(self, save):
        messages = [{"role": "user", "content": "hello"}]
        app.save_memory(messages)
        save.assert_called_once_with(
            messages, app.MEMORY_FILE, app.MEMORY_LOCK, app.MAX_MEMORY_MESSAGES
        )

    @patch("app.append_chat_exchange_to_store")
    def test_append_chat_exchange_uses_extracted_service(self, append):
        app.append_chat_exchange("hello", "reply")
        append.assert_called_once_with(
            "hello", "reply", app.MEMORY_FILE, app.MEMORY_LOCK,
            app.MAX_MEMORY_MESSAGES,
        )


if __name__ == "__main__":
    unittest.main()
