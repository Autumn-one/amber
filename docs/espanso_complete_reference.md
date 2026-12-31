# Espanso Complete Feature Reference

## 1. Overview & Directory Structure

Espanso is a cross-platform text expander that detects typed keywords (triggers) and replaces them with configured text, images, scripts, or dynamic content. It uses file-based YAML configuration.

### Config Directory Locations
- **Linux**: `$XDG_CONFIG_HOME/espanso` (e.g. `/home/user/.config/espanso`)
- **Windows**: `%APPDATA%\espanso` (e.g. `C:\Users\user\AppData\Roaming\espanso`)
- **macOS**: `$HOME/Library/Application Support/espanso` (or `$HOME/.config/espanso` if manually moved)

Find your path: `espanso path`

### Default Structure
```
$CONFIG/
  config/
    default.yml      # HOW espanso behaves (options, settings)
  match/
    base.yml          # WHAT espanso does (snippets, matches)
```

- `config/` = profiles controlling behavior, options, app-specific settings
- `match/` = match definitions (snippets), global variables
- Only one config profile active at a time; `default.yml` is the base/fallback
- All YAML files in `match/` are auto-loaded EXCEPT files starting with `_` (underscore)
- From v2.3.0: `.yaml` extension also supported (avoid mixing `.yml` and `.yaml`)

---

## 2. Matches — Basics

Matches associate a *trigger* (cause) with a *replacement* (effect).

### 2.1 Static Matches
```yaml
  - trigger: hello
    replace: world
```
Quotes around `trigger`/`replace` are optional for simple strings.

### 2.2 Multi-line Expansions

Using `\n` (requires double quotes):
```yaml
  - trigger: hello
    replace: "line1\nline2"
```

Literal Block Scalar `|` (preserves newlines):
```yaml
  - trigger: ":poem"
    replace: |
      exactly as you see
      will appear these three
      lines of poetry
```

Folded Block Scalar `>` (folds newlines to spaces):
```yaml
  - trigger: ":fold"
    replace: >
      this is really a
      single line of text
      despite appearances
```

### 2.3 Dynamic Matches (Variables + Extensions)

Variables use `{{variable_name}}` syntax in `replace`. Extensions compute the variable value.

```yaml
  - trigger: ":now"
    replace: "It's {{mytime}}"
    vars:
      - name: mytime
        type: date
        params:
          format: "%H:%M"
```

Fields:
- `name`: variable identifier (letters, numbers, underscore only)
- `type`: the extension to execute (e.g. `date`, `shell`, `script`, `clipboard`, `echo`, `random`, `choice`, `form`, `match`, `global`)
- `params`: extension-specific parameters
- `inject_vars`: (optional, default `true`) set to `false` to disable variable injection in params
- `depends_on`: (optional) list of variable names that must be evaluated first

### 2.4 Global Variables

Defined above `matches:` in a file, available across all matches in that file and its children:

```yaml
global_vars:
  - name: myname
    type: echo
    params:
      echo: "John"

matches:
  - trigger: ":greet"
    replace: "Hello {{myname}}"
  - trigger: ":sig"
    replace: "Best regards, {{myname}}"
```

### 2.5 Word Triggers

Prevents expansion inside other words (e.g. `ther` → `there` but not `other` → `othere`):

```yaml
  - trigger: ther
    replace: there
    word: true
```

Related properties:
- `left_word: true` — only match at beginning of words
- `right_word: true` — only match at end of words

The `word_separators` config option customizes which characters qualify as word separators.

### 2.6 Case Propagation

```yaml
  - trigger: alh
    replace: although
    propagate_case: true
    word: true
```

- `alh` → `although`
- `Alh` → `Although`
- `ALH` → `ALTHOUGH`

Multi-word capitalization control:
```yaml
  - trigger: ";ols"
    replace: ordinary least squares
    propagate_case: true
    uppercase_style: capitalize_words   # Capitalizes each word: "Ordinary Least Squares"
```
Default `uppercase_style` only capitalizes the first word.

### 2.7 Cursor Hints

Place `$|$` where the cursor should land after expansion:

```yaml
  - trigger: ":div"
    replace: "<div>$|$</div>"
```

Constraints:
- Only ONE cursor hint per match
- May yield unexpected results in multiline expansions with auto-indenting editors

### 2.8 Match Disambiguation

Multiple matches sharing the same trigger cause a selection dialog:

```yaml
  - trigger: ":sig"
    replace: |
      Best Regards, John
  - trigger: ":sig"
    replace: |
      All the best, John
```

### 2.9 Search Labels

Override the default description shown in the Search Bar:

```yaml
  - trigger: ":tomorrow"
    replace: "{{mytime}}"
    label: "Insert tomorrow's date, such as 5-Jan-2022"
    vars:
      - name: mytime
        type: date
        params:
          format: "%v"
          offset: 86400
```

