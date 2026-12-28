import copy
import json
import unittest

from nb_output_review.review import cells, review


def code(key, source="display(value)", outputs=None):
    return {
        "cell_type": "code",
        "id": key,
        "source": source,
        "metadata": {},
        "execution_count": 1,
        "outputs": [] if outputs is None else outputs,
    }


def notebook(items):
    return json.dumps({"nbformat": 4, "nbformat_minor": 5, "metadata": {}, "cells": items}).encode()


def report(a, b):
    return review(cells(notebook(a), "before"), cells(notebook(b), "after"))


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.display = {"output_type": "display_data", "data": {"text/plain": "3"}, "metadata": {}}
        self.base = [code("inputs", "value = 3"), code("show", outputs=[self.display])]

    def test_edited_source_marks_only_unchanged_outputs(self):
        after = copy.deepcopy(self.base)
        after[1]["source"] = "display(value + 1)"
        self.assertEqual(
            report(self.base, after)["findings"],
            [{"cell": 2, "id": "show", "reason": "direct", "outputs": ["display_data"]}],
        )
        after[1]["outputs"][0]["data"]["text/plain"] = "4"
        self.assertEqual(report(self.base, after)["findings"], [])
        after[1]["outputs"] = []
        self.assertEqual(report(self.base, after)["findings"], [])

    def test_upstream_addition_edit_deletion_and_move(self):
        for prefix in ([code("inputs", "value = 4")], [], [code("new"), self.base[0]]):
            findings = report(self.base, [*prefix, self.base[1]])["findings"]
            self.assertEqual([(r["id"], r["reason"]) for r in findings], [("show", "upstream")])
        self.assertEqual(report(self.base, list(reversed(self.base)))["findings"][0]["cell"], 1)

    def test_earlier_outputs_and_markdown_are_untouched(self):
        first = code("first", outputs=[self.display])
        note = {"id": "note", "cell_type": "markdown", "source": "Title"}
        old = [first, *self.base]
        after = [note, first, code("inputs", "value = 4"), self.base[1]]
        self.assertEqual([r["cell"] for r in report(old, after)["findings"]], [4])
        self.assertEqual(report(old, [note, *old, code("extra")])["findings"], [])

    def test_new_ids_have_no_baseline(self):
        new = code("new", outputs=[self.display])
        result = report(self.base, [new])
        self.assertEqual(
            result, {"findings": [], "paired_saved_cells": 0, "unpaired_saved_ids": ["new"]}
        )

    def test_equivalent_source_encodings_match(self):
        a = code("show", ["x = 2\r\n", "print(x)"], [self.display])
        b = code("show", "x = 2\nprint(x)", [self.display])
        self.assertEqual(report([a], [b])["findings"], [])

    def test_normalizes_stream_text_and_execution_counters(self):
        outputs = [
            {"output_type": "stream", "name": "stdout", "text": ["a\n", "b"]},
            {
                "output_type": "execute_result",
                "data": {"text/plain": ["ab"]},
                "metadata": {},
                "execution_count": 2,
            },
        ]
        new = copy.deepcopy(outputs)
        new[0]["text"] = "a\nb"
        new[1].update(execution_count=8, data={"text/plain": "ab"})
        self.assertEqual(
            len(report([code("x", "1", outputs)], [code("x", "2", new)])["findings"]), 1
        )

    def test_json_mime_values_keep_structure_and_types(self):
        for mime in ("application/json", "application/vnd.example+json"):
            for prior, candidate in [(["a", "b"], "ab"), (True, 1)]:
                a = code("x", "1", [{"output_type": "display_data", "data": {mime: prior}}])
                b = code("x", "2", [{"output_type": "display_data", "data": {mime: candidate}}])
                self.assertEqual(report([a], [b])["findings"], [])

    def test_errors_and_images_are_reported_without_their_payload(self):
        outs = [
            {
                "output_type": "error",
                "ename": "ValueError",
                "evalue": "private example",
                "traceback": ["private example"],
            },
            {
                "output_type": "display_data",
                "data": {"image/png": "opaque-example"},
                "metadata": {},
            },
        ]
        result = report([code("x", "1", outs)], [code("x", "2", outs)])
        self.assertEqual(result["findings"][0]["outputs"], ["error", "display_data"])
        for hidden in ("opaque-example", "private example"):
            self.assertNotIn(hidden, json.dumps(result))

    def test_ambiguous_ids_and_invalid_inputs_are_rejected(self):
        for raw in [
            b"not JSON",
            notebook([code("a"), code("a")]),
            notebook([code(None)]),
            notebook([code("bad id")]),
            notebook([dict(code("bad"), outputs=None)]),
            notebook([dict(code("bad"), source=1)]),
            b'{"nbformat":3,"cells":[]}',
        ]:
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "baseline"):
                cells(raw, "baseline")
