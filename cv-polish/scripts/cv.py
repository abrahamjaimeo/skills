#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

STARTER_CONFIG = {
    "paper": "A4",
    "cv_language": "en",
    "chat_language": "es",
    "readback_quote": "",
}

VALID_PAPERS = ("A4", "Letter")
VALID_LANGUAGES = ("en", "es")
VALID_FACT_SOURCES = ("cv", "user")
VALID_FACT_STATUSES = ("unconfirmed", "confirmed", "rejected")
VALID_GAP_SEVERITIES = ("blocking", "optional")
VALID_GAP_STATUSES = ("open", "answered", "declined")

ALWAYS_BLOCKING_TOPICS = {
    "target_role": False,
    "target_market": False,
    "contact": False,
    "role_identity": False,
    "role_results": True,
    "employment_gaps": True,
    "contradictions": False,
    "education": True,
    "current_tools": True,
}
GAP_ONLY_TOPICS = ("employment_gaps", "contradictions")
PER_ROLE_TOPICS = ("role_identity", "role_results")

CONFIG_KEYS = {"paper", "cv_language", "chat_language", "readback_quote"}
FACT_KEYS = {"id", "text", "source", "status", "quote", "topics", "role", "approximate"}
GAP_KEYS = {"id", "topic", "role", "question", "severity", "status", "answer", "fact_ids"}
CV_SINGLE_ITEM_KEYS = ("name", "headline", "summary")
CV_OPTIONAL_SINGLE_ITEM_KEYS = ("earlier_career",)
CV_LIST_ITEM_KEYS = ("contact", "skills")
CV_OPTIONAL_LIST_ITEM_KEYS = ("impact", "certifications", "languages")
CV_ALLOWED_KEYS = (
    set(CV_SINGLE_ITEM_KEYS)
    | set(CV_OPTIONAL_SINGLE_ITEM_KEYS)
    | set(CV_LIST_ITEM_KEYS)
    | set(CV_OPTIONAL_LIST_ITEM_KEYS)
    | {"experience", "education"}
)
EXP_ALLOWED_KEYS = {"role", "title", "employer", "location", "dates", "bullets"}
ITEM_KEYS = {"text", "fact_ids"}

PHOTO_KEY_WORDS = ("photo", "image", "img", "avatar", "picture", "headshot", "portrait", "thumbnail")
ADDRESS_KEY_WORDS = ("address", "street", "postal", "mailing")
YEAR_KEY_WORDS = ("year", "graduation", "dates")
DOB_KEY_TOKENS = {"dob", "birth", "born", "birthday", "nacimiento"}
DOB_KEY_PHRASES = ("date of birth", "birth date", "fecha de nacimiento")
MARITAL_KEY_TOKENS = {"marital", "married", "casado", "casada", "soltero", "soltera"}
MARITAL_KEY_PHRASES = ("marital status", "civil status", "estado civil")
NATIONAL_ID_KEY_TOKENS = {
    "ssn",
    "dni",
    "curp",
    "rfc",
    "nie",
    "nif",
    "nss",
    "passport",
    "pasaporte",
    "cedula",
    "cédula",
}
NATIONAL_ID_KEY_PHRASES = ("national id", "social security", "seguridad social", "documento identidad")

DOB_TEXT_RE = re.compile(
    r"\bdate\s+of\s+birth\b"
    r"|\bbirth\s*date\b"
    r"|\bfecha\s+de\s+nacimiento\b"
    r"|\b(?:birthday|nacimiento)\s*:"
    r"|\bd\.?o\.?b\.?(?=\W|$)"
    r"|\bborn\s*(?:[:]|(?:on|in)?\s*(?:(?:19|20)\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
    r"|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b))"
    r"|\bnacid[oa]\s*(?:[:]|(?:en|el)?\s*(?:(?:19|20)\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}"
    r"|\d{1,2}\s+de\s+(?:ene(?:ro)?|feb(?:rero)?|mar(?:zo)?|abr(?:il)?|may(?:o)?|jun(?:io)?|"
    r"jul(?:io)?|ago(?:sto)?|sep(?:tiembre)?|oct(?:ubre)?|nov(?:iembre)?|dic(?:iembre)?)\b))",
    re.IGNORECASE,
)

MARITAL_TEXT_RE = re.compile(
    r"\b(?:marital\s+status|civil\s+status|estado\s+civil)\b"
    r"|\b(?:married|casad[oa]|solter[oa]|divorciad[oa]|viud[oa])\s*:",
    re.IGNORECASE,
)

CONTACT_MARITAL_RE = re.compile(
    r"^\s*(?:married|single|divorced|widowed|separated|casad[oa]|solter[oa]|divorciad[oa]|viud[oa]|separad[oa])"
    r"(?:\s*[.,;:!|/-].*)?\s*$",
    re.IGNORECASE,
)

NATIONAL_ID_LABEL_RE = (
    r"(?:ssn|dni|curp|rfc|nie|nif|nss"
    r"|national\s+id(?:entity)?|social\s+security|seguridad\s+social|seguro\s+social"
    r"|c[eé]dula(?:\s+de\s+(?:identidad|ciudadan[ií]a))?"
    r"|documento\s+(?:nacional\s+)?de\s+identidad"
    r"|passport|pasaporte)"
)

NATIONAL_ID_TEXT_RE = re.compile(
    rf"\b{NATIONAL_ID_LABEL_RE}\s*[:=#]\s*\S"
    rf"|\b{NATIONAL_ID_LABEL_RE}\s+"
    r"(?:no(?:\.|\b)|n\.?[º°o](?:\.|\b)|num(?:ber)?(?:\.|\b)|n[uú]m(?:ero)?(?:\.|\b)|id\b)"
    r"\s*(?:[:=#]\s*\S|[-#]?\s*(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]+)"
    r"|\b(?:n[uú]mero|n\.?[oº°]\.?|num\.?)\s+de\s+"
    r"(?:pasaporte|seguridad\s+social|seguro\s+social|documento\s+de\s+identidad|"
    r"identidad|c[eé]dula|dni|nie|nif|nss|rfc|curp)\b"
    r"\s*(?:[:=#]\s*\S|[-#]?\s*(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]+)"
    r"|\b(?:ssn|dni|curp|nie|nif|nss)\s+#?\s*(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]+\b"
    r"|\brfc\s+#?\s*(?:[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{2,3}|\d{6,})\b"
    r"|\b(?:passport|pasaporte)\s+#?\s*(?=[A-Z0-9-]*\d)[A-Z0-9-]{5,}\b"
    r"|\b(?:national\s+id(?:entity)?|social\s+security|seguridad\s+social|seguro\s+social|"
    r"c[eé]dula(?:\s+de\s+(?:identidad|ciudadan[ií]a))?|documento\s+(?:nacional\s+)?de\s+identidad)"
    r"\s+#?\s*(?!(?:19|20)\d{2}\b\s+[A-Za-z])(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]{2,}\b",
    re.IGNORECASE,
)