Additional search terms:
```yaml
  - trigger: ":meat"
    replace: "🥩"
    search_terms:
      - steak
      - t-bone
```

### 2.10 Multiple Triggers

```yaml
  - triggers: [hello, hi]
    replace: world
```

### 2.11 Rich Text (Markdown & HTML)

```yaml
  - trigger: ":rich"
    markdown: "This *text* is **very rich**!"

  - trigger: ":ric2"
    html: |
      <p>But <span style="color: #ce181e;">this</span> is even richer!</p>
```

Option `paragraph: true` for markdown to avoid injecting newline/paragraph.

### 2.12 Image Matches

```yaml
  - trigger: ":cat"
    image_path: "$CONFIG/images/cat.png"
```

- Windows/macOS: PNG, JPEG, GIF supported
- Linux: prefer PNG
- `$CONFIG` variable resolves to espanso config directory

### 2.13 Nested Matches

Include output of one match inside another:

```yaml
  - trigger: ":one"
    replace: "nested"

  - trigger: ":nested"
    replace: "This is a {{output}} match"
    vars:
      - name: output
        type: match
        params:
          trigger: ":one"
```

### 2.14 Special Characters

Hex and Unicode injection:
```yaml
  - trigger: ":euro"
    replace: "\u20ac"
```
Supports `\xC4`, `\u0105`, `\U00000105` formats.

### 2.15 Keyboard (CTRL-key) Triggers

```yaml
  - trigger: "\x05"    # CTRL+E
    replace: "testing"
    force_mode: keys
```

### 2.16 Injection Mechanism

```yaml
  - trigger: ":test"
    replace: "something"
    force_mode: clipboard   # or: keys
```

Global backend set in `default.yml`: `auto` (default), `clipboard`, or `inject`.

---

## 3. Extensions (Dynamic Match Types)

### 3.1 Date Extension

```yaml
  - trigger: ":now"
    replace: "It's {{mytime}}"
    vars:
      - name: mytime
        type: date
        params:
          format: "%H:%M"        # Required: strftime format string
          offset: 86400          # Optional: seconds offset (positive=future, negative=past)
          locale: "en-US"        # Optional: BCP47 locale override
          tz: "America/New_York" # Optional (v2.3.0+): IANA timezone name
```

Parameters:
| Param | Description | Required |
|-------|-------------|----------|
| `format` | strftime format string (see Date Format Specifiers below) | Yes |
| `offset` | Seconds to add/subtract from current time | No |
| `locale` | BCP47 locale string to override system locale | No |
| `tz` | IANA timezone name (v2.3.0+), falls back to local time if invalid | No |

Examples:
```yaml
  - trigger: ":tomorrow"
    replace: "{{mytime}}"
    vars:
      - name: mytime
        type: date
        params:
          format: "%x"
          offset: 86400       # 24 hours in seconds

  - trigger: ":yesterday"
    replace: "{{mytime}}"
    vars:
      - name: mytime
        type: date
        params:
          format: "%x"
          offset: -86400

  - trigger: ":today"
    replace: "{{mytime}}"
    vars:
      - name: mytime
        type: date
        params:
          format: "%x"
          locale: "en-US"
```

### 3.2 Date Format Specifiers (Complete Reference)

#### Date Specifiers
| Specifier | Example | Description |
|-----------|---------|-------------|
| `%Y` | 2001 | Full year, zero-padded to 4 digits |
| `%C` | 20 | Year divided by 100, zero-padded to 2 digits |
| `%y` | 01 | Year modulo 100, zero-padded to 2 digits |
| `%m` | 07 | Month number (01-12), zero-padded |
| `%b` | Jul | Abbreviated month name (3 letters) |
| `%B` | July | Full month name |
| `%h` | Jul | Same as `%b` |
| `%d` | 08 | Day number (01-31), zero-padded |
| `%e` | ` 8` | Day number, space-padded |
| `%a` | Sun | Abbreviated weekday (3 letters) |
| `%A` | Sunday | Full weekday name |
| `%w` | 0 | Weekday: Sunday=0 ... Saturday=6 |
| `%u` | 7 | Weekday ISO 8601: Monday=1 ... Sunday=7 |
| `%U` | 28 | Week number (Sunday start, 00-53) |
| `%W` | 27 | Week number (Monday start) |
| `%G` | 2001 | ISO 8601 week date year |
| `%g` | 01 | ISO 8601 week date year mod 100 |
| `%V` | 27 | ISO 8601 week number (01-53) |
| `%j` | 189 | Day of year (001-366) |
| `%D` | 07/08/01 | `%m/%d/%y` |
| `%x` | 07/08/01 | Locale's date representation |
| `%F` | 2001-07-08 | ISO 8601 `%Y-%m-%d` |
| `%v` | ` 8-Jul-2001` | `%e-%b-%Y` |

