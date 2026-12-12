#!/usr/bin/env python3
"""security-audit-multiphase — validadores determinísticos (Python stdlib, zero deps).

Helenizado de cloudflare/security-audit-skill (MIT, commit c1c8a8c1) via pipeline
Hefesto: essência transcrita (contratos de veredito, coverage ledger determinístico,
fail-closed I/O), implementação REESCRITA — nenhuma linha copiada do original.

Corrige a falha F-01 da auditoria adversarial: TODA string do documento deve conter
apenas Unicode scalar values válidos (lone surrogates são rejeitados em qualquer
campo, não apenas nos com visibleContent).

Fail-closed em: symlink, FIFO/diretório/dispositivo (só regular file), UTF-8
inválido, BOM, oversized (>5 MiB), nesting profundo (>64), arrays/objetos gigantes,
traversal de path, Windows device names, caracteres de controle/formato/DI,
campos proibidos por veredito, severity acima do impact demonstrado.

Uso:
    python3 mecanica.py findings <findings.json>
    python3 mecanica.py ledger   <coverage-ledger.json>

Exit: 0 = PASS · 1 = FAIL (leitura, estrutura ou contrato violado).
"""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import string
import sys
import unicodedata

# ---------------------------------------------------------------------------
# Limites (fail-closed antes e depois do parse)
# ---------------------------------------------------------------------------

LIMITS = {
    "input_bytes": 5 * 1024 * 1024,
    "max_findings": 1000,
    "max_units": 10000,
    "max_collection_items": 1000,
    "max_object_fields": 1000,
    "max_nesting_depth": 64,
    "max_preflight_values": 500000,
    "max_errors": 100,
    "max_text_length": 4096,
    "read_chunk": 65536,
}

FINGERPRINT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$")
AGENT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
WINDOWS_DEVICE_RE = re.compile(r"^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", re.IGNORECASE)

SEVERITIES = ("informational", "low", "medium", "high", "critical")
SEVERITY_RANK = {name: rank for rank, name in enumerate(SEVERITIES)}
TRACE_KINDS = ("entrypoint", "propagation", "sink")
CONDITION_KINDS = (
    "authentication_level",
    "authorization_role",
    "user_interaction",
    "system_configuration",
    "network_routing",
    "environmental_dependency",
    "data_state",
    "timing_dependency",
    "third_party_dependency",
)

# Contratos por veredito: required (presente, mesmo vazio quando permitido),
# optional (declarado no branch) e forbidden (proibido com additionalProperties
# estrito — qualquer campo fora de required+optional é rejeitado).
VERDICT_CONTRACTS = {
    "confirmed": {
        "required": (
            "verdict", "fingerprint", "title", "description", "root_cause",
            "intended_behavior", "trace", "evidence", "conditions", "execution",
            "remediation", "severity", "confidence",
        ),
        "optional": (),
        "forbidden": ("claimed_root_cause", "blockers", "validation_plan", "reason"),
    },
    "needs_validation": {
        "required": (
            "verdict", "fingerprint", "title", "description",
            "claimed_root_cause", "trace", "evidence", "blockers", "validation_plan",
        ),
        "optional": (),
        "forbidden": ("severity", "execution", "remediation", "reason", "root_cause"),
    },
    "rejected": {
        "required": (
            "verdict", "fingerprint", "title", "description",
            "claimed_root_cause", "trace", "evidence", "reason",
        ),
        "optional": (),
        "forbidden": (
            "severity", "execution", "remediation", "blockers",
            "validation_plan", "root_cause",
        ),
    },
}

# ---------------------------------------------------------------------------
# Coverage ledger — contrato estrutural
# ---------------------------------------------------------------------------

LEDGER_REQUIRED_FIELDS = (
    "coverage_id", "canonical_refs", "surface", "boundary", "subsystem",
    "attack_class", "starting_paths", "ordinary_attack_class_block",
    "selected_companion_blocks", "excluded_blocks", "prior_status", "attempts",
    "wave", "status", "agent_id", "reviewed_paths", "local_checks",
    "result_fingerprints", "unresolved",
)
REF_FIELDS = ("surface", "boundary", "subsystem", "attack_class")
LEDGER_STATUSES = (
    "planned", "not_applicable", "out_of_scope", "in_progress",
    "covered", "candidate", "blocked", "deferred",
)
ATTEMPT_STATUSES = ("covered", "candidate", "blocked")
ATTEMPT_REQUIRED_FIELDS = (
    "wave", "status", "agent_id", "reviewed_paths", "local_checks",
    "result_fingerprints", "unresolved", "reassignment_reason",
)
PRIOR_STATUSES = (
    "new", "prior_confirmed_same_source", "prior_confirmed_changed_source",
    "prior_needs_validation", "prior_deferred", "prior_blocked",
    "prior_out_of_scope", "prior_covered_same_source",
    "prior_covered_changed_source", "prior_rejected_claim_changed", "none",
)

# Default_Ignorable_Code_Point — faixas principais (Unicode 15, PropList).
_DI_RANGES = (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160),
    (0x17B4, 0x17B5), (0x180B, 0x180E), (0x200B, 0x200F), (0x202A, 0x202E),
    (0x2060, 0x2064), (0x2066, 0x206F), (0x3164, 0x3164), (0xFE00, 0xFE0F),
    (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0), (0xFFF9, 0xFFFB), (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A), (0xE0001, 0xE0001), (0xE0020, 0xE007F),
)

_UNRESERVED_BYTES = frozenset(
    (string.ascii_letters + string.digits + "-._~").encode("ascii")
)


# ---------------------------------------------------------------------------
# Erros e barreiras de leitura
# ---------------------------------------------------------------------------


