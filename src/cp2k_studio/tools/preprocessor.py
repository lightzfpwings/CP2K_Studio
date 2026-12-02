"""CP2K official preprocessor implementation (@SET, @INCLUDE, @IF/@ELSE/@ENDIF, ${VAR}).

Implements the CP2K input reference manual preprocessor rules:
- Case-insensitive directives: @SET, @INCLUDE, @IF, @ELSE, @ENDIF
- Comments ('#' and '!') outside quotes
- Variable naming: [A-Za-z_][A-Za-z0-9_]*, one @SET per line
- Recursive variable expansion: ${VAR}, ${VAR-DEFAULT}, $VAR
- @INCLUDE 'file' / "file" / file (relative to file dir or CWD; recursive includes forbidden)
- @IF / @ELSE / @ENDIF with '==' and '/=' lexical comparisons, 0/blank = false;
  nesting and cross-file spanning forbidden per CP2K specification.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from .ast_nodes import Diagnostic

VALID_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
VAR_EXPR_RE = re.compile(
    r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?:-([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)"
)
DIRECTIVE_RE = re.compile(r"^\s*@([A-Za-z_]+)(?:\s+(.*))?$")


@dataclass
class SourceLine:
    """A single physical or preprocessed line with origin metadata."""

    text: str
    file_path: str
    line_no: int


@dataclass
class PreprocessResult:
    """Output of preprocessing a CP2K input file."""

    lines: List[SourceLine] = field(default_factory=list)
    variables: Dict[str, str] = field(default_factory=dict)
    included_files: List[str] = field(default_factory=list)
    diagnostics: List[Diagnostic] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(sl.text for sl in self.lines) + ("\n" if self.lines else "")


def strip_inline_comment(line: str) -> Tuple[str, Optional[str]]:
    """Split a line into (code, comment) respecting single/double quotes."""
    in_single = False
    in_double = False
    for i, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch in ("#", "!") and not in_single and not in_double:
            return line[:i], line[i:]
    return line, None


def _expand_variables(
    text: str,
    variables: Dict[str, str],
    file_path: str,
    line_no: int,
    diagnostics: List[Diagnostic],
    max_depth: int = 16,
) -> str:
    """Recursively expand ${VAR}, ${VAR-DEFAULT}, and $VAR expressions."""
    current = text
    reported_missing: Set[str] = set()

    for _ in range(max_depth):
        changed = False

        def _replacer(match: re.Match) -> str:
            nonlocal changed
            braced_name, default_val, bare_name = match.group(1), match.group(2), match.group(3)
            var_name = braced_name if braced_name is not None else bare_name

            if var_name in variables:
                changed = True
                return variables[var_name]
            if braced_name is not None and default_val is not None:
                changed = True
                return default_val

            if var_name not in reported_missing:
                reported_missing.add(var_name)
                diagnostics.append(
                    Diagnostic("error", "PP002", f"Undefined preprocessor variable '{var_name}'", file_path, line_no)
                )
            return match.group(0)

        updated = VAR_EXPR_RE.sub(_replacer, current)
        if not changed or updated == current:
            return updated
        current = updated

    diagnostics.append(
        Diagnostic(
            "error",
            "PP003",
            "Maximum recursive variable expansion depth exceeded (possible self-reference)",
            file_path,
            line_no,
        )
    )
    return current


def _eval_if_condition(condition: str) -> bool:
    """Evaluate a CP2K @IF condition after variable expansion."""
    cond = condition.strip()
    if "==" in cond:
        left, right = cond.split("==", 1)
        return left.strip() == right.strip()
    if "/=" in cond:
        left, right = cond.split("/=", 1)
        return left.strip() != right.strip()
    return cond not in ("", "0")


def _parse_include_target(
    arg: str, file_path: str, line_no: int, diagnostics: List[Diagnostic]
) -> Optional[str]:
    """Extract the target filename from an @INCLUDE argument."""
    raw = arg.strip()
    if not raw:
        diagnostics.append(Diagnostic("error", "PP004", "@INCLUDE directive is missing a file path", file_path, line_no))
        return None

    if raw[0] in ("'", '"'):
        end_idx = raw.find(raw[0], 1)
        if end_idx == -1:
            diagnostics.append(Diagnostic("error", "PP005", f"Unterminated quote in @INCLUDE directive: {raw}", file_path, line_no))
            return None
        rest = raw[end_idx + 1 :].strip()
        if rest:
            diagnostics.append(Diagnostic("error", "PP006", f"Unexpected trailing tokens after @INCLUDE path: {rest}", file_path, line_no))
        return raw[1:end_idx]

    parts = raw.split()
    if len(parts) > 1:
        diagnostics.append(
            Diagnostic("error", "PP006", "@INCLUDE path with spaces must be enclosed in single or double quotes", file_path, line_no)
        )
        return None
    return parts[0]


def preprocess_text(
    text: str,
    file_path: Optional[str] = None,
    base_dir: Optional[Path] = None,
    initial_vars: Optional[Dict[str, str]] = None,
) -> PreprocessResult:
    """Preprocess CP2K input text according to CP2K manual rules."""
    result = PreprocessResult()
    if initial_vars:
        result.variables.update(initial_vars)

    display_path = file_path or "<memory>"
    resolved_base = (
        base_dir.resolve()
        if base_dir is not None
        else (Path(file_path).resolve().parent if file_path else Path.cwd().resolve())
    )
    active_stack = [str(Path(file_path).resolve())] if file_path else []

    _process_buffer(text, display_path, resolved_base, active_stack, result)
    return result


def preprocess_file(
    path: Path, initial_vars: Optional[Dict[str, str]] = None
) -> PreprocessResult:
    """Read and preprocess a CP2K input file from disk."""
    resolved = path.resolve()
    content = resolved.read_text(encoding="utf-8-sig", errors="replace")
    return preprocess_text(content, file_path=str(resolved), base_dir=resolved.parent, initial_vars=initial_vars)


def _handle_include(
    arg: str,
    file_path: str,
    line_no: int,
    base_dir: Path,
    active_stack: List[str],
    result: PreprocessResult,
) -> None:
    expanded_arg = _expand_variables(arg, result.variables, file_path, line_no, result.diagnostics)
    target = _parse_include_target(expanded_arg, file_path, line_no, result.diagnostics)
    if target is None:
        return

    candidate = Path(target)
    if not candidate.is_absolute():
        in_base = (base_dir / candidate).resolve()
        resolved = in_base if in_base.exists() else (Path.cwd() / candidate).resolve()
    else:
        resolved = candidate.resolve()

    if not resolved.exists() or not resolved.is_file():
        result.diagnostics.append(Diagnostic("error", "PP007", f"@INCLUDE file not found: '{target}'", file_path, line_no))
        return

    resolved_str = str(resolved)
    if resolved_str in active_stack:
        result.diagnostics.append(
            Diagnostic("error", "PP008", f"Recursive @INCLUDE detected (forbidden by CP2K): '{target}'", file_path, line_no)
        )
        return

    result.included_files.append(resolved_str)
    inc_text = resolved.read_text(encoding="utf-8-sig", errors="replace")
    active_stack.append(resolved_str)
    try:
        _process_buffer(inc_text, resolved_str, resolved.parent, active_stack, result)
    finally:
        active_stack.pop()


def _process_buffer(
    text: str,
    file_path: str,
    base_dir: Path,
    active_stack: List[str],
    result: PreprocessResult,
) -> None:
    """Process one file buffer (CP2K @IF blocks cannot span files)."""
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    in_if, if_line, seen_else, branch_active = False, 0, False, True

    for idx, raw_line in enumerate(raw_lines, start=1):
        code_part, comment_part = strip_inline_comment(raw_line)
        dir_match = DIRECTIVE_RE.match(code_part)

        if dir_match:
            directive = dir_match.group(1).upper()
            arg = (dir_match.group(2) or "").strip()

            if directive == "IF":
                if in_if:
                    result.diagnostics.append(
                        Diagnostic("error", "PP010", "Nested @IF blocks are not supported by CP2K", file_path, idx)
                    )
                    continue
                in_if, if_line, seen_else = True, idx, False
                expanded_cond = _expand_variables(arg, result.variables, file_path, idx, result.diagnostics)
                branch_active = _eval_if_condition(expanded_cond)
                continue

            if directive == "ELSE":
                if not in_if:
                    result.diagnostics.append(Diagnostic("error", "PP011", "@ELSE without matching @IF", file_path, idx))
                    continue
                if seen_else:
                    result.diagnostics.append(Diagnostic("error", "PP012", "Duplicate @ELSE in the same @IF block", file_path, idx))
                    continue
                seen_else = True
                branch_active = not branch_active
                continue

            if directive == "ENDIF":
                if not in_if:
                    result.diagnostics.append(Diagnostic("error", "PP013", "@ENDIF without matching @IF", file_path, idx))
                    continue
                in_if, seen_else, branch_active = False, False, True
                continue

            if not branch_active:
                continue

            if directive == "SET":
                if not arg:
                    result.diagnostics.append(
                        Diagnostic("error", "PP001", "@SET directive requires a variable name and value", file_path, idx)
                    )
                    continue
                parts = arg.split(None, 1)
                var_name = parts[0]
                var_val = parts[1].strip() if len(parts) > 1 else ""
                if not VALID_VAR_NAME_RE.match(var_name):
                    result.diagnostics.append(
                        Diagnostic(
                            "error",
                            "PP001",
                            f"Invalid @SET variable name '{var_name}' (must match [A-Za-z_][A-Za-z0-9_]*)",
                            file_path,
                            idx,
                        )
                    )
                    continue
                result.variables[var_name] = _expand_variables(var_val, result.variables, file_path, idx, result.diagnostics)
                continue

            if directive == "INCLUDE":
                _handle_include(arg, file_path, idx, base_dir, active_stack, result)
                continue

            result.diagnostics.append(Diagnostic("warning", "PP009", f"Unknown preprocessor directive '@{directive}'", file_path, idx))
            result.lines.append(SourceLine(raw_line, file_path, idx))
            continue

        if not branch_active:
            continue

        expanded_code = _expand_variables(code_part, result.variables, file_path, idx, result.diagnostics)
        result.lines.append(SourceLine(expanded_code + (comment_part or ""), file_path, idx))

    if in_if:
        result.diagnostics.append(
            Diagnostic("error", "PP014", "Unclosed @IF block (missing @ENDIF before end of file)", file_path, if_line)
        )
