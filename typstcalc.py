"""IPython cell magic for handcalcs-style Typst/MiTeX calculation output.

Load in a notebook with:

    %load_ext typstcalc

Then use:

    %%typstcalc define
    f_c = 50 * ureg.MPa  # symbol=f'_c | Concrete strength

    %%typstcalc
    E_c = 4700 * sqrt(mag(f_c, ureg.MPa)) * ureg.MPa >> ureg.GPa  # Elastic modulus

Comment syntax after "#":

    # Explanation only
    # symbol=f'_c
    # symbol=E_c | Explanation rendered in the aligned comment column
    # symbol=E_c; label=eq-elastic-modulus | Numbered and referenceable equation

"symbol=" is only for display. It tells the magic what LaTeX/SymPy symbol to
print on the left-hand side, while the Python variable name remains the name
before "=". For example, Python uses f_c, but the equation can display f'_c.

Use ">> unit" at the end of an expression to convert the calculated Pint
quantity before it is displayed and stored, e.g. ">> ureg.GPa".

To print a value that was already defined or calculated in an earlier
%%typstcalc cell, write the variable name without "=":

    A_s_8 | Area of reinforcement # 8

Sums over tabulated data use arrays and sum(...), rendered as a summation over
i.  "define hidden" registers arrays that a table already shows:

    %%typstcalc define hidden
    C_D = [0.7, 1.2] * ureg.dimensionless  # symbol=C_{D,i}
    A = [12.5, 4.0] * ureg.m**2  # symbol=A_i

    %%typstcalc
    A_D = sum(C_D * A)  # symbol=A_D | Effective area

The first calculation cell in each IPython session automatically includes the
raw Typst/MiTeX preamble required by the generated ``#calc-block`` calls.  Use
``%%typstcalc ... no-preamble`` only when the document provides a custom
``calc-block`` implementation itself.
"""

import ast
import json
import math
import re
from contextlib import contextmanager
from dataclasses import dataclass, replace

import sympy as sp
from IPython.display import Markdown, display
from pint import Quantity, UnitRegistry

ureg = UnitRegistry()
Q_ = ureg.Quantity
def sqrt(value):
    # A quantity keeps its unit (sqrt of s^2 is s); a plain number uses math.sqrt.
    if isinstance(value, Quantity):
        return value**0.5
    return math.sqrt(value)


ceil = math.ceil
floor = math.floor
calc_max = max
calc_vars = {}

# Function names that should render as a mathematical maximum.  The older
# calc_max name is kept for notebooks that already used it, while plain max(...)
# lets new cells read like normal Python.
MAX_FUNCTION_NAMES = {"max", "calc_max"}
MIN_FUNCTION_NAMES = {"min"}
TRIG_FUNCTION_NAMES = {"sin", "cos", "tan", "cot"}
TRIG_LATEX = {"sin": r"\sin", "cos": r"\cos", "tan": r"\tan", "cot": r"\cot"}
# Functions of a dimensionless argument, written like the trigonometric ones.
TRANSCENDENTAL_LATEX = {"ln": r"\ln", "exp": r"\exp"}
FUNCTION_LATEX = {**TRIG_LATEX, **TRANSCENDENTAL_LATEX}
# Keeping each generated grid short gives the Typst page builder frequent,
# useful break points and avoids both bottom-margin overflow and avoidable
# half-empty pages.  The historical constant names remain part of the small
# public surface used by existing notebooks.
MAX_ALIGNED_ROWS_PER_BLOCK = 9
MAX_ALIGNED_ROWS_TOGETHER = 15
WRAPPED_FUNCTION_ARGS_PER_ROW = 2
# Substituted row of sum(...): factors are written out up to the first limit,
# then only the value of each term, and beyond the second limit the middle
# terms are replaced by dots.
MAX_SUM_TERMS_WITH_FACTORS = 3
MAX_SUM_TERMS_SHOWN = 12

# Raw Typst emitted before the first calculation block in each IPython session.
# Keeping this template in the extension makes notebooks self-contained: users
# do not need to know that generated rows call a document-level calc-block.
TYPST_PREAMBLE = r'''```{=typst}
#import "@preview/mitex:0.2.7": *

// Lines stacked inside delimiters (a broken sum in parentheses, under a
// radical or over a fraction bar), centred on the math axis.
#let calc-stack(arg0: none, it) = context {
  let level = if type(arg0) == content and arg0.has("text") { arg0.text } else { "0" }
  let styled = if level == "0" { math.display(it) } else if level == "1" {
    math.inline(it)
  } else if level == "2" { math.script(it) } else { math.sscript(it) }
  let lines = pad(y: 0.4em, block(math.op(styled)))
  box(baseline: measure(lines).height / 2 - 0.25em, lines)
}
#let calc-scope = mitex-scope + (alignedat: calc-stack)
#let calc-math(latex) = math.equation(
  block: true,
  eval("$" + mitex-convert(latex) + "$", scope: calc-scope),
)
#let calc-styles = ("", "\\textstyle ", "\\scriptstyle ", "\\scriptscriptstyle ")

// A break tree is a LaTeX string, ("s", items) for a sum, product or argument
// list with items (separator, break-end, break-start, tree), ("w", before,
// tree, after) for delimiters, or ("f", numerator, denominator).
#let calc-flat(node) = {
  if type(node) == str { node } else if node.at(0) == "s" {
    node.at(1).map(item => item.at(0) + calc-flat(item.at(3))).join()
  } else if node.at(0) == "w" {
    node.at(1) + calc-flat(node.at(2)) + node.at(3)
  } else { "\\frac{" + calc-flat(node.at(1)) + "}{" + calc-flat(node.at(2)) + "}" }
}

#let calc-join(lines, level) = if lines.len() == 1 { lines.first() } else {
  (
    "\\begin{alignedat}{" + str(level) + "}"
      + lines.map(line => "&" + line).join("\\\\")
      + "\\end{alignedat}"
  )
}

// Break a tree into lines no wider than `width`, measuring every candidate
// line as it will be typeset.  Terms fill each line in order; when one term
// alone is too wide, its own contents are broken inside its delimiters.
#let calc-lines(node, width, level) = {
  if type(node) == str { return (node,) }
  let level = calc.min(level, 3)
  let w(latex) = measure(calc-math(calc-styles.at(level) + latex)).width
  let flat = calc-flat(node)
  let flat-width = w(flat)
  if flat-width <= width { return (flat,) }
  if node.at(0) == "w" {
    let body = node.at(2)
    let inside = width - (flat-width - w(calc-flat(body)))
    return (node.at(1) + calc-join(calc-lines(body, inside, level), level) + node.at(3),)
  }
  if node.at(0) == "f" {
    let inner = calc.min(level + 1, 3)
    let wi(part) = measure(calc-math(calc-styles.at(inner) + calc-flat(part))).width
    let inside = width - (flat-width - calc.max(wi(node.at(1)), wi(node.at(2))))
    let parts = node.slice(1).map(part => calc-join(calc-lines(part, inside, inner), inner))
    return ("\\frac{" + parts.at(0) + "}{" + parts.at(1) + "}",)
  }
  let pack(limit) = {
    let lines = ()
    let widths = ()
    let current = none
    let current-width = 0pt
    let closed = false
    let nested = false
    for (index, item) in node.at(1).enumerate() {
      let (separator, break-end, break-start, child) = item
      let child-flat = calc-flat(child)
      if current != none and not closed {
        let candidate = current + separator + child-flat
        let candidate-width = w(candidate)
        if candidate-width <= limit {
          current = candidate
          current-width = candidate-width
          continue
        }
      }
      if current != none {
        lines.push(current + break-end)
        widths.push(current-width)
      }
      closed = false
      let lead = if index == 0 { separator } else { break-start }
      current = lead + child-flat
      current-width = w(current)
      if current-width > width and type(child) != str {
        let inside = width - (current-width - w(child-flat))
        let broken = calc-lines(child, inside, level)
        nested = true
        if child.at(0) == "s" and broken.len() > 1 {
          // A chain broken inside another (a long product within a sum):
          // indent its continuation lines and start the next term on a
          // fresh line.
          lines.push(lead + broken.first())
          widths.push(width)
          for line in broken.slice(1, -1) {
            lines.push("\\quad " + line)
            widths.push(width)
          }
          current = "\\quad " + broken.last()
          closed = true
        } else {
          current = lead + calc-join(broken, level)
        }
        current-width = w(current)
      }
    }
    lines.push(current)
    widths.push(current-width)
    (lines, widths, nested)
  }
  let (lines, widths, nested) = pack(width)
  if lines.len() > 1 and not nested {
    // Same number of lines with the narrowest block: no orphan last line.
    let low = widths.sum() / lines.len()
    let high = width
    for _ in range(3) {
      let middle = (low + high) / 2
      let (balanced, ..) = pack(middle)
      if balanced.len() == lines.len() {
        lines = balanced
        high = middle
      } else { low = middle }
    }
  }
  lines
}

// One variable's equation trail: (lhs: latex, rows: break trees).  With
// `width: none` every row stays on one line.
#let calc-eq(equation, width) = {
  let lead = if width == none { 0pt } else {
    (
      measure(calc-math("\\begin{aligned}" + equation.lhs + " &= 0\\end{aligned}")).width
        - measure(calc-math("0")).width
    )
  }
  let rows = ()
  for (index, node) in equation.rows.enumerate() {
    let lines = if width == none { (calc-flat(node),) } else {
      calc-lines(node, width - lead, 0)
    }
    rows.push((if index == 0 { equation.lhs + " " } else { "" }) + "&= " + lines.first())
    for line in lines.slice(1) { rows.push("&\\phantom{{}={}} " + line) }
  }
  calc-math("\\begin{aligned}\n" + rows.join("\\\\\n") + "\n\\end{aligned}")
}

// Fit an equation to its column.  Break trees are broken into lines when
// the equation would have to shrink below `min-scale`; what still does not
// fit (or any finished content) is scaled down.
#let calc-fit(body, side: left, min-scale: 0.9) = layout(size => {
  let boxed = if type(body) == dictionary {
    let whole = box(calc-eq(body, none))
    if measure(whole).width * min-scale <= size.width { whole } else {
      box(calc-eq(body, size.width))
    }
  } else { box(body) }
  let natural = measure(boxed)
  let fitted = if natural.width > size.width {
    let factor = size.width / natural.width
    scale(x: factor * 100%, y: factor * 100%, reflow: true, boxed)
  } else { boxed }
  align(side, fitted)
})

#let calc-block(rows, note-align: left, min-scale: 0.9) = block(
  width: 100%,
  above: 12pt,
  below: 12pt,
)[
  #let cells = ()
  #for row in rows {
    let equation = row.at(0)
    let note = row.at(1)
    let equation-label = if row.len() > 2 { row.at(2) } else { none }
    let fitted-equation = calc-fit(equation, side: center, min-scale: min-scale)
    let equation-body = if equation-label == none {
      fitted-equation
    } else {
      [#math.equation(block: true, numbering: "(1)")[#fitted-equation]
      #label(equation-label)]
    }
    cells.push(equation-body)
    let note-body = if note == none { [] } else {
      [#set par(justify: false); #text(note)]
    }
    cells.push(grid.cell(align: note-align + top, note-body))
  }
  #grid(
    columns: (5.3fr, 3.7fr),
    column-gutter: 4mm,
    row-gutter: 4pt,
    // Count padding in each row's height so tall MiTeX content cannot overlap.
    inset: (top: 4pt, bottom: 4pt),
    align: (center + top, note-align + top),
    ..cells,
  )
]
```'''