CONTACT_NATIONAL_ID_RE = re.compile(
    rf"^\s*(?:{NATIONAL_ID_LABEL_RE}(?:\b.*)?|"
    r"\d{3}-\d{2}-\d{4}|"
    r"\d{8}[-\s]?[A-HJ-NP-TV-Z]|"
    r"[XYZ][-\s]?\d{7}[-\s]?[A-Z]|"
    r"[A-ZÑ&]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d|"
    r"[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3})\s*$",
    re.IGNORECASE,
)

APPROX_MARKER_PREFIX_RE = re.compile(
    r"(?:"
    r"(?:^|(?<!\w))~"
    r"|\b(?:about|around|approximately|aproximadamente|cerca\s+de|alrededor\s+de|unos|unas)\b"
    r"|\b(?:approx|aprox)(?:\.|(?=\s))"
    r")"
    r"(?:\s+(?:a|un)\b)?"
    r"\s*$",
    re.IGNORECASE,
)

PHOTO_TEXT_RE = re.compile(
    r"!\[[^\]]*\]\([^)]+\)"
    r"|<img\b"
    r"|data:image/"
    r"|\b[\w./:-]+\.(?:png|jpe?g|gif|webp|svg|bmp|tiff?|heic|avif)\b",
    re.IGNORECASE,
)

EMAIL_OR_URL_RE = re.compile(
    r"\S+@\S+|https?://\S+|\b(?:www\.|linkedin\.com/|github\.com/)\S+",
    re.IGNORECASE,
)

STREET_APT_RE = re.compile(
    r"\b(?:p\.?\s*o\.?\s*box|apt\.?|apartment|suite|ste\.?|unit)(?:\s+#?\s*|#\s*)[A-Za-z0-9-]+\b",
    re.IGNORECASE,
)
STREET_EN_RE = re.compile(
    r"\b\d+[A-Za-z]?(?!st\b|nd\b|rd\b|th\b)\s+"
    r"(?:[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9.'-]+\s+){1,4}"
    r"(?:street|st\.?|avenue|ave\.?|road|rd\.?|boulevard|blvd\.?|lane|ln\.?|"
    r"drive|dr\.?|court|ct\.?|way|place|pl\.?|terrace|ter\.?|parkway|pkwy\.?|"
    r"circle|cir\.?|highway|hwy\.?)(?=\b|[\s.,;)]|$)",
    re.IGNORECASE,
)
STREET_ES_RE = re.compile(
    r"(?:\b(?:calle|avenida|avda|av|bulevar|boulevard|blvd|paseo|plaza|carrera|camino|pasaje|carretera|calzada|calz|prolongaci[oó]n|prol|rambla|ronda|traves[ií]a)\.?(?=\s)|(?:^|\s)c/)"
    r"\s*[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9.' -]{1,60}?(?:,?\s*(?:n\.?[º°o]?|n[uú]m\.?|#)?\s*\d+)\b",
    re.IGNORECASE,
)

EDU_YEAR_RE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}(?!\d)"
    r"|(?<!\w)['\u2018\u2019]\d{2}\b"
    r"|\b(?:class(?:\s+of)?|graduated(?:\s+in)?|promoci[oó]n(?:\s+del?)?|generaci[oó]n(?:\s+del?)?)\s+['\u2018\u2019]?\d{2}\b",
    re.IGNORECASE,
)

CONTACT_DIGITS_RE = re.compile(r"(?:[+(][ \t]*)*\d(?:[\d \t().\-\u2013\u2014]*\d)?")

PHONE_SPAN_RE = re.compile(
    r"(?:\+\d{1,3}[\s.-]*)?\(\d{2,4}\)[\s.-]*\d{2,4}(?:[\s.-]*\d{2,4}){1,3}"
    r"|\+\d{1,3}[\s.-]+\d{2,4}(?:[\s.-]+\d{2,4}){1,4}"
    r"|\b\d{3}[.-]\d{3}[.-]\d{4}\b"
    r"|\b\d{3}[-\s]\d{2}[-\s]\d{2}[-\s]\d{2}\b"
)

CURRENCY_CODES_RE = r"(?:USD|EUR|GBP|MXN|CAD|AUD|CHF|JPY|CNY|BRL|INR|ARS|CLP|COP|PEN|SGD|HKD|NZD)"

# Numeronyms like i18n, k8s, B2B embed digits between letters without stating a numeric quantity.
ALNUM_SANDWICH_RE = re.compile(
    rf"\b(?!{CURRENCY_CODES_RE}\d)[A-Za-z_]+\d+[A-Za-z_][A-Za-z0-9_]*\b",
    re.IGNORECASE,
)

DATE_DOT_RE = re.compile(
    r"(?<![\d$€£¥])(?<!\d[.,])"
    r"(?:"
    r"(?:0?[1-9]|[12]\d|3[01])\.(?:0?[1-9]|1[0-2])\.(?:19|20)\d{2}"
    r"|(?:0?[1-9]|1[0-2])\.(?:19|20)\d{2}"
    r"|(?:19|20)\d{2}\.(?:0[1-9]|1[0-2])"
    r")"
    r"(?!(?:\d|[.,]\d|\s*%))"
)

AMBIGUOUS_COMMA_RE = re.compile(r"[1-9]\d{0,2},\d{3}")
AMBIGUOUS_DOT_RE = re.compile(r"[1-9]\d{0,2}\.\d{3}")

