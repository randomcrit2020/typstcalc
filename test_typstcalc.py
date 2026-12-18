import math
import unittest
from unittest.mock import patch

from pint.errors import DimensionalityError

import typstcalc


class NativeTypstGridTests(unittest.TestCase):
    def test_automatic_preamble_reserves_height_for_tall_mitex_rows(self):
        self.assertIn("#let calc-block", typstcalc.TYPST_PREAMBLE)
        self.assertIn("inset: (top: 4pt, bottom: 4pt)", typstcalc.TYPST_PREAMBLE)

    def test_magic_emits_automatic_preamble_only_once(self):
        class FakeIPython:
            def __init__(self):
                self.user_ns = {}
                self.magic = None

            def register_magic_function(self, function, *_args):
                self.magic = function

        shell = FakeIPython()
        with patch.object(typstcalc, "display") as mocked_display:
            typstcalc.register(shell)
            shell.magic("define", "auto_preamble_a = 2")
            shell.magic("", "auto_preamble_b = auto_preamble_a + 1")

        first_output = mocked_display.call_args_list[0].args[0].data
        second_output = mocked_display.call_args_list[1].args[0].data
        self.assertIn("#let calc-block", first_output)
        self.assertNotIn("#let calc-block", second_output)
        self.assertIn("#calc-block", first_output)
        self.assertIn("#calc-block", second_output)

    def test_manual_preamble_option_suppresses_automatic_template(self):
        class FakeIPython:
            def __init__(self):
                self.user_ns = {}
                self.magic = None

            def register_magic_function(self, function, *_args):
                self.magic = function

        shell = FakeIPython()
        with patch.object(typstcalc, "display") as mocked_display:
            typstcalc.register(shell)
            shell.magic("define no-preamble", "manual_preamble_a = 2")

        output = mocked_display.call_args.args[0].data
        self.assertNotIn("#let calc-block", output)
        self.assertIn("#calc-block", output)

    def test_comment_parses_symbol_label_and_description(self):
        symbol, description, label = typstcalc._parse_comment(
            r"symbol=\frac{q_2}{q_1}; label=eq-capacity-ratio | Capacity ratio"
        )

        self.assertEqual(symbol, r"\frac{q_2}{q_1}")
        self.assertEqual(description, "Capacity ratio")
        self.assertEqual(label, "eq-capacity-ratio")

    def test_comment_rejects_invalid_typst_label(self):
        with self.assertRaisesRegex(ValueError, "Typst equation labels"):
            typstcalc._parse_comment("label=eq capacity")

    def test_reprinting_variable_does_not_duplicate_equation_label(self):
        name = "numbered_value_for_reprint_test"
        previous = typstcalc._calc_var(
            name, "x", 3, "Original equation", "eq-original-equation"
        )
        typstcalc.calc_vars[name] = previous
        try:
            reprinted = typstcalc._lookup_calc_var(name, {name: 3})
        finally:
            typstcalc.calc_vars.pop(name, None)

        self.assertEqual(reprinted.equation_label, "")

    def test_explicit_fraction_display_symbol_preserves_latex(self):
        variable = typstcalc._calc_var(
            name="ratio_q_explicit",
            symbol_text=r"\frac{q_2}{q_1}",
            value=0.5,
            description="Capacity ratio",
        )

        self.assertEqual(variable.latex, r"\frac{q_2}{q_1}")

    def test_definition_rows_keep_math_and_comment_separate(self):
        variable = typstcalc.CalcVar(
            name="force",
            symbol=typstcalc.sp.Symbol("F"),
            value=12 * typstcalc.ureg.kN,
            description="Applied force",
        )

        row = typstcalc._definition_row(variable)

        self.assertEqual(row.lhs, "F")
        self.assertEqual(row.rhs, r"12\ \mathrm{kN}")
        self.assertEqual(row.description, "Applied force")

    def test_calculation_rows_mark_only_the_first_row_as_a_new_variable(self):
        lhs = typstcalc.CalcVar(
            name="area",
            symbol=typstcalc.sp.Symbol("A"),
            value=6,
            description="Calculated area",
        )
        namespace = {"b": 2, "h": 3}

        rows = typstcalc._calculation_rows(lhs, "b * h", 6, namespace)

        self.assertTrue(rows[0].starts_new_variable)
        self.assertEqual(rows[0].description, "Calculated area")
        self.assertTrue(all(not row.starts_new_variable for row in rows[1:]))

    def test_note_math_segments_render_as_inline_mitex(self):
        note = typstcalc._typst_note(r"Equilibrium, equal to $T_{\mathrm{max}}$")

        self.assertEqual(
            note, '[#"Equilibrium, equal to "#mi("T_{\\\\mathrm{max}}")]'
        )

    def test_note_without_paired_dollars_stays_a_string(self):
        self.assertEqual(typstcalc._typst_note("Cost in $"), '"Cost in $"')
        self.assertEqual(typstcalc._typst_note(r"From \$5 to \$8"), '"From $5 to $8"')

    def test_note_references_render_as_typst_refs(self):
        note = typstcalc._typst_note("Design load (@tbl-loads).")

        self.assertEqual(
            note, '[#"Design load ("#ref(label("tbl-loads"))#")."]'
        )

    def test_note_references_combine_with_math(self):
        note = typstcalc._typst_note(r"Limit $V_u$ from @eq-shear:max, see @sec-2")

        self.assertEqual(
            note,
            '[#"Limit "#mi("V_u")#" from "#ref(label("eq-shear:max"))'
            '#", see "#ref(label("sec-2"))]',
        )

    def test_note_at_signs_that_are_not_references_stay_text(self):
        self.assertEqual(typstcalc._typst_note("Mail a@b.com"), '"Mail a@b.com"')
        self.assertEqual(typstcalc._typst_note(r"Literal \@tbl-loads"), '"Literal @tbl-loads"')
        self.assertEqual(typstcalc._typst_note("Price @ 5"), '"Price @ 5"')

    def test_typst_block_groups_equation_trails_and_uses_safe_strings(self):
        rows = [
            typstcalc.CalcRow("a", "x + y", 'Quoted "note" #1'),
            typstcalc.CalcRow("", "3"),
            typstcalc.CalcRow("b", r"\frac{1}{2}", ""),
        ]

        output = typstcalc.typst_calc_block(rows)

        self.assertIn(
            '(mitex("\\\\begin{aligned}\\na &= x + y\\\\\\\\\\n&= 3\\n\\\\end{aligned}"), "Quoted \\"note\\" #1")',
            output,
        )
        self.assertIn(
            '(mitex("\\\\begin{aligned}\\nb &= \\\\frac{1}{2}\\n\\\\end{aligned}"), none)',
            output,
        )
        self.assertNotIn(r"\text{Quoted", output)

    def test_typst_block_emits_label_only_for_numbered_equation(self):
        rows = [
            typstcalc.CalcRow(
                "a", "x + y", "Numbered note", "eq-numbered-result"
            ),
            typstcalc.CalcRow("", "3"),
            typstcalc.CalcRow("b", "4", "Unnumbered note"),
        ]

        output = typstcalc.typst_calc_block(rows)

        self.assertIn(', "Numbered note", "eq-numbered-result"),', output)
        self.assertIn(', "Unnumbered note"),', output)
        self.assertNotIn('"Unnumbered note", "', output)

    def test_balancing_preserves_complete_three_row_calculations(self):
        rows = []
        for index in range(4):
            rows.extend(
                (
                    typstcalc.CalcRow(f"x_{index}", "formula", f"Note {index}"),
                    typstcalc.CalcRow("", "substitution"),
                    typstcalc.CalcRow("", "result"),
                )
            )

        chunks = typstcalc._chunk_aligned_rows(rows, max_rows=9)

        self.assertEqual([len(chunk) for chunk in chunks], [6, 6])
        self.assertTrue(all(chunk[0].starts_new_variable for chunk in chunks))