@dataclass
class CalcVar:
    name: str
    symbol: sp.Symbol
    value: object
    description: str = ""
    display_latex: str = ""
    equation_label: str = ""

    @property
    def latex(self):
        if self.display_latex:
            return self.display_latex
        return sp.latex(self.symbol)


@dataclass(frozen=True)
class CalcRow:
    """One equation-grid row before it is serialized to Typst."""

    lhs: str
    rhs: str
    description: str = ""
    equation_label: str = ""

    @property
    def starts_new_variable(self):
        return bool(self.lhs)


def _calc_var(name, symbol_text, value, description, equation_label=""):
    """Create a calculation variable with an optional display-only symbol.

    Plain names such as "f_c" can safely go through SymPy's printer. Composite
    LaTeX snippets such as "E_{s} A_{s}" should be preserved literally so they
    render as products instead of a single odd-looking symbol.
    """
    symbol_text = symbol_text or name
    display_latex = ""
    if any(token in symbol_text for token in ("\\", "{", "}", " ")):
        display_latex = symbol_text
    return CalcVar(
        name,
        sp.Symbol(symbol_text),
        value,
        description,
        display_latex,
        equation_label,
    )


def mag(value, unit):
    # Pint quantities need conversion before their magnitude is used inside
    # math functions. Plain numbers can appear after guards such as max(x, 0);
    # in that case they are already dimensionless magnitudes.
    if not hasattr(value, "to"):
        return value
    return value.to(unit).magnitude


def _angle_radians(value):
    if hasattr(value, "to"):
        return value.to(ureg.radian).magnitude
    return value


def sin(value):
    return math.sin(_angle_radians(value))


def cos(value):
    return math.cos(_angle_radians(value))


def tan(value):
    return math.tan(_angle_radians(value))


def cot(value):
    return 1 / tan(value)


def _dimensionless_magnitude(value):
    # A logarithm or exponential of a dimensional quantity has no meaning; Pint
    # raises DimensionalityError here instead of silently dropping the unit.
    if hasattr(value, "to"):
        return value.to(ureg.dimensionless).magnitude
    return value


def ln(value):
    return math.log(_dimensionless_magnitude(value))


def exp(value):
    return math.exp(_dimensionless_magnitude(value))


def _is_array(value):
    """Tell whether a value holds one entry per item of a summation."""

    magnitude = value.magnitude if isinstance(value, Quantity) else value
    return isinstance(magnitude, (list, tuple)) or getattr(magnitude, "ndim", 0) == 1


def _array_latex(value, digits=4):
    """Render the entries once and the shared unit after the closing parenthesis."""

    magnitude = value.magnitude if isinstance(value, Quantity) else value
    body = "" if len(magnitude) == 0 else q_latex(magnitude[0], digits)
    for entry in magnitude[1:]:
        body = _chain_latex("args", body, ", ", q_latex(entry, digits))
    latex = _wrap_latex(body)
    if isinstance(value, Quantity) and not value.unitless:
        latex = _suffix_latex(latex, rf"\ {format(value.units, '~L')}")
    return latex


def q_latex(value, digits=4):
    if _is_array(value):
        return _array_latex(value, digits)
    if isinstance(value, Quantity):
        if value.dimensionless:
            return f"{value.magnitude:.{digits}g}"
        return format(value, f".{digits}g~L")
    if isinstance(value, sp.Basic):
        return sp.latex(value)
    if isinstance(value, (int, float)):
        return f"{value:.{digits}g}"
    return str(value)


def _needs_group(node):
    return isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub))


def _is_sum_call(node):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "sum"
    )


def _sum_argument(node):
    if len(node.args) != 1 or node.keywords:
        raise ValueError("sum() in typstcalc takes exactly one expression")
    return node.args[0]


def _unit_from_ast(node):
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "ureg":
            return getattr(ureg, node.attr)
    if isinstance(node, ast.BinOp):
        left = _unit_from_ast(node.left)
        right = _unit_from_ast(node.right)
        if isinstance(node.op, ast.Pow) and left is not None and isinstance(node.right, ast.Constant):
            return left ** node.right.value
        if isinstance(node.op, ast.Mult) and left is not None and right is not None:
            return left * right
        if isinstance(node.op, ast.Div) and left is not None and right is not None:
            return left / right
    return None


def _unit_latex_from_ast(node):
    unit = _unit_from_ast(node)
    if unit is None:
        return None
    return format(unit, "~L")


