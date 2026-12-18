# typstcalc

`typstcalc` is an IPython cell magic for engineering calculations in Jupyter
and Quarto notebooks. It evaluates Python expressions and emits
Typst-compatible MiTeX equations showing the symbolic expression, substituted
values, units, and final result.

## What this project does

Engineering reports often need to show more than a final number. A reader
should be able to see the equation, the values substituted into it, the units,
and the result. Writing that calculation once in Python and then transcribing
it again into a report is repetitive and can introduce inconsistencies.

`typstcalc` turns one Python calculation into both:

- an evaluated value that later notebook cells can reuse; and
- a report-ready equation for a Typst document.

It is intended for executable Jupyter or Quarto notebooks that are rendered
to Typst. It does not replace Typst or create an entire document by itself;
it generates the equation blocks that become part of that document.

The best fit is a **Quarto calculation report rendered to PDF through Typst**.
In this kind of document, showing only the governing formula or final answer
is often insufficient. Reviewers need to see which values replaced each
variable, whether the units are consistent, and how the reported result was
obtained. `typstcalc` generates that calculation trail automatically:

$$
\text{symbolic equation}
\;\longrightarrow\;
\text{substituted values}
\;\longrightarrow\;
\text{result with units}
$$

This makes calculation reports easier to review, audit, and understand while
keeping the displayed equations tied directly to the executed Python code.

### What is a cell magic?

In IPython and Jupyter, a command beginning with `%%` is a *cell magic*. It
controls how the entire code cell is processed. `%%typstcalc` must therefore
be the first line of a cell, and every calculation below it is evaluated and
formatted by this extension.

The single-percent command `%load_ext typstcalc` loads the extension into the
current notebook session. It normally appears once near the beginning of the
notebook.

### Typical workflow

1. Put `typstcalc.py` on the Python import path and load the extension.
2. Enter known values in a `%%typstcalc define` cell.
3. Enter derived equations in later `%%typstcalc` cells.
4. Continue using the calculated Python variables elsewhere in the notebook.
5. Render the notebook through Quarto/Typst. MiTeX converts the generated math
   notation into equations in the final document.

### Small example

First load the extension:

```python
%load_ext typstcalc
```

Define the input values in a new cell:

```python
%%typstcalc define
P = 120 * ureg.kN       # Applied axial force
A = 2000 * ureg.mm**2   # Cross-sectional area
```

Definition mode displays each input as a value with its unit and description:

$$
\begin{aligned}
P &= 120\ \mathrm{kN} && \quad \text{Applied axial force} \\
A &= 2000\ \mathrm{mm}^2 && \quad \text{Cross-sectional area}
\end{aligned}
$$

Calculate the stress in another cell:

```python
%%typstcalc
sigma = P / A >> ureg.MPa  # Axial stress
```

Python stores `sigma` as a Pint quantity equal to `60 MPa`. The generated
equation communicates the calculation approximately as:

$$
\begin{aligned}
\sigma &= \frac{P}{A} && \quad \text{Axial stress} \\
&= \frac{120\ \mathrm{kN}}{2000\ \mathrm{mm}^2} \\
&= 60\ \mathrm{MPa}
\end{aligned}
$$

The comment after `#` becomes the description shown beside the first equation
line. The final
`>> ureg.MPa` requests the unit used for the stored and displayed result.

Use `%%typstcalc aligned` (aliases: `align` and `together`) when a compact set
of calculations should share one calculation grid. The option keeps up to 15
generated rows together; longer output remains split into balanced,
page-friendly blocks.

## Rendering pipeline

`typstcalc` combines a LaTeX-based mathematical representation with native
Typst layout:

1. Python and Pint evaluate the expression and handle quantities and units.
2. The expression renderer uses SymPy's LaTeX printer where needed to produce
   LaTeX mathematical notation for symbols, values, and equations.
3. The magic sends each equation cell through MiTeX, together with the places
   where a long row may be broken.