#### Time Specifiers
| Specifier | Example | Description |
|-----------|---------|-------------|
| `%H` | 00 | Hour (00-23), zero-padded |
| `%k` | ` 0` | Hour (00-23), space-padded |
| `%I` | 12 | Hour 12-hour (01-12), zero-padded |
| `%l` | 12 | Hour 12-hour, space-padded |
| `%P` | am | am/pm lowercase |
| `%p` | AM | AM/PM uppercase |
| `%M` | 34 | Minute (00-59) |
| `%S` | 60 | Second (00-60) |
| `%f` | 026490000 | Fractional seconds (nanoseconds) |
| `%.f` | .026490 | Left-aligned fractional with dot |
| `%.3f` | .026 | Fixed 3-digit fractional with dot |
| `%.6f` | .026490 | Fixed 6-digit fractional with dot |
| `%.9f` | .026490000 | Fixed 9-digit fractional with dot |
| `%3f` | 026 | 3-digit fractional without dot |
| `%6f` | 026490 | 6-digit fractional without dot |
| `%9f` | 026490000 | 9-digit fractional without dot |
| `%R` | 00:34 | `%H:%M` |
| `%T` | 00:34:60 | `%H:%M:%S` |
| `%X` | 00:34:60 | Locale's time representation |
| `%r` | 12:34:60 AM | `%I:%M:%S %p` |

#### Timezone Specifiers
| Specifier | Example | Description |
|-----------|---------|-------------|
| `%Z` | ACST | Local timezone name |
| `%z` | +0930 | UTC offset |
| `%:z` | +09:30 | UTC offset with colon |
| `%#z` | +09 | Parsing only: minutes optional |

#### Date & Time Combined
| Specifier | Example | Description |
|-----------|---------|-------------|
| `%c` | Sun Jul 8 00:34:60 2001 | Locale's date and time |
| `%+` | 2001-07-08T00:34:60.026490+09:30 | ISO 8601 / RFC 3339 |
| `%s` | 994518299 | UNIX timestamp |

#### Special Specifiers
| Specifier | Description |
|-----------|-------------|
| `%t` | Literal tab |
| `%n` | Literal newline |
| `%%` | Literal percent sign |

#### Padding Modifiers
| Modifier | Description | Example |
|----------|-------------|---------|
| `%-?` | Suppress padding | `%-j` = `12` (vs `012`) |
| `%_?` | Space padding | `%_j` = ` 12` |
| `%0?` | Zero padding | `%0e` = `09` (vs ` 9`) |

### 3.3 Choice Extension (v2.1.2+)

Opens a selection dialog to choose a value from a list:

```yaml
  - trigger: ":quote"
    replace: "{{output}}"
    vars:
      - name: output
        type: choice
        params:
          values:
            - "Every moment is a fresh beginning."
            - "Everything you can imagine is real."
            - "Whatever you do, do it well."
```

Advanced use with IDs (label differs from value):
```yaml
  - trigger: ":quote"
    replace: "{{output}}"
    vars:
      - name: output
        type: choice
        params:
          values:
            - label: "Every moment is a fresh beginning."
              id: "bar"
            - label: "Everything you can imagine is real."
              id: "foo"
```

### 3.4 Random Extension

Randomly selects from a list of choices:

```yaml
  - trigger: ":quote"
    replace: "{{output}}"
    vars:
      - name: output
        type: random
        params:
          choices:
            - "Every moment is a fresh beginning."
            - "Everything you can imagine is real."
            - "Whatever you do, do it well."
```

### 3.5 Clipboard Extension

Inserts current clipboard content:

```yaml
  - trigger: ":a"
    replace: "<a href='{{clipb}}' />$|$</a>"
    vars:
      - name: "clipb"
        type: "clipboard"
```

### 3.6 Echo Extension

Creates a variable with a fixed value:

```yaml
  - trigger: ":greet"
    replace: "Hello {{myname}}"
    vars:
      - name: myname
        type: echo
        params:
          echo: "John"
```

Especially useful for global variables:
```yaml
global_vars:
  - name: myname
    type: echo
    params:
      echo: "John"
```

### 3.7 Shell Extension

Executes shell commands and uses their output:

```yaml
  - trigger: ":ip"
    replace: "{{output}}"
    vars:
      - name: output
        type: shell
        params:
          cmd: "curl 'https://api.ipify.org'"
          shell: bash        # Optional: override default shell
          trim: true         # Optional: trim whitespace (default: true)
          debug: true        # Optional: log debug info
```