class SymbolicProductTests(unittest.TestCase):
    def test_adjacent_numeric_factors_use_cdot(self):
        self.assertEqual(typstcalc._symbolic_latex("0.75*0.2*P"), r"0.75 \cdot 0.2 P")

    def test_unit_followed_by_symbol_uses_cdot(self):
        self.assertEqual(
            typstcalc._symbolic_latex("0.8*ureg.ksi*(B*Y)"),
            r"0.8\ \mathrm{ksi} \cdot B Y",
        )

    def test_sum_factor_is_grouped(self):
        self.assertEqual(typstcalc._symbolic_latex("(a+b)*c"), r"\left(a + b\right) c")

    def test_negative_factor_is_grouped(self):
        self.assertEqual(typstcalc._symbolic_latex("a*-b"), r"a \left(-b\right)")

    def test_coefficient_before_symbols_stays_implicit(self):
        self.assertEqual(typstcalc._symbolic_latex("2*a*b"), "2 a b")

    def test_subtracted_sum_is_grouped(self):
        self.assertEqual(typstcalc._symbolic_latex("a-(b-c)"), r"a - \left(b - c\right)")
        self.assertEqual(typstcalc._symbolic_latex("a-(b+c)"), r"a - \left(b + c\right)")

    def test_negated_sum_is_grouped(self):
        self.assertEqual(typstcalc._symbolic_latex("-(a+b)"), r"-\left(a + b\right)")