class UnsafeInputError(Exception):
    """Entrada rejeitada por condição hostil de arquivo ou bytes."""


class StructureError(Exception):
    """Estrutura JSON rejeitada antes do parse (barreira de DoS)."""


def _is_default_ignorable(code: int) -> bool:
    return any(low <= code <= high for low, high in _DI_RANGES)


def _is_forbidden_char(ch: str) -> bool:
    """Cc/Cf/Zl/Zp ou Default_Ignorable — proibido em paths e referências."""
    category = unicodedata.category(ch)
    if category in ("Cc", "Cf", "Zl", "Zp"):
        return True
    return _is_default_ignorable(ord(ch))


def has_valid_scalar_values(value: str) -> bool:
    """True se a string contém apenas Unicode scalar values (sem lone surrogates).

    Correção da falha F-01: o original não verificava surrogates em campos sem
    visibleContent; aqui TODA string é fail-closed (surrogate não é UTF-8).
    """
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def has_visible_char(value: str) -> bool:
    """True se existe ao menos um caractere visível (não whitespace/controle/DI)."""
    for ch in value:
        category = unicodedata.category(ch)
        if category in ("Cc", "Cf", "Zs", "Zl", "Zp"):
            continue
        if _is_default_ignorable(ord(ch)):
            continue
        return True
    return False


def escape_unsafe(text: str) -> str:
    """Escapa caracteres de controle/formato em mensagens de erro (sem vazamento)."""
    out = []
    for ch in text:
        if _is_forbidden_char(ch) or unicodedata.category(ch) == "Cs":
            out.append("\\u%04x" % ord(ch) if ord(ch) <= 0xFFFF else "\\u{%x}" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


class ErrorList(list):
    """Lista de erros com cap determinístico (nunca cresce sem limite)."""

    def push(self, message: str) -> None:
        if len(self) < LIMITS["max_errors"]:
            super().append(escape_unsafe(str(message)))


def _clip(value, limit: int = 256) -> str:
    text = repr(value) if not isinstance(value, str) else value
    if len(text) > limit:
        text = text[:limit] + "..."
    return text


def quote(value) -> str:
    try:
        return json.dumps(_clip(value))
    except (TypeError, ValueError):
        return '"<unserializable>"'


def read_file_within_limit(path) -> str:
    """Leitura fail-closed: no-follow, nonblocking, regular file, byte limit,
    UTF-8 estrito. BOM único no início é descartado (alinhado ao original)."""
    no_follow = getattr(os, "O_NOFOLLOW", 0)
    non_block = getattr(os, "O_NONBLOCK", 0)
    if not no_follow or not non_block:
        raise UnsafeInputError("OS no-follow and nonblocking input protection is unavailable")
    try:
        fd = os.open(os.fspath(path), os.O_RDONLY | no_follow | non_block)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.EMLINK):
            raise UnsafeInputError("input must not be a symlink") from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise UnsafeInputError("input must be a regular file")
        if info.st_size > LIMITS["input_bytes"]:
            raise UnsafeInputError(
                "input exceeds %d byte limit" % LIMITS["input_bytes"]
            )
        chunks = []
        total = 0
        while True:
            data = os.read(fd, LIMITS["read_chunk"])
            if not data:
                break
            total += len(data)
            if total > LIMITS["input_bytes"]:
                raise UnsafeInputError(
                    "input exceeds %d byte limit" % LIMITS["input_bytes"]
                )
            chunks.append(data)
        raw = b"".join(chunks)
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UnsafeInputError("input is not valid UTF-8") from exc
        if text.startswith("\ufeff"):
            text = text[1:]
        return text
    finally:
        os.close(fd)


# ---------------------------------------------------------------------------
# Preflight estrutural — barreira textual antes do json.loads
# ---------------------------------------------------------------------------


def preflight_json_text(text: str) -> None:
    """Varredura textual com pilha estrita: depth, items, fields, values totais,
    truncamento, strings não fechadas e containers desbalanceados.
    Correção F-04: underflow de container é erro explícito (mismatched)."""
    stack = []  # entradas: ["array", items, expects_item] | ["object", fields]
    in_string = False
    escaped = False
    values = 0

    def begin_value() -> None:
        nonlocal values
        values += 1
        if values > LIMITS["max_preflight_values"]:
            raise StructureError(
                "input exceeds %d total value limit" % LIMITS["max_preflight_values"]
            )
        if stack and stack[-1][0] == "array" and stack[-1][2]:
            stack[-1][2] = False
            stack[-1][1] += 1
            if stack[-1][1] > LIMITS["max_collection_items"]:
                raise StructureError(
                    "input exceeds %d item array limit"
                    % LIMITS["max_collection_items"]
                )

    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            begin_value()
            if stack and stack[-1][0] == "object":
                stack[-1][1] += 1
                if stack[-1][1] > LIMITS["max_object_fields"]:
                    raise StructureError(
                        "input exceeds %d field object limit"
                        % LIMITS["max_object_fields"]
                    )
            in_string = True
        elif ch in "[{":
            begin_value()
            if len(stack) >= LIMITS["max_nesting_depth"]:
                raise StructureError(
                    "input exceeds %d level nesting depth limit"
                    % LIMITS["max_nesting_depth"]
                )
            if ch == "[":
                stack.append(["array", 0, True])
            else:
                stack.append(["object", 0])
        elif ch in "]}":
            if not stack:
                raise StructureError("mismatched JSON containers")
            top = stack[-1]
            if (ch == "]" and top[0] != "array") or (ch == "}" and top[0] != "object"):
                raise StructureError("mismatched JSON containers")
            stack.pop()
        elif ch == ",":
            if stack and stack[-1][0] == "array":
                stack[-1][2] = True
        elif not ch.isspace():
            begin_value()

    if in_string:
        raise StructureError("unterminated JSON string")
    if stack:
        raise StructureError("truncated JSON structure")