4. Native Typst grid columns position the complete MiTeX-aligned equation and
   its wrapping description inside the available text width. Typst measures a
   row that does not fit and breaks it into lines (see
   [Long expressions](#long-expressions)).
5. During Typst compilation, MiTeX interprets only the mathematical cells;
   Typst handles comment wrapping, alignment, column widths, and page margins.

In short: **Python/Pint calculation → SymPy/LaTeX notation → MiTeX math cells
→ native Typst grid**. No LaTeX engine or separate LaTeX compilation step is
required.

## Requirements

- Python with IPython
- [Pint](https://pint.readthedocs.io/) for quantities and units
- [SymPy](https://www.sympy.org/) for mathematical symbols and LaTeX output
- Typst with the MiTeX package when rendering the generated raw Typst blocks

Install the Python dependencies in a project managed by `uv`:

```powershell
uv add ipykernel ipython nbclient nbformat pint sympy
```

Place `typstcalc.py` in the notebook's working directory or elsewhere on the
Python import path. Load it once near the beginning of the notebook:

```python
%load_ext typstcalc
```

The extension adds `ureg`, `Q_`, `sqrt`, trigonometric helpers, `mag`, and
other calculation helpers to the notebook namespace.

### Using this repository as a submodule

For a shared copy that can be updated across several projects, add the
repository as a submodule. The name `typstcalc-src` avoids a Python import-name
collision with the `typstcalc.py` module inside it:

```powershell
git submodule add git@github.com:randomcrit2020/typstcalc.git typstcalc-src
git commit -m "Add typstcalc submodule"
```

Add the submodule directory to the Python import path before loading the
extension:

```python
import sys
from pathlib import Path

typstcalc_path = str((Path.cwd() / "typstcalc-src").resolve())
if typstcalc_path not in sys.path:
    sys.path.insert(0, typstcalc_path)

%load_ext typstcalc
```

Initialize the submodule after cloning an existing parent project:

```powershell
git submodule update --init --recursive
```

### Minimal reproducible notebook in another project

The following sequence is sufficient for a new calculation report. A manual
Typst preamble is not part of the setup because the extension emits it
automatically.

1. Create or update the project environment and initialize the submodule:

   ```powershell
   uv add ipykernel ipython nbclient nbformat pint sympy
   git submodule update --init --recursive
   uv sync
   ```

2. Put this Quarto front matter in the first **Markdown** cell of the notebook:

   ```yaml
   ---
   title: "Calculation report"
   format:
     typst:
       papersize: a4
       toc: true
       number-sections: true
   execute:
     echo: false
     warning: false
     error: false
   jupyter: python3
   ---
   ```

3. Put this initialization in the first **code** cell:

   ```python
   import sys
   from pathlib import Path

   typstcalc_path = str((Path.cwd() / "typstcalc-src").resolve())
   if typstcalc_path not in sys.path:
       sys.path.insert(0, typstcalc_path)

   %load_ext typstcalc
   ```

4. Define inputs and calculate results in separate cells:

   ```python
   %%typstcalc define
   P = 120 * ureg.kN       # Applied axial force
   A = 2000 * ureg.mm**2   # Cross-sectional area
   ```

   ```python
   %%typstcalc
   sigma = P / A >> ureg.MPa  # Axial stress
   ```

5. Execute the notebook and render it from the project root:

   ```powershell
   uv run quarto render calculation.ipynb --to typst
   ```

The first `%%typstcalc` output contains the hidden raw Typst definitions and
the first calculation grid. Later cells emit only their calculation grids.
Starting a fresh kernel resets this once-per-session behavior, which keeps a
fully executed notebook self-contained and reproducible.

## Basic calculation

Use `%%typstcalc define` for input values:

```python
%%typstcalc define
f_c = 50 * ureg.MPa  # symbol=f'_c | Concrete strength
b = 300 * ureg.mm    # Member width
h = 600 * ureg.mm    # Member depth
```

Use `%%typstcalc` for derived calculations. The rendered equation includes
the formula, numerical substitution, and result:

```python
%%typstcalc
A_g = b * h >> ureg.mm**2  # Gross section area
E_c = 4700 * sqrt(mag(f_c, ureg.MPa)) * ureg.MPa >> ureg.GPa  # Elastic modulus
```

The `>> unit` suffix converts the evaluated Pint quantity before it is stored
and displayed.

## Mathematical expressions

Normal Python arithmetic is supported, including `+`, `-`, `*`, `/`,
parentheses, and powers written with `**`:

```python
%%typstcalc define
L = 4 * ureg.m       # Length
b = 300 * ureg.mm    # Width
h = 600 * ureg.mm    # Height
```

In a new cell:

```python
%%typstcalc
A = b * h >> ureg.mm**2       # Area
I = b * h**3 / 12 >> ureg.mm**4  # Second moment of area
```

The extension currently recognizes these mathematical helpers:

- `sqrt(x)`
- `sin(x)`, `cos(x)`, `tan(x)`, and `cot(x)`
- `ln(x)` and `exp(x)`, whose argument must be dimensionless
- `abs(x)`
- `ceil(x)` and `floor(x)`
- `max(...)` and `min(...)`
- `sum(...)` over arrays, described in [Summations](#summations)

Example:

```python
%%typstcalc define
x = 9                         # Dimensionless value
theta = 30 * ureg.degree      # Angle
V_1 = -12 * ureg.kN           # Signed force
V_2 = 18 * ureg.kN            # Second force
n = 3.2                       # Dimensionless count
```

In a new cell:

```python
%%typstcalc
root_x = sqrt(x)               # Square root
s_theta = sin(theta)           # Sine
c_theta = cos(theta)           # Cosine
V_abs = abs(V_1)               # Absolute value
V_max = max(V_1, V_2)          # Maximum
n_up = ceil(n)                 # Round upward
n_down = floor(n)              # Round downward
```

The name `pi` is predefined. It stays the symbol $\pi$ in the substituted row
as well, so `2 * pi / T_n` substitutes as $\frac{2 \cdot \pi}{0.5\ \mathrm{s}}$.

`ln` and `exp` take a ratio of like quantities or a plain number. A ratio such
as `u_1 / u_2` with both amplitudes in centimetres is accepted; a dimensional
argument such as `ln(u_1)` raises Pint's `DimensionalityError` instead of
silently dropping the unit. A logarithmic decrement, for example:

```python
%%typstcalc
zeta = ln(u_1 / u_2) / (2 * pi * j)  # Damping ratio from j cycles
```

`sqrt` keeps the unit of a quantity, so a natural frequency can be written
directly as `omega_n = sqrt(k / m) >> ureg.rad / ureg.s` and a period as
`T_n = 2 * pi * sqrt(m / k) >> ureg.s`.

The trigonometric helpers accept plain radians or Pint angle quantities such
as `30 * ureg.degree`. For dimensional quantities, convert to a magnitude
before applying a function that expects a plain number:

```python
%%typstcalc
E_c = 4700 * sqrt(mag(f_c, ureg.MPa)) * ureg.MPa >> ureg.GPa
```

Here, `mag(f_c, ureg.MPa)` converts `f_c` to MPa and returns its numerical
magnitude. The expression then reapplies the correct output unit.

### Summations

`sum(...)` of an array expression renders as a summation over $i$. Define the
data as lists multiplied by their unit, and give each array a symbol with the
index `i`:

```python
%%typstcalc define
m = [4.25, 2.5] * ureg.tonne  # symbol=m_i | Mass of each part
x = [1.5, 3.0] * ureg.m          # symbol=x_i | Distance to the axis
g = 9.81 * ureg.m / ureg.s**2    # Gravity
```

```python
%%typstcalc
M_g = g * sum(m * x) >> ureg.kN * ureg.m  # symbol=M_g | Moment of the self-weight
```

This renders $M_g = g \sum_i m_i x_i$, then the substituted values and the
result. Use `ureg.dimensionless` as the unit of plain coefficients.

The substituted row adapts to the number of terms:

| Terms | Substituted row |
|---|---|
| Up to 3 | Every factor: $4.25\ \mathrm{t} \cdot 1.5\ \mathrm{m} + \dots$ |
| 4 to 12 | The value of each term, with the shared unit after the parenthesis |
| More than 12 | The first 11 terms, dots, and the last term |

When a table already lists the data, add `hidden` to the definition cell. It
registers the values and symbols without printing anything:

```python
%%typstcalc define hidden
C_D = [0.7, 1.2, 2.1] * ureg.dimensionless  # symbol=C_{D,i}
A = [12.5, 4.0, 3.2] * ureg.m**2         # symbol=A_i
```

### Adding another function

A new function must be available to Python and understood by both equation
rendering passes. For example, to add base-10 logarithms as `log10(x)`:

1. Define the evaluator near the other helpers. Reuse
   `_dimensionless_magnitude` so a dimensional argument is rejected:

   ```python
   def log10(value):
       return math.log10(_dimensionless_magnitude(value))
   ```

2. Add it to the notebook namespace inside `register`:

   ```python
   namespace.setdefault("log10", log10)
   ```

3. Add it to `TRANSCENDENTAL_LATEX` as `"log10": r"\log_{10}"`, which renders
   it in both rows like `ln` and `exp`, and add a branch to `_sympy_from_ast`
   that returns `sp.log(argument, 10)`.

After those additions, it can be used normally:

```python
%%typstcalc
y = log10(x)  # Common logarithm
```

Defining a Python function in the notebook is sufficient for evaluation but
not for equation output; unsupported call syntax is intentionally rejected by
the renderer.

## Symbols and descriptions

Comments control presentation without changing the Python variable name:

```python
%%typstcalc
phi_V_n = 0.75 * 420 * ureg.kN  # symbol=\phi V_n | Design shear resistance
```

- `# Description` adds an explanatory note.
- `# symbol=E_c` changes only the displayed mathematical symbol.
- `# symbol=E_c | Description` sets both the symbol and note.
- `# label=eq-elastic-modulus | Description` numbers one equation and gives it
  a Typst label that can be referenced as `@eq-elastic-modulus`.
- Combine both directives with a semicolon:
  `# symbol=E_c; label=eq-elastic-modulus | Description`.
- `symbol=` accepts LaTeX/MiTeX notation, not native Typst math syntax.
- Fractions must be explicit: write `# symbol=\frac{q_2}{q_1}` to display
  $\frac{q_2}{q_1}$. Do **not** write `# symbol=q_2/q_1`; that text is treated
  as a symbol name and does not describe a fraction.
- Math inside a description goes between dollar signs, in the same LaTeX/MiTeX
  notation as `symbol=`: `# Equilibrium, equal to $T_{\mathrm{max}}$` renders
  the symbol inline. Write `\$` for a literal dollar sign; a description
  without a matched pair of dollar signs stays plain text.
- `@label` inside a description, outside the dollar signs, renders as a Typst
  reference to that label: `# Design load (@tbl-loads)` renders like
  "Design load (Table 3)". Any element with a Typst label works: tables,
  figures, headings or equations numbered with `label=`. Write `\@` for a
  literal at sign; an `@` preceded by a letter or digit (an e-mail address)
  or followed by a space stays plain text.

### Number and reference one equation

Equation numbering is opt-in. Add a valid Typst label only to the calculation
that should be numbered:

```python
ratio_q = q_2 / q_1  # symbol=\frac{q_2}{q_1}; label=eq-capacity-ratio | Capacity ratio
```

Then reference it in Typst text with `@eq-capacity-ratio`. Typst supplies the
localized equation supplement, the current number, and a link to the equation.
For example, with Spanish text settings, `La @eq-capacity-ratio gobierna...`
renders like "La Ecuación 1 gobierna...". Renumbering remains automatic when
another labeled equation is inserted earlier. Unlabeled calculations do not
enter the equation counter.

In a Quarto Markdown or notebook cell, use a raw Typst inline because Quarto
cannot discover labels nested inside generated raw Typst blocks:

```markdown
La `#ref(<eq-capacity-ratio>)`{=typst} gobierna el diseño.
```

Writing plain `@eq-capacity-ratio` in that Markdown cell asks Quarto to resolve
the label before Typst compilation and produces an unresolved-cross-reference
warning.

Labels may contain letters, numbers, `_`, `-`, `:`, and `.`. Use a unique,
descriptive `eq-...` label. An invalid or empty label raises an error instead of
silently generating a broken reference. The label belongs to that rendered
occurrence; printing the same stored variable again does not duplicate it.

### Greek letters

Variable names are passed through SymPy's LaTeX printer. The following
lowercase names render automatically as Greek letters:

GitHub Markdown uses MathJax for the previews in the **Rendered symbols**
column. This README rendering is only a visual reference; notebook output
still follows the SymPy/LaTeX → MiTeX → Typst pipeline described above.

| Python names | Rendered symbols |
| --- | --- |
| `alpha`, `beta`, `gamma`, `delta` | $\alpha,\ \beta,\ \gamma,\ \delta$ |
| `epsilon`, `zeta`, `eta`, `theta` | $\epsilon,\ \zeta,\ \eta,\ \theta$ |
| `iota`, `kappa`, `mu`, `nu` | $\iota,\ \kappa,\ \mu,\ \nu$ |
| `xi`, `pi`, `rho`, `sigma`, `tau` | $\xi,\ \pi,\ \rho,\ \sigma,\ \tau$ |
| `upsilon`, `phi`, `chi`, `psi`, `omega` | $\upsilon,\ \phi,\ \chi,\ \psi,\ \omega$ |

`omicron` is accepted but renders as the Latin letter `o`, since the glyphs
are identical. `lambda` renders as `\lambda`, but `lambda` is a reserved Python
keyword and cannot be used as the left side of an assignment. Use a safe
Python name with a display override instead:

```python
%%typstcalc define
lambda_value = 1.15  # symbol=\lambda | Slenderness factor
```

The uppercase names with distinct Greek glyphs are:

| Python name | Rendered | Python name | Rendered |
| --- | --- | --- | --- |
| `Gamma` | $\Gamma$ | `Delta` | $\Delta$ |
| `Theta` | $\Theta$ | `Lambda` | $\Lambda$ |
| `Xi` | $\Xi$ | `Pi` | $\Pi$ |
| `Sigma` | $\Sigma$ | `Upsilon` | $\Upsilon$ |
| `Phi` | $\Phi$ | `Psi` | $\Psi$ |
| `Omega` | $\Omega$ |  |  |

Other uppercase Greek names render as upright Latin letters because their
usual mathematical glyphs are identical to Latin capitals.

Variant forms are also recognized:

| Python name | Rendered | Python name | Rendered |
| --- | --- | --- | --- |
| `varepsilon` | $\varepsilon$ | `vartheta` | $\vartheta$ |
| `varpi` | $\varpi$ | `varrho` | $\varrho$ |
| `varsigma` | $\varsigma$ | `varphi` | $\varphi$ |

Underscores create subscripts automatically:

```python
%%typstcalc define
alpha_1 = 0.85                 # Displays as \alpha_1
theta_max = 45 * ureg.degree   # Displays as \theta_{max}
phi_n = 0.75                   # Displays as \phi_n
```

For any notation that is awkward or invalid as a Python identifier, use
`symbol=` with raw LaTeX/MiTeX notation:

```python
%%typstcalc
rho_prime = 0.012  # symbol=\rho' | Compression reinforcement ratio
```

## Reusing a previous value

Write a previously calculated variable without `=` to display it again. An
optional description can follow `|`:

```python
%%typstcalc define
A_g | Gross section area used in the resistance check
```

## Long expressions

A row that is wider than the equation column is broken into lines
automatically, at full size, instead of being shrunk until it fits. Nothing
has to be marked in the notebook:

```python
%%typstcalc
f_2 = ((M_b2 / S_w)**2 + (T_2 / (2 * S_w))**2)**0.5 + C_u / (pi * D_c * 0.707 * w_s) >> ureg.MPa
```

$$
\begin{aligned}
f_2 &= \left(\left(\frac{M_{b,2}}{S_w}\right)^{2} + \left(\frac{T_2}{2 S_w}\right)^{2}\right)^{0.5} + \frac{C_u}{\pi D_c \cdot 0.707 w} \\
&= \left(\left(\frac{1.63\ \mathrm{kN \cdot m}}{9.02\ \mathrm{cm}^{3}}\right)^{2} + \left(\frac{0.52\ \mathrm{kN \cdot m}}{2 \cdot 9.02\ \mathrm{cm}^{3}}\right)^{2}\right)^{0.5} \\
&\phantom{{}={}} + \frac{12\ \mathrm{kN}}{\pi \cdot 57\ \mathrm{mm} \cdot 0.707 \cdot 5\ \mathrm{mm}} \\
&= 201.9\ \mathrm{MPa}
\end{aligned}
$$

Python does not guess widths. It sends each row as a tree of the places where
the expression may be broken, and Typst measures the candidate lines with the
real fonts in the real column:

- Each row is broken on its own, so a symbolic row that fits stays on one line
  even when its substituted row needs two.
- A sum breaks before `+` or `−`, and the operator opens the continuation line.
- A product breaks between factors, and the continuation line opens with `×`,
  which stays visible where an implicit product or a dot would not. A unit
  never leaves its value.
- `max`/`min` arguments break after a comma.
- Terms fill each line in order. Once the number of lines is known, they are
  redistributed over that same number of lines so the last one is not left
  with a single short term.
- When one term alone is too wide, its own contents are broken inside its
  delimiters: lines are stacked inside the parentheses (which keep their
  exponent), under the radical, or above and below the fraction bar. A long
  product inside a sum continues on indented `×` lines.

Breaking a row makes its equation taller, and that interacts with page
breaks. A variable's complete trail (symbolic row, substitution and result,
with all their continuation lines) is never split between two pages: when it
does not fit in what is left of a page, it moves to the next one together
with its description. Page breaks fall between variables, as before.

A row that overflows by less than 10 % is scaled instead of broken, because
that reduction is hardly visible; `calc-block` takes that limit as
`min-scale` (default `0.9`). Scaling remains the last resort for a row that
still does not fit after every break, such as one long unbreakable symbol.

Add `nobreak` (aliases: `no-break`, `nobreaks`, `no-breaks`) to a cell to keep
every row on one line and scale it to fit, as earlier versions did.

Add `wrap` to stack long function argument lists two per line in a compact
size, whether or not the row fits:

```python
%%typstcalc wrap
V_u = max(V_dead, V_live, V_wind, V_seismic)  # Governing shear demand
```

Equivalent option names include `breaks`, `linebreaks`, and `autobreaks`.

## Automatic Typst preamble

Generated output uses raw Typst blocks containing row data passed to
`#calc-block(...)`. `typstcalc` automatically emits the required MiTeX import,
the line-breaking helpers, and the `calc-fit` and `calc-block` definitions
before the first rendered calculation in each IPython session. A normal
notebook therefore does **not** need to copy or maintain a Typst preamble
manually.

The layout part of the automatically emitted template is equivalent to the
following. The line-breaking helpers it calls (`calc-eq`, `calc-lines` and
their support functions) are left out here; the complete text is
`TYPST_PREAMBLE` in `typstcalc.py`.

```typst
#import "@preview/mitex:0.2.7": *

#let calc-fit(body, side: left, min-scale: 0.9) = layout(size => {
  let boxed = if type(body) == dictionary {
    // A break tree: keep it whole if it fits (almost), else break it.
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
```

The fractional columns consume only the width available inside the document's
text area, so changing the page size or margins does not require hard-coded
equation widths. Each variable's symbolic equation, substitution, and result
remain in one MiTeX `aligned` group, so its equals signs stay aligned and its
typography consistent. The first element of a row is either finished content
(`mitex(...)`, for a trail with nothing to break) or a dictionary
`(lhs: ..., rows: ...)` holding the break tree of each row; `calc-fit` breaks
the latter into lines as described under [Long expressions](#long-expressions)
and scales the complete group only as a last resort. Comments remain native Typst text
in a wide column anchored at the right page margin. They are left-aligned by
default for readable multiline wrapping; set `note-align: right` if a
right-aligned text edge is preferred. The vertical `inset` is included in the
measured height of every grid row, so tall fractions and stacked units such as
`kN/m³` cannot overflow into adjacent equations.

Advanced documents may provide a custom `calc-block` instead. Put the custom
Typst definitions earlier in the document and add `no-preamble` to the first
calculation cell so the extension does not replace them:

```python
%%typstcalc define no-preamble
P = 120 * ureg.kN  # Applied load
```

Equivalent suppression options are `nopreamble`, `manual-preamble`, and
`manualpreamble`. The choice applies to the rest of the current IPython
session. Use it only when the document deliberately owns a custom template.
A custom `calc-block` receives the dictionary form described above for
breakable trails; add `nobreak` to the cells if it only handles finished
content.

The magic automatically divides large calculation groups into page-friendly
blocks and rebalances short trailing blocks while keeping each variable
calculation intact.