class SubstitutedGroupingTests(unittest.TestCase):
    """Substituted-value rows must keep the grouping of the source expression."""

    def setUp(self):
        self.ns = {"ureg": typstcalc.ureg}

    def sub(self, expression):
        return typstcalc._substituted_latex(expression, self.ns)

    def test_sum_factor_is_grouped(self):
        self.assertEqual(self.sub("2*(3-1)"), r"2 \cdot \left(3 - 1\right)")
        self.assertEqual(self.sub("(3-1)*2"), r"\left(3 - 1\right) \cdot 2")

    def test_sum_factor_in_division_is_grouped(self):
        self.assertEqual(self.sub("5-(1-0.25)*20/2"), r"5 - \frac{\left(1 - 0.25\right) \cdot 20}{2}")

    def test_division_keeps_the_fraction_layout_of_the_symbolic_row(self):
        # a·2·b/c·d: the symbolic row is \frac{a 2 b}{c} d, so the values stack the same way.
        self.assertEqual(typstcalc._symbolic_latex("a*2*b/c*d"), r"\frac{a \cdot 2 b}{c} d")
        self.assertEqual(self.sub("0.7*2*3/4*5"), r"\frac{0.7 \cdot 2 \cdot 3}{4} \cdot 5")
        self.assertEqual(self.sub("2*3/(4*5)"), r"\frac{2 \cdot 3}{4 \cdot 5}")

    def test_subtracted_sum_is_grouped(self):
        self.assertEqual(self.sub("5-(3-1)"), r"5 - \left(3 - 1\right)")

    def test_negated_sum_is_grouped(self):
        self.assertEqual(self.sub("-(3+1)"), r"-\left(3 + 1\right)")

    def test_ungrouped_terms_stay_plain(self):
        self.assertEqual(self.sub("5-3*2"), r"5 - 3 \cdot 2")
        self.assertEqual(self.sub("5+3-1"), r"5 + 3 - 1")