NUMBER_RE = re.compile(
    rf"""
    (?:
        \b{CURRENCY_CODES_RE}\s*
        | (?:(?:US|CA|AU|NZ|HK|SG)?[$€£¥]\s*)?
    )
    (?<!\d)
    (?P<num>
        \d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?(?!\d)
        | \d{{1,3}}(?:\.\d{{3}}){{2,}}(?:,\d+)?(?!\d)
        | \d{{1,3}}\.\d{{3}},\d+(?!\d)
        | \d{{1,3}}\.\d{{3}}(?!(?:\.\d|\d))
        | \d+,\d+(?!(?:,\d|\d))
        | \d+\.\d+(?!\d)
        | \d+
    )
    (?:
        \s*(?P<attached_mult>[mM]{{2}}|[bB][nN]|[kKmMbB])(?:(?={CURRENCY_CODES_RE}\b)|(?![A-Za-z0-9_&]))
        | \s+(?P<word_mult>
            mil\s+millones
            | millardos?
            | millones|mill[oó]n
            | mil
            | trillions?
            | billions?
            | millions?|mln|mn
            | thousands?
        )\b
    )?
    (?P<pct>\s*%)?
    """,
    re.IGNORECASE | re.VERBOSE,
)

MULTIPLIERS = {
    "k": Decimal("1000"),
    "thousand": Decimal("1000"),
    "thousands": Decimal("1000"),
    "mil": Decimal("1000"),
    "m": Decimal("1000000"),
    "mm": Decimal("1000000"),
    "mn": Decimal("1000000"),
    "mln": Decimal("1000000"),
    "million": Decimal("1000000"),
    "millions": Decimal("1000000"),
    "millon": Decimal("1000000"),
    "millón": Decimal("1000000"),
    "millones": Decimal("1000000"),
    "b": Decimal("1000000000"),
    "bn": Decimal("1000000000"),
    "billion": Decimal("1000000000"),
    "billions": Decimal("1000000000"),
    "millardo": Decimal("1000000000"),
    "millardos": Decimal("1000000000"),
    "mil millones": Decimal("1000000000"),
    "trillion": Decimal("1000000000000"),
    "trillions": Decimal("1000000000000"),
}


def _add(problems: list[str], entry_id: str, message: str) -> None:
    clean = " ".join(f"{entry_id}: {message}".splitlines())
    problems.append(clean)


def _is_nonempty_str(val: object) -> bool:
    return isinstance(val, str) and val.strip() != ""


def init(ws: str | os.PathLike[str]) -> None:
    ws_path = Path(ws)
    ws_path.mkdir(parents=True, exist_ok=True)
    starters = (
        ("config.json", json.dumps(STARTER_CONFIG, indent=2) + "\n"),
        ("original.md", ""),
        ("facts.json", "[]\n"),
        ("gaps.json", "[]\n"),
    )
    for name, content in starters:
        target = ws_path / name
        if not os.path.lexists(target):
            target.write_text(content, encoding="utf-8")


def _read_text(path: Path, label: str, problems: list[str]) -> str | None:
    if not os.path.lexists(path):
        _add(problems, label, f"file is missing; create {label} or run 'cv.py init'")
        return None
    if path.is_dir():
        _add(problems, label, f"{label} is a directory; replace it with a UTF-8 file")
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        _add(problems, label, f"file is not valid UTF-8 ({exc.reason}); save {label} as UTF-8")
        return None
    except OSError as exc:
        _add(problems, label, f"cannot read file ({exc}); check permissions and path")
        return None


def _read_json(path: Path, label: str, problems: list[str]) -> tuple[bool, object]:
    raw = _read_text(path, label, problems)
    if raw is None:
        return False, None
    try:
        return True, json.loads(raw)
    except json.JSONDecodeError as exc:
        _add(
            problems,
            label,
            f"malformed JSON at line {exc.lineno} column {exc.colno} ({exc.msg}); fix JSON syntax",
        )
        return False, None


def _check_config(ws: Path, problems: list[str]) -> None:
    ok, data = _read_json(ws / "config.json", "config.json", problems)
    if not ok:
        return
    if not isinstance(data, dict):
        _add(problems, "config.json", "root value must be a JSON object; replace with {...}")
        return
    for key in data:
        if key not in CONFIG_KEYS:
            _add(problems, f"config.json ({key})", f"unexpected key '{key}'; remove it")
    paper = data.get("paper")
    if not isinstance(paper, str) or paper not in VALID_PAPERS:
        _add(problems, "config.json (paper)", "paper must be 'A4' or 'Letter'; set a valid paper size")
    for lang_key in ("cv_language", "chat_language"):
        val = data.get(lang_key)
        if not isinstance(val, str) or val not in VALID_LANGUAGES:
            _add(problems, f"config.json ({lang_key})", f"{lang_key} must be 'en' or 'es'; set a valid language")
    quote = data.get("readback_quote")
    if not isinstance(quote, str):
        _add(problems, "config.json (readback_quote)", "readback_quote must be a string; record the user's confirmation words")
    elif not quote.strip():
        _add(problems, "config.json (readback_quote)", "readback_quote is empty; read back the facts and record the user's confirmation words")


def _preprocess_number_text(text: str) -> str:
    masked = ALNUM_SANDWICH_RE.sub(lambda m: " " * (m.end() - m.start()), text)
    return DATE_DOT_RE.sub(lambda m: m.group(0).replace(".", " "), masked)


def _parse_decimals(num_str: str) -> set[Decimal]:
    out: set[Decimal] = set()
    try:
        if "," in num_str and "." in num_str:
            if num_str.rfind(",") > num_str.rfind("."):
                cleaned = num_str.replace(".", "").replace(",", ".")
            else:
                cleaned = num_str.replace(",", "")
            out.add(Decimal(cleaned))
        elif "," in num_str:
            if num_str.count(",") >= 2:
                out.add(Decimal(num_str.replace(",", "")))
            elif AMBIGUOUS_COMMA_RE.fullmatch(num_str):
                out.add(Decimal(num_str.replace(",", "")))
                out.add(Decimal(num_str.replace(",", ".")))
            else:
                out.add(Decimal(num_str.replace(",", ".")))
        elif "." in num_str:
            if num_str.count(".") >= 2:
                out.add(Decimal(num_str.replace(".", "")))
            elif AMBIGUOUS_DOT_RE.fullmatch(num_str):
                out.add(Decimal(num_str.replace(".", "")))
                out.add(Decimal(num_str))
            else:
                out.add(Decimal(num_str))
        else:
            out.add(Decimal(num_str))
    except InvalidOperation:
        return set()
    return out