# ---------------------------------------------------------------------------
# Igualdade profunda e caminhos seguros
# ---------------------------------------------------------------------------


def deep_equal(left, right) -> bool:
    """Igualdade estrita por tipo (bool != int, int != float) — igual ao contrato
    original de uniqueItems, sem colapsos de identidade Python."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            deep_equal(left[k], right[k]) for k in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(
            deep_equal(a, b) for a, b in zip(left, right)
        )
    return left == right


def _has_duplicate(items: list) -> int:
    for i in range(len(items)):
        for j in range(i):
            if deep_equal(items[i], items[j]):
                return i
    return -1


def is_safe_relative_source_path(value) -> bool:
    """Path repository-relative seguro: sem absolutos (POSIX/Win32), traversal,
    backslash, drive, ~, espaços finais, Windows devices, controle/formato/DI
    ou surrogates (F-01)."""
    if not isinstance(value, str) or not value:
        return False
    if not has_valid_scalar_values(value):
        return False
    if value.strip() != value:
        return False
    for ch in value:
        if _is_forbidden_char(ch):
            return False
    if "\\" in value or ":" in value:
        return False
    if value.startswith("/") or value.startswith("~"):
        return False
    for segment in value.split("/"):
        if segment in ("", ".", ".."):
            return False
        if segment.endswith(" ") or segment.endswith("."):
            return False
        if WINDOWS_DEVICE_RE.match(segment):
            return False
    return True


def is_safe_agent_id(value) -> bool:
    """ID canônico lowercase de agente; nunca Windows device name."""
    return (
        isinstance(value, str)
        and AGENT_ID_RE.match(value) is not None
        and WINDOWS_DEVICE_RE.match(value) is None
    )


def is_owned_artifact_path(value, agent_id) -> bool:
    """Artefato promovido pertence exclusivamente ao owner do check."""
    if not is_safe_agent_id(agent_id) or not is_safe_relative_source_path(value):
        return False
    prefix = "agents/%s/artifacts/" % agent_id
    return value.startswith(prefix) and len(value) > len(prefix)


# ---------------------------------------------------------------------------
# Referências canônicas e coverage_id
# ---------------------------------------------------------------------------


def is_canonical_ref(value) -> bool:
    """Referência estável derivada da fonte: NFC, sem controle/formato/DI,
    sem whitespace nas bordas, com conteúdo visível e scalars válidos."""
    if not isinstance(value, str) or not value:
        return False
    if not has_valid_scalar_values(value):
        return False
    if unicodedata.normalize("NFC", value) != value:
        return False
    if value.strip() != value:
        return False
    for ch in value:
        if _is_forbidden_char(ch):
            return False
    return has_visible_char(value)


def encode_canonical_ref(value: str) -> str:
    """Percent-encoding RFC 3986 (uppercase %HH) sobre os bytes UTF-8;
    apenas A-Z a-z 0-9 - . _ ~ ficam literais. Sem slugs lossy."""
    if not is_canonical_ref(value):
        raise ValueError("invalid canonical reference")
    out = []
    for byte in value.encode("utf-8"):
        if byte in _UNRESERVED_BYTES:
            out.append(chr(byte))
        else:
            out.append("%%%02X" % byte)
    return "".join(out)


def canonical_coverage_id(refs) -> str:
    """coverage_id = referências canônicas codificadas, unidas por '::'.
    Colisão de identidade nunca é fundida — quem duplica é rejeitado."""
    if not isinstance(refs, dict):
        raise ValueError("canonical_refs must be an object")
    fields = list(REF_FIELDS)
    if "lifecycle" in refs:
        fields.append("lifecycle")
    if set(refs.keys()) != set(fields):
        raise ValueError("canonical_refs has missing or unexpected fields")
    return "::".join(encode_canonical_ref(refs[field]) for field in fields)


# ---------------------------------------------------------------------------
# Varredura global de strings (F-01: fail-closed em TODO o documento)
# ---------------------------------------------------------------------------


def check_all_strings_scalar(node, path: str, errors: ErrorList) -> None:
    """Rejeita lone surrogates em QUALQUER string do documento."""
    budget = [0]

    def walk(value, where):
        budget[0] += 1
        if budget[0] > LIMITS["max_preflight_values"]:
            return
        if isinstance(value, str):
            if not has_valid_scalar_values(value):
                errors.push(
                    "%s: invalid Unicode scalar values (lone surrogate)"
                    % where
                )
        elif isinstance(value, dict):
            for key, item in value.items():
                walk(key, "%s.<key>" % where)
                walk(item, "%s.%s" % (where, key) if key.isidentifier() else "%s[%s]" % (where, quote(key)))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, "%s[%d]" % (where, index))

    walk(node, path)


# ---------------------------------------------------------------------------
# Validador de findings
# ---------------------------------------------------------------------------


def _check_string(value, path: str, errors: ErrorList, *, visible: bool = False,
                  min_len: int = 0, pattern: re.Pattern = None) -> None:
    if not isinstance(value, str):
        errors.push("%s: expected string, got %s" % (path, quote(_clip(value, 40))))
        return
    if len(value) < min_len:
        errors.push("%s: must have at least %d character(s)" % (path, min_len))
    if visible and not has_visible_char(value):
        errors.push("%s: must contain a visible character" % path)
    if pattern is not None and pattern.match(value) is None:
        errors.push("%s: must match pattern %s" % (path, pattern.pattern))


def _check_fingerprint(value, path: str, errors: ErrorList) -> None:
    _check_string(value, path, errors, min_len=1, pattern=FINGERPRINT_RE)


def _check_safe_path(value, path: str, errors: ErrorList) -> None:
    if not is_safe_relative_source_path(value):
        errors.push("%s: must be a safe repository-relative source path" % path)


def _check_positive_int(value, path: str, errors: ErrorList) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        errors.push("%s: must be a positive integer" % path)


def _check_trace(trace, base: str, errors: ErrorList) -> None:
    if not isinstance(trace, list):
        errors.push("%s.trace: expected array" % base)
        return
    if len(trace) < 1:
        errors.push("%s.trace: must have at least 1 item(s)" % base)
        return
    kinds = []
    for index, step in enumerate(trace):
        path = "%s.trace[%d]" % (base, index)
        if not isinstance(step, dict):
            errors.push("%s: expected object" % path)
            kinds.append(None)
            continue
        for required in ("kind", "file", "line", "scope", "description"):
            if required not in step:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        for key in step:
            if key not in ("kind", "file", "line", "scope", "description"):
                errors.push("%s: unexpected field %s" % (path, quote(key)))
        kind = step.get("kind")
        kinds.append(kind if isinstance(kind, str) else None)
        if kind not in TRACE_KINDS:
            errors.push(
                "%s.kind: expected one of %s" % (path, "/".join(TRACE_KINDS))
            )
        _check_safe_path(step.get("file"), "%s.file" % path, errors)
        _check_positive_int(step.get("line"), "%s.line" % path, errors)
        _check_string(step.get("scope"), "%s.scope" % path, errors, visible=True, min_len=1)
        _check_string(step.get("description"), "%s.description" % path, errors, visible=True, min_len=1)
    dup = _has_duplicate(trace)
    if dup >= 0:
        errors.push("%s.trace: items must be unique; duplicate at index %d" % (base, dup))
    if len(kinds) == 1:
        if kinds[0] not in ("entrypoint", "sink"):
            errors.push(
                '%s.trace[0].kind: a one-line trace must be "entrypoint" or "sink"' % base
            )
    elif all(isinstance(k, str) for k in kinds):
        if kinds[0] != "entrypoint":
            errors.push('%s.trace[0].kind: must be "entrypoint"' % base)
        if kinds[-1] != "sink":
            errors.push('%s.trace[%d].kind: must be "sink"' % (base, len(kinds) - 1))
        for index in range(1, len(kinds) - 1):
            if kinds[index] != "propagation":
                errors.push(
                    '%s.trace[%d].kind: must be "propagation"' % (base, index)
                )


def _check_evidence(evidence, base: str, errors: ErrorList) -> None:
    if not isinstance(evidence, list):
        errors.push("%s.evidence: expected array" % base)
        return
    if len(evidence) < 1:
        errors.push("%s.evidence: must have at least 1 item(s)" % base)
        return
    for index, item in enumerate(evidence):
        path = "%s.evidence[%d]" % (base, index)
        if not isinstance(item, dict):
            errors.push("%s: expected object" % path)
            continue
        for required in ("file", "line", "description"):
            if required not in item:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        for key in item:
            if key not in ("file", "line", "description"):
                errors.push("%s: unexpected field %s" % (path, quote(key)))
        _check_safe_path(item.get("file"), "%s.file" % path, errors)
        _check_positive_int(item.get("line"), "%s.line" % path, errors)
        _check_string(item.get("description"), "%s.description" % path, errors, visible=True, min_len=1)
    dup = _has_duplicate(evidence)
    if dup >= 0:
        errors.push("%s.evidence: items must be unique; duplicate at index %d" % (base, dup))


def _check_conditions(conditions, base: str, errors: ErrorList) -> None:
    if not isinstance(conditions, list):
        errors.push("%s.conditions: expected array" % base)
        return
    for index, item in enumerate(conditions):
        path = "%s.conditions[%d]" % (base, index)
        if not isinstance(item, dict):
            errors.push("%s: expected object" % path)
            continue
        for required in ("kind", "description"):
            if required not in item:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        for key in item:
            if key not in ("kind", "description"):
                errors.push("%s: unexpected field %s" % (path, quote(key)))
        if item.get("kind") not in CONDITION_KINDS:
            errors.push("%s.kind: expected one of %s" % (path, "/".join(CONDITION_KINDS)))
        _check_string(item.get("description"), "%s.description" % path, errors, visible=True, min_len=1)
    dup = _has_duplicate(conditions)
    if dup >= 0:
        errors.push("%s.conditions: items must be unique; duplicate at index %d" % (base, dup))


def _check_execution(execution, base: str, errors: ErrorList) -> None:
    if not isinstance(execution, dict):
        errors.push("%s.execution: expected object" % base)
        return
    for required in ("attacker_perspective", "payloads", "instructions", "observed_result"):
        if required not in execution:
            errors.push("%s.execution: missing required field %s" % (base, quote(required)))
    for key in execution:
        if key not in ("attacker_perspective", "payloads", "instructions", "observed_result"):
            errors.push("%s.execution: unexpected field %s" % (base, quote(key)))
    _check_string(
        execution.get("attacker_perspective"),
        "%s.execution.attacker_perspective" % base, errors, visible=True, min_len=1,
    )
    payloads = execution.get("payloads")
    if not isinstance(payloads, list):
        errors.push("%s.execution.payloads: expected array" % base)
    else:
        if len(payloads) < 1:
            errors.push("%s.execution.payloads: must have at least 1 item(s)" % base)
        for index, payload in enumerate(payloads):
            # payload preservado byte-a-byte: sem visibleContent, apenas string
            _check_string(payload, "%s.execution.payloads[%d]" % (base, index), errors)
    instructions = execution.get("instructions")
    if not isinstance(instructions, list):
        errors.push("%s.execution.instructions: expected array" % base)
    else:
        if len(instructions) < 1:
            errors.push("%s.execution.instructions: must have at least 1 item(s)" % base)
        for index, step in enumerate(instructions):
            _check_string(
                step, "%s.execution.instructions[%d]" % (base, index),
                errors, visible=True, min_len=1,
            )
    _check_string(
        execution.get("observed_result"),
        "%s.execution.observed_result" % base, errors, visible=True, min_len=1,
    )


def _check_remediation(remediation, base: str, errors: ErrorList) -> None:
    if not isinstance(remediation, dict):
        errors.push("%s.remediation: expected object" % base)
        return
    if "strategy" not in remediation:
        errors.push("%s.remediation: missing required field %s" % (base, quote("strategy")))
    for key in remediation:
        if key not in ("strategy", "code_changes"):
            errors.push("%s.remediation: unexpected field %s" % (base, quote(key)))
    _check_string(
        remediation.get("strategy"), "%s.remediation.strategy" % base,
        errors, visible=True, min_len=1,
    )
    changes = remediation.get("code_changes")
    if changes is None:
        return
    if not isinstance(changes, list):
        errors.push("%s.remediation.code_changes: expected array" % base)
        return
    for index, change in enumerate(changes):
        path = "%s.remediation.code_changes[%d]" % (base, index)
        if not isinstance(change, dict):
            errors.push("%s: expected object" % path)
            continue
        for required in ("file_name", "fixed_code"):
            if required not in change:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        for key in change:
            if key not in ("file_name", "fixed_code"):
                errors.push("%s: unexpected field %s" % (path, quote(key)))
        _check_safe_path(change.get("file_name"), "%s.file_name" % path, errors)
        if not isinstance(change.get("fixed_code"), str):
            errors.push("%s.fixed_code: expected string" % path)


def _check_severity(severity, base: str, errors: ErrorList) -> None:
    if not isinstance(severity, dict):
        errors.push("%s.severity: expected object" % base)
        return
    for required in ("likelihood", "impact", "overall_severity"):
        if required not in severity:
            errors.push("%s.severity: missing required field %s" % (base, quote(required)))
    for key in severity:
        if key not in ("likelihood", "impact", "overall_severity"):
            errors.push("%s.severity: unexpected field %s" % (base, quote(key)))
    for axis in ("likelihood", "impact"):
        block = severity.get(axis)
        path = "%s.severity.%s" % (base, axis)
        if not isinstance(block, dict):
            errors.push("%s: expected object" % path)
            continue
        for required in ("score", "reason"):
            if required not in block:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        for key in block:
            if key not in ("score", "reason"):
                errors.push("%s: unexpected field %s" % (path, quote(key)))
        if block.get("score") not in SEVERITIES:
            errors.push("%s.score: expected one of %s" % (path, "/".join(SEVERITIES)))
        _check_string(block.get("reason"), "%s.reason" % path, errors, visible=True, min_len=1)
    overall = severity.get("overall_severity")
    if overall not in SEVERITIES:
        errors.push(
            "%s.severity.overall_severity: expected one of %s"
            % (base, "/".join(SEVERITIES))
        )
    impact = severity.get("impact")
    if (
        isinstance(overall, str) and overall in SEVERITY_RANK
        and isinstance(impact, dict) and impact.get("score") in SEVERITY_RANK
        and SEVERITY_RANK[overall] > SEVERITY_RANK[impact["score"]]
    ):
        errors.push(
            "%s.severity.overall_severity: cannot exceed demonstrated impact %s"
            % (base, quote(impact["score"]))
        )


def _check_confidence(confidence, base: str, errors: ErrorList) -> None:
    if not isinstance(confidence, dict):
        errors.push("%s.confidence: expected object" % base)
        return
    for required in ("score", "reason"):
        if required not in confidence:
            errors.push("%s.confidence: missing required field %s" % (base, quote(required)))
    for key in confidence:
        if key not in ("score", "reason"):
            errors.push("%s.confidence: unexpected field %s" % (base, quote(key)))
    if confidence.get("score") not in ("low", "medium", "high"):
        errors.push("%s.confidence.score: expected one of low/medium/high" % base)
    _check_string(
        confidence.get("reason"), "%s.confidence.reason" % base,
        errors, visible=True, min_len=1,
    )


def _check_blockers(blockers, base: str, errors: ErrorList) -> None:
    if not isinstance(blockers, list):
        errors.push("%s.blockers: expected array" % base)
        return
    if len(blockers) < 1:
        errors.push("%s.blockers: must have at least 1 item(s)" % base)
        return
    for index, blocker in enumerate(blockers):
        _check_string(
            blocker, "%s.blockers[%d]" % (base, index), errors, visible=True, min_len=1,
        )
    dup = _has_duplicate(blockers)
    if dup >= 0:
        errors.push("%s.blockers: items must be unique; duplicate at index %d" % (base, dup))


def _check_validation_plan(plan, base: str, errors: ErrorList) -> None:
    if not isinstance(plan, dict):
        errors.push("%s.validation_plan: expected object" % base)
        return
    for key in plan:
        if key not in ("local", "deployment"):
            errors.push("%s.validation_plan: unexpected field %s" % (base, quote(key)))
    has_local = isinstance(plan.get("local"), str) and has_visible_char(plan["local"])
    has_deployment = isinstance(plan.get("deployment"), str) and has_visible_char(plan["deployment"])
    if not has_local and not has_deployment:
        errors.push(
            "%s.validation_plan: requires at least one visible local or deployment plan" % base
        )


def validate_findings(doc) -> list:
    """Valida o documento findings.json completo. Retorna lista de erros
    (vazia = válido). Contratos por veredito com campos proibidos estritos."""
    errors = ErrorList()
    if not isinstance(doc, list):
        errors.push("$: expected a top-level array")
        return errors
    if len(doc) > LIMITS["max_findings"]:
        errors.push("$: exceeds %d top-level finding limit" % LIMITS["max_findings"])
        return errors
    check_all_strings_scalar(doc, "$", errors)
    seen = {}
    previous = None
    for index, finding in enumerate(doc):
        base = "$[%d]" % index
        if not isinstance(finding, dict):
            errors.push("%s: expected object" % base)
            continue
        verdict = finding.get("verdict")
        if verdict not in VERDICT_CONTRACTS:
            errors.push(
                "%s.verdict: must match exactly one schema branch; got %s"
                % (base, quote(verdict))
            )
            continue
        contract = VERDICT_CONTRACTS[verdict]
        for required in contract["required"]:
            if required not in finding:
                errors.push("%s: missing required field %s" % (base, quote(required)))
        allowed = set(contract["required"]) | set(contract["optional"])
        for key in finding:
            if key not in allowed:
                errors.push("%s: unexpected field %s" % (base, quote(key)))
        for forbidden in contract["forbidden"]:
            if forbidden in finding:
                errors.push(
                    "%s: %s finding must not contain %s"
                    % (base, verdict, quote(forbidden))
                )
        _check_fingerprint(finding.get("fingerprint"), "%s.fingerprint" % base, errors)
        _check_string(finding.get("title"), "%s.title" % base, errors, visible=True, min_len=1)
        _check_string(finding.get("description"), "%s.description" % base, errors, visible=True, min_len=1)
        if verdict == "confirmed":
            _check_string(finding.get("root_cause"), "%s.root_cause" % base, errors, visible=True, min_len=1)
            _check_string(finding.get("intended_behavior"), "%s.intended_behavior" % base, errors, visible=True, min_len=1)
            _check_conditions(finding.get("conditions"), base, errors)
            _check_execution(finding.get("execution"), base, errors)
            _check_remediation(finding.get("remediation"), base, errors)
            _check_severity(finding.get("severity"), base, errors)
            _check_confidence(finding.get("confidence"), base, errors)
        else:
            _check_string(
                finding.get("claimed_root_cause"), "%s.claimed_root_cause" % base,
                errors, visible=True, min_len=1,
            )
            if verdict == "needs_validation":
                _check_blockers(finding.get("blockers"), base, errors)
                _check_validation_plan(finding.get("validation_plan"), base, errors)
            else:
                _check_string(finding.get("reason"), "%s.reason" % base, errors, visible=True, min_len=1)
        _check_trace(finding.get("trace"), base, errors)
        _check_evidence(finding.get("evidence"), base, errors)
        fingerprint = finding.get("fingerprint")
        if isinstance(fingerprint, str) and FINGERPRINT_RE.match(fingerprint):
            if fingerprint in seen:
                errors.push(
                    "%s.fingerprint: duplicate of $[%d].fingerprint"
                    % (base, seen[fingerprint])
                )
            else:
                seen[fingerprint] = index
            if previous is not None and fingerprint < previous:
                errors.push(
                    "%s.fingerprint: findings must be sorted lexicographically" % base
                )
            previous = fingerprint
    return errors


# ---------------------------------------------------------------------------
# Validador de coverage ledger
# ---------------------------------------------------------------------------


def _check_ledger_string(value, path: str, errors: ErrorList, *, min_len: int = 1) -> None:
    _check_string(value, path, errors, visible=True, min_len=min_len)


def _check_string_array(value, path: str, errors: ErrorList, *, safe_paths: bool = False) -> None:
    if not isinstance(value, list):
        errors.push("%s: expected array" % path)
        return
    for index, item in enumerate(value):
        item_path = "%s[%d]" % (path, index)
        if safe_paths:
            _check_safe_path(item, item_path, errors)
        else:
            _check_ledger_string(item, item_path, errors)
    if len(value) > LIMITS["max_collection_items"]:
        errors.push("%s: exceeds %d item limit" % (path, LIMITS["max_collection_items"]))


def _check_checks(checks, base: str, errors: ErrorList) -> None:
    if not isinstance(checks, list):
        errors.push("%s: expected array" % base)
        return
    for index, check in enumerate(checks):
        path = "%s[%d]" % (base, index)
        if not isinstance(check, dict):
            errors.push("%s: expected object" % path)
            continue
        for required in ("agent_id", "reviewed_paths", "invariant", "method", "result", "artifact"):
            if required not in check:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        agent_id = check.get("agent_id")
        if not is_safe_agent_id(agent_id):
            errors.push("%s.agent_id: must be a canonical lowercase agent ID" % path)
        _check_string_array(check.get("reviewed_paths"), "%s.reviewed_paths" % path, errors, safe_paths=True)
        if isinstance(check.get("reviewed_paths"), list) and not check.get("reviewed_paths"):
            errors.push("%s.reviewed_paths: must have at least 1 item(s)" % path)
        _check_ledger_string(check.get("invariant"), "%s.invariant" % path, errors)
        method = check.get("method")
        if method not in ("source", "local"):
            errors.push("%s.method: expected source or local" % path)
        _check_ledger_string(check.get("result"), "%s.result" % path, errors)
        artifact = check.get("artifact")
        if method == "source":
            if artifact is not None:
                errors.push('%s.artifact: a source check must use "null" artifact' % path)
        elif method == "local":
            if not is_owned_artifact_path(artifact, agent_id if isinstance(agent_id, str) else ""):
                errors.push(
                    "%s.artifact: a local check requires a parent-promoted artifact "
                    "under agents/<agent_id>/artifacts/" % path
                )


def _check_state_invariants(unit, base: str, errors: ErrorList) -> None:
    """Tabela de estados exata: cada estado obriga combinação precisa de owner,
    evidência, fingerprints e motivos não resolvidos."""
    status = unit.get("status")
    agent = unit.get("agent_id")
    paths = unit.get("reviewed_paths")
    checks = unit.get("local_checks")
    fingerprints = unit.get("result_fingerprints")
    unresolved = unit.get("unresolved")
    has_paths = isinstance(paths, list) and len(paths) > 0
    has_checks = isinstance(checks, list) and len(checks) > 0
    has_fingerprints = isinstance(fingerprints, list) and len(fingerprints) > 0
    has_unresolved = isinstance(unresolved, list) and len(unresolved) > 0
    owner_ok = is_safe_agent_id(agent)

    if status == "planned":
        if agent is not None:
            errors.push("%s: planned unit must have a null agent_id" % base)
        if has_paths or has_checks or has_fingerprints or has_unresolved:
            errors.push("%s: planned unit must have empty evidence" % base)
    elif status in ("not_applicable", "out_of_scope", "deferred"):
        if agent is not None:
            errors.push("%s: %s unit must have a null agent_id" % (base, status))
        if has_paths or has_checks or has_fingerprints:
            errors.push("%s: %s unit must have empty evidence" % (base, status))
        if not has_unresolved:
            errors.push("%s: %s unit requires a nonempty unresolved reason" % (base, status))
    elif status == "in_progress":
        if not owner_ok:
            errors.push("%s: in_progress unit requires a canonical owner agent_id" % base)
        if has_paths or has_checks or has_fingerprints or has_unresolved:
            errors.push("%s: in_progress unit must have empty live evidence" % base)
    elif status == "blocked":
        if not owner_ok:
            errors.push("%s: blocked unit requires a canonical owner agent_id" % base)
        if not (has_paths and has_checks):
            errors.push("%s: blocked unit requires owned partial evidence" % base)
        if has_fingerprints:
            errors.push("%s: blocked unit must have empty result_fingerprints" % base)
        if not has_unresolved:
            errors.push("%s: blocked unit requires a nonempty blocker" % base)
    elif status == "covered":
        if not owner_ok:
            errors.push("%s: covered unit requires a canonical owner agent_id" % base)
        if not (has_paths and has_checks):
            errors.push("%s: covered unit requires owned evidence" % base)
        if has_fingerprints:
            errors.push("%s: covered unit must have empty result_fingerprints" % base)
        if has_unresolved:
            errors.push("%s: covered unit must have empty unresolved" % base)
    elif status == "candidate":
        if not owner_ok:
            errors.push("%s: candidate unit requires a canonical owner agent_id" % base)
        if not (has_paths and has_checks):
            errors.push("%s: candidate unit requires owned evidence" % base)
        if not has_fingerprints:
            errors.push("%s: candidate unit requires nonempty result_fingerprints" % base)


def _check_attempts(attempts, live_wave, base: str, errors: ErrorList) -> None:
    """Arquivo append-only: waves estritamente crescentes abaixo da wave viva,
    estados terminais, owner e razão de reatribuição preservados."""
    if not isinstance(attempts, list):
        errors.push("%s: expected array" % base)
        return
    previous_wave = 0
    for index, attempt in enumerate(attempts):
        path = "%s[%d]" % (base, index)
        if not isinstance(attempt, dict):
            errors.push("%s: expected object" % path)
            continue
        for required in ATTEMPT_REQUIRED_FIELDS:
            if required not in attempt:
                errors.push("%s: missing required field %s" % (path, quote(required)))
        wave = attempt.get("wave")
        if isinstance(wave, bool) or not isinstance(wave, int) or wave < 1:
            errors.push("%s.wave: must be a positive integer" % path)
            wave = None
        if wave is not None:
            if isinstance(live_wave, int) and wave >= live_wave:
                errors.push(
                    "%s.wave: archived wave must be below the live wave %d"
                    % (path, live_wave)
                )
            if wave <= previous_wave:
                errors.push(
                    "%s.wave: archived waves must be strictly increasing" % path
                )
            previous_wave = wave
        if attempt.get("status") not in ATTEMPT_STATUSES:
            errors.push(
                "%s.status: archived attempts allow only %s"
                % (path, "/".join(ATTEMPT_STATUSES))
            )
        _check_ledger_string(
            attempt.get("reassignment_reason"), "%s.reassignment_reason" % path, errors
        )
        _check_state_invariants(attempt, path, errors)


def validate_ledger(doc) -> list:
    """Valida o coverage-ledger.json completo. Retorna lista de erros
    (vazia = válido). IDs canônicos derivados, nunca slugs."""
    errors = ErrorList()
    if not isinstance(doc, list):
        errors.push("$: expected a top-level array")
        return errors
    if len(doc) > LIMITS["max_units"]:
        errors.push("$: exceeds %d top-level unit limit" % LIMITS["max_units"])
        return errors
    check_all_strings_scalar(doc, "$", errors)
    seen_ids = {}
    semantic_ids = {}
    for index, unit in enumerate(doc):
        base = "$[%d]" % index
        if not isinstance(unit, dict):
            errors.push("%s: expected object" % base)
            continue
        for required in LEDGER_REQUIRED_FIELDS:
            if required not in unit:
                errors.push("%s: missing required field %s" % (base, quote(required)))
        refs = unit.get("canonical_refs")
        derived = None
        if isinstance(refs, dict):
            try:
                derived = canonical_coverage_id(refs)
            except ValueError:
                errors.push("%s.canonical_refs: invalid canonical reference" % base)
        else:
            errors.push("%s.canonical_refs: expected object" % base)
        coverage_id = unit.get("coverage_id")
        if derived is not None and coverage_id != derived:
            errors.push(
                "%s.coverage_id: must equal the canonical derivation of canonical_refs" % base
            )
        for label in ("surface", "boundary", "subsystem", "attack_class"):
            _check_ledger_string(unit.get(label), "%s.%s" % (base, label), errors)
        _check_string_array(
            unit.get("starting_paths"), "%s.starting_paths" % base, errors, safe_paths=True
        )
        block = unit.get("ordinary_attack_class_block")
        if block is not None:
            _check_ledger_string(
                block, "%s.ordinary_attack_class_block" % base, errors
            )
        _check_string_array(
            unit.get("selected_companion_blocks"), "%s.selected_companion_blocks" % base, errors
        )
        excluded = unit.get("excluded_blocks")
        if excluded is not None:
            if not isinstance(excluded, list):
                errors.push("%s.excluded_blocks: expected array" % base)
            else:
                for j, item in enumerate(excluded):
                    path = "%s.excluded_blocks[%d]" % (base, j)
                    if not isinstance(item, dict):
                        errors.push("%s: expected object" % path)
                        continue
                    for required in ("block", "reason"):
                        if required not in item:
                            errors.push("%s: missing required field %s" % (path, quote(required)))
                    _check_ledger_string(item.get("block"), "%s.block" % path, errors)
                    _check_ledger_string(item.get("reason"), "%s.reason" % path, errors)
        if unit.get("prior_status") not in PRIOR_STATUSES:
            errors.push(
                "%s.prior_status: expected one of %s" % (base, "/".join(PRIOR_STATUSES))
            )
        wave = unit.get("wave")
        if isinstance(wave, bool) or not isinstance(wave, int) or wave < 1:
            errors.push("%s.wave: must be a positive integer" % base)
            wave = None
        if unit.get("status") not in LEDGER_STATUSES:
            errors.push("%s.status: expected one of %s" % (base, "/".join(LEDGER_STATUSES)))
        agent = unit.get("agent_id")
        if agent is not None and not is_safe_agent_id(agent):
            errors.push("%s.agent_id: must be a canonical lowercase agent ID" % base)
        _check_string_array(
            unit.get("reviewed_paths"), "%s.reviewed_paths" % base, errors, safe_paths=True
        )
        _check_checks(unit.get("local_checks"), "%s.local_checks" % base, errors)
        fingerprints = unit.get("result_fingerprints")
        if fingerprints is not None:
            if not isinstance(fingerprints, list):
                errors.push("%s.result_fingerprints: expected array" % base)
            else:
                for j, fp in enumerate(fingerprints):
                    _check_fingerprint(fp, "%s.result_fingerprints[%d]" % (base, j), errors)
        _check_string_array(unit.get("unresolved"), "%s.unresolved" % base, errors)
        _check_state_invariants(unit, base, errors)
        _check_attempts(unit.get("attempts"), wave, "%s.attempts" % base, errors)
        # ownership: reviewed_paths é exatamente a união dos paths dos checks
        checks = unit.get("local_checks")
        paths = unit.get("reviewed_paths")
        if isinstance(checks, list) and isinstance(paths, list):
            union = set()
            for check in checks:
                if isinstance(check, dict) and isinstance(check.get("reviewed_paths"), list):
                    union.update(check["reviewed_paths"])
            if set(paths) != union:
                errors.push(
                    "%s.reviewed_paths: must be exactly the union of check paths" % base
                )
        if isinstance(coverage_id, str):
            if coverage_id in seen_ids:
                errors.push(
                    "%s.coverage_id: duplicate of $[%d].coverage_id"
                    % (base, seen_ids[coverage_id])
                )
            else:
                seen_ids[coverage_id] = index
        labels = (
            unit.get("surface"), unit.get("boundary"),
            unit.get("subsystem"), unit.get("attack_class"),
        )
        if all(isinstance(label, str) for label in labels):
            key = tuple(labels)
            if key in semantic_ids and semantic_ids[key] != coverage_id:
                errors.push(
                    "%s: canonical identity collision: the same semantic tuple is "
                    "represented by different canonical references" % base
                )
            elif key not in semantic_ids:
                semantic_ids[key] = coverage_id
    return errors


# ---------------------------------------------------------------------------
# CLI fail-closed
# ---------------------------------------------------------------------------


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] not in ("findings", "ledger"):
        sys.stderr.write("usage: mecanica.py {findings|ledger} <path>\n")
        return 1
    mode, target = argv
    try:
        text = read_file_within_limit(target)
    except UnsafeInputError as exc:
        sys.stderr.write("FAIL: %s\n" % exc)
        return 1
    except OSError as exc:
        sys.stderr.write("FAIL: cannot read input: %s\n" % (exc.strerror or exc))
        return 1
    try:
        preflight_json_text(text)
    except StructureError as exc:
        sys.stderr.write("FAIL: %s\n" % exc)
        return 1
    try:
        doc = json.loads(text)
    except ValueError:
        sys.stderr.write("FAIL: invalid JSON syntax\n")
        return 1
    errors = validate_findings(doc) if mode == "findings" else validate_ledger(doc)
    for message in errors:
        sys.stderr.write("ERROR: %s\n" % message)
    if errors:
        capped = (
            "; output capped at %d" % LIMITS["max_errors"]
            if len(errors) >= LIMITS["max_errors"]
            else ""
        )
        sys.stderr.write("FAIL: %d validation error(s)%s\n" % (len(errors), capped))
        return 1
    count = len(doc) if isinstance(doc, list) else 0
    noun = "findings" if mode == "findings" else "coverage units"
    sys.stdout.write("PASS: %d %s valid\n" % (count, noun))
    return 0


if __name__ == "__main__":
    sys.exit(main())