class BreakTreeTests(unittest.TestCase):
    """Long rows carry a tree of break points for Typst to measure and break."""

    def setUp(self):
        self.ns = {"ureg": typstcalc.ureg}

    def tree(self, expression):
        return typstcalc._node(typstcalc._symbolic_latex(expression))

    def items(self, node):
        return [(separator, start, child) for separator, _, start, child in node[1]]

    def test_flat_text_is_the_unbroken_expression(self):
        expression = "sqrt((a/b)**2 + c*(d - e)) + max(a, b, c)/f - abs(g)*2"
        latex = typstcalc._symbolic_latex(expression)

        self.assertEqual(
            latex,
            r"\sqrt{\left(\frac{a}{b}\right)^{2} + c \left(d - e\right)}"
            r" + \frac{\max\left(a, b, c\right)}{f} - \left|g\right| \cdot 2",
        )
        self.assertEqual(typstcalc._flat_latex(latex.node), latex)

    def test_sum_terms_are_break_points_with_leading_operators(self):
        node = self.tree("a + b - c")

        self.assertEqual(node[0], "s")
        self.assertEqual(
            self.items(node),
            [("", "", "a"), (" + ", r"+\: ", "b"), (" - ", r"-\: ", "c")],
        )

    def test_product_factors_break_with_a_times_sign(self):
        node = self.tree("2*a*(b + c)")

        self.assertEqual(
            [(separator, start) for separator, start, _ in self.items(node)],
            [("", ""), (" ", r"\times\: "), (" ", r"\times\: ")],
        )
        self.assertEqual(node[1][2][3][0], "w")

    def test_unit_never_leaves_its_value(self):
        self.assertEqual(self.tree("5*ureg.kN"), r"5\ \mathrm{kN}")
        self.assertEqual(
            typstcalc._node(typstcalc._substituted_latex("2*5*ureg.kN", self.ns)),
            ("s", (("", "", "", "2"), (r" \cdot ", "", r"\times\: ", r"5\ \mathrm{kN}")), "prod"),
        )

    def test_group_keeps_delimiters_and_exponent_around_its_body(self):
        node = self.tree("(a + b)**2")

        self.assertEqual((node[0], node[1], node[3]), ("w", r"\left(", r"\right)^{2}"))
        self.assertEqual(node[2][0], "s")

    def test_fraction_and_radical_expose_their_parts(self):
        fraction = self.tree("(a + b)/c")
        radical = self.tree("sqrt(a + b)")

        self.assertEqual(fraction[0], "f")
        self.assertEqual(fraction[1][0], "s")
        self.assertEqual(fraction[2], "c")
        self.assertEqual((radical[1], radical[3]), (r"\sqrt{", "}"))

    def test_function_arguments_break_after_the_comma(self):
        node = self.tree("max(a, b)")

        self.assertEqual(node[1], r"\max\left(")
        self.assertEqual(
            node[2][1], (("", "", "", "a"), (", ", ",", "", "b"))
        )

    def test_wrap_option_keeps_stacked_arguments_unbreakable(self):
        latex = typstcalc._symbolic_latex("max(a, b, c)", wrap_functions=True)

        self.assertEqual(latex, r"\max\left(\substack{a, b\\c}\right)")
        self.assertFalse(typstcalc._has_break_points(typstcalc._node(latex)))

    def test_breakable_trail_is_emitted_as_a_tree(self):
        rows = [
            typstcalc.CalcRow("x", typstcalc._symbolic_latex("a + b"), "Sum"),
            typstcalc.CalcRow("", "3"),
        ]

        output = typstcalc.typst_calc_block(rows)

        self.assertIn(
            '((lhs: "x", rows: (("s", (("", "", "", "a"), '
            '(" + ", "", "+\\\\: ", "b"), )), "3", )), "Sum"),',
            output,
        )
        self.assertNotIn("mitex(", output)

    def test_trail_without_break_points_stays_finished_latex(self):
        rows = [typstcalc.CalcRow("x", typstcalc._symbolic_latex("a/b"), "Ratio")]

        output = typstcalc.typst_calc_block(rows)

        self.assertIn(
            '(mitex("\\\\begin{aligned}\\nx &= \\\\frac{a}{b}\\n\\\\end{aligned}"), "Ratio")',
            output,
        )

    def test_nobreak_option_emits_finished_latex(self):
        rows = [typstcalc.CalcRow("x", typstcalc._symbolic_latex("a + b"), "Sum")]

        output = typstcalc.typst_calc_block(rows, auto_break=False)

        self.assertIn(
            '(mitex("\\\\begin{aligned}\\nx &= a + b\\n\\\\end{aligned}"), "Sum")',
            output,
        )

    def test_preamble_breaks_before_it_scales(self):
        self.assertIn("#let calc-lines", typstcalc.TYPST_PREAMBLE)
        self.assertIn("min-scale: 0.9", typstcalc.TYPST_PREAMBLE)