Parameters:
| Param | Description | Default |
|-------|-------------|---------|
| `cmd` | The shell command to execute | Required |
| `shell` | Override the default shell | Platform default |
| `trim` | Remove trailing whitespace/newlines | `true` |
| `debug` | Log execution details (use `espanso log` to view) | `false` |

Available shells by platform:
| Platform | Available Shells |
|----------|-----------------|
| Windows | `cmd`, `powershell`, `pwsh`, `wsl`, `nu` |
| macOS | `sh`, `bash`, `pwsh`, `nu` |
| Linux | `sh`, `bash`, `pwsh`, `nu` |

Note: Windows `cmd` doesn't work with multiline inline code.

Supports bash pipes:
```yaml
  - trigger: ":localip"
    replace: "{{output}}"
    vars:
      - name: output
        type: shell
        params:
          cmd: "ip a | grep 'inet 192' | awk '{ print $2 }'"
```

Environment variables injected automatically:
- `CONFIG`: path to espanso config directory
- All previously evaluated match variables (as `ESPANSO_VARNAME`)

### 3.8 Script Extension

Calls external scripts in any language:

```yaml
  - trigger: ":pyscript"
    replace: "{{output}}"
    vars:
      - name: output
        type: script
        params:
          args:
            - python
            - "%CONFIG%/scripts/script.py"
            - parameter_1
            - parameter_2
```

Or compact form:
```yaml
          args: [python, /path/to/your/script.py]
```

`%CONFIG%` wildcard auto-resolves to the espanso config directory path.

#### Inline Scripts

```yaml
  - trigger: ":test"
    replace: "{{output}}"
    vars:
      - name: output
        type: script
        params:
          args:
            - python
            - -c
            - |
              fruits = ["apple", "banana", "cherry"]
              for x in fruits:
                print(x)
```

Windows has an 8191 character limit on inline scripts.

#### Global Variable for Shared Scripts (Echo method)

```yaml
global_vars:
  - name: pscript
    type: echo
    params:
      echo: |
        fruits = ["apple", "banana", "cherry"]
        for x in fruits:
          print(x)

matches:
  - trigger: ":test"
    replace: "{{output}}"
    vars:
      - name: output
        type: script
        params:
          args: [python, -c, "{{pscript}}"]
```

#### YAML Anchors and Aliases for Scripts

```yaml
anchors:
  - &script1 |
      fruits = ["apple", "banana", "cherry"]
      for x in fruits:
        print(x)

matches:
  - trigger: ":test"
    replace: "{{output}}"
    vars:
      - name: output
        type: script
        params:
          args: [python, -c, *script1]
```

Anchors can also be embedded inside triggers:
```yaml
  - trigger: ":test"
    replace: "{{output}}"
    anchor: &script1 |
      fruits = ["apple", "banana", "cherry"]
      for x in fruits:
        print(x)
    vars:
      - name: output
        type: script
        params:
          args: [python, -c, *script1]
```

The `anchors:` section must precede the `matches:` section in the same file.

#### UTF-8 Character Handling

Python:
```python
import sys
sys.stdout.reconfigure(encoding='utf-8')
```

PowerShell:
```powershell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
```

HTML:
```html
<meta charset="UTF-8">
```

Bash:
```bash
export LANG='cs_CZ.UTF-8'
```

---

## 4. Forms

Forms create structured input dialogs with multiple fields.

### 4.1 Basic Form Syntax (Shorthand)

```yaml
  - trigger: ":greet"
    form: |
      Hey [[name]],
      Happy Birthday!
```

Fields use `[[field_name]]` syntax. Submit with "Submit" button or CTRL+Enter.

### 4.2 Verbose Form Syntax (Extension)

The shorthand above is equivalent to:

```yaml
  - trigger: ":greet"
    replace: "Hey {{form1.name}}, Happy Birthday!"
    vars:
      - name: "form1"
        type: form
        params:
          layout: "Hey [[name]], Happy Birthday!"
```

### 4.3 Form Controls

#### Text Fields (default control)

| Property | Description | Default |
|----------|-------------|---------|
| `multiline` | Makes field a multiline text area | `false` |
| `default` | Default value | `(empty)` |

```yaml
  - trigger: ":greet"
    form: |
      Hey [[name]],
      [[text]]
      Happy Birthday!
    form_fields:
      text:
        multiline: true
```

#### Choice Box

```yaml
  - trigger: ":form"
    form: |
      [[choices]]
    form_fields:
      choices:
        type: choice
        values:
          - First choice
          - Second choice
```

Values can also be a multiline string (useful for dynamic population):
```yaml
    form_fields:
      choices:
        type: choice
        values: |
          First choice
          Second choice
```

| Property | Description | Default |
|----------|-------------|---------|
| `values` | List of values (array or multiline string) | `[empty]` |
| `default` | Default selected value | `(empty)` |
| `trim_string_values` | Trim values and remove empty ones (multiline string mode) | `true` |

