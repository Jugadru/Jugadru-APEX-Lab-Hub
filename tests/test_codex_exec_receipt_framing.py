"""JSONL framing regression; valid Unicode content and LF delimiters."""
import json
import unittest
from hub import codex_exec_receipt as m

def trace(delimiter="\n", final=True):
    response = {"edits": [{"content": "alpha\u2028beta\u2029gamma\u0085delta"}]}
    events = [{"type": "thread.started", "thread_id": "fixture"},
              {"type": "turn.started"},
              {"type": "item.completed", "item": {"id": "i", "type": "agent_message",
               "text": json.dumps(response, ensure_ascii=False)}},
              {"type": "turn.completed"}]
    text = delimiter.join(json.dumps(e, ensure_ascii=False) for e in events)
    return (text + (delimiter if final else "")).encode("utf-8"), response

class FramingTests(unittest.TestCase):
    def test_unicode_inside_string(self):
        raw, expected = trace()
        self.assertEqual(m.inspect(raw, 0)[1], expected)

    def test_crlf_and_optional_final_lf(self):
        for separator, final in (("\r\n", True), ("\n", False)):
            raw, expected = trace(separator, final)
            self.assertEqual(m.inspect(raw, 0)[1], expected)

    def test_non_lf_delimiters_rejected(self):
        events = [{"type": "thread.started", "thread_id": "fixture"},
                  {"type": "turn.started"},
                  {"type": "item.completed", "item": {"id": "i", "type": "agent_message",
                   "text": "{}"}}, {"type": "turn.completed"}]
        for sep in ("\r", "\v", "\u2028", "\u0085"):
            with self.subTest(separator=repr(sep)), self.assertRaises(ValueError):
                m.inspect(sep.join(json.dumps(x) for x in events).encode(), 0)