class _Tex(str):
    """Flat LaTeX that also remembers where it may be broken across lines.

    The string value is the unbroken expression, so every caller that only
    needs text keeps working.  ``node`` is the break tree sent to Typst, which
    measures the real widths and decides the line breaks:

    * ``str``: LaTeX that is never broken.
    * ``("s", items, kind)``: a sum, product or argument list.  Each item is
      ``(separator, break_end, break_start, node)``; the separator joins the
      item to the previous one on the same line, ``break_end`` closes the
      previous line and ``break_start`` opens the new one when the item moves
      to a continuation line.
    * ``("w", before, node, after)``: delimiters around a node, such as
      parentheses with their exponent or a radical.
    * ``("f", numerator, denominator)``: a fraction.
    """

    def __new__(cls, node):
        text = super().__new__(cls, _flat_latex(node))
        text.node = node
        return text


def _flat_latex(node):
    """Return the unbroken LaTeX of a break tree."""

    if isinstance(node, str):
        return node
    if node[0] == "s":
        return "".join(
            separator + _flat_latex(child) for separator, _, _, child in node[1]
        )
    if node[0] == "w":
        return node[1] + _flat_latex(node[2]) + node[3]
    return rf"\frac{{{_flat_latex(node[1])}}}{{{_flat_latex(node[2])}}}"


def _node(text):
    return getattr(text, "node", None) or str(text)


def _tex(node):
    return node if isinstance(node, str) else _Tex(node)


def _has_break_points(node):
    """Tell whether a break tree offers at least one place to break."""

    if isinstance(node, str):
        return False
    if node[0] == "s":
        return len(node[1]) > 1 or any(
            _has_break_points(child) for _, _, _, child in node[1]
        )
    if node[0] == "w":
        return _has_break_points(node[2])
    return _has_break_points(node[1]) or _has_break_points(node[2])


def _append_node(node, suffix):
    """Attach unbreakable LaTeX (a unit, an exponent) after a node."""

    if isinstance(node, str):
        return node + suffix
    if node[0] == "w":
        return ("w", node[1], node[2], node[3] + suffix)
    if node[0] == "f":
        return ("w", "", node, suffix)
    items = list(node[1])
    separator, break_end, break_start, child = items[-1]
    items[-1] = (separator, break_end, break_start, _append_node(child, suffix))
    return ("s", tuple(items), node[2])


def _prepend_node(prefix, node):
    """Attach unbreakable LaTeX (a sign, a unit) before a node."""

    if isinstance(node, str):
        return prefix + node
    if node[0] == "w":
        return ("w", prefix + node[1], node[2], node[3])
    if node[0] == "f":
        return ("w", prefix, node, "")
    items = list(node[1])
    separator, break_end, break_start, child = items[0]
    items[0] = (separator, break_end, break_start, _prepend_node(prefix, child))
    return ("s", tuple(items), node[2])


def _suffix_latex(text, suffix):
    return _tex(_append_node(_node(text), suffix))


def _prefix_latex(prefix, text):
    return _tex(_prepend_node(prefix, _node(text)))


def _group_latex(before, text, after):
    """Enclose text in delimiters that keep a broken body unambiguous."""

    return _Tex(("w", before, _node(text), after))


def _frac_latex(numerator, denominator):
    return _Tex(("f", _node(numerator), _node(denominator)))


# Operator that opens a continuation line, by the separator used when the
# item stays on the same line.  A product broken across lines shows a times
# sign, which stays visible where an implicit product or a dot would not.
_BREAK_START = {
    " + ": r"+\: ",
    " - ": r"-\: ",
    " ": r"\times\: ",
    r" \cdot ": r"\times\: ",
    ", ": "",
}
_BREAK_END = {", ": ","}


def _chain_items(text, kind):
    node = _node(text)
    if not isinstance(node, str) and node[0] == "s" and node[2] == kind:
        return list(node[1])
    return [("", "", "", node)]


def _chain_latex(kind, left, separator, right):
    """Join two operands of a sum, product or argument list.

    Operands of the same kind are merged into one flat list, so a long chain
    can be broken before any of its terms.
    """

    items = _chain_items(left, kind)
    tail = _chain_items(right, kind)
    items.append(
        (
            separator,
            _BREAK_END.get(separator, ""),
            _BREAK_START[separator],
            tail[0][3],
        )
    )
    items.extend(tail[1:])
    return _Tex(("s", tuple(items), kind))


def _wrap_latex(text):
    return _group_latex(r"\left(", text, r"\right)")


def _needs_power_wrap_latex(text):
    return "/" in text or text.startswith(r"\frac")


def _typst_string(text):
    """Serialize text safely as a Typst string literal."""

    return json.dumps(text, ensure_ascii=False)


_NOTE_DOLLAR = re.compile(r"(?<!\\)\$")
# Typst reference syntax inside descriptions: "@tbl-loads" outside math. A
# preceding word character (an e-mail address) or backslash keeps the "@" as
# text, and trailing sentence punctuation is not part of the label.
_NOTE_REF = re.compile(r"(?<![\w\\])@([A-Za-z_](?:[\w\-:.]*[\w\-])?)")


def _note_unescape(text):
    return text.replace("\\$", "$").replace("\\@", "@")


def _typst_text_pieces(text):
    """Split plain description text into Typst string and reference pieces."""

    pieces = []
    position = 0
    for match in _NOTE_REF.finditer(text):
        if match.start() > position:
            pieces.append(f"#{_typst_string(_note_unescape(text[position:match.start()]))}")
        pieces.append(f"#ref(label({_typst_string(match.group(1))}))")
        position = match.end()
    if position < len(text):
        pieces.append(f"#{_typst_string(_note_unescape(text[position:]))}")
    return pieces


def _typst_note(text):
    """Serialize a description with inline math and references.

    Paired ``$...$`` segments render as inline MiTeX and ``@label`` outside
    them renders as a Typst reference to that label (a table, figure, heading
    or numbered equation). Notes with neither stay plain Typst strings.
    ``\\$`` and ``\\@`` write a literal dollar sign and at sign.
    """

    parts = _NOTE_DOLLAR.split(text)
    if len(parts) < 3 or len(parts) % 2 == 0:
        parts = [text]
    if len(parts) == 1 and not _NOTE_REF.search(text):
        return _typst_string(_note_unescape(text))
    pieces = []
    for index, part in enumerate(parts):
        if index % 2:
            pieces.append(f"#mi({_typst_string(part)})")
        elif part:
            pieces.extend(_typst_text_pieces(part))
    return "[" + "".join(pieces) + "]"


def _mitex_content(latex):
    return f"mitex({_typst_string(latex)})" if latex else "[]"


def _row_groups(rows):
    """Group a symbolic equation with its substitution and result rows."""

    groups = []
    group = []
    for row in rows:
        if row.starts_new_variable and group:
            groups.append(group)
            group = []
        group.append(row)
    if group:
        groups.append(group)
    return groups


def _typst_break_tree(node):
    """Serialize a break tree as nested Typst arrays."""

    if isinstance(node, str):
        return _typst_string(node)
    if node[0] == "s":
        items = "".join(
            f"({_typst_string(separator)}, {_typst_string(break_end)}, "
            f"{_typst_string(break_start)}, {_typst_break_tree(child)}), "
            for separator, break_end, break_start, child in node[1]
        )
        return f'("s", ({items}))'
    if node[0] == "w":
        return (
            f'("w", {_typst_string(node[1])}, {_typst_break_tree(node[2])}, '
            f"{_typst_string(node[3])})"
        )
    return f'("f", {_typst_break_tree(node[1])}, {_typst_break_tree(node[2])})'


def _breakable_equation(group):
    """Serialize an equation trail so Typst can break its long rows."""

    lhs = group[0].lhs
    trees = "".join(f"{_typst_break_tree(_node(row.rhs))}, " for row in group)
    return f"(lhs: {_typst_string(lhs)}, rows: ({trees}))"