def _multiplier_values(attached_raw: str | None, word_raw: str | None) -> set[Decimal]:
    if attached_raw is not None:
        if attached_raw == "m":
            return {Decimal("1"), Decimal("1000000")}
        return {MULTIPLIERS[attached_raw.casefold()]}
    if word_raw is not None:
        mult_key = " ".join(word_raw.casefold().split())
        return {MULTIPLIERS[mult_key]}
    return {Decimal("1")}


def _iter_numbers(text: str) -> list[tuple[re.Match[str], str, set[Decimal]]]:
    cleaned = _preprocess_number_text(text)
    results: list[tuple[re.Match[str], str, set[Decimal]]] = []
    for match in NUMBER_RE.finditer(cleaned):
        bases = _parse_decimals(match.group("num"))
        if not bases:
            continue
        mults = _multiplier_values(match.group("attached_mult"), match.group("word_mult"))
        vals = {b * m for b in bases for m in mults}
        raw = text[match.start() : match.end()].strip()
        results.append((match, raw, vals))
    return results


def _extract_numbers(text: str) -> list[tuple[str, set[Decimal]]]:
    return [(raw, vals) for _, raw, vals in _iter_numbers(text)]


def _extract_contact_digits(text: str) -> list[tuple[str, str]]:
    groups: list[tuple[str, str]] = []
    for match in CONTACT_DIGITS_RE.finditer(text):
        raw = match.group(0).strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits:
            groups.append((raw, digits))
    return groups


def _warn_fact_numbers(fid: str, text: str, quote: str, is_contact: bool) -> None:
    if is_contact:
        quote_digits = {digits for _, digits in _extract_contact_digits(quote)}
        warned_digits: set[str] = set()
        for raw, digits in _extract_contact_digits(text):
            if digits not in quote_digits and digits not in warned_digits:
                warned_digits.add(digits)
                msg = " ".join(
                    f"warning: {fid}: number '{raw}' in fact text is absent from quote; verify the number against the quote".splitlines()
                )
                print(msg, file=sys.stderr)
        return

    quote_digits = {digits for _, digits in _extract_contact_digits(quote)}
    quote_nums: set[Decimal] = set()
    for _, vals in _extract_numbers(quote):
        quote_nums |= vals

    spans: list[tuple[int, int]] = []
    warned_digits = set()
    for match in PHONE_SPAN_RE.finditer(text):
        raw = match.group(0).strip()
        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits:
            spans.append(match.span())
            if digits not in quote_digits and digits not in warned_digits:
                warned_digits.add(digits)
                msg = " ".join(
                    f"warning: {fid}: number '{raw}' in fact text is absent from quote; verify the number against the quote".splitlines()
                )
                print(msg, file=sys.stderr)

    if spans:
        chars = list(text)
        for start, end in spans:
            for idx in range(start, end):
                chars[idx] = " "
        remainder = "".join(chars)
    else:
        remainder = text

    warned_nums: set[frozenset[Decimal]] = set()
    for raw, vals in _extract_numbers(remainder):
        key = frozenset(vals)
        if not (vals & quote_nums) and key not in warned_nums:
            warned_nums.add(key)
            msg = " ".join(
                f"warning: {fid}: number '{raw}' in fact text is absent from quote; verify the number against the quote".splitlines()
            )
            print(msg, file=sys.stderr)


def _check_fact_entry(
    entry: object,
    index: int,
    seen_ids: set[str],
    norm_original: str | None,
    problems: list[str],
) -> dict[str, object] | None:
    fallback_id = f"facts.json[{index}]"
    if not isinstance(entry, dict):
        _add(problems, fallback_id, "fact entry must be a JSON object; replace with {...}")
        return None
    raw_id = entry.get("id")
    if not _is_nonempty_str(raw_id):
        _add(problems, fallback_id, "missing or invalid 'id'; set a unique non-empty string id like 'F-001'")
        fid = fallback_id
    else:
        fid = str(raw_id)
        if fid in seen_ids:
            _add(problems, fid, "duplicate fact id; give each fact a unique id")
        seen_ids.add(fid)

    for key in entry:
        if key not in FACT_KEYS:
            _add(problems, fid, f"unexpected key '{key}'; remove it")

    text = entry.get("text")
    if not _is_nonempty_str(text):
        _add(problems, fid, "missing or empty 'text'; write one atomic fact string")

    source = entry.get("source")
    if not isinstance(source, str) or source not in VALID_FACT_SOURCES:
        _add(problems, fid, "source must be 'cv' or 'user'; set a valid source")

    status = entry.get("status")
    if not isinstance(status, str) or status not in VALID_FACT_STATUSES:
        _add(problems, fid, "status must be 'unconfirmed', 'confirmed' or 'rejected'; set a valid status")
    elif status == "unconfirmed":
        _add(problems, fid, "fact is still 'unconfirmed'; confirm it with the user or mark it 'rejected'")

    quote = entry.get("quote")
    if not _is_nonempty_str(quote):
        _add(problems, fid, "quote is missing or empty; include the exact quote from original.md or the user")
    elif source == "cv" and norm_original is not None:
        norm_quote = " ".join(str(quote).split())
        if norm_quote not in norm_original:
            _add(problems, fid, "quote with source 'cv' does not appear in original.md; match original.md verbatim or use source 'user'")

    role = entry.get("role")
    if role is not None and not _is_nonempty_str(role):
        _add(problems, fid, "role must be a non-empty string like 'R-1'; fix or omit 'role'")

    topics = entry.get("topics")
    valid_topics: list[str] = []
    if topics is not None:
        if not isinstance(topics, list) or not all(_is_nonempty_str(t) for t in topics):
            _add(problems, fid, "topics must be a list of non-empty strings; fix 'topics'")
        else:
            valid_topics = [str(t) for t in topics]
            for topic in valid_topics:
                if topic in PER_ROLE_TOPICS and not _is_nonempty_str(role):
                    _add(problems, fid, f"topic '{topic}' is per-role; set 'role' on this fact")

    approx = entry.get("approximate")
    if approx is not None and not isinstance(approx, bool):
        _add(problems, fid, "'approximate' must be a boolean (true or false); fix or omit 'approximate'")

    if _is_nonempty_str(text) and _is_nonempty_str(quote):
        _warn_fact_numbers(fid, str(text), str(quote), "contact" in valid_topics)

    return {
        "id": fid if _is_nonempty_str(raw_id) else None,
        "text": text if _is_nonempty_str(text) else None,
        "status": status if isinstance(status, str) and status in VALID_FACT_STATUSES else None,
        "topics": valid_topics,
        "role": str(role) if _is_nonempty_str(role) else None,
        "approximate": approx is True,
    }


