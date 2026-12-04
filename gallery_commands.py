from __future__ import annotations

import re
from collections.abc import Mapping, Sequence


DEFAULT_CATEGORY = "default"
DEFAULT_COMMAND_ALIASES = {
    "/sz": "/上传",
    "/看最近": "/看最近上传",
}


def sanitize_component(
    value: str, *, default_category: str = DEFAULT_CATEGORY
) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]+", "_", value.strip())
    cleaned = cleaned.strip(". _")
    return cleaned or default_category


def strip_at_prefix(text: str) -> str:
    stripped = re.sub(r"^@\S+(\(\d+\))?\s*", "", text)
    return stripped.strip()


def replace_command_aliases(
    text: str, aliases: Mapping[str, str] | None = None
) -> str:
    mapping = DEFAULT_COMMAND_ALIASES if aliases is None else aliases
    for alias, full_cmd in mapping.items():
        if text == alias:
            return full_cmd
        if text.startswith(alias + " ") or text.startswith(alias + "\t"):
            return full_cmd + text[len(alias) :]
    return text



def parse_delete_command(text: str) -> tuple[str, list[int]] | None:
    """Parse `/删除` picture IDs without swallowing `/删除分类` commands.

    Explicit delete commands with invalid arguments are still consumed by the
    plugin, so AstrBot's '/' LLM wake prefix cannot turn them into chat.
    """
    normalized = text.strip()
    if normalized == "/删除":
        return "delete_invalid", []
    # Also support the documented compact form `/删除123`.
    # Require a command boundary; `/删除分类 123` must not delete image 123.
    if re.match(r"^/删除(?=[\s\d])", normalized) is None:
        return None
    tail = normalized[len("/删除"):].strip()
    if re.fullmatch(r"[0-9]+(?:[ \t]+[0-9]+)*", tail) is None:
        return "delete_invalid", []
    return "delete", [int(part) for part in tail.split()]


def parse_aliases(entries: Sequence[str]) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for entry in entries:
        if "=" in entry:
            alias, target = entry.split("=", 1)
            alias = alias.strip()
            target = target.strip()
            if alias and target:
                aliases[alias] = target
    return aliases


def normalize_match_text(text: str) -> str:
    return re.sub(
        r"[\s_\-./\\:：，,。！？!?【】\[\]（）()<>《》\"'“”‘’]+",
        "",
        text,
    ).lower()


def resolve_gallery_category_query(
    query: str,
    categories: Sequence[str],
    category_aliases: Mapping[str, str],
) -> str:
    query = str(query or "").strip()
    if not query:
        return ""

    categories = list(categories)
    if not categories:
        resolved = category_aliases.get(query, query)
        return sanitize_component(resolved)

    alias_to_category = {
        str(alias): str(category)
        for alias, category in category_aliases.items()
        if str(alias).strip() and str(category).strip()
    }

    if query in alias_to_category:
        resolved = alias_to_category[query]
        if resolved in categories:
            return resolved
    if query in categories:
        return query

    query_lower = query.lower()
    category_by_lower = {category.lower(): category for category in categories}
    alias_by_lower = {
        alias.lower(): category for alias, category in alias_to_category.items()
    }

    if query_lower in alias_by_lower and alias_by_lower[query_lower] in categories:
        return alias_by_lower[query_lower]
    if query_lower in category_by_lower:
        return category_by_lower[query_lower]

    normalized_query = normalize_match_text(query)
    candidates: list[tuple[int, int, str]] = []

    for category in categories:
        normalized = normalize_match_text(category)
        if normalized and normalized in normalized_query:
            candidates.append((len(normalized), 1, category))

    for alias, category in alias_to_category.items():
        if category not in categories:
            continue
        normalized = normalize_match_text(alias)
        if normalized and normalized in normalized_query:
            candidates.append((len(normalized), 2, category))

    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][2]

    return ""