def typst_calc_block(rows, auto_break=True):
    """Serialize rows for the native Typst calculation grid.

    Each variable's complete equation trail remains in one MiTeX ``aligned``
    group so its equals signs, line spacing, and scale stay consistent.
    Descriptions are emitted as plain Typst strings so the document can wrap
    and align them without allowing the block to exceed its text area; only
    their ``$...$`` segments become inline MiTeX math.

    A trail with a sum, product or argument list is emitted as a break tree
    instead of finished LaTeX.  Typst then measures it in the real column and
    moves terms to continuation lines only when the row does not fit.
    """

    output = ["```{=typst}", "#calc-block(("]
    for group in _row_groups(rows):
        first = group[0]
        if auto_break and any(_has_break_points(_node(row.rhs)) for row in group):
            equation = _breakable_equation(group)
        else:
            equation_rows = []
            for index, row in enumerate(group):
                if index == 0 and row.lhs:
                    equation_rows.append(f"{row.lhs} &= {row.rhs}")
                else:
                    equation_rows.append(f"&= {row.rhs}")
            equation_latex = (r"\\" + "\n").join(equation_rows)
            equation = _mitex_content(
                "\\begin{aligned}\n" + equation_latex + "\n\\end{aligned}"
            )
        description = _short_description(first.description)
        note = _typst_note(description) if description else "none"
        if first.equation_label:
            label = _typst_string(first.equation_label)
            output.append(f"  ({equation}, {note}, {label}),")
        else:
            output.append(f"  ({equation}, {note}),")
    output.extend(("))", "```"))
    return "\n".join(output)


def aligned_block(rows, max_rows=MAX_ALIGNED_ROWS_PER_BLOCK, auto_break=True):
    blocks = []
    for chunk in _chunk_aligned_rows(rows, max_rows=max_rows):
        blocks.append(typst_calc_block(chunk, auto_break=auto_break))
    return "\n\n".join(blocks)


def typst_output(
    rows,
    max_rows=MAX_ALIGNED_ROWS_PER_BLOCK,
    include_preamble=False,
    auto_break=True,
):
    """Build self-contained raw Typst output for one calculation cell."""

    calculations = aligned_block(rows, max_rows=max_rows, auto_break=auto_break)
    if include_preamble:
        return f"{TYPST_PREAMBLE}\n\n{calculations}"
    return calculations


def _chunk_aligned_rows(rows, max_rows=MAX_ALIGNED_ROWS_PER_BLOCK):
    """Split grid output into page-friendly, approximately balanced blocks.

    A normal variable calculation stays together.  Exceptionally long
    calculations are divided into balanced continuation blocks.
    """
    groups = []
    group = []
    for row in rows:
        starts_new_variable = row.starts_new_variable
        if starts_new_variable and group:
            groups.append(group)
            group = []
        group.append(row)
    if group:
        groups.append(group)

    page_groups = []
    for group in groups:
        if len(group) <= max_rows:
            page_groups.append(group)
            continue

        part_count = math.ceil(len(group) / max_rows)
        base_size, extra = divmod(len(group), part_count)
        start = 0
        for part_index in range(part_count):
            part_size = base_size + (1 if part_index < extra else 0)
            page_groups.append(group[start : start + part_size])
            start += part_size

    # First pack whole variables greedily, then rebalance adjacent blocks.  A
    # plain greedy pass can leave a visually awkward tail (for example four
    # three-row calculations become 9 + 3).  Moving the last complete variable
    # from the preceding block produces 6 + 6 while preserving equation
    # integrity and the page-friendly row limit.
    grouped_chunks = []
    chunk = []
    chunk_rows = 0
    for group in page_groups:
        if chunk and chunk_rows + len(group) > max_rows:
            grouped_chunks.append(chunk)
            chunk = []
            chunk_rows = 0
        chunk.append(group)
        chunk_rows += len(group)
    if chunk:
        grouped_chunks.append(chunk)

    for index in range(len(grouped_chunks) - 1, 0, -1):
        previous = grouped_chunks[index - 1]
        current = grouped_chunks[index]
        while len(previous) > 1:
            previous_rows = sum(map(len, previous))
            current_rows = sum(map(len, current))
            moving_rows = len(previous[-1])
            if current_rows + moving_rows > max_rows:
                break
            old_difference = abs(previous_rows - current_rows)
            new_difference = abs(
                (previous_rows - moving_rows) - (current_rows + moving_rows)
            )
            if new_difference >= old_difference:
                break
            current.insert(0, previous.pop())

    return [
        [row for group in grouped_chunk for row in group]
        for grouped_chunk in grouped_chunks
    ]


def register(ipython):
    """Register the %%typstcalc magic in an IPython shell."""
    namespace = ipython.user_ns
    namespace.setdefault("ureg", ureg)
    namespace.setdefault("Q_", Q_)
    namespace.setdefault("sqrt", sqrt)
    namespace.setdefault("ceil", ceil)
    namespace.setdefault("floor", floor)
    namespace.setdefault("max", max)
    namespace.setdefault("calc_max", calc_max)
    namespace.setdefault("mag", mag)
    namespace.setdefault("sin", sin)
    namespace.setdefault("cos", cos)
    namespace.setdefault("tan", tan)
    namespace.setdefault("cot", cot)
    namespace.setdefault("ln", ln)
    namespace.setdefault("exp", exp)
    # pi stays a symbol in both the symbolic and the substituted rows.
    namespace.setdefault("pi", math.pi)
    namespace.setdefault("calc_vars", calc_vars)
    preamble_emitted = False

    def typstcalc(line, cell):
        nonlocal preamble_emitted
        options = set(line.strip().lower().split())
        define_mode = bool(options & {"define", "definitions", "defs", "vars"})
        wrap_functions = bool(options & {"wrap", "breaks", "linebreaks", "autobreaks", "auto-breaks", "cortes"})
        keep_aligned = bool(options & {"align", "aligned", "together"})
        hidden = bool(options & {"hidden", "hide"})
        auto_break = not options & {"nobreak", "no-break", "nobreaks", "no-breaks"}
        manual_preamble = bool(
            options
            & {
                "no-preamble",
                "nopreamble",
                "manual-preamble",
                "manualpreamble",
            }
        )
        max_rows = MAX_ALIGNED_ROWS_TOGETHER if keep_aligned else MAX_ALIGNED_ROWS_PER_BLOCK
        rows = []
        calc_rows = []

        for raw_line in cell.splitlines():
            if not raw_line.strip():
                continue
            reference = _parse_reference_line(raw_line)
            if reference is not None:
                name, description = reference
                calc_var = _lookup_calc_var(name, namespace, description)
                if define_mode:
                    rows.append(_definition_row(calc_var))
                else:
                    calc_rows.append(_definition_row(calc_var))
                continue

            code, comment = _split_code_comment(raw_line)
            if not code:
                continue
            name, expression = _split_assignment(code)
            expression, unit_expression = _split_conversion(expression)
            # Inline comments control presentation:
            #   # plain text
            #       Adds the plain text to the native Typst comment column.
            #   # symbol=E_c
            #       Uses E_c as the rendered left-hand symbol instead of the
            #       Python variable name. This is handy when the Python-safe
            #       name differs from the math notation, e.g. f_c -> f'_c.
            #   # symbol=E_c | Elastic modulus
            #       Uses the symbol before the pipe and the explanation after it.
            symbol_text, description, equation_label = _parse_comment(comment)

            result = eval(expression, namespace)
            if unit_expression:
                # ">> unit" means: evaluate first, then convert the Pint result
                # to the requested display unit before saving and rendering.
                result = result.to(eval(unit_expression, namespace))

            namespace[name] = result
            calc_vars[name] = _calc_var(
                name, symbol_text, result, description, equation_label
            )

            if define_mode:
                rows.append(_definition_row(calc_vars[name]))
            else:
                calc_rows.extend(_calculation_rows(calc_vars[name], expression, result, namespace, wrap_functions=wrap_functions))

        output_rows = rows if define_mode else calc_rows
        if output_rows and not hidden:
            if manual_preamble:
                preamble_emitted = True
            output = typst_output(
                output_rows,
                max_rows=max_rows,
                include_preamble=not preamble_emitted,
                auto_break=auto_break,
            )
            preamble_emitted = True
            display(Markdown(output))

    ipython.register_magic_function(typstcalc, "cell", "typstcalc")