def _check_facts(
    ws: Path,
    original_text: str | None,
    problems: list[str],
) -> tuple[list[dict[str, object]] | None, dict[str, dict[str, object]] | None]:
    ok, data = _read_json(ws / "facts.json", "facts.json", problems)
    if not ok:
        return None, None
    if not isinstance(data, list):
        _add(problems, "facts.json", "root value must be a JSON array; replace with [...]")
        return None, None
    if not data:
        _add(problems, "facts.json", "facts.json is empty; extract facts at intake before running check")
        return [], {}

    norm_original = " ".join(original_text.split()) if original_text is not None else None
    seen_ids: set[str] = set()
    parsed: list[dict[str, object]] = []
    by_id: dict[str, dict[str, object]] = {}
    for idx, entry in enumerate(data):
        item = _check_fact_entry(entry, idx, seen_ids, norm_original, problems)
        if item is not None:
            parsed.append(item)
            fid = item["id"]
            if isinstance(fid, str) and fid not in by_id:
                by_id[fid] = item
    return parsed, by_id


def _check_gap_entry(
    entry: object,
    index: int,
    seen_ids: set[str],
    facts_by_id: dict[str, dict[str, object]] | None,
    problems: list[str],
) -> dict[str, object] | None:
    fallback_id = f"gaps.json[{index}]"
    if not isinstance(entry, dict):
        _add(problems, fallback_id, "gap entry must be a JSON object; replace with {...}")
        return None
    raw_id = entry.get("id")
    if not _is_nonempty_str(raw_id):
        _add(problems, fallback_id, "missing or invalid 'id'; set a unique non-empty string id like 'G-001'")
        gid = fallback_id
    else:
        gid = str(raw_id)
        if gid in seen_ids:
            _add(problems, gid, "duplicate gap id; give each gap a unique id")
        seen_ids.add(gid)

    for key in entry:
        if key not in GAP_KEYS:
            _add(problems, gid, f"unexpected key '{key}'; remove it")

    topic = entry.get("topic")
    if not _is_nonempty_str(topic):
        _add(problems, gid, "missing or empty 'topic'; set the gap topic")
        topic_str: str | None = None
    else:
        topic_str = str(topic)

    role = entry.get("role")
    if topic_str in PER_ROLE_TOPICS:
        if not _is_nonempty_str(role):
            _add(problems, gid, f"topic '{topic_str}' is per-role; set a non-empty 'role' like 'R-1'")
    elif role is not None and not _is_nonempty_str(role):
        _add(problems, gid, "role must be a non-empty string like 'R-1'; fix or omit 'role'")

    question = entry.get("question")
    if not _is_nonempty_str(question):
        _add(problems, gid, "missing or empty 'question'; write the question asked for this gap")

    severity = entry.get("severity")
    if not isinstance(severity, str) or severity not in VALID_GAP_SEVERITIES:
        _add(problems, gid, "severity must be 'blocking' or 'optional'; set a valid severity")
    elif topic_str in ALWAYS_BLOCKING_TOPICS and severity != "blocking":
        _add(problems, gid, f"topic '{topic_str}' is always blocking; set severity to 'blocking'")

    status = entry.get("status")
    if not isinstance(status, str) or status not in VALID_GAP_STATUSES:
        _add(problems, gid, "status must be 'open', 'answered' or 'declined'; set a valid status")
    else:
        is_blocking = severity == "blocking" or topic_str in ALWAYS_BLOCKING_TOPICS
        if status == "open" and is_blocking:
            _add(problems, gid, f"blocking gap on '{topic_str or 'unknown'}' is still 'open'; ask the user and close it")
        if status == "declined" and topic_str in ALWAYS_BLOCKING_TOPICS and not ALWAYS_BLOCKING_TOPICS[topic_str]:
            _add(problems, gid, f"topic '{topic_str}' cannot be declined; get an answer and set status to 'answered'")

    answer = entry.get("answer")
    if isinstance(status, str) and status in ("answered", "declined"):
        if not _is_nonempty_str(answer):
            _add(problems, gid, "closed gap requires a non-empty 'answer' in the user's own words; record the user's answer")
    elif answer is not None and not isinstance(answer, str):
        _add(problems, gid, "'answer' must be a string; set a string value")

    fact_ids = entry.get("fact_ids")
    if fact_ids is not None:
        if not isinstance(fact_ids, list) or not all(_is_nonempty_str(f) for f in fact_ids):
            _add(problems, gid, "'fact_ids' must be a list of non-empty fact id strings; fix 'fact_ids'")
        elif facts_by_id is not None:
            for fid in fact_ids:
                if fid not in facts_by_id:
                    _add(problems, gid, f"cites unknown fact '{fid}'; add '{fid}' to facts.json or fix 'fact_ids'")

    return {
        "id": gid,
        "topic": topic_str,
        "role": str(role) if _is_nonempty_str(role) else None,
        "severity": severity if isinstance(severity, str) and severity in VALID_GAP_SEVERITIES else None,
        "status": status if isinstance(status, str) and status in VALID_GAP_STATUSES else None,
        "has_answer": _is_nonempty_str(answer),
    }


def _check_gaps(
    ws: Path,
    facts_by_id: dict[str, dict[str, object]] | None,
    problems: list[str],
) -> tuple[list[dict[str, object]] | None, bool]:
    ok, data = _read_json(ws / "gaps.json", "gaps.json", problems)
    if not ok:
        return None, False
    if not isinstance(data, list):
        _add(problems, "gaps.json", "root value must be a JSON array; replace with [...]")
        return None, False
    if not data:
        _add(problems, "gaps.json", "gaps.json is empty; record audit gaps before running check")
        return [], False

    seen_ids: set[str] = set()
    parsed: list[dict[str, object]] = []
    education_declined = False
    for idx, entry in enumerate(data):
        item = _check_gap_entry(entry, idx, seen_ids, facts_by_id, problems)
        if item is not None:
            parsed.append(item)
            if item["topic"] == "education" and item["status"] == "declined":
                education_declined = True
    return parsed, education_declined


