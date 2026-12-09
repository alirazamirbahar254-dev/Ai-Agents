import os
import sys
import types
import unittest
from unittest.mock import MagicMock, call, patch

os.environ.setdefault("API_KEY", "test-key")
os.environ.setdefault("BASE_URL", "https://example.invalid/v1")

database_module = types.ModuleType("database.db")
database_module.pool = MagicMock()

with patch.dict(sys.modules, {"database.db": database_module}):
    import router.router as chat_api
    import agent.memory as agent_memory
    from fastapi import HTTPException
    from schemas.schema import ChatModel, SwitchChatModel


class ChatMemorySwitchTests(unittest.TestCase):
    def test_chat_titles_are_scoped_to_authenticated_user(self):
        titles = [(42, "My chat")]
        with patch.object(chat_api, "get_all_titles", return_value=titles) as get_titles:
            result = chat_api.chat_titles({"user_id": 7})

        get_titles.assert_called_once_with(7)
        self.assertEqual(result, {"chat_titles": titles})

    def test_new_chat_switch_does_not_extract_memory(self):
        with (
            patch.object(chat_api, "save_memory") as save_memory,
            patch.object(chat_api, "switch_new_chat") as switch_new_chat,
        ):
            chat_api.switch_chat(SwitchChatModel(), {"user_id": 7})

        save_memory.assert_not_called()
        switch_new_chat.assert_called_once_with()

    def test_existing_chat_switch_saves_owned_complete_history(self):
        history = [
            {"role": "user", "content": "Remember this"},
            {"role": "assistant", "content": "I will."},
        ]
        with (
            patch.object(chat_api, "get_owned_chat_history", return_value=history) as get_history,
            patch.object(chat_api, "save_memory") as save_memory,
            patch.object(chat_api, "switch_new_chat") as switch_new_chat,
        ):
            chat_api.switch_chat(SwitchChatModel(previous_chat_id=42), {"user_id": 7})

        get_history.assert_called_once_with(42, 7)
        save_memory.assert_called_once_with(history, user_id=7, chat_id=42)
        switch_new_chat.assert_called_once_with()

    def test_switch_rejects_chat_owned_by_another_user(self):
        with (
            patch.object(chat_api, "get_owned_chat_history", return_value=None),
            patch.object(chat_api, "save_memory") as save_memory,
            patch.object(chat_api, "switch_new_chat") as switch_new_chat,
        ):
            with self.assertRaises(HTTPException) as error:
                chat_api.switch_chat(
                    SwitchChatModel(previous_chat_id=42),
                    {"user_id": 7},
                )

        self.assertEqual(error.exception.status_code, 404)
        save_memory.assert_not_called()
        switch_new_chat.assert_not_called()

    def test_new_chat_is_created_for_authenticated_owner(self):
        with (
            patch.object(chat_api, "create_new_chat", return_value=42) as create_new_chat,
            patch.object(chat_api, "get_chat_history", return_value=[]),
            patch.object(chat_api, "run_agent", return_value="Hello"),
            patch.object(chat_api, "save_message"),
        ):
            result = chat_api.chat(ChatModel(message="Hi"), {"user_id": 7})

        create_new_chat.assert_called_once_with("Hi", 7)
        self.assertEqual(result["chat_id"], 42)

    def test_normal_message_persists_both_roles_without_extracting_memory(self):
        with (
            patch.object(chat_api, "create_new_chat") as create_new_chat,
            patch.object(chat_api, "save_message") as save_message,
            patch.object(chat_api, "get_chat_history", return_value=[]),
            patch.object(chat_api, "run_agent", return_value="Hello"),
            patch.object(chat_api, "save_memory") as save_memory,
        ):
            result = chat_api.chat(
                ChatModel(message="Hi", chat_id=42),
                {"user_id": 7},
            )

        create_new_chat.assert_not_called()
        self.assertEqual(
            save_message.call_args_list,
            [
                call(42, "user", "Hi"),
                call(42, "assistant", "Hello"),
            ],
        )
        save_memory.assert_not_called()
        self.assertEqual(result, {"response": "Hello", "chat_id": 42})

    def test_unchanged_chat_history_is_not_extracted_twice(self):
        history = [{"role": "user", "content": "Remember this"}]
        response = MagicMock()
        response.choices[0].message.content = '{"new_memories": [], "updates": []}'
        with (
            patch.object(agent_memory, "extract_memory", return_value={"memories": []}) as extract,
            patch.object(agent_memory, "get_memory", return_value=[]),
            patch.object(agent_memory, "ask_agent", return_value=response),
        ):
            first_result = agent_memory.save_memory(history, user_id=7, chat_id=42)
            second_result = agent_memory.save_memory(history, user_id=7, chat_id=42)

        self.assertTrue(first_result)
        self.assertFalse(second_result)
        extract.assert_called_once_with(history)


if __name__ == "__main__":
    unittest.main()