def load_ipython_extension(ipython):
    register(ipython)


def _short_description(text):
    """Return a compact label that fits beside hand-calculation equations.

    Known calculation notes are abbreviated explicitly. Unknown notes are kept
    whole so the document never silently renders clipped labels.
    """
    text = " ".join(text.split())
    replacements = [
        ("Factor de resistencia del acero de refuerzo", "Factor resistencia acero"),
        ("Fluencia del acero Grade 60", "Fluencia acero G60"),
        ("Área nominal de barra #6", "Área barra #6"),
        ("Diámetro nominal de barra #6", "Diámetro barra #6"),
        ("Separación longitudinal de barras embebidas del proveedor", "Separación barras"),
        ("Longitud longitudinal de caja de apoyo", "Longitud caja apoyo"),
        ("Coeficiente de fricción para superficie rugosa", "Coef. fricción"),
        ("Separación máxima en zonas de frenado/sesgo", "Sep. máx. frenado/sesgo"),
        ("Longitud recta mínima de embebido", "Long. mín. embebido"),
        ("Factor de distribución de carga adoptado", "Factor distribución"),
        ("Multiplicador dinámico total para cargas de rueda", "Factor dinámico"),
        ("Longitud efectiva conservadora de distribución longitudinal", "Longitud efectiva"),
        ("Ancho local AASHTO para carga de rueda sobre MBJS", "Ancho rueda AASHTO"),
        ("Separación transversal entre ruedas de un eje", "Sep. ruedas eje"),
        ("Separación real entre barras embebidas usada como longitud tributaria", "Separación tributaria"),
        ("Carga vertical de rueda para caso local de resistencia", "Rueda vertical resistencia"),
        ("Relación entre carga horizontal y carga vertical de rueda", "Relación H/V"),
        ("Carga vertical de rueda para Fatiga I", "Rueda vertical fatiga"),
        ("Carga vertical de eje para Fatiga I", "Eje vertical fatiga"),
        ("Factor de carga para Fatiga I", "Factor fatiga I"),
        ("Profundidad total de caja de apoyo del proveedor", "Altura caja"),
        ("Brazo vertical entre capas de barras embebidas", "Brazo z"),
        ("Separación real entre barras expresada en pies", "Separación en ft"),
        ("Cuantía de anclajes por metro lineal", "Anclajes por m"),
        ("Multiplicador dinámico total para carga de rueda", "Factor dinámico"),
        ("Carga vertical factorizada, caso distribuido por eje", "Vertical eje"),
        ("Carga horizontal factorizada, caso distribuido por eje", "Horizontal eje"),
        ("Carga vertical factorizada, caso local por rueda", "Vertical rueda"),
        ("Carga horizontal factorizada, caso local por rueda", "Horizontal rueda"),
        ("Envolvente vertical factorizada de resistencia por metro lineal", "Envolvente vertical/m"),
        ("Envolvente horizontal factorizada de resistencia por metro lineal", "Envolvente horizontal/m"),
        ("Carga vertical factorizada de resistencia por metro lineal", "Vertical resistencia/m"),
        ("Carga horizontal factorizada de resistencia por metro lineal", "Horizontal resistencia/m"),
        ("Carga vertical factorizada por metro lineal", "Carga vertical/m"),
        ("Carga horizontal factorizada por metro lineal", "Carga horizontal/m"),
        ("Carga vertical total para Fatiga I", "Carga fatiga total"),
        ("Carga vertical total de eje para Fatiga I", "Fatiga total eje"),
        ("Carga vertical total de rueda para Fatiga I", "Fatiga total rueda"),
        ("Carga vertical de fatiga por metro lineal", "Carga fatiga/m"),
        ("Carga vertical de fatiga, caso distribuido por eje", "Fatiga eje"),
        ("Carga vertical de fatiga, caso local por rueda", "Fatiga rueda"),
        ("Envolvente vertical de fatiga por metro lineal", "Envolvente fatiga/m"),
        ("Carga vertical factorizada equivalente por anclaje", "Vertical por anclaje"),
        ("Carga horizontal factorizada equivalente por anclaje", "Horizontal por anclaje"),
        ("Carga vertical factorizada equivalente por anclaje con cuantía continua", "Vertical/barra continua"),
        ("Carga horizontal factorizada equivalente por anclaje con cuantía continua", "Horizontal/barra continua"),
        ("Barras completas bajo el ancho local de rueda", "Barras bajo rueda"),
        ("Reacción vertical total bajo el ancho local de rueda", "Reacción V local"),
        ("Reacción horizontal total bajo el ancho local de rueda", "Reacción H local"),
        ("Carga vertical por barra en chequeo local discreto", "V/barra local"),
        ("Carga horizontal por barra en chequeo local discreto", "H/barra local"),
        ("Envolvente vertical de diseño por barra", "V diseño/barra"),
        ("Envolvente horizontal de diseño por barra", "H diseño/barra"),
        ("Carga vertical de fatiga equivalente por anclaje", "Fatiga por anclaje"),
        ("Carga vertical de fatiga equivalente por anclaje con cuantía continua", "Fatiga/barra continua"),
        ("Cortante de diseño por metro lineal para la revisión de anclajes", "Cortante diseño/m"),
        ("Cortante de diseño por metro lineal para revisión de anclajes", "Cortante diseño/m"),
        ("Tensión de diseño por metro lineal para la revisión de anclajes", "Tensión diseño/m"),
        ("Tensión directa horizontal por metro lineal", "Tensión directa/m"),
        ("Tensión directa horizontal, caso distribuido por eje", "Tensión directa eje"),
        ("Tensión directa horizontal, caso local por rueda", "Tensión directa rueda"),
        ("Carga horizontal por caja de apoyo", "Horizontal por caja"),
        ("Momento de volcamiento por caja de apoyo", "Volcamiento caja"),
        ("Tensión por volcamiento en la caja de apoyo", "Tensión por brazo z"),
        ("Tensión por volcamiento equivalente por metro lineal", "Tensión por z/m"),
        ("Tensión por volcamiento, caso distribuido por eje", "Tensión z eje"),
        ("Tensión por volcamiento, caso local por rueda", "Tensión z rueda"),
        ("Tensión máxima de diseño por metro lineal", "Tensión máxima/m"),
        ("Tensión máxima equivalente por anclaje", "Tensión máx./anclaje"),
        ("Tensión máxima equivalente por anclaje con cuantía continua", "Tensión/barra continua"),
        ("Tensión total por volcamiento bajo ancho local de rueda", "Tensión z local"),
        ("Tensión por barra en chequeo local discreto", "Tensión/barra local"),
        ("Envolvente de tensión de diseño por barra", "Tensión diseño/barra"),
        ("Demanda vertical por posición transversal del detalle de dos barras", "Vertical por posición (2 barras)"),
        ("Demanda vertical total transferida al grupo completo de la caja", "Vertical total del grupo"),
        ("Carga vertical redistribuida sobre ancho conservador de caja", "Vertical sobre ancho de caja"),
        ("Carga vertical factorizada final por metro lineal", "Vertical final/m"),
        ("Carga horizontal factorizada final por metro lineal", "Horizontal final/m"),
        ("Carga vertical final de fatiga por metro lineal", "Fatiga final/m"),
        ("Carga vertical equivalente por anclaje", "Vertical/anclaje"),
        ("Carga horizontal equivalente por anclaje", "Horizontal/anclaje"),
        ("Área requerida de acero por metro lineal", "A_s/m requerido"),
        ("Área provista por metro lineal con barras #6 a 150 mm", "A_s/m provisto"),
        ("Demanda/capacidad por cuantía de acero por metro", "D/C A_s/m"),
        ("Resistencia de diseño a tensión de una barra #6", "Resistencia T barra"),
        ("Demanda/capacidad de tensión por barra", "D/C T barra"),
        ("Separación real en pulgadas", "Separación en in"),
        ("Separación real respecto al límite de 9 in", "D/C separación"),
        ("Rango de esfuerzo vertical por fatiga con cuantía por metro", "Esfuerzo fatiga"),
        ("Demanda/capacidad por fatiga vertical", "D/C fatiga"),
        ("Demanda/capacidad por fatiga vertical con cuantía continua", "D/C fatiga continua"),
        ("Reacción vertical de fatiga bajo el ancho local de rueda", "Reacción fatiga local"),
        ("Fatiga vertical por barra en chequeo local discreto", "Fatiga/barra local"),
        ("Rango de esfuerzo vertical por fatiga en barra local", "Esfuerzo fatiga barra"),
        ("Demanda/capacidad de fatiga por barra local", "D/C fatiga barra"),
        ("Envolvente demanda/capacidad por fatiga", "D/C fatiga diseño"),
        ("Resistencia a tensión por metro lineal de barras embebidas", "Resistencia tensión/m"),
        ("Resistencia por fricción cortante por metro lineal", "Resistencia cortante/m"),
        ("Resistencia simplificada por fricción cortante por metro lineal", "Resistencia cortante/m"),
        ("Demanda/capacidad por tensión distribuida", "D/C tensión"),
        ("Demanda/capacidad por cortante distribuido", "D/C cortante"),
        ("Índice de interacción tensión-cortante por metro lineal", "Interacción T/V"),
        ("Cohesión preliminar para AASHTO 5.7.4, pendiente de confirmar", "Cohesión preliminar"),
        ("Fuerza compresiva conservadora para AASHTO 5.7.4", "Compresión conservadora"),
        ("Factor preliminar para fricción cortante AASHTO 5.7.4", "Factor fricción AASHTO"),
        ("Fluencia limitada a 60 ksi para interface shear", "Fy interfaz"),
        ("Margen por cuantía de acero provista por metro", "Margen A_s"),
        ("Margen de fatiga vertical", "Margen fatiga"),
        ("Margen de fatiga vertical de diseño", "Margen fatiga"),
        ("Margen de interacción tensión-cortante", "Margen T/V"),
        ("Margen de separación en zonas de frenado/sesgo", "Margen separación"),
        ("Demanda de soldadura por tensión horizontal en una barra", "Tensión horizontal por barra"),
        ("Demanda por tensión horizontal en una barra", "Tensión horizontal por barra"),
        ("Cortante vertical total de caja distribuido como tensión entre todas las barras verticales", "Vertical de caja distribuida por barra"),
        ("Cortante vertical total de caja distribuido como tensión por barra", "Vertical de caja por barra"),
        ("Demanda envolvente de soldadura por barra", "Demanda gobernante por barra"),
        ("Factor direccional para carga paralela al cordón, theta=0 grados", "Factor direccional, carga paralela"),
        ("Factor direccional para carga transversal al cordón, theta=90 grados", "Factor direccional, carga a 90 grados"),
        ("Resistencia base factorizada por unidad de longitud", "Resistencia base de soldadura"),
        ("Resistencia por unidad de longitud con carga paralela", "Resistencia/longitud, carga paralela"),
        ("Resistencia por unidad de longitud con carga a 90 grados", "Resistencia/longitud, carga a 90 grados"),
        ("Menor resistencia por unidad de longitud adoptada", "Resistencia/longitud gobernante"),
        ("Menor resistencia factorizada con longitud adoptada", "Resistencia mínima con longitud adoptada"),
        ("Longitud por tensión horizontal y carga paralela al cordón", "Longitud horizontal, carga paralela"),
        ("Longitud por tensión horizontal y carga paralela", "Longitud horizontal, carga paralela"),
        ("Longitud por tensión horizontal y carga a 90 grados", "Longitud horizontal, carga a 90 grados"),
        ("Longitud por cortante vertical distribuido y carga paralela al cordón", "Longitud vertical, carga paralela"),
        ("Longitud por cortante vertical distribuido y carga paralela", "Longitud vertical, carga paralela"),
        ("Longitud por cortante vertical distribuido y carga a 90 grados", "Longitud vertical, carga a 90 grados"),
        ("Longitud requerida por la menor capacidad direccional", "Longitud requerida gobernante"),
        ("D/C por tensión horizontal con carga paralela", "D/C horizontal, carga paralela"),
        ("D/C tensión horizontal con carga paralela", "D/C horizontal, carga paralela"),
        ("D/C por tensión horizontal con carga a 90 grados", "D/C horizontal, carga a 90 grados"),
        ("D/C tensión horizontal con carga a 90 grados", "D/C horizontal, carga a 90 grados"),
        ("D/C por cortante vertical distribuido con carga paralela", "D/C vertical, carga paralela"),
        ("D/C cortante vertical distribuido con carga paralela", "D/C vertical, carga paralela"),
        ("D/C por cortante vertical distribuido con carga a 90 grados", "D/C vertical, carga a 90 grados"),
        ("D/C cortante vertical distribuido con carga a 90 grados", "D/C vertical, carga a 90 grados"),
    ]
    for long, short in replacements:
        if text == long:
            return short
    return text