def _roles_needing_coverage(
    facts: list[dict[str, object]],
    gaps: list[dict[str, object]],
    cv_roles: set[str],
) -> list[str]:
    fact_roles_all: set[str] = set()
    fact_roles_active: set[str] = set()
    for fact in facts:
        role = fact.get("role")
        if isinstance(role, str):
            fact_roles_all.add(role)
            if fact.get("status") != "rejected":
                fact_roles_active.add(role)
    # A role whose facts are all rejected is not shown and needs nothing (unless present in cv.json).
    all_rejected_roles = fact_roles_all - fact_roles_active
    gap_roles = {str(g["role"]) for g in gaps if isinstance(g.get("role"), str)}
    active = ((fact_roles_active | gap_roles) - all_rejected_roles) | cv_roles
    return sorted(active)


def _gap_covers(gap: dict[str, object], topic: str, can_decline: bool, role: str | None = None) -> bool:
    if gap.get("topic") != topic or gap.get("severity") != "blocking" or not gap.get("has_answer"):
        return False
    if role is not None and gap.get("role") != role:
        return False
    allowed = ("answered", "declined") if can_decline else ("answered",)
    return gap.get("status") in allowed


def _fact_covers(fact: dict[str, object], topic: str, role: str | None = None) -> bool:
    if fact.get("status") != "confirmed":
        return False
    if role is not None and fact.get("role") != role:
        return False
    topics = fact.get("topics")
    return isinstance(topics, list) and topic in topics


def _check_topic_coverage(
    facts: list[dict[str, object]],
    gaps: list[dict[str, object]],
    cv_roles: set[str],
    problems: list[str],
) -> None:
    for topic, can_decline in ALWAYS_BLOCKING_TOPICS.items():
        if topic in PER_ROLE_TOPICS:
            continue
        if topic in GAP_ONLY_TOPICS:
            if not any(_gap_covers(g, topic, can_decline) for g in gaps):
                action = "answered or declined" if can_decline else "answered"
                _add(
                    problems,
                    f"gaps.json ({topic})",
                    f"topic '{topic}' always requires a closed ({action}) blocking gap entry, never only a fact; add one to gaps.json",
                )
        else:
            covered = any(_gap_covers(g, topic, can_decline) for g in gaps) or any(
                _fact_covers(f, topic) for f in facts
            )
            if not covered:
                action = "an answered/declined blocking gap" if can_decline else "an answered blocking gap"
                _add(
                    problems,
                    f"gaps.json ({topic})",
                    f"always-blocking topic '{topic}' is uncovered; add {action} or a confirmed fact listing '{topic}' in topics",
                )

    for role in _roles_needing_coverage(facts, gaps, cv_roles):
        for topic in PER_ROLE_TOPICS:
            can_decline = ALWAYS_BLOCKING_TOPICS[topic]
            covered = any(_gap_covers(g, topic, can_decline, role) for g in gaps) or any(
                _fact_covers(f, topic, role) for f in facts
            )
            if not covered:
                action = "an answered/declined blocking gap" if can_decline else "an answered blocking gap"
                _add(
                    problems,
                    f"gaps.json ({topic} / {role})",
                    f"role '{role}' is missing '{topic}' coverage; add {action} or a confirmed fact for role '{role}'",
                )


def _contains_verbatim(needle: str, haystack: str) -> bool:
    norm_n = " ".join(needle.split()).casefold()
    norm_h = " ".join(haystack.split()).casefold()
    if not norm_n:
        return False
    left_word = norm_n[0].isalnum() or norm_n[0] == "_"
    right_word = norm_n[-1].isalnum() or norm_n[-1] == "_"
    start = 0
    while True:
        idx = norm_h.find(norm_n, start)
        if idx == -1:
            return False
        end = idx + len(norm_n)
        ok_left = (not left_word) or idx == 0 or not (norm_h[idx - 1].isalnum() or norm_h[idx - 1] == "_")
        ok_right = (not right_word) or end == len(norm_h) or not (norm_h[end].isalnum() or norm_h[end] == "_")
        if ok_left and ok_right:
            return True
        start = idx + 1


def _has_street_address(text: str) -> bool:
    scrubbed = EMAIL_OR_URL_RE.sub(" ", text)
    return bool(
        STREET_APT_RE.search(scrubbed)
        or STREET_EN_RE.search(scrubbed)
        or STREET_ES_RE.search(scrubbed)
    )


def _key_tokens(key: str) -> tuple[str, set[str]]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key)
    normalized = " ".join(re.split(r"[^0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", spaced.casefold())).strip()
    return normalized, set(normalized.split())


def _report_unexpected_cv_key(loc: str, key: str, problems: list[str], in_education: bool = False) -> None:
    low = key.casefold()
    norm, tokens = _key_tokens(key)
    if any(word in low for word in PHOTO_KEY_WORDS):
        _add(problems, loc, f"photo or image field '{key}' is refused; remove '{key}'")
    elif any(word in low for word in ADDRESS_KEY_WORDS):
        _add(problems, loc, f"street address field '{key}' is refused; remove '{key}'")
    elif in_education and any(word in low for word in YEAR_KEY_WORDS):
        _add(problems, loc, f"year field '{key}' in education is refused; remove '{key}'")
    elif (tokens & DOB_KEY_TOKENS) or any(phrase in norm for phrase in DOB_KEY_PHRASES):
        _add(problems, loc, f"date of birth field '{key}' is refused; remove '{key}'")
    elif (tokens & MARITAL_KEY_TOKENS) or any(phrase in norm for phrase in MARITAL_KEY_PHRASES):
        _add(problems, loc, f"marital status field '{key}' is refused; remove '{key}'")
    elif (tokens & NATIONAL_ID_KEY_TOKENS) or any(phrase in norm for phrase in NATIONAL_ID_KEY_PHRASES):
        _add(problems, loc, f"national ID field '{key}' is refused; remove '{key}'")
    else:
        _add(problems, loc, f"unexpected key '{key}' is not accepted; remove '{key}'")