def should_handle_gallery_category_view(
    command_text: str,
    category: str,
    categories: Sequence[str],
    category_aliases: Mapping[str, str],
) -> bool:
    """Require slash for missing-category feedback; bare views need an existing category.

    Slash-prefixed views are explicit commands, including requests for missing
    categories. Bare 看/看看 commands are accepted only for existing exact
    category names or configured aliases, avoiding false positives in chat.
    """
    command_text = str(command_text or "").strip()
    category = str(category or "").strip()
    if not category:
        return False
    if command_text.startswith("/"):
        return True

    known = {str(name).casefold() for name in categories}
    if category.casefold() in known:
        return True
    for alias, resolved in category_aliases.items():
        if str(alias).casefold() == category.casefold() and str(resolved).casefold() in known:
            return True
    return False


_VIEW_RANGE_SEPARATOR = r"[-~～—–－−到至]"
_HORIZONTAL_SPACE = r"[^\S\r\n]*"


def match_view_command(normalized: str, *, use_prefix: bool) -> re.Match[str] | None:
    # A standalone hash is an explicit read-only prefix in either mode.
    # Require an entire numeric target so hashtags and normal chat stay untouched.
    gap = _HORIZONTAL_SPACE
    shortcut = re.fullmatch(
        rf"/?([#＃]{gap}\d+(?:{gap}{_VIEW_RANGE_SEPARATOR}{gap}(?:[#＃]{gap})?\d+)?)",
        normalized,
    )
    if shortcut:
        return shortcut
    prefix = "/" if use_prefix else "/?"
    return re.match(rf"^{prefix}(?:查看|看看|看)\s*(.+)$", normalized)


def match_view_all_command(normalized: str, *, use_prefix: bool) -> re.Match[str] | None:
    prefix = "/" if use_prefix else "/?"
    return re.match(rf"^{prefix}(?:查看|看看|看)\s*(?:全部|所有)\s*(.+)$", normalized)


def extract_view_target(normalized: str, *, use_prefix: bool) -> str | None:
    match = match_view_command(normalized, use_prefix=use_prefix)
    if match is None:
        return None
    return match.group(1).strip()


def extract_view_all_target(normalized: str, *, use_prefix: bool) -> str | None:
    match = match_view_all_command(normalized, use_prefix=use_prefix)
    if match is None:
        return None
    return match.group(1).strip()


def parse_view_target(
    target: str,
    *,
    categories: Sequence[str] = (),
    category_aliases: Mapping[str, str] | None = None,
) -> tuple[str, object]:
    # Keep category names intact; only consume '#' and range separators when
    # the complete target has numeric syntax.
    range_match = re.fullmatch(
        rf"(?:[#＃]\s*)?(\d+)\s*{_VIEW_RANGE_SEPARATOR}\s*(?:[#＃]\s*)?(\d+)",
        target,
    )
    if range_match:
        return "range", (int(range_match.group(1)), int(range_match.group(2)))

    number_match = re.fullmatch(r"(?:[#＃]\s*)?(\d+)", target)
    if number_match:
        return "number", int(number_match.group(1))

    many_match = re.fullmatch(r"(.+?)\s+(\d+)(?:\s*张)?", target)
    if many_match:
        return "multiple", (many_match.group(1).strip(), int(many_match.group(2)))

    # Compact counts are ambiguous without the actual gallery catalog. Never
    # guess a missing category or reinterpret a whole existing name/alias.
    compact_match = re.fullmatch(r"(.+?)(\d+)(?:\s*张)?", target)
    if compact_match and categories:
        real_categories = {str(name).casefold() for name in categories}
        known = real_categories | {
            str(alias).casefold()
            for alias, resolved in (category_aliases or {}).items()
            if str(resolved).casefold() in real_categories
        }
        if target.casefold() not in known:
            stem, digits = compact_match.groups()
            # A digit-ending category may itself have a compact count, e.g.
            # mfy33 means mfy3 + 3 if mfy3 exists. Longest known prefix wins.
            for cut in range(len(digits) - 1, -1, -1):
                category = stem + digits[:cut]
                if category.casefold() in known:
                    return "multiple", (category, int(digits[cut:]))

    return "category", target


def build_category_card_entry(
    category: str,
    category_aliases: Mapping[str, str],
    images: Sequence[object],
) -> tuple[str, int, object | None]:
    """Build one category overview card using the folder name and first image."""
    category = str(category)
    _ = category_aliases  # kept for call-site compatibility; overview labels use folder names
    image_list = list(images)
    cover = image_list[0] if image_list else None
    return category, len(image_list), cover