#### List Box

Same as Choice Box but different appearance. Use `type: list`:

```yaml
    form_fields:
      choices:
        type: list
        values:
          - First choice
          - Second choice
```

### 4.4 Form Sizes

- Input fields default to 100px wide; expand to fit if line has no other text
- `max_form_width` and `max_form_height` config options (v2.2.2+) constrain form dimensions

### 4.5 Forms with Shell/Script Extensions (Verbose Syntax)

```yaml
  - trigger: ":rev"
    replace: "{{reversed}}"
    vars:
      - name: form1
        type: form
        params:
          layout: |
            Reverse [[name]]
      - name: reversed
        type: shell
        params:
          cmd: "echo '{{form1.name}}' | rev"
```

With controls in verbose syntax, use `fields` parameter:
```yaml
  - trigger: ":form"
    replace: "Hey {{form1.name}}, do you like {{form1.fruit}}?"
    vars:
      - name: "form1"
        type: form
        params:
          layout: "Name: [[name]] \nFruit: [[fruit]]"
          fields:
            name:
              multiline: true
            fruit:
              type: list
              values:
                - Apples
                - Bananas
                - Oranges
```

---

## 5. Regex Triggers

Use `regex:` instead of `trigger:` for pattern-based matching.

### 5.1 Basic Regex

```yaml
  - regex: ":greet\\d"
    replace: "Hello!"
```

Note: backslashes must be escaped in double-quoted YAML strings. Plain (unquoted) scalars don't need escaping:
```yaml
  - regex: :greet\d
    replace: "Hello!"
```

### 5.2 Named Groups (Arguments)

Named groups become Espanso variables automatically:

```yaml
  - regex: ":greet\\((?P<person>.*)\\)"
    replace: "Hi {{person}}!"
```

Typing `:greet(Bob)` → `Hi Bob!`

Named group syntax (Rust regex): `(?P<name>exp)` — the `P` is required.

### 5.3 Named Groups with Shell/Script Extensions

```yaml
  - regex: "=sum\\((?P<num1>\\d+),(?P<num2>\\d+)\\)"
    replace: "{{result}}"
    vars:
      - name: result
        type: shell
        params:
          cmd: "expr $ESPANSO_NUM1 + $ESPANSO_NUM2"
```

Or using variable injection:
```yaml
          cmd: "expr {{num1}} + {{num2}}"
```

### 5.4 Regex Limitations

- Default max regex buffer: 30 characters (including captured groups)
- Override with `max_regex_buffer_size:` in config (v2.3.0+)
- Uses Rust regex library (not all regex features supported)
- Less efficient than regular triggers; use only when necessary

### 5.5 Regex for Categorization Example

```yaml
  - regex: "(code|cd) (all|py) (all|pr)"
    label: "Code - Python - Print - 'cd py pr'"
    replace: "print(\"Hello World\")"
```

---

## 6. Variables — Advanced Features

### 6.1 Variable Injection

Variables can be injected into:
- Replacement text: `"Hello {{myname}}"`
- Other variables' `params` fields: `format: "{{shellcmd}}"`

```yaml
  - trigger: ":now"
    replace: "It's {{mytime}}"
    vars:
      - name: shellcmd
        type: shell
        params:
          cmd: "echo '%H:%M'"
      - name: mytime
        type: date
        params:
          format: "{{shellcmd}}"
```

Variable injection only works inside `params` — NOT in `name` or `type` fields.

### 6.2 Populating Form Controls Dynamically

```yaml
  - trigger: ":file"
    replace: "{{form1.file}}"
    vars:
      - name: files
        type: shell
        params:
          cmd: "find ~/Documents -maxdepth 1"
      - name: form1
        type: form
        params:
          layout: |
            Select file:
            [[file]]
          fields:
            file:
              type: list
              values: "{{files}}"
```

### 6.3 Disabling Variable Injection

Escape curly brackets (double-quoted strings need double backslashes):
```yaml
  - trigger: ":hello"
    replace: "hello \\{\\{var}}"
```

Plain/single-quoted strings need single backslashes:
```yaml
  - trigger: ":hello"
    replace: hello \{\{var}}
```

Or use `inject_vars: false`:
```yaml
      - name: output
        type: echo
        inject_vars: false
        params:
          echo: "{{var}}"
```

### 6.4 Evaluation Order

- Local variables: evaluated sequentially (top to bottom)
- Global variables: evaluated based on dependency resolution (not necessarily in order)
- To force a global variable into local evaluation order, re-declare as `type: global`:

```yaml
global_vars:
  - name: three
    type: shell
    params:
      cmd: "echo three"

matches:
  - trigger: ":hello"
    replace: "hello {{one}} {{two}} {{three}}"
    vars:
      - name: one
        type: shell
        params:
          cmd: "echo one"
      - name: two
        type: shell
        params:
          cmd: "echo two"
      - name: three
        type: global
```