def _check_personal_data_text(text_str: str, loc: str, is_contact: bool, problems: list[str]) -> None:
    if DOB_TEXT_RE.search(text_str):
        _add(problems, loc, "date of birth in CV item is refused; remove personal birth data")
    if MARITAL_TEXT_RE.search(text_str) or (is_contact and CONTACT_MARITAL_RE.match(text_str)):
        _add(problems, loc, "marital status in CV item is refused; remove personal marital status")
    scrubbed_contact = EMAIL_OR_URL_RE.sub("", text_str) if is_contact else ""
    if NATIONAL_ID_TEXT_RE.search(text_str) or (
        is_contact and scrubbed_contact.strip() and CONTACT_NATIONAL_ID_RE.match(scrubbed_contact)
    ):
        _add(problems, loc, "national ID in CV item is refused; remove personal identification numbers")


def _check_cv_item(
    item: object,
    loc: str,
    facts_by_id: dict[str, dict[str, object]] | None,
    problems: list[str],
    *,
    is_contact: bool = False,
    is_location: bool = False,
    is_education: bool = False,
    verbatim: bool = False,
) -> None:
    if not isinstance(item, dict):
        _add(problems, loc, "item must be a JSON object with 'text' and 'fact_ids'; replace with {\"text\": ..., \"fact_ids\": [...]}")
        return

    for key in item:
        if key not in ITEM_KEYS:
            _report_unexpected_cv_key(loc, str(key), problems, in_education=is_education)

    text = item.get("text")
    if not _is_nonempty_str(text):
        _add(problems, loc, "item 'text' must be a non-empty string; provide item text")
        text_str: str | None = None
    else:
        text_str = str(text)

    if text_str is not None:
        if PHOTO_TEXT_RE.search(text_str):
            _add(problems, loc, "photo or image in CV item is refused; remove image references")
        if (is_contact or is_location) and _has_street_address(text_str):
            _add(problems, loc, "street address is refused; keep only city/region/country, phone, email or links")
        if is_education:
            year_match = EDU_YEAR_RE.search(text_str)
            if year_match:
                _add(
                    problems,
                    loc,
                    f"year '{year_match.group(0)}' in education is refused; remove any graduation or attendance year",
                )
        _check_personal_data_text(text_str, loc, is_contact, problems)

    fact_ids = item.get("fact_ids")
    if not isinstance(fact_ids, list) or not fact_ids:
        _add(problems, loc, "'fact_ids' must be a non-empty list of confirmed fact ids; cite at least one fact")
        return
    if not all(_is_nonempty_str(f) for f in fact_ids):
        _add(problems, loc, "'fact_ids' must contain only non-empty string fact ids; fix 'fact_ids'")
        return

    if facts_by_id is None:
        return

    cited_texts: list[str] = []
    exact_nums: set[Decimal] = set()
    approx_nums: set[Decimal] = set()
    for fid in fact_ids:
        fact = facts_by_id.get(fid)
        if fact is None:
            _add(problems, loc, f"cites unknown fact '{fid}'; add '{fid}' to facts.json or cite an existing confirmed fact")
            continue
        status = fact.get("status")
        if status != "confirmed":
            _add(problems, loc, f"cites fact '{fid}' with status '{status}'; cite only confirmed facts")
            continue
        ftext = fact.get("text")
        if isinstance(ftext, str):
            cited_texts.append(ftext)
            fnums: set[Decimal] = set()
            for _, vals in _extract_numbers(ftext):
                fnums |= vals
            if fact.get("approximate"):
                approx_nums |= fnums
            else:
                exact_nums |= fnums

    if text_str is None or not cited_texts:
        return

    if verbatim and not any(_contains_verbatim(text_str, ftext) for ftext in cited_texts):
        _add(
            problems,
            loc,
            f"'{text_str}' must appear word for word (case aside) in a cited fact {fact_ids}; match the fact wording or confirm a new fact",
        )

    if is_contact:
        cited_digits = {digits for ftext in cited_texts for _, digits in _extract_contact_digits(ftext)}
        seen_digits: set[str] = set()
        for raw, digits in _extract_contact_digits(text_str):
            if digits not in cited_digits and digits not in seen_digits:
                seen_digits.add(digits)
                _add(
                    problems,
                    loc,
                    f"contact number '{raw}' does not match digits in cited facts {fact_ids}; use confirmed contact digits",
                )
    else:
        cited_nums = exact_nums | approx_nums
        seen_nums: set[frozenset[Decimal]] = set()
        seen_unmarked_approx: set[frozenset[Decimal]] = set()
        for match, raw, vals in _iter_numbers(text_str):
            key = frozenset(vals)
            if not (vals & cited_nums):
                if key not in seen_nums:
                    seen_nums.add(key)
                    _add(
                        problems,
                        loc,
                        f"number '{raw}' does not appear in cited facts {fact_ids}; cite the fact holding '{raw}' or remove the unverified number",
                    )
            elif not (vals & exact_nums):
                prefix = text_str[: match.start()]
                if not APPROX_MARKER_PREFIX_RE.search(prefix) and key not in seen_unmarked_approx:
                    seen_unmarked_approx.add(key)
                    _add(
                        problems,
                        loc,
                        f"number '{raw}' comes from an approximate fact {fact_ids} and needs an approximation marker right before it",
                    )


def _check_cv_item_list(
    val: object,
    field: str,
    facts_by_id: dict[str, dict[str, object]] | None,
    problems: list[str],
    *,
    allow_empty: bool = False,
    is_contact: bool = False,
    is_education: bool = False,
) -> None:
    loc = f"cv.json ({field})"
    if not isinstance(val, list):
        _add(problems, loc, "section must be a JSON array of items; replace with [...]")
        return
    if not val and not allow_empty:
        _add(problems, loc, "section cannot be empty; add at least one item")
        return
    for idx, entry in enumerate(val):
        _check_cv_item(
            entry,
            f"cv.json ({field}[{idx}])",
            facts_by_id,
            problems,
            is_contact=is_contact,
            is_education=is_education,
        )