_COMMENT_DIRECTIVE_SPLIT = re.compile(r";\s*(?=(?:symbol|label)\s*=)")
_TYPST_LABEL = re.compile(r"^[A-Za-z0-9_.:-]+$")


def _parse_comment(comment):
    comment = comment.strip()
    if not comment:
        return None, "", ""

    metadata, separator, description = comment.partition("|")
    metadata = metadata.strip()
    if not re.match(r"^(?:symbol|label)\s*=", metadata):
        return None, comment, ""

    directives = {}
    for directive in _COMMENT_DIRECTIVE_SPLIT.split(metadata):
        key, equals, value = directive.partition("=")
        key = key.strip()
        value = value.strip()
        if not equals or key not in {"symbol", "label"}:
            raise ValueError(f"Invalid typstcalc comment directive: {directive!r}")
        if key in directives:
            raise ValueError(f"Duplicate typstcalc comment directive: {key}")
        if not value:
            raise ValueError(f"typstcalc comment directive {key!r} cannot be empty")
        directives[key] = value

    equation_label = directives.get("label", "")
    if equation_label and not _TYPST_LABEL.fullmatch(equation_label):
        raise ValueError(
            "Typst equation labels may contain only letters, numbers, '_', '-', "
            "':', and '.'"
        )

    return (
        directives.get("symbol"),
        description.strip() if separator else "",
        equation_label,
    )


def _parse_reference_line(line):
    line = line.strip()
    if "=" in line:
        return None
    if "|" in line:
        name, description = line.split("|", 1)
        return name.strip(), description.strip()
    return line, ""


def _lookup_calc_var(name, namespace, description=""):
    if name in calc_vars:
        previous = calc_vars[name]
        return CalcVar(
            name=previous.name,
            symbol=previous.symbol,
            value=namespace.get(name, previous.value),
            description=description or previous.description,
            display_latex=previous.display_latex,
        )
    if name in namespace:
        return CalcVar(name, sp.Symbol(name), namespace[name], description)
    raise NameError(f"No previous typstcalc variable named {name!r}")


def _split_code_comment(line):
    if "#" not in line:
        return line.strip(), ""
    code, comment = line.split("#", 1)
    return code.strip(), comment.strip()


def _split_assignment(code):
    if "=" not in code:
        raise ValueError(f"Expected an assignment in: {code}")
    name, expression = code.split("=", 1)
    return name.strip(), expression.strip()


def _split_conversion(expression):
    if ">>" not in expression:
        return expression.strip(), None
    expression, unit_expression = expression.split(">>", 1)
    return expression.strip(), unit_expression.strip()