### 6.5 `depends_on` Option

Force evaluation order between global variables:

```yaml
global_vars:
  - name: one
    type: shell
    params:
      cmd: "echo one"
  - name: two
    type: shell
    depends_on: ["one"]
    params:
      cmd: "echo $ESPANSO_ONE"
```

### 6.6 Environment Variables in Shell/Script Extensions

All previously evaluated variables are passed as environment variables:
- `myname` → `ESPANSO_MYNAME`
- `form1.name` → `ESPANSO_FORM1_NAME`

Reading env vars by shell:
| Shell | Syntax |
|-------|--------|
| Bash/Unix | `$ESPANSO_VARNAME` |
| PowerShell | `$env:ESPANSO_VARNAME` |
| Command Prompt | `%ESPANSO_VARNAME%` |
| WSL | `$ESPANSO_VARNAME` |

Python script example:
```python
import os
myvar = os.environ['ESPANSO_MYVAR']
```

When using env vars (not injection), Espanso can't auto-detect dependencies — use `depends_on` explicitly.

---

## 7. YAML Quoting Rules

### Double Quotes
```yaml
  - trigger: ":test"
    replace: "something"
```
- Must escape backslashes (`\\`) in regex triggers
- Must escape internal double quotes (`\"`)
- Required for escape sequences (`\n`, `\t`, `\u`)

### No Quotes (Plain Scalar)
```yaml
  - trigger: :test
    replace: something
```
- Quotes required when using escape sequences or when string begins with YAML reserved characters: `' " [] {} > | * & ! % # ` @`
- Includes `replace: "{{variable}}"` (must be quoted because of reserved chars)

### Single Quotes
```yaml
  - trigger: ':test'
    replace: 'something'
```
- Most flexible; allows reserved characters, doesn't interfere with regex
- Double-up single quotes inside values (`''`)
- Still need double quotes for escape sequences

---

## 8. Organizing Matches

### 8.1 Auto-loading

All YAML files in `$CONFIG/match/` (and sub-folders) are auto-loaded, EXCEPT files starting with `_` underscore.

### 8.2 Splitting Matches

Create additional files in `$CONFIG/match/`:
```yaml
# $CONFIG/match/emails.yml
matches:
  - trigger: ":sig"
    replace: "Best, John"
```

### 8.3 Imports

Load match sets from external locations:
```yaml
# $CONFIG/match/company.yml
imports:
  - "/path/to/other/matchsets.yml"
  - "/path/to/shared/google/drive/matches.yml"

matches:
  - trigger: ":company"
    replace: "Company trigger"
```

### 8.4 Grouping Private Match Sets with Imports

```yaml
# $CONFIG/match/_js_snippets.yml (not auto-loaded due to underscore)
matches:
  - trigger: ":log"
    replace: "console.log($|$);"
```

```yaml
# $CONFIG/match/_code_snippets.yml
imports:
  - "./_js_snippets.yml"
  - "./_css_snippets.yml"
```

Then include in app-specific config:
```yaml
# $CONFIG/config/vscode.yml
filter_title: "Visual Studio Code"
extra_includes:
  - "../match/_code_snippets.yml"
```

---

## 9. Configuration

### 9.1 Config Directory Structure

- `config/default.yml` — default/base configuration for all apps
- `config/<appname>.yml` — app-specific overrides
- App-specific configs inherit from `default.yml` and override specific options

### 9.2 CLI Shortcuts

```bash
espanso path          # Show config directory path
espanso edit          # Edit match/base.yml
espanso edit emails   # Edit match/emails.yml (auto-resolves)
espanso edit config/default.yml  # Edit specific file
espanso status        # Check if running
espanso start         # Start espanso
espanso restart       # Restart espanso
espanso log           # View logs
espanso install <pkg> # Install a package
```

Customize editor via `EDITOR` or `VISUAL` environment variable.

### 9.3 Debug Commands (typed in any app)

- `#detect#` — Show active application info (title, exec, class) in popup
- `#pdetect#` — Paste active application info into current app
- `#acfg#` — Show active configuration in popup
- `#pacfg#` — Paste active configuration into current app

---

## 10. App-Specific Configurations

### 10.1 Disabling Espanso for an App

```yaml
# $CONFIG/config/telegram.yml
filter_exec: Telegram
enable: false
```

### 10.2 Available Filters

| Filter | Description | Windows | macOS | Linux |
|--------|-------------|---------|-------|-------|
| `filter_title` | Window title (regex) | Full | Full | Full |
| `filter_exec` | Executable path (regex) | Full | Full | Partial |
| `filter_class` | Window class (regex) | Uses exec path | Uses App ID | Full |
| `filter_os` | Operating system | — | — | — |

