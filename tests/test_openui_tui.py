"""Tests for openui-tui: lexer, parser, evaluator, renderer, streaming."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openui_tui import ast
from openui_tui.evaluator import Evaluator
from openui_tui.lexer import T, tokenize
from openui_tui.library import Library, load_library
from openui_tui.parser import auto_close, parse, split_statements
from openui_tui.render import Renderer, wrap
from openui_tui.stream import StreamRenderer

ROOT = Path(__file__).resolve().parents[1]
LIB = load_library(ROOT / "demos" / "pulse.json")


class LexerTests(unittest.TestCase):
    def test_minus_is_a_literal_after_equals(self):
        toks = tokenize("a = -3")
        self.assertEqual(toks[2].t, T.NUM)
        self.assertEqual(toks[2].v, -3)

    def test_minus_is_an_operator_after_a_value(self):
        toks = tokenize("a = 4 - 3")
        self.assertEqual([t.t for t in toks[2:5]], [T.NUM, T.MINUS, T.NUM])

    def test_state_variable(self):
        toks = tokenize("$slot = 2")
        self.assertEqual(toks[0].t, T.STATEVAR)
        self.assertEqual(toks[0].v, "$slot")

    def test_pascal_case_is_a_type_and_lowercase_a_reference(self):
        toks = tokenize("a = Card(b)")
        self.assertEqual(toks[2].t, T.TYPE)
        self.assertEqual(toks[4].t, T.IDENT)

    def test_string_escapes(self):
        toks = tokenize(r'a = "line\nbreak"')
        self.assertEqual(toks[2].v, "line\nbreak")

    def test_single_quoted_string(self):
        toks = tokenize("a = 'it\\'s'")
        self.assertEqual(toks[2].v, "it's")

    def test_comments_are_skipped(self):
        toks = tokenize("# a comment\na = 1")
        self.assertTrue(all("comment" not in str(t.v) for t in toks))
        self.assertEqual(toks[1].t, T.IDENT)


class ParserTests(unittest.TestCase):
    def test_forward_reference_resolves(self):
        doc = parse("root = Card([table])\ntable = Table(columns: [\"a\"], rows: [])")
        self.assertEqual(doc.root, "root")
        self.assertEqual(doc.unresolved, [])
        self.assertEqual(doc.statement_count, 2)

    def test_unresolved_reference_is_reported(self):
        doc = parse("root = Card([missing])")
        self.assertIn("missing", doc.unresolved)

    def test_orphans_are_reported(self):
        doc = parse("root = Card([])\nspare = Header(\"unused\")")
        self.assertIn("spare", doc.orphaned)

    def test_auto_close_repairs_a_streaming_string(self):
        text, incomplete = auto_close('root = Header("Patch pl')
        self.assertTrue(incomplete)
        self.assertTrue(text.endswith('")'))
        doc = parse('root = Header("Patch pl')
        self.assertTrue(doc.incomplete)

    def test_auto_close_repairs_brackets(self):
        text, incomplete = auto_close("root = Card([a, b")
        self.assertTrue(incomplete)
        self.assertEqual(text.count("]"), 1)
        self.assertEqual(text.count(")"), 1)

    def test_ternary_across_lines_stays_one_statement(self):
        doc = parse("a = $n > 3 ? \"late\"\n : \"early\"")
        self.assertIn("a", doc.statements)
        self.assertEqual(len(doc.statements), 1)

    def test_ternary_evaluates(self):
        ev = Evaluator(LIB, {"n": 5})
        doc = parse('a = $n > 3 ? "late" : "early"\nroot = Text(a)')
        node = ev.build(doc)
        self.assertEqual(node.props["value"], "late")

    def test_operator_precedence(self):
        ev = Evaluator(LIB, {})
        doc = parse("a = 2 + 3 * 4\nroot = Text(a)")
        self.assertEqual(ev.build(doc).props["value"], 14)

    def test_object_and_array_literals(self):
        doc = parse('root = KV(rows: [{key: "a", value: 1}, {key: "b", value: 2}])')
        rows = doc.statements["root"].named["rows"]
        self.assertEqual(len(rows.els), 2)
        self.assertEqual(rows.els[0].entries[0][0], "key")


class EvaluatorTests(unittest.TestCase):
    def test_state_read_and_write(self):
        ev = Evaluator(LIB, {"slot": 1})
        doc = parse("$slot = 4\nroot = Text($slot)")
        node = ev.build(doc)
        self.assertEqual(node.props["value"], 4)
        self.assertEqual(ev.state["slot"], 4)

    def test_builtins(self):
        ev = Evaluator(LIB, {})
        doc = parse('a = [3, 1, 2]\nroot = Text(@Sum(a) + @Count(a))')
        self.assertEqual(ev.build(doc).props["value"], 9)

    def test_filter_and_sort(self):
        ev = Evaluator(LIB, {})
        doc = parse('rows = [{n: 3}, {n: 1}, {n: 2}]\nf = @Filter(rows, "n", ">", 1)\ns = @Sort(f, "n", false)\nroot = Text(@First(s).n)')
        self.assertEqual(ev.build(doc).props["value"], 2)

    def test_member_on_a_node_reads_a_prop(self):
        ev = Evaluator(LIB, {})
        doc = parse('head = Header("Title", subtitle: "Sub")\nroot = Text(head.subtitle)')
        self.assertEqual(ev.build(doc).props["value"], "Sub")

    def test_unknown_component_is_reported_not_fatal(self):
        ev = Evaluator(LIB, {})
        doc = parse("root = Nope([])")
        node = ev.build(doc)
        self.assertIsNotNone(node)
        self.assertTrue(any("unknown component" in e for e in ev.errors))

    def test_cycle_does_not_hang(self):
        ev = Evaluator(LIB, {})
        doc = parse("root = Card([root])")
        node = ev.build(doc)
        self.assertIsNotNone(node)
        self.assertTrue(any("cycle" in e for e in ev.errors))

    def test_children_are_resolved_in_order(self):
        ev = Evaluator(LIB, {})
        doc = parse('root = Screen([b, a])\na = Text("A")\nb = Text("B")')
        node = ev.build(doc)
        self.assertEqual([c.props["value"] for c in node.children], ["B", "A"])


class RenderTests(unittest.TestCase):
    def test_wrap_respects_width(self):
        self.assertEqual(wrap("one two three", 7), ["one two", "three"])

    def test_render_produces_a_frame(self):
        doc = parse('root = Screen([h, t])\nh = Header("Hi")\nt = Text("body")')
        canvas = Renderer(LIB).render(doc, 40)
        text = canvas.to_text()
        self.assertIn("Hi", text)
        self.assertIn("body", text)

    def test_box_drawing_closes(self):
        doc = parse('root = Card([t], title: "Box")\nt = Text("x")')
        text = Renderer(LIB).render(doc, 30).to_text()
        self.assertIn("╭", text)
        self.assertIn("╯", text)

    def test_table_columns_align(self):
        doc = parse('root = Table(columns: ["a", "b"], rows: [["x", "1"], ["yy", "22"]], align: ["left", "right"])')
        lines = Renderer(LIB).render(doc, 40).to_text().split("\n")
        self.assertEqual(len({len(l) for l in lines if l.startswith("x") or l.startswith("yy")}), 1)

    def test_bars_and_progress_draw(self):
        doc = parse('root = Screen([b, p])\nb = Bar(data: [{label: "a", value: 2}])\np = Progress(value: 0.5)')
        text = Renderer(LIB).render(doc, 40).to_text()
        self.assertIn("█", text)
        self.assertIn("50%", text)

    def test_narrow_width_does_not_crash(self):
        doc = parse('root = Screen([t])\nt = Text("a long line of words that must wrap a lot")')
        for width in (5, 10, 20, 80):
            self.assertIsNotNone(Renderer(LIB).render(doc, width).to_text())


class StreamingTests(unittest.TestCase):
    def test_every_prefix_parses(self):
        text = (ROOT / "demos" / "patch-plan.oui").read_text()
        stream = StreamRenderer(LIB, width=80, height=20)
        for i in range(0, len(text), 7):
            frame = stream.feed(text[i:i + 7])
            self.assertIsNotNone(frame.canvas)
        self.assertFalse(stream.doc.incomplete)
        self.assertEqual(stream.doc.unresolved, [])

    def test_partial_component_still_draws_something(self):
        stream = StreamRenderer(LIB, width=60, height=10)
        stream.feed('root = Header("Par')
        canvas = stream.frame().canvas
        self.assertIn("Par", canvas.to_text())

    def test_final_frame_matches_one_shot_render(self):
        text = 'root = Screen([h])\nh = Header("Hi", subtitle: "there")'
        stream = StreamRenderer(LIB, width=60, height=10)
        stream.feed(text)
        one_shot = Renderer(LIB).render(parse(text), 60)
        a = [l for l in stream.frame().canvas.to_text().split("\n") if l.strip()]
        b = [l for l in one_shot.to_text().split("\n") if l.strip()]
        self.assertEqual(a, b)


class LibraryTests(unittest.TestCase):
    def test_prompt_mentions_every_component(self):
        prompt = LIB.system_prompt()
        for name in LIB.components:
            self.assertIn(name, prompt)

    def test_unknown_primitive_is_rejected(self):
        with self.assertRaises(ValueError):
            Library.from_dict({"components": {"X": {"primitive": "nope"}}})

    def test_roundtrip(self):
        again = Library.from_dict(LIB.to_dict())
        self.assertEqual(set(again.components), set(LIB.components))


if __name__ == "__main__":
    unittest.main()


class MergeTests(unittest.TestCase):
    def test_patch_overrides_by_id(self):
        from openui_tui.merge import merge_statements
        base = 'root = Screen([h])\nh = Header("old")'
        out = merge_statements(base, 'h = Header("new")')
        self.assertIn('Header("new")', out)
        self.assertNotIn('Header("old")', out)

    def test_unreachable_statements_are_dropped(self):
        from openui_tui.merge import merge_statements
        base = 'root = Screen([h])\nh = Header("keep")\nstale = Text("drop me")'
        out = merge_statements(base, 'h = Header("keep")')
        self.assertNotIn("stale", out)

    def test_state_statements_are_kept(self):
        from openui_tui.merge import merge_statements
        base = 'root = Screen([h])\nh = Header("x")\n$slot = 2'
        out = merge_statements(base, 'h = Header("y")')
        self.assertIn("$slot = 2", out)

    def test_new_reachable_statement_is_added(self):
        from openui_tui.merge import merge_statements
        base = 'root = Screen([h])\nh = Header("x")'
        out = merge_statements(base, 'h = Header("x")\nroot = Screen([h, b])\nb = Text("new")')
        self.assertIn('b = Text("new")', out)

    def test_fences_are_stripped(self):
        from openui_tui.merge import merge_statements
        base = 'root = Header("x")'
        out = merge_statements(base, '```\nroot = Header("y")\n```')
        self.assertIn('Header("y")', out)
        self.assertNotIn("```", out)

    def test_merged_program_still_renders(self):
        from openui_tui.merge import merge_statements
        base = 'root = Screen([h])\nh = Header("x")'
        merged = merge_statements(base, 'h = Header("y", subtitle: "z")')
        text = Renderer(LIB).render(parse(merged), 40).to_text()
        self.assertIn("y", text)
        self.assertIn("z", text)