def _check_cv_experience(
    exp_val: object,
    facts_by_id: dict[str, dict[str, object]] | None,
    problems: list[str],
) -> None:
    if not isinstance(exp_val, list):
        _add(problems, "cv.json (experience)", "'experience' must be a JSON array of role objects; replace with [...]")
        return
    if not exp_val:
        _add(problems, "cv.json (experience)", "'experience' cannot be empty; add at least one role")
        return
    for idx, entry in enumerate(exp_val):
        base_loc = f"cv.json (experience[{idx}])"
        if not isinstance(entry, dict):
            _add(problems, base_loc, "experience entry must be a JSON object; replace with {...}")
            continue
        role = entry.get("role")
        if not _is_nonempty_str(role):
            _add(problems, f"{base_loc}.role", "missing or empty 'role'; set a role id like 'R-1'")
            role_tag = f"experience[{idx}]"
        else:
            role_tag = f"experience[{idx}] / {role}"

        for key in entry:
            if key not in EXP_ALLOWED_KEYS:
                _report_unexpected_cv_key(f"cv.json ({role_tag}.{key})", str(key), problems)

        for req_key, is_verbatim in (("title", True), ("employer", True), ("dates", False)):
            if req_key not in entry:
                _add(problems, f"cv.json ({role_tag}.{req_key})", f"missing required field '{req_key}'; add an item")
            else:
                _check_cv_item(
                    entry[req_key],
                    f"cv.json ({role_tag}.{req_key})",
                    facts_by_id,
                    problems,
                    verbatim=is_verbatim,
                )

        if "location" in entry:
            _check_cv_item(
                entry["location"],
                f"cv.json ({role_tag}.location)",
                facts_by_id,
                problems,
                is_location=True,
            )

        if "bullets" not in entry:
            _add(problems, f"cv.json ({role_tag}.bullets)", "missing required field 'bullets'; add a non-empty list of items")
        else:
            _check_cv_item_list(
                entry["bullets"],
                f"{role_tag}.bullets",
                facts_by_id,
                problems,
            )


def _peek_cv_roles(data: object) -> set[str]:
    roles: set[str] = set()
    if not isinstance(data, dict):
        return roles
    exp = data.get("experience")
    if isinstance(exp, list):
        for entry in exp:
            if isinstance(entry, dict) and _is_nonempty_str(entry.get("role")):
                roles.add(str(entry["role"]))
    return roles


def _check_cv_data(
    data: object,
    facts_by_id: dict[str, dict[str, object]] | None,
    education_declined: bool,
    gaps_ok: bool,
    problems: list[str],
) -> None:
    if not isinstance(data, dict):
        _add(problems, "cv.json", "root value must be a JSON object; replace with {...}")
        return

    for key in data:
        if key not in CV_ALLOWED_KEYS:
            _report_unexpected_cv_key(f"cv.json ({key})", str(key), problems)

    for key in CV_SINGLE_ITEM_KEYS:
        if key not in data:
            _add(problems, f"cv.json ({key})", f"missing required field '{key}'; add an item")
        else:
            _check_cv_item(
                data[key],
                f"cv.json ({key})",
                facts_by_id,
                problems,
                verbatim=(key == "name"),
            )

    for key in CV_OPTIONAL_SINGLE_ITEM_KEYS:
        if key in data:
            _check_cv_item(data[key], f"cv.json ({key})", facts_by_id, problems)

    for key in CV_LIST_ITEM_KEYS:
        if key not in data:
            _add(problems, f"cv.json ({key})", f"missing required field '{key}'; add a non-empty list of items")
        else:
            _check_cv_item_list(
                data[key],
                key,
                facts_by_id,
                problems,
                is_contact=(key == "contact"),
            )

    for key in CV_OPTIONAL_LIST_ITEM_KEYS:
        if key in data:
            _check_cv_item_list(data[key], key, facts_by_id, problems, allow_empty=True)

    if "experience" not in data:
        _add(problems, "cv.json (experience)", "missing required field 'experience'; add experience roles")
    else:
        _check_cv_experience(data["experience"], facts_by_id, problems)

    if "education" not in data:
        if gaps_ok and not education_declined:
            _add(
                problems,
                "cv.json (education)",
                "'education' may be omitted only when the education gap is declined; add 'education' items or decline the education gap",
            )
    else:
        _check_cv_item_list(
            data["education"],
            "education",
            facts_by_id,
            problems,
            allow_empty=education_declined,
            is_education=True,
        )


def check(ws: str | os.PathLike[str]) -> list[str]:
    ws_path = Path(ws)
    problems: list[str] = []
    if not os.path.lexists(ws_path):
        _add(problems, f"workspace ({ws_path})", f"folder does not exist; run 'cv.py init {ws_path}' first")
        return problems
    if not ws_path.is_dir():
        _add(problems, f"workspace ({ws_path})", "path is not a directory; pass a workspace folder path")
        return problems

    _check_config(ws_path, problems)
    original_text = _read_text(ws_path / "original.md", "original.md", problems)
    if original_text is not None and not original_text.strip():
        _add(problems, "original.md", "original.md is empty; paste the original CV text before running check")
    facts, facts_by_id = _check_facts(ws_path, original_text, problems)
    gaps, education_declined = _check_gaps(ws_path, facts_by_id, problems)

    cv_path = ws_path / "cv.json"
    has_cv = os.path.lexists(cv_path)
    cv_ok = False
    cv_data: object = None
    cv_problems: list[str] = []
    if has_cv:
        cv_ok, cv_data = _read_json(cv_path, "cv.json", cv_problems)

    cv_roles = _peek_cv_roles(cv_data) if cv_ok else set()
    if facts is not None and gaps is not None:
        _check_topic_coverage(facts, gaps, cv_roles, problems)

    if has_cv:
        problems.extend(cv_problems)
        if cv_ok:
            _check_cv_data(cv_data, facts_by_id, education_declined, gaps is not None, problems)

    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in ("init", "check"):
        print("usage: cv.py <init|check> <ws>", file=sys.stderr)
        return 1
    cmd, ws = args
    if cmd == "init":
        try:
            init(ws)
        except OSError as exc:
            msg = " ".join(f"workspace ({ws}): cannot initialize workspace ({exc}); check the path".splitlines())
            print(msg, file=sys.stderr)
            return 1
        return 0
    problems = check(ws)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