class SummationTests(unittest.TestCase):
    """sum(...) over arrays renders as a summation and as its written-out terms."""

    def setUp(self):
        ureg = typstcalc.ureg
        saved = dict(typstcalc.calc_vars)
        self.addCleanup(typstcalc.calc_vars.update, saved)
        self.addCleanup(typstcalc.calc_vars.clear)
        self.ns = {"ureg": ureg}
        self.define("m", "m_i", [4.25, 2.5] * ureg.tonne)
        self.define("x", "x_i", [1.5, 3.0] * ureg.m)
        self.define("g", "g", 9.81 * ureg.m / ureg.s**2)
        self.define("c", "C_{D,i}", [0.7, 1.2, 2.0, 2.1] * ureg.dimensionless)
        self.define("a", "A_i", [10.0, 5.0, 2.0, 1.0] * ureg.m**2)

    def define(self, name, symbol, value):
        self.ns[name] = value
        typstcalc.calc_vars[name] = typstcalc._calc_var(name, symbol, value, "")

    def sub(self, expression):
        return typstcalc._substituted_latex(expression, self.ns)

    def test_symbolic_row_uses_the_summation_sign(self):
        self.assertEqual(typstcalc._symbolic_latex("sum(c*a)"), r"\sum_{i} C_{D,i} A_{i}")
        self.assertEqual(typstcalc._symbolic_latex("g*sum(m*x)"), r"g \sum_{i} m_{i} x_{i}")

    def test_summation_is_grouped_where_it_would_be_ambiguous(self):
        grouped = r"\left(\sum_{i} m_{i} x_{i}\right)"
        self.assertEqual(typstcalc._symbolic_latex("sum(m*x)*g"), grouped + " g")
        self.assertEqual(typstcalc._symbolic_latex("sum(m*x)**2"), grouped + "^{2}")
        self.assertEqual(
            typstcalc._symbolic_latex("sum(m + x)"), r"\sum_{i} \left(m_{i} + x_{i}\right)"
        )

    def test_short_sum_writes_every_factor(self):
        terms = (
            r"4.25\ \mathrm{t} \cdot 1.5\ \mathrm{m} + 2.5\ \mathrm{t} \cdot 3\ \mathrm{m}"
        )
        self.assertEqual(self.sub("sum(m*x)"), terms)
        self.assertEqual(
            self.sub("g*sum(m*x)"),
            r"9.81\ \frac{\mathrm{m}}{\mathrm{s}^{2}} \cdot \left(" + terms + r"\right)",
        )
        self.assertEqual(self.sub("5 - sum(m*x)"), r"5 - \left(" + terms + r"\right)")

    def test_array_values_are_restored_after_writing_the_terms(self):
        self.sub("sum(m*x)")
        self.assertEqual(len(typstcalc.calc_vars["m"].value), 2)

    def test_longer_sum_writes_the_value_of_each_term(self):
        self.assertEqual(
            self.sub("sum(c*a)"), r"\left(7 + 6 + 4 + 2.1\right)\ \mathrm{m}^{2}"
        )
        self.assertEqual(
            self.sub("2*sum(c*a)"), r"2 \cdot \left(7 + 6 + 4 + 2.1\right)\ \mathrm{m}^{2}"
        )

    def test_very_long_sum_is_shortened(self):
        self.define("n", "n_i", list(range(1, 21)) * typstcalc.ureg.dimensionless)
        latex = self.sub("sum(n)")
        self.assertTrue(latex.startswith("1 + 2 + 3"))
        self.assertTrue(latex.endswith(r"11 + \dots + 20"))

    def test_negative_terms_are_grouped(self):
        self.define("v", "v_i", [4, -3] * typstcalc.ureg.kN)
        self.assertEqual(
            self.sub("sum(v)"), r"4\ \mathrm{kN} + \left(-3\ \mathrm{kN}\right)"
        )

    def test_scalar_argument_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "array expression"):
            self.sub("sum(g)")

    def test_array_definition_lists_its_entries(self):
        self.assertEqual(
            typstcalc.q_latex(self.ns["m"]), r"\left(4.25, 2.5\right)\ \mathrm{t}"
        )

    def test_hidden_cell_registers_without_printing(self):
        class FakeIPython:
            def __init__(self):
                self.user_ns = {}
                self.magic = None

            def register_magic_function(self, function, *_args):
                self.magic = function

        shell = FakeIPython()
        with patch.object(typstcalc, "display") as mocked_display:
            typstcalc.register(shell)
            shell.magic("define hidden", "hid_a = [1, 2] * ureg.m  # symbol=a_i")
            mocked_display.assert_not_called()
            shell.magic("", "hid_s = sum(hid_a)  # symbol=S")

        output = mocked_display.call_args.args[0].data
        self.assertIn("#let calc-block", output)
        self.assertIn(r"\\sum_{i} ", output)
        self.assertEqual(shell.user_ns["hid_s"], 3 * typstcalc.ureg.m)


