import json
import unittest

from tools import TOOL_DEFINITIONS


class ToolDefinitionTests(unittest.TestCase):
    def test_definitions_serialize_as_openai_function_tools(self):
        definitions = json.loads(json.dumps(TOOL_DEFINITIONS))

        for definition in definitions:
            self.assertIsInstance(definition, dict)
            self.assertEqual(definition.get("type"), "function")

            function = definition.get("function")
            self.assertIsInstance(function, dict)
            self.assertIsInstance(function.get("name"), str)

            parameters = function.get("parameters")
            self.assertIsInstance(parameters, dict)
            self.assertEqual(parameters.get("type"), "object")


if __name__ == "__main__":
    unittest.main()
