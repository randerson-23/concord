"""FIX Orchestra reader: the subset the writer emits, back into the IR (item 28, D37).

Reads an Orchestra 1.0 (``fixprotocol.io/2020``) or 1.1 release-candidate (``/2026``)
repository: fields, code sets and ``NewOrderSingle`` scenarios become strategies and parameters;
the two D19 rule shapes and the writer's "Not enforceable" annotations become StrategyEdits again.
Anything else is kept as a warning that names its location; nothing is dropped silently.
Orchestra does not carry citations, labels, defaults or descriptions, so those are not recovered.

Parsing is hardened for untrusted input: no entity resolution, no network, no DTD, a size cap and a
depth bound.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from lxml import etree
from pydantic import ValidationError

from concord.fixatdl.read import ReadResult
from concord.ir import (
    AlgoSpec,
    Edit,
    EnumValue,
    Parameter,
    ParamType,
    Strategy,
    StrategyEdit,
)
from concord.orchestra import GROUP_NUM_TAG, NS_REPOSITORY, sanitize_name

NS_RC = "http://fixprotocol.io/2026/orchestra/repository"
MAX_BYTES = 50_000_000
MAX_DEPTH = 100
_NAMESPACES = {NS_REPOSITORY: "1.0", NS_RC: "1.1 release candidate"}
_DATATYPES = {"int": ParamType.INT, "char": ParamType.CHAR, "float": ParamType.FLOAT,
              "data": ParamType.DATA}  # fmt: skip
_BY_NAME = {t.value: t for t in ParamType}
_NOTE = re.compile(
    r"Not enforceable in Orchestra 1\.0: (?P<msg>.*?) Valid when: (?P<expr>.*)\Z", re.S
)
_VALID_FIELDS = {"StrategyVersionIdentifier": "version", "StrategyDraftFlag": "draft"}


class OrchestraReadError(ValueError):
    """The document is not an Orchestra repository Concord can read. The message says where."""


# --------------------------------------------------------------------------- Score parser

_TOKEN = re.compile(
    r"""\s*(?:(?P<op>&&|\|\||==|!=|<=|>=|<|>|!|\(|\))
    |(?P<str>"(?:[^"\\]|\\.)*")
    |(?P<num>-?\d+(?:\.\d+)?)
    |\^(?P<code>[A-Za-z][A-Za-z0-9_]*)
    |(?P<id>[A-Za-z][A-Za-z0-9_]*))""",
    re.X,
)
_OPS = {"==": "EQ", "!=": "NE", "<": "LT", "<=": "LE", ">": "GT", ">=": "GE"}


class ScoreParseError(ValueError):
    """A Score expression outside the subset ``concord.score`` writes."""


def _tokens(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pos = 0
    text = text.rstrip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ScoreParseError(f"unexpected text at {text[pos : pos + 20]!r}")
        kind = m.lastgroup or ""
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, text: str, resolve_field: Any, resolve_code: Any) -> None:
        self.toks = _tokens(text)
        self.i = 0
        self.field = resolve_field  # Score identifier -> IR field name
        self.code = resolve_code  # (IR field, code name) -> wire value | None

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self) -> tuple[str, str]:
        tok = self.peek()
        if tok is None:
            raise ScoreParseError("unexpected end of expression")
        self.i += 1
        return tok

    def expect(self, value: str) -> None:
        if self.take()[1] != value:
            raise ScoreParseError(f"expected {value!r}")

    def parse(self) -> Edit:
        edit = self.or_()
        if self.peek() is not None:
            raise ScoreParseError(f"unexpected {self.peek()[1]!r}")  # type: ignore[index]
        return edit

    def _group(self, logic: str, kids: list[Edit]) -> Edit:
        return kids[0] if len(kids) == 1 else Edit(logic=logic, children=kids)  # type: ignore[arg-type]

    def or_(self) -> Edit:
        kids = [self.and_()]
        while self.peek() == ("op", "||"):
            self.take()
            kids.append(self.and_())
        return self._group("OR", kids)

    def and_(self) -> Edit:
        kids = [self.unary()]
        while self.peek() == ("op", "&&"):
            self.take()
            kids.append(self.unary())
        return self._group("AND", kids)

    def unary(self) -> Edit:
        if self.peek() == ("op", "!"):
            self.take()
            if self.peek() == ("id", "exists"):
                self.take()
                return Edit(field=self.ident(), operator="NX")
            return Edit(logic="NOT", children=[self.unary()])
        if self.peek() == ("op", "("):
            self.take()
            inner = self.or_()
            self.expect(")")
            return inner
        if self.peek() == ("id", "exists"):
            self.take()
            return Edit(field=self.ident(), operator="EX")
        return self.comparison()

    def ident(self) -> str:
        kind, value = self.take()
        if kind != "id":
            raise ScoreParseError(f"expected a field name, got {value!r}")
        return self.field(value)

    def comparison(self) -> Edit:
        name = self.ident()
        kind, op = self.take()
        if op not in _OPS:
            raise ScoreParseError(f"expected a comparison operator, got {op!r}")
        kind, value = self.take()
        if kind == "id":
            return Edit(field=name, operator=_OPS[op], field2=self.field(value))  # type: ignore[arg-type]
        if kind == "num":
            literal = value
        elif kind == "str":
            literal = re.sub(r"\\(.)", r"\1", value[1:-1])
        elif kind == "code":
            wire = self.code(name, value)
            if wire is None:
                raise ScoreParseError(f"unknown code ^{value} for {name}")
            literal = wire
        else:
            raise ScoreParseError(f"expected a value, got {value!r}")
        return Edit(field=name, operator=_OPS[op], value=literal)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- reader


@dataclass
class _Code:
    name: str
    value: str


@dataclass
class _CodeSet:
    datatype: str
    codes: list[_Code] = field(default_factory=list)


@dataclass
class _Field:
    tag: int
    name: str
    type: str


def _local(el: etree._Element) -> str:
    return etree.QName(el).localname


def _kids(el: etree._Element, name: str) -> list[etree._Element]:
    return [c for c in el if isinstance(c.tag, str) and _local(c) == name]


def _depth(root: etree._Element) -> int:
    deepest, stack = 0, [(root, 1)]
    while stack:
        node, d = stack.pop()
        deepest = max(deepest, d)
        stack.extend((c, d + 1) for c in node if isinstance(c.tag, str))
    return deepest


def _loc(msg: etree._Element) -> str:
    return f"message[@name='{msg.get('name')}'][@scenario='{msg.get('scenario')}']"


def read_orchestra(data: bytes) -> ReadResult:
    """Parse Orchestra bytes into an :class:`AlgoSpec` plus warnings."""
    if len(data) > MAX_BYTES:
        raise OrchestraReadError(f"{len(data)} bytes; expected at most {MAX_BYTES}")
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, remove_comments=True
    )
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as exc:
        raise OrchestraReadError(f"not well-formed XML: {exc}") from exc
    ns = etree.QName(root).namespace
    if _local(root) != "repository" or ns not in _NAMESPACES:
        raise OrchestraReadError(
            f"root element {root.tag!r}: expected an Orchestra <repository> in the "
            f"{NS_REPOSITORY} or {NS_RC} namespace"
        )
    if _depth(root) > MAX_DEPTH:
        raise OrchestraReadError(f"element nesting deeper than {MAX_DEPTH}")
    return _Reader(root, _NAMESPACES[ns]).read()


class _Reader:
    def __init__(self, root: etree._Element, version: str) -> None:
        self.root = root
        self.warnings: list[str] = []
        if version != "1.0":
            self.warnings.append(
                f"repository: Orchestra {version} namespace; read as the 1.0 subset "
                "(Concord writes 1.0)"
            )
        self.code_sets: dict[str, _CodeSet] = {}
        self.fields: dict[int, _Field] = {}
        self.names: dict[str, int] = {}
        self.scoped: dict[tuple[int, str], _Field] = {}

    # -- definitions

    def definitions(self) -> None:
        for sets in _kids(self.root, "codeSets"):
            for cs in _kids(sets, "codeSet"):
                codes = [_Code(c.get("name", ""), c.get("value", "")) for c in _kids(cs, "code")]
                self.code_sets[cs.get("name", "")] = _CodeSet(cs.get("type", "String"), codes)
        for fields in _kids(self.root, "fields"):
            for f in _kids(fields, "field"):
                try:
                    tag = int(f.get("id", ""))
                except ValueError:
                    self.warnings.append(f"field[@name='{f.get('name')}']: tag is not a number")
                    continue
                field_ = _Field(tag, f.get("name", ""), f.get("type", "String"))
                if f.get("scenario"):  # a scenario-specific definition (D45)
                    self.scoped[(tag, f.get("scenario", ""))] = field_
                    continue
                self.fields[tag] = field_
                self.names[f.get("name", "")] = tag
        for tag_name in ("components", "groups"):
            for el in _kids(self.root, tag_name):
                for item in el:
                    if not isinstance(item.tag, str):
                        continue
                    if tag_name == "groups" and item.get("id") == str(GROUP_NUM_TAG):
                        continue  # the StrategyParameters group the writer emits
                    self.warnings.append(
                        f"{_local(item)}[@name='{item.get('name')}']: unsupported "
                        f"{_local(item)} kept as warning"
                    )

    def param_type(self, f: _Field, where: str) -> ParamType:
        cs = self.code_sets.get(f.type)
        base = cs.datatype if cs else f.type
        found = _DATATYPES.get(base) or _BY_NAME.get(base)
        if found is None:
            self.warnings.append(f"{where}: unknown datatype {base!r}; read as String")
            return ParamType.STRING
        return found

    # -- messages

    def read(self) -> ReadResult:
        self.definitions()
        meta = (
            {etree.QName(c).localname: c.text for c in _kids(self.root, "metadata")[0]}
            if (_kids(self.root, "metadata"))
            else {}
        )
        name = self.root.get("name")
        provider = meta.get("publisher") or (name if name != "AlgoSpecification" else None)
        spec_kwargs: dict[str, Any] = {"provider": provider}
        for f in self.fields.values():
            kind = _VALID_FIELDS.get(f.name)
            if kind == "version":
                spec_kwargs["version_identifier_tag"] = f.tag
            elif kind == "draft":
                spec_kwargs["draft_flag_identifier_tag"] = f.tag

        scenarios: list[etree._Element] = []
        replaces: list[etree._Element] = []
        for messages in _kids(self.root, "messages"):
            for msg in _kids(messages, "message"):
                if msg.get("name") == "NewOrderSingle" and msg.get("scenario"):
                    scenarios.append(msg)
                elif msg.get("name") == "OrderCancelReplaceRequest" and msg.get("scenario"):
                    replaces.append(msg)
                elif msg.get("name") == "NewOrderSingle":
                    continue  # the bare message the writer adds when there are no strategies
                else:
                    self.warnings.append(f"{_loc(msg)}: unsupported message kept as warning")

        identifier_tag: int | None = None
        strategies: list[Strategy] = []
        by_scenario: dict[str, Strategy] = {}
        for msg in scenarios:
            strategy, tag = self.strategy(msg)
            if strategy is None:
                continue
            identifier_tag = identifier_tag or tag
            strategies.append(strategy)
            by_scenario[msg.get("scenario", "")] = strategy
        if identifier_tag is not None:
            spec_kwargs["strategy_identifier_tag"] = identifier_tag
        for msg in replaces:
            self.cancel_replace(msg, by_scenario)
        try:
            spec = AlgoSpec(strategies=strategies, **spec_kwargs)
        except ValidationError as exc:
            raise OrchestraReadError(f"not a valid spec: {exc.errors()[0]['msg']}") from exc
        return ReadResult(spec, self.warnings)

    def strategy(self, msg: etree._Element) -> tuple[Strategy | None, int | None]:
        where = _loc(msg)
        structure = _kids(msg, "structure")
        refs = _kids(structure[0], "fieldRef") if structure else []
        if not refs or refs[0].get("presence") != "constant":
            self.warnings.append(
                f"{where}: no constant strategy identifier fieldRef; scenario skipped"
            )
            return None, None
        ident = refs[0]
        params: list[Parameter] = []
        rules: list[tuple[etree._Element, str]] = []
        seen: set[int] = {int(ident.get("id", "0"))}
        for ref in refs[1:]:
            tag = int(ref.get("id", "0"))
            f = self.scoped.get((tag, ref.get("scenario", ""))) or self.fields.get(tag)
            if f is None or tag in seen:
                why = "undefined field" if f is None else "duplicate fieldRef"
                self.warnings.append(f"{where}/fieldRef[@id='{tag}']: {why} kept as warning")
                continue
            seen.add(tag)
            params.append(self.parameter(f, ref, where))
            rules.extend((r, f.name) for r in _kids(ref, "rule"))
        for other in structure[0] if structure else []:
            if isinstance(other.tag, str) and _local(other) not in ("fieldRef",):
                if not (_local(other) == "groupRef" and other.get("id") == str(GROUP_NUM_TAG)):
                    self.warnings.append(f"{where}/{_local(other)}: unsupported, kept as warning")
                else:
                    self.warnings.append(
                        f"{where}/groupRef[@id='{GROUP_NUM_TAG}']: StrategyParameters group "
                        "parameters cannot be attributed to a strategy"
                    )
        strategy = Strategy(
            name=msg.get("scenario", ""),
            wire_value=ident.get("value", ""),
            parameters=params,
        )
        strategy.edits = self.edits(msg, strategy, rules, where)
        return strategy, int(ident.get("id", "0"))

    def parameter(self, f: _Field, ref: etree._Element, where: str) -> Parameter:
        cs = self.code_sets.get(f.type)
        enums = [
            EnumValue(
                wire_value=c.value,
                label=None if c.name == sanitize_name(f"Code_{c.value}", "C") else c.name,
            )
            for c in (cs.codes if cs else [])
        ]
        kwargs: dict[str, Any] = {
            "name": f.name,
            "type": self.param_type(f, f"{where}/fieldRef[@id='{f.tag}']"),
            "fix_tag": f.tag,
            "enum_values": enums,
        }
        presence = ref.get("presence")
        if presence == "constant":
            kwargs["const_value"] = ref.get("value")
        elif presence == "required":
            kwargs["required"] = True
        if ref.get("minInclusive") is not None:
            kwargs["min_value"] = ref.get("minInclusive")
        if ref.get("maxInclusive") is not None:
            kwargs["max_value"] = ref.get("maxInclusive")
        return Parameter(**kwargs)

    def resolvers(self, strategy: Strategy):
        names = {p.name for p in strategy.parameters}

        def field_name(ident: str) -> str:
            return ident if ident in names else f"FIX_{ident}"

        def code_value(field_: str, code: str) -> str | None:
            param = next((p for p in strategy.parameters if p.name == field_), None)
            if param is None or param.fix_tag is None:
                return None
            f = self.scoped.get((param.fix_tag, strategy.name)) or self.fields.get(param.fix_tag)
            cs = self.code_sets.get(f.type) if f else None
            return next((c.value for c in (cs.codes if cs else []) if c.name == code), None)

        return field_name, code_value

    def edits(
        self,
        msg: etree._Element,
        strategy: Strategy,
        rules: list[tuple[etree._Element, str]],
        where: str,
    ) -> list[StrategyEdit]:
        field_name, code_value = self.resolvers(strategy)
        out: list[StrategyEdit] = []

        def parse(text: str) -> Edit:
            return _Parser(text, field_name, code_value).parse()

        for rule, fname in rules:
            presence = rule.get("presence")
            when = (_kids(rule, "when") or [None])[0]
            text = (when.text or "").strip() if when is not None else ""
            loc = f"{where}/fieldRef[@name='{fname}']/rule[@name='{rule.get('name')}']"
            if presence not in ("forbidden", "required") or not (
                text.startswith("!(") and text.endswith(")")
            ):
                self.warnings.append(f"{loc}: unsupported rule kept as warning")
                continue
            try:
                unless = parse(text[2:-1])
                present = Edit(field=fname, operator="NX" if presence == "forbidden" else "EX")
                out.append(
                    StrategyEdit(
                        message=rule.get("name") or f"{fname} {presence}",
                        edit=Edit(logic="OR", children=[present, unless]),
                    )
                )
            except (ScoreParseError, ValidationError) as exc:
                self.warnings.append(f"{loc}: unsupported rule kept as warning ({exc})")
        for ann in _kids(msg, "annotation"):
            for doc in _kids(ann, "documentation"):
                note = (doc.text or "").strip()
                m = _NOTE.fullmatch(note)
                if not m:
                    self.warnings.append(f"{where}/annotation: {note[:80]}")
                    continue
                try:
                    out.append(StrategyEdit(message=m["msg"], edit=parse(m["expr"].strip())))
                except (ScoreParseError, ValidationError):
                    self.warnings.append(
                        f"{where}/annotation: edit {m['msg']!r} has no readable Score form "
                        f"({m['expr'][:60]})"
                    )
        return out

    def cancel_replace(self, msg: etree._Element, by_scenario: dict[str, Strategy]) -> None:
        strategy = by_scenario.get(msg.get("scenario", ""))
        if strategy is None:
            self.warnings.append(f"{_loc(msg)}: no matching NewOrderSingle scenario")
            return
        structure = _kids(msg, "structure")
        for ref in (_kids(structure[0], "fieldRef") if structure else [])[1:]:
            for p in strategy.parameters:
                if p.fix_tag == int(ref.get("id", "0")):
                    p.mutable_on_cxl_rpl = False