`filter_os` accepts: `linux`, `macos`, `windows`. Useful with `extra_includes` for OS-specific configs.

Filter values match by regex:
- `filter_title: Chrome` matches "Google Chrome"
- `filter_title: "^Chrome$"` matches only exactly "Chrome"
- Alternation: `filter_class: libreoffice-writer|VSCodium`

Only ONE app-specific config active at a time. If multiple could match, first alphabetically by filename wins.

### 10.3 Configuration Inheritance

App-specific configs extend `default.yml`. Only overridden options change:
```yaml
# If default.yml has option_A: 10, option_B: 20
# And specific.yml has option_B: 30
# Result: option_A: 10, option_B: 30
```

### 10.4 Advanced: filter_title Use Cases

```yaml
# Disable on YouTube
filter_title: YouTube
enable: false
```

Title reflects content: webpage title in browsers, filename in editors.

---

## 11. Include and Exclude Rules

### 11.1 `extra_includes` — Extend Default Includes

```yaml
# $CONFIG/config/chrome.yml
filter_exec: chrome
extra_includes:
  - "../match/_email.yml"
```

This ADDS `_email.yml` to the default includes (`../match/**/[!_]*.yml`).

### 11.2 `includes` — Replace Default Includes

```yaml
# $CONFIG/config/telegram.yml
filter_exec: Telegram
includes:
  - "../match/jokes.yml"
```

This REPLACES default includes — only `jokes.yml` loaded for Telegram.

### 11.3 `extra_excludes` — Exclude Specific Files/Packages

```yaml
# $CONFIG/config/telegram.yml
filter_exec: Telegram
extra_excludes:
  - "../match/packages/all-emojis/*"
```

Supports glob patterns.

### 11.4 `excludes` — Replace Default Excludes

Same relationship as `includes` vs `extra_includes`.

### 11.5 `use_standard_includes`

```yaml
use_standard_includes: true|false
```

Controls whether standard matches are loaded, regardless of `includes`/`extra_includes`.

### 11.6 External Match Files

Files outside the espanso folder tree can be referenced by:
- `includes:` items in `config/` files
- `imports:` items in `match/` files

Paths must be absolute or relative to `config/` or `match/` directories. No shell tilde expansion (`~/`) or environment variables.

External files are NOT monitored — requires `espanso restart` after edits.

---

## 12. Options Reference (Complete)

### 12.1 Global-Only Options (`default.yml` only)

| Option | Description | Values | Default |
|--------|-------------|--------|---------|
| `auto_restart` | Restart worker on config file change | `true`/`false` | `true` |
| `backspace_limit` | Max backspace presses tracked for typo correction | number | `5` |
| `keyboard_layout` | Wayland RMLVO keyboard override | Object: `{rules, model, layout, variant, options}` | `{layout: us}` |
| `preserve_clipboard` | Restore previous clipboard after expansion | `true`/`false` | `true` |
| `search_shortcut` | Hotkey for Search UI | Key combo or `off` | `ALT+Space` |
| `search_trigger` | Trigger string for Search UI | string or `off` | `off` |
| `show_icon` | Show tray/menu bar icon | `true`/`false` | `true` |
| `show_notifications` | Show notifications | `true`/`false` | `true` |
| `toggle_key` | Double-press key to toggle espanso | See toggle key options | `OFF` |
| `undo_backspace` | Revert expansion on immediate backspace | `true`/`false` | `true` |
| `win32_exclude_orphan_events` | Filter keyboard events without HID source (Windows) | `true`/`false` | `true` |
| `win32_keyboard_layout_cache_interval` | Keyboard layout cache interval (ms, Windows) | number | `2000` |
| `word_separators` | Characters that mark word boundaries | array of strings | `[" ", ",", ".", "?", "!", "\r", "\n", "\t", "'", "\"", "\x0c", "(", ")", "[", "]", "{", "}", "<", ">", ":", ";", "\xa0"]` |

Toggle key options: `CTRL`, `ALT`, `SHIFT`, `META`, `OFF`, `LEFT_CTRL`, `LEFT_ALT`, `LEFT_SHIFT`, `LEFT_META`, `RIGHT_CTRL`, `RIGHT_ALT`, `RIGHT_SHIFT`, `RIGHT_META`

### 12.2 App-Specific Options (usable in `default.yml` AND app-specific configs)

