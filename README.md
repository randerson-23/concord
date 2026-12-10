# Concord

Machine-readable rules of engagement for FIX.

Brokers publish their algo specifications as long PDFs. Every OMS and EMS that
connects reads them by hand and re-keys every parameter. Concord turns those
specifications into verified, machine-readable form — FIXatdl today, FIX
Orchestra next — with every extracted rule citing the page it came from.

> **Status:** early development. Not yet a product. See
> [docs/STATUS.md](docs/STATUS.md) for where things stand and
> [docs/business-plan.md](docs/business-plan.md) for why.

## What works today

- A format-neutral **intermediate representation** (IR) for algo specs —
  strategies, parameters, enums, defaults, validation rules, applicability and
  source citations. [`src/concord/ir.py`](src/concord/ir.py)
- A **FIXatdl 1.1 reader** that handles real-world namespace sloppiness, pulls
  enum labels and defaults out of the layout section, resolves `EditRef`s, and
  refuses external entities. [`src/concord/fixatdl/read.py`](src/concord/fixatdl/read.py)
- A **FIXatdl 1.1 writer** that emits schema-valid output with a generated
  layout. [`src/concord/fixatdl/write.py`](src/concord/fixatdl/write.py)

## Quick start

```sh
uv sync
uv run concord inspect tests/fixtures/fixatdl/example_broker.xml
uv run concord convert tests/fixtures/fixatdl/example_broker.xml --to json
uv run pytest
```

Schema-validation tests run only when the official FIXatdl 1.1 XSDs are
available locally (they are not committed until their license is confirmed):

```sh
CONCORD_FIXATDL_XSD_DIR=/path/to/xsds uv run pytest
```

## Convert your own specification (local, no network)

`uv run concord roe your-spec.pdf --out out/` writes the fields, an audit, a FIX Orchestra file and a
small website from a PDF you are licensed to use, entirely on your machine. See
[`docs/quickstart-roe.md`](docs/quickstart-roe.md).

## API key (live extraction only)

Live extraction (`concord extract`, `concord corpus convert` without `--replay`) reads the key from
`CONCORD_ANTHROPIC_API_KEY`, then `ANTHROPIC_API_KEY`. Everything else needs no key.

## MCP server (optional)

`concord mcp` runs a read-only [MCP](https://modelcontextprotocol.io) server on stdio, so an
assistant can answer "what is tag 849 in FIX 4.2?" or "what breaks between v1 and v2 of this spec?"
with Concord's deterministic results. Tools: `fix_field`, `lint_spec`, `diff_specs`,
`describe_spec`. It reads only the files you name, writes nothing, and needs no API key. The FIX
dictionaries are read from disk as for `concord lint` (see `docs/DECISIONS.md` D21). It needs the
`mcp` extra:

```sh
uv sync --extra mcp
claude mcp add concord -- uv run --extra mcp concord mcp      # Claude Code
```

Add `--library DIR` (repeatable) to ask across many specs: DIR is a folder tree of `spec.json`
files, such as `corpus/out` after `concord corpus convert`. Four more tools then answer questions like
"which of my brokers' VWAP strategies take a MaxPctVolume, and on which tag?": `list_specs`,
`find_parameter`, `compare_strategies` and `get_strategy`. Tools take no file paths, so nothing
outside the library folders can be reached.

```sh
claude mcp add concord -- uv run --extra mcp concord mcp --library corpus/out
```

Claude Desktop (`claude_desktop_config.json`):

```json
{"mcpServers": {"concord": {"command": "uv",
  "args": ["run", "--directory", "/path/to/concord", "--extra", "mcp", "concord", "mcp"]}}}
```

## Layout

| Path | What |
|---|---|
| `src/concord/ir.py` | The IR: the contract every input and output shares |
| `src/concord/fixatdl/` | FIXatdl 1.1 reader, writer, schema facts |
| `corpus/` | Manifest of **public** specs used for testing — see its README |
| `docs/` | Status, backlog, decisions, business plan |
| `CLAUDE.md` | Operating manual for automated development sessions |