def _sympy_from_ast(node, used_names):
    if isinstance(node, ast.Constant):
        return sp.sympify(node.value)
    if isinstance(node, ast.Name):
        if node.id in calc_vars:
            used_names.add(node.id)
            return calc_vars[node.id].symbol
        return sp.Symbol(node.id)
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "ureg":
            return sp.Integer(1)
        return sp.Symbol(node.attr)
    if isinstance(node, ast.UnaryOp):
        value = _sympy_from_ast(node.operand, used_names)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left = _sympy_from_ast(node.left, used_names)
        right = _sympy_from_ast(node.right, used_names)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Pow):
            return left**right
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "sqrt":
            return sp.sqrt(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id in TRIG_FUNCTION_NAMES:
            return getattr(sp, node.func.id)(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id == "ln":
            return sp.log(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id == "exp":
            return sp.exp(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id == "ceil":
            return sp.ceiling(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id == "floor":
            return sp.floor(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id == "abs":
            return sp.Abs(_sympy_from_ast(node.args[0], used_names))
        if isinstance(node.func, ast.Name) and node.func.id in MAX_FUNCTION_NAMES:
            return sp.Max(*[_sympy_from_ast(arg, used_names) for arg in node.args])
        if isinstance(node.func, ast.Name) and node.func.id in MIN_FUNCTION_NAMES:
            return sp.Min(*[_sympy_from_ast(arg, used_names) for arg in node.args])
        if isinstance(node.func, ast.Name) and node.func.id == "mag":
            return _sympy_from_ast(node.args[0], used_names)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "to":
            return _sympy_from_ast(node.func.value, used_names)
    raise ValueError(f"Unsupported expression syntax: {ast.unparse(node)}")


def _symbolic_expr(expression):
    node = ast.parse(expression, mode="eval").body
    used_names = set()
    return _sympy_from_ast(node, used_names), used_names


def _wrap_function_args(args, args_per_row=WRAPPED_FUNCTION_ARGS_PER_ROW):
    """Render long function argument lists in stacked rows."""
    if len(args) <= args_per_row:
        return ", ".join(args)
    rows = []
    for index in range(0, len(args), args_per_row):
        rows.append(", ".join(args[index : index + args_per_row]))
    return r"\substack{" + r"\\".join(rows) + "}"


def _function_latex(name, args, wrap_functions=False):
    """Render ``max``/``min`` with arguments that may move to a new line."""

    if wrap_functions:
        return rf"\{name}\left({_wrap_function_args(args)}\right)"
    body = args[0]
    for arg in args[1:]:
        body = _chain_latex("args", body, ", ", arg)
    return _group_latex(rf"\{name}\left(", body, r"\right)")


def _edge_leaf(node, side):
    """Return the leftmost or rightmost printed leaf of a product chain."""
    while True:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            node = node.left if side == "left" else node.right
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and side == "left":
            node = node.left
        else:
            return node


def _is_numeric_leaf(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, (int, float))


def _symbolic_product_latex(left_node, right_node, left, right):
    """Join two factors so adjacent numbers, units and symbols stay readable."""
    if _needs_group(left_node) or _is_sum_call(_edge_leaf(left_node, "right")):
        left = _wrap_latex(left)
    if _needs_group(right_node) or isinstance(right_node, ast.UnaryOp):
        right = _wrap_latex(right)
    if not left or not right:
        return left or right
    left_is_unit = _unit_latex_from_ast(left_node) is not None
    right_is_unit = _unit_latex_from_ast(right_node) is not None
    if right_is_unit and not left_is_unit:
        # A unit never leaves the value it belongs to.
        return _suffix_latex(left, rf"\ {right}")
    right_leaf = _edge_leaf(right_node, "left")
    left_ends_in_unit = _unit_latex_from_ast(_edge_leaf(left_node, "right")) is not None
    if _is_numeric_leaf(right_leaf) or left_ends_in_unit or left_is_unit:
        return _chain_latex("prod", left, r" \cdot ", right)
    return _chain_latex("prod", left, " ", right)


def _symbol_latex_from_ast(node, wrap_functions=False):
    unit_latex = _unit_latex_from_ast(node)
    if unit_latex is not None:
        return unit_latex
    if isinstance(node, ast.Constant):
        return q_latex(node.value)
    if isinstance(node, ast.Name):
        if node.id in calc_vars:
            return calc_vars[node.id].latex
        return sp.latex(sp.Symbol(node.id))
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "ureg":
            return ""
        return sp.latex(sp.Symbol(node.attr))
    if isinstance(node, ast.UnaryOp):
        value = _symbol_latex_from_ast(node.operand, wrap_functions)
        if isinstance(node.op, ast.USub):
            if _needs_group(node.operand):
                value = _wrap_latex(value)
            return _prefix_latex("-", value)
        return value
    if isinstance(node, ast.BinOp):
        left = _symbol_latex_from_ast(node.left, wrap_functions)
        right = _symbol_latex_from_ast(node.right, wrap_functions)
        if isinstance(node.op, ast.Add):
            return _chain_latex("sum", left, " + ", right)
        if isinstance(node.op, ast.Sub):
            if _needs_group(node.right):
                right = _wrap_latex(right)
            return _chain_latex("sum", left, " - ", right)
        if isinstance(node.op, ast.Mult):
            return _symbolic_product_latex(node.left, node.right, left, right)
        if isinstance(node.op, ast.Div):
            return _frac_latex(left, right)
        if isinstance(node.op, ast.Pow):
            if (
                isinstance(node.left, ast.BinOp)
                or _is_sum_call(node.left)
                or _needs_power_wrap_latex(left)
            ):
                left = _wrap_latex(left)
            return _suffix_latex(left, rf"^{{{right}}}")
    if _is_sum_call(node):
        argument = _sum_argument(node)
        body = _symbol_latex_from_ast(argument, wrap_functions)
        if _needs_group(argument):
            body = _wrap_latex(body)
        return _group_latex(r"\sum_{i} ", body, "")
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "sqrt":
            return _group_latex(r"\sqrt{", _symbol_latex_from_ast(node.args[0], wrap_functions), "}")
        if isinstance(node.func, ast.Name) and node.func.id in FUNCTION_LATEX:
            func_latex = FUNCTION_LATEX[node.func.id]
            return _group_latex(
                rf"{func_latex}\left(", _symbol_latex_from_ast(node.args[0], wrap_functions), r"\right)"
            )
        if isinstance(node.func, ast.Name) and node.func.id == "ceil":
            return _group_latex(
                r"\left\lceil ", _symbol_latex_from_ast(node.args[0], wrap_functions), r" \right\rceil"
            )
        if isinstance(node.func, ast.Name) and node.func.id == "floor":
            return _group_latex(
                r"\left\lfloor ", _symbol_latex_from_ast(node.args[0], wrap_functions), r" \right\rfloor"
            )
        if isinstance(node.func, ast.Name) and node.func.id == "abs":
            return _group_latex(r"\left|", _symbol_latex_from_ast(node.args[0], wrap_functions), r"\right|")
        if isinstance(node.func, ast.Name) and node.func.id in MAX_FUNCTION_NAMES:
            args = [_symbol_latex_from_ast(arg, wrap_functions) for arg in node.args]
            return _function_latex("max", args, wrap_functions)
        if isinstance(node.func, ast.Name) and node.func.id in MIN_FUNCTION_NAMES:
            args = [_symbol_latex_from_ast(arg, wrap_functions) for arg in node.args]
            return _function_latex("min", args, wrap_functions)
        if isinstance(node.func, ast.Name) and node.func.id == "mag":
            return _symbol_latex_from_ast(node.args[0], wrap_functions)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "to":
            return _symbol_latex_from_ast(node.func.value, wrap_functions)
    raise ValueError(f"Unsupported expression syntax: {ast.unparse(node)}")


def _symbolic_latex(expression, wrap_functions=False):
    node = ast.parse(expression, mode="eval").body
    return _symbol_latex_from_ast(node, wrap_functions)


@contextmanager
def _summation_item(names, index):
    """Replace every array variable by one of its entries."""

    saved = {name: calc_vars[name] for name in names}
    try:
        for name, calc_var in saved.items():
            calc_vars[name] = replace(calc_var, value=calc_var.value[index])
        yield
    finally:
        calc_vars.update(saved)


def _add_term_latex(total, term):
    """Append one term of a written-out summation, with its own sign."""

    if total is None:
        return term
    if term.startswith("-"):
        return _chain_latex("sum", total, " + ", _wrap_latex(term))
    return _chain_latex("sum", total, " + ", term)


def _sum_value_latex(node, namespace, digits, wrap_functions):
    """Write a summation out, term by term.

    Short sums show the factors of each term.  Longer ones show the value of
    each term, which is what a supporting table lists, and very long ones
    keep only the first terms and the last.
    """

    argument = _sum_argument(node)
    terms = eval(ast.unparse(argument), namespace)
    if not _is_array(terms):
        raise ValueError(f"sum() needs an array expression: {ast.unparse(node)}")
    count = len(terms)
    total = None
    if count <= MAX_SUM_TERMS_WITH_FACTORS:
        arrays = {
            leaf.id
            for leaf in ast.walk(argument)
            if isinstance(leaf, ast.Name)
            and leaf.id in calc_vars
            and _is_array(calc_vars[leaf.id].value)
        }
        for index in range(count):
            with _summation_item(arrays, index):
                term = _value_latex_from_ast(argument, namespace, digits, wrap_functions)
            if _needs_group(argument):
                term = _wrap_latex(term)
            total = _add_term_latex(total, term)
        return total if total is not None else "0"

    magnitudes = terms.magnitude if isinstance(terms, Quantity) else terms
    shown = [q_latex(magnitude, digits) for magnitude in magnitudes]
    if count > MAX_SUM_TERMS_SHOWN:
        shown = [*shown[: MAX_SUM_TERMS_SHOWN - 1], r"\dots", shown[-1]]
    for term in shown:
        total = _add_term_latex(total, term)
    if isinstance(terms, Quantity) and not terms.unitless:
        total = _suffix_latex(_wrap_latex(total), rf"\ {format(terms.units, '~L')}")
    return total


def _needs_value_group(node, latex):
    """Tell whether an operand must be grouped in the substituted row."""

    if _needs_group(node):
        return True
    tree = _node(latex)
    return _is_sum_call(node) and not isinstance(tree, str) and tree[0] == "s" and tree[2] == "sum"


def _value_latex_from_ast(node, namespace, digits=4, wrap_functions=False):
    unit_latex = _unit_latex_from_ast(node)
    if unit_latex is not None:
        return unit_latex
    if isinstance(node, ast.Constant):
        return q_latex(node.value, digits)
    if isinstance(node, ast.Name):
        if node.id in calc_vars:
            return q_latex(calc_vars[node.id].value, digits)
        return sp.latex(sp.Symbol(node.id))
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "ureg":
            return ""
        return sp.latex(sp.Symbol(node.attr))
    if isinstance(node, ast.UnaryOp):
        value = _value_latex_from_ast(node.operand, namespace, digits, wrap_functions)
        if isinstance(node.op, ast.USub):
            if _needs_value_group(node.operand, value):
                value = _wrap_latex(value)
            return _prefix_latex("-", value)
        return value
    if isinstance(node, ast.BinOp):
        left = _value_latex_from_ast(node.left, namespace, digits, wrap_functions)
        right = _value_latex_from_ast(node.right, namespace, digits, wrap_functions)
        if isinstance(node.op, ast.Add):
            return _chain_latex("sum", left, " + ", right)
        if isinstance(node.op, ast.Sub):
            if _needs_value_group(node.right, right):
                right = _wrap_latex(right)
            return _chain_latex("sum", left, " - ", right)
        if isinstance(node.op, ast.Mult):
            # Sums and differences keep their grouping as factors.
            if _needs_value_group(node.left, left):
                left = _wrap_latex(left)
            if _needs_value_group(node.right, right):
                right = _wrap_latex(right)
            if not left or not right:
                return left or right
            # A unit never leaves the value it belongs to.
            if _unit_latex_from_ast(node.right) is not None:
                return _suffix_latex(left, rf"\ {right}")
            if _unit_latex_from_ast(node.left) is not None:
                return _prefix_latex(rf"{left}\ ", right)
            return _chain_latex("prod", left, r" \cdot ", right)
        if isinstance(node.op, ast.Div):
            # Same fraction layout as the symbolic row, so each value sits where its symbol was.
            return _frac_latex(left, right)
        if isinstance(node.op, ast.Pow):
            if (
                isinstance(node.left, ast.BinOp)
                or _is_sum_call(node.left)
                or (isinstance(node.left, ast.Name) and node.left.id in calc_vars)
                or _needs_power_wrap_latex(left)
            ):
                left = _wrap_latex(left)
            return _suffix_latex(left, rf"^{{{right}}}")
    if _is_sum_call(node):
        return _sum_value_latex(node, namespace, digits, wrap_functions)
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "sqrt":
            return _group_latex(
                r"\sqrt{", _value_latex_from_ast(node.args[0], namespace, digits, wrap_functions), "}"
            )
        if isinstance(node.func, ast.Name) and node.func.id in FUNCTION_LATEX:
            func_latex = FUNCTION_LATEX[node.func.id]
            arg = _value_latex_from_ast(node.args[0], namespace, digits, wrap_functions)
            return _group_latex(rf"{func_latex}\left(", arg, r"\right)")
        if isinstance(node.func, ast.Name) and node.func.id == "ceil":
            arg = _value_latex_from_ast(node.args[0], namespace, digits, wrap_functions)
            return _group_latex(r"\left\lceil ", arg, r" \right\rceil")
        if isinstance(node.func, ast.Name) and node.func.id == "floor":
            arg = _value_latex_from_ast(node.args[0], namespace, digits, wrap_functions)
            return _group_latex(r"\left\lfloor ", arg, r" \right\rfloor")
        if isinstance(node.func, ast.Name) and node.func.id == "abs":
            arg = _value_latex_from_ast(node.args[0], namespace, digits, wrap_functions)
            return _group_latex(r"\left|", arg, r"\right|")
        if isinstance(node.func, ast.Name) and node.func.id in MAX_FUNCTION_NAMES:
            args = [_value_latex_from_ast(arg, namespace, digits, wrap_functions) for arg in node.args]
            return _function_latex("max", args, wrap_functions)
        if isinstance(node.func, ast.Name) and node.func.id in MIN_FUNCTION_NAMES:
            args = [_value_latex_from_ast(arg, namespace, digits, wrap_functions) for arg in node.args]
            return _function_latex("min", args, wrap_functions)
        if isinstance(node.func, ast.Name) and node.func.id == "mag":
            return q_latex(eval(ast.unparse(node), namespace), digits)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "to":
            return _value_latex_from_ast(node.func.value, namespace, digits, wrap_functions)
    raise ValueError(f"Unsupported expression syntax: {ast.unparse(node)}")


def _substituted_latex(expression, namespace, digits=4, wrap_functions=False):
    node = ast.parse(expression, mode="eval").body
    return _value_latex_from_ast(node, namespace, digits, wrap_functions=wrap_functions)


def _definition_row(calc_var, digits=4):
    return CalcRow(
        lhs=calc_var.latex,
        rhs=q_latex(calc_var.value, digits),
        description=calc_var.description,
        equation_label=calc_var.equation_label,
    )


def _calculation_rows(lhs, expression, result, namespace, digits=4, wrap_functions=False):
    symbolic = _symbolic_latex(expression, wrap_functions)
    substituted = _substituted_latex(expression, namespace, digits, wrap_functions)
    final = q_latex(result, digits)
    if symbolic == substituted == final:
        return [CalcRow(lhs.latex, symbolic, lhs.description, lhs.equation_label)]
    if substituted == final:
        return [
            CalcRow(lhs.latex, symbolic, lhs.description, lhs.equation_label),
            CalcRow("", final),
        ]
    return [
        CalcRow(lhs.latex, symbolic, lhs.description, lhs.equation_label),
        CalcRow("", substituted),
        CalcRow("", final),
    ]