class TranscendentalFunctionTests(unittest.TestCase):
    """ln, exp and pi, as used for logarithmic decrements and natural frequencies."""

    def setUp(self):
        ureg = typstcalc.ureg
        self.ns = {"ureg": ureg, "ln": typstcalc.ln, "exp": typstcalc.exp, "pi": math.pi}

    def test_ln_and_exp_render_like_named_functions(self):
        self.assertEqual(typstcalc._symbolic_latex("ln(u_1/u_2)"), r"\ln\left(\frac{u_{1}}{u_{2}}\right)")
        self.assertEqual(typstcalc._symbolic_latex("exp(2*pi*zeta)"), r"\exp\left(2 \pi \zeta\right)")

    def test_substituted_row_keeps_the_function_and_pi(self):
        self.assertEqual(
            typstcalc._substituted_latex("ln(5/2.5)/(2*pi*4)", self.ns),
            r"\frac{\ln\left(\frac{5}{2.5}\right)}{2 \cdot \pi \cdot 4}",
        )

    def test_values_of_dimensionless_quantities(self):
        ureg = typstcalc.ureg
        self.assertAlmostEqual(typstcalc.ln((5 * ureg.cm) / (2.5 * ureg.cm)), math.log(2))
        self.assertAlmostEqual(typstcalc.exp(0.5 * ureg.dimensionless), math.exp(0.5))
        self.assertAlmostEqual(typstcalc.ln(math.e), 1.0)

    def test_sqrt_keeps_the_unit_of_a_quantity(self):
        ureg = typstcalc.ureg
        omega = typstcalc.sqrt((1600 * ureg.kN / ureg.m) / (10132 * ureg.kg))
        self.assertAlmostEqual(omega.to(1 / ureg.s).magnitude, math.sqrt(1.6e6 / 10132))
        period = 2 * math.pi * typstcalc.sqrt((10132 * ureg.kg) / (1600 * ureg.kN / ureg.m))
        self.assertAlmostEqual(period.to(ureg.s).magnitude, 2 * math.pi * math.sqrt(10132 / 1.6e6))
        self.assertEqual(typstcalc.sqrt(9), 3.0)

    def test_dimensional_argument_is_rejected(self):
        with self.assertRaises(DimensionalityError):
            typstcalc.ln(5 * typstcalc.ureg.cm)
        with self.assertRaises(DimensionalityError):
            typstcalc.exp(1 * typstcalc.ureg.s)

    def test_magic_provides_the_functions_and_pi(self):
        class FakeIPython:
            def __init__(self):
                self.user_ns = {}
                self.magic = None

            def register_magic_function(self, function, *_args):
                self.magic = function

        shell = FakeIPython()
        with patch.object(typstcalc, "display") as mocked_display:
            typstcalc.register(shell)
            shell.magic("define hidden", "u_a = 5 * ureg.cm\nu_b = 2.5 * ureg.cm\nj_c = 4")
            shell.magic("", "zeta_t = ln(u_a/u_b)/(2*pi*j_c)  # symbol=\\zeta")
        self.assertAlmostEqual(float(shell.user_ns["zeta_t"]), math.log(2) / (8 * math.pi))
        output = mocked_display.call_args.args[0].data
        self.assertIn(r"\\ln\\left(", output)


if __name__ == "__main__":
    unittest.main()
