import json
import unittest
from unittest.mock import Mock, patch

from print_studio.extraction import ExtractedPage
from print_studio.providers import ProviderError, analyse


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.pages = [ExtractedPage(b"image", "sample", 10, 10)]

    @patch("print_studio.providers.requests.post")
    def test_openai_json_is_returned_as_data(self, post):
        response = Mock()
        response.json.return_value = {
            "output": [{"content": [{"type": "output_text", "text": json.dumps({"blocks": []})}]}]
        }
        post.return_value = response
        self.assertEqual(analyse("OpenAI", "secret", "model", self.pages, {}, ""), {"blocks": []})
        self.assertIn("untrusted", post.call_args.kwargs["json"]["input"][0]["content"][0]["text"])

    @patch("print_studio.providers.requests.post")
    def test_invalid_result_fails_without_exposing_provider_error(self, post):
        response = Mock()
        response.json.return_value = {"content": [{"type": "text", "text": "not json"}]}
        post.return_value = response
        with self.assertRaises(ProviderError) as error:
            analyse("Anthropic", "secret", "model", self.pages, {}, "")
        self.assertNotIn("secret", str(error.exception))


if __name__ == "__main__":
    unittest.main()