| Option | Description | Values | Default |
|--------|-------------|--------|---------|
| `apply_patch` | Apply built-in patches | `true`/`false` | `true` |
| `backend` | Injection mechanism | `clipboard`, `inject`, `auto` | `auto` |
| `clipboard_threshold` | Chars before switching to clipboard backend (auto mode) | number | `100` |
| `disable_x11_fast_inject` | Use slower XTestFakeKeyEvent (Linux X11) | `true`/`false` | `false` |
| `emulate_alt_codes` | Restore ALT-code functionality (Windows) | `true`/`false` | `false` |
| `enable` | Enable/disable espanso for this config | `true`/`false` | `true` |
| `evdev_modifier_delay` | Extra modifier delay for Wayland EVDEV (ms) | number | `10` |
| `inject_delay` | Delay between text injection events (ms) | number | `0-1` (platform dependent) |
| `key_delay` | Delay between key injection events (ms) | number | `0-1` (platform dependent) |
| `max_form_height` | Max form height (pixels, v2.2.2+) | number | `500` |
| `max_form_width` | Max form width (pixels, v2.2.2+) | number | `700` |
| `max_regex_buffer_size` | Max regex match length (v2.3.0+) | number | `30` |
| `paste_shortcut` | Keyboard shortcut for paste | Key combo (e.g. `CTRL+V`) | `CTRL+V` (patched per app) |
| `paste_shortcut_event_delay` | Delay between paste shortcut keystrokes (ms) | number | `10` |
| `post_form_delay` | Delay after form close before text return (ms) | number | `200` |
| `post_search_delay` | Delay after search bar close (ms) | number | `200` |
| `pre_paste_delay` | Delay before paste shortcut after clipboard copy (ms) | number | `300` |
| `restore_clipboard_delay` | Delay before restoring previous clipboard (ms) | number | `300` |
| `x11_use_xclip_backend` | Use xclip for clipboard (Linux X11) | `true`/`false` | `false` |
| `x11_use_xdotool_backend` | Use xdotool for injection (Linux X11) | `true`/`false` | `false` |

### 12.3 Patches

Espanso has built-in hard-coded patches for various programs (especially terminals on Linux/Windows) that override options like paste shortcuts and delays. Indicated by `(PATCHED: ...)` in `#acfg#` output.

Disable patches:
```yaml
filter_class: terminal
apply_patch: false
```

---

## 13. Search Bar

### Opening
- `ALT+Space` (Option+Space on macOS) — default shortcut
- Status icon → "Open Search bar"
- Custom `search_trigger` string

### Search Bar Commands
Type `>` at the beginning to access control/report commands.

### Customization
```yaml
# Custom shortcut
search_shortcut: ALT+SHIFT+SPACE

# Disable shortcut
search_shortcut: off

# Custom trigger
search_trigger: ".search"

# Disable trigger
search_trigger: off
```

Supported shortcut keys: `ALT`, `CTRL`, `CMD`, `SHIFT`, `ENTER`, `TAB`, `SPACE`, `META`, `OPTION`, `INSERT`, `DOWN`, `LEFT`, `RIGHT`, `UP`, `END`, `HOME`, `PAGEDOWN`, `PAGEUP`, `F1`-`F20`, `A`-`Z`, `0`-`9`, `NUMPAD0`-`NUMPAD9`

---

## 14. Packages

- Built-in package manager and store ([Espanso Hub](https://hub.espanso.org/))
- Install: `espanso install <package-name>`
- Auto-reloads configuration after install

---

## 15. Match Field Summary (All Properties)

| Field | Description |
|-------|-------------|
| `trigger` | Single trigger string |
| `triggers` | Array of trigger strings (alternative to `trigger`) |
| `regex` | Regex pattern trigger (alternative to `trigger`) |
| `replace` | Replacement text |
| `markdown` | Markdown replacement (rich text) |
| `html` | HTML replacement (rich text) |
| `image_path` | Path to image file |
| `form` | Form layout shorthand |
| `form_fields` | Form field control definitions |
| `vars` | Array of variable definitions |
| `label` | Search bar description override |
| `search_terms` | Additional search keywords |
| `word` | Only trigger on word boundaries (`true`/`false`) |
| `left_word` | Only trigger at word start (`true`/`false`) |
| `right_word` | Only trigger at word end (`true`/`false`) |
| `propagate_case` | Preserve trigger casing in replacement (`true`/`false`) |
| `uppercase_style` | Multi-word capitalization: `capitalize_words` |
| `force_mode` | Override backend: `clipboard` or `keys` |
| `paragraph` | For markdown: avoid newline injection (`true`/`false`) |

### Variable Definition Fields

| Field | Description |
|-------|-------------|
| `name` | Variable name (letters, numbers, underscore) |
| `type` | Extension type: `date`, `shell`, `script`, `clipboard`, `echo`, `random`, `choice`, `form`, `match`, `global` |
| `params` | Extension-specific parameters |
| `inject_vars` | Enable/disable variable injection in params (`true`/`false`, default `true`) |
| `depends_on` | List of variable names to evaluate first |
