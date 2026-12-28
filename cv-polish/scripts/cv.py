#!/usr/bin/env python3
from __future__ import annotations

import contextlib, difflib, html, io, json, logging, math, os, re, sys, tempfile, unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path
import pypdf
from reportlab.lib import colors, pagesizes
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics, rl_codecs, ttfonts
from reportlab.platypus import Flowable, HRFlowable, Paragraph, SimpleDocTemplate
from reportlab.platypus.doctemplate import LayoutError

STARTER_CONFIG = {
    "paper": "",
    "cv_language": "",
    "chat_language": "",
    "readback_quote": "",
}

VALID_PAPERS = ("A4", "Letter")
VALID_CV_LANGUAGES = ("en", "es", "fr")
VALID_CHAT_LANGUAGES = ("en", "es")
VALID_FACT_SOURCES = ("cv", "user", "file")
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
FACT_KEYS = {"id", "text", "source", "status", "quote", "topics", "role", "approximate", "file", "entry"}
GAP_KEYS = {"id", "topic", "role", "question", "severity", "status", "answer", "fact_ids"}
CV_SINGLE_ITEM_KEYS = ("name", "headline", "summary")
CV_OPTIONAL_SINGLE_ITEM_KEYS = ("earlier_career",)
CV_LIST_ITEM_KEYS = ("contact", "skills")
CV_OPTIONAL_LIST_ITEM_KEYS = ("impact", "certifications", "publications", "languages")
CV_ALLOWED_KEYS = (
    set(CV_SINGLE_ITEM_KEYS)
    | set(CV_OPTIONAL_SINGLE_ITEM_KEYS)
    | set(CV_LIST_ITEM_KEYS)
    | set(CV_OPTIONAL_LIST_ITEM_KEYS)
    | {"experience", "education"}
)
EXP_ALLOWED_KEYS = {"role", "title", "employer", "location", "dates", "about", "bullets"}
BREAK_ALLOWED_KEYS = {"break", "dates"}
ITEM_KEYS = {"text", "fact_ids"}

PHOTO_KEY_WORDS = ("photo", "image", "img", "avatar", "picture", "headshot", "portrait", "thumbnail")
ADDRESS_KEY_WORDS = ("address", "adresse", "street", "postal", "mailing")
ADDRESS_KEY_TOKENS = {"rue", "avenue", "boulevard", "place", "chemin", "impasse", "allee", "allée", "quai", "cours", "route", "faubourg", "bld", "domicile", "bis"}
YEAR_KEY_WORDS = ("year", "graduation", "dates", "annee", "promotion")
DOB_KEY_TOKENS = {"dob", "yob", "birth", "birthplace", "born", "birthday", "nacimiento", "naissance", "ddn", "ne", "nee", "né", "née"}
DOB_KEY_PHRASES = (
    "date of birth", "birth date", "year of birth", "birth year", "birth place", "place of birth",
    "fecha de nacimiento", "fecha nac", "ano de nacimiento", "date de naissance", "annee de naissance",
)
MARITAL_KEY_TOKENS = {
    "marital", "married", "casado", "casada", "soltero", "soltera",
    "marie", "marié", "mariee", "mariée", "celibataire", "célibataire",
    "pacse", "pacsé", "pacsee", "pacsée", "pacs",
    "divorce", "divorcé", "divorcee", "divorcée", "veuf", "veuve",
    "separe", "séparé", "separee", "séparée", "familiale", "matrimonial", "matrimoniale",
}
MARITAL_KEY_PHRASES = (
    "marital status", "civil status", "estado civil", "etat civil", "état civil",
    "situation familiale", "statut marital", "situation matrimoniale", "statut matrimonial",
)
NATIONAL_ID_KEY_TOKENS = {
    "ssn",
    "dni",
    "curp",
    "rfc",
    "nie",
    "nif",
    "nss",
    "nir",
    "cni",
    "insee",
    "passport",
    "pasaporte",
    "passeport",
    "cedula",
    "cédula",
}
NATIONAL_ID_KEY_PHRASES = (
    "national id", "social security", "seguridad social", "securite sociale", "sécurité sociale",
    "documento identidad", "carte nationale", "carte d identite", "carte identite",
    "piece d identite", "piece identite",
)

FR_MONTH_RE = (
    r"(?:jan(?:v(?:ier)?)?|f[eé]vr?(?:ier)?|mars|avr(?:il)?|mai|juin|juil(?:let)?|"
    r"ao[uû]t|sep(?:t(?:embre)?)?|oct(?:obre)?|nov(?:embre)?|d[eé]c(?:embre)?)"
)
EN_MONTH_RE = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
ES_MONTH_RE = (
    r"(?:ene(?:ro)?|feb(?:rero)?|mar(?:zo)?|abr(?:il)?|may(?:o)?|jun(?:io)?|"
    r"jul(?:io)?|ago(?:sto)?|sep(?:t(?:iembre)?)?|oct(?:ubre)?|nov(?:iembre)?|dic(?:iembre)?)"
)
NUMERIC_DATE_RE = r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|(?:19|20)\d{2}[/.-]\d{1,2}[/.-]\d{1,2})\b"
EN_DATE_RE = rf"(?:{NUMERIC_DATE_RE}|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{EN_MONTH_RE}\b|{EN_MONTH_RE}\.?\s+\d{{1,2}}\b)"
ES_DATE_RE = rf"(?:{NUMERIC_DATE_RE}|\d{{1,2}}\s+(?:de\s+)?{ES_MONTH_RE}\b|{ES_MONTH_RE}\s+(?:de\s+)?\d{{1,2}}\b)"
FR_DATE_RE = rf"(?:{NUMERIC_DATE_RE}|\d{{1,2}}(?:er|e)?\s+{FR_MONTH_RE}\b)"
FR_NE_RE = r"(?:n[eé](?:e|\(e\))|n[é])"
PLACE_WORD_RE = r"(?-i:[A-ZÁÉÍÓÚÑÀ-ÖØ-ÞŒŸ])[A-Za-zÁÉÍÓÚÜÑáéíóúüñÀ-ÖØ-öø-ÿŒœŸ.'-]*"
PLACE_CONN_RE = r"(?:(?:de|del|la|las|los|el|en|sur|sous|les|du|des|of|upon)[ \t]+|(?:d|l)['\u2019][ \t]*)"
CAP_PLACE_RE = (
    rf"{PLACE_WORD_RE}(?:[ \t]+{PLACE_CONN_RE}?{PLACE_WORD_RE}){{0,4}}"
    rf"(?:,\s*{PLACE_WORD_RE}(?:[ \t]+{PLACE_WORD_RE}){{0,2}})?"
)
PLACE_SPAN_RE = r"\S(?:(?:\.(?=[A-Za-z,\s])|[^.;:\n]){0,43}\S)?"

DOB_TEXT_RE = re.compile(
    r"\b(?:(?:place|date)\s+and\s+)?date\s+of\s+birth\b"
    r"|\bdate\s+and\s+place\s+of\s+birth\b"
    r"|\bbirth\s*date\b"
    r"|\b(?:year\s+of\s+birth|birth\s+year|a[ñn]o\s+de\s+nacimiento|ann[eé]e\s+de\s+naissance)\b"
    r"|\b(?:birth\s*place|place\s+of\s+birth|lugar\s+de\s+nacimiento|lieu\s+de\s+naissance)\s*[:=]"
    r"|\b(?:lugar\s+y\s+)?fecha\s+de\s+nacimiento\b"
    r"|\bfecha\s+y\s+lugar\s+de\s+nacimiento\b"
    r"|\b(?:lieu\s+et\s+)?date\s+de\s+naissance\b"
    r"|\bdate\s+et\s+lieu\s+de\s+naissance\b"
    r"|\b(?:birthday|birth|nacimiento|naissance|ddn)\s*[:=]"
    r"|\bd\.?o\.?b\.?(?=\W|$)"
    r"|\by\.?o\.?b\.?(?:\s*[:=]\s*\S|\s+(?:19|20)\d{2}\b)"
    rf"|\bf(?:echa|\.)\s*(?:de\s+)?nac(?:imiento)?\.?(?:\s*[:=]\s*\S|\s+{ES_DATE_RE}|\s+(?:19|20)\d{{2}}\b)"
    rf"|\b[A-Za-zÁÉÍÓÚÜÑáéíóúüñÀ-ÖØ-öø-ÿŒœŸ'-]+-born(?:\s*[,(]\s*|\s+on\s+)(?:{EN_DATE_RE}|(?:19|20)\d{{2}}\b)"
    r"|\bborn\s*(?:(?:on|in)\s*)?:\s*\S"
    rf"|\bborn\s+(?:(?:on|in)\s+)?(?:{EN_DATE_RE}|(?:19|20)\d{{2}}\b)"
    rf"|\bborn\s+(?:in|at)\s+{PLACE_SPAN_RE}(?:\s+on\s*(?::\s*)?|\s*,\s*|\s*\(\s*){EN_DATE_RE}"
    rf"|(?:^|[,;|()\n\u2013\u2014]|\s[-/])\s*born\s+(?:in|at)\s+{CAP_PLACE_RE}(?:\s+\bin\s+|,\s*|\s*\(\s*)(?:19|20)\d{{2}}\b"
    r"|\bnacid[oa@]\s*(?:(?:el|en)\s*)?:\s*\S"
    rf"|\bnacid[oa@]\s+(?:(?:en|el)\s+)?(?:{ES_DATE_RE}|(?:19|20)\d{{2}}\b)"
    rf"|\bnacid[oa@]\s+en\s+{PLACE_SPAN_RE}(?:\s+el\s*(?::\s*)?|\s*,\s*|\s*\(\s*){ES_DATE_RE}"
    rf"|(?:^|[,;|()\n\u2013\u2014]|\s[-/])\s*nacid[oa@]\s+en\s+{CAP_PLACE_RE}(?:\s+\ben\s+|,\s*|\s*\(\s*)(?:19|20)\d{{2}}\b"
    rf"|\b{FR_NE_RE}\s*(?:le\s*)?:\s*\S"
    rf"|\b{FR_NE_RE}\s+(?:(?:en|le)\s+)?(?:{FR_DATE_RE}|(?:19|20)\d{{2}}\b)"
    rf"|\b{FR_NE_RE}\s+[àa]\s+{PLACE_SPAN_RE}(?:\s+le\s*(?::\s*)?|\s*,\s*|\s*\(\s*){FR_DATE_RE}"
    rf"|(?:^|[,;|()\n\u2013\u2014]|\s[-/])\s*{FR_NE_RE}\s+[àa]\s+{CAP_PLACE_RE}(?:\s+\ben\s+|,\s*|\s*\(\s*)(?:19|20)\d{{2}}\b"
    rf"|\bne\s*(?:le\s*:\s*\S|:\s*(?:{FR_DATE_RE}|(?:19|20)\d{{2}}\b)|(?:en|le)\s+(?:{FR_DATE_RE}|(?:19|20)\d{{2}}\b)|a\s+{PLACE_SPAN_RE}\s+le\s*(?::\s*)?{FR_DATE_RE})",
    re.IGNORECASE,
)

MARITAL_TEXT_RE = re.compile(
    r"\b(?:marital\s+status|civil\s+status|estado\s+civil|[eé]tat\s+civil|"
    r"situation\s+familiale|statut\s+marital|situation\s+matrimoniale|statut\s+matrimonial)\b"
    r"|\b(?:married|casad[oa]|solter[oa]|divorciad[oa]|viud[oa]|"
    r"mari[eé](?:e|\(e\))?|c[eé]libataire|pacs[eé](?:e|\(e\))?|divorc[eé](?:e|\(e\))?|veuf|veuve|s[eé]par[eé](?:e|\(e\))?)\s*:",
    re.IGNORECASE,
)

ITEM_MARITAL_RE = re.compile(
    r"^\s*(?:"
    r"(?:married|widowed|casad[oa]|solter[oa]|divorciad[oa]|viud[oa]|separad[oa]|"
    r"mari(?:[é](?:e|\(e\))?|e(?:e|\(e\)))|c[eé]libataire|pacs[eé](?:e|\(e\))?|divorc[eé](?:e|\(e\))?|veuf|veuve|s[eé]par[eé](?:e|\(e\))?)"
    r"(?:\s*(?:[.,;:!|/()\u2013\u2014].*|-\s.*)"
    r"|\s+(?:(?:et|y|and)\s+\S[^;\n]{0,29}?\b|(?:avec|con|with|sans|sin|no)\s+)?(?:\d+\s+|un[ea]?\s+|deux\s+|trois\s+|quatre\s+|dos\s+|tres\s+|one\s+|two\s+|three\s+)?(?:enfants?|children|child|kids?|hij[oa]s?)\b.*)?"
    r"|(?:single|divorced|separated)(?:\s*[.!]?|\s*(?:[,;:!|/()\u2013\u2014-]\s*|\s+(?:with|no)\s+)(?:\d+\s+|one\s+|two\s+|three\s+|no\s+)?(?:children|child|kids?)\b.*)"
    r"|marie\s*(?:[,;:!|/()\u2013\u2014-]\s*|\s+(?:avec|sans)\s+)(?:\d+\s+|un[ea]?\s+|deux\s+|trois\s+|sans\s+)?enfants?\b.*"
    r")\s*$",
    re.IGNORECASE,
)

CONTACT_MARITAL_RE = re.compile(
    r"^\s*(?:married|single|divorced|widowed|separated|casad[oa]|solter[oa]|divorciad[oa]|viud[oa]|separad[oa]|"
    r"mari[eé](?:e|\(e\))?|c[eé]libataire|pacs[eé](?:e|\(e\))?|divorc[eé](?:e|\(e\))?|veuf|veuve|s[eé]par[eé](?:e|\(e\))?)"
    r"(?:\s*[.,;:!|/].*|\s+-.*)?\s*$",
    re.IGNORECASE,
)

NATIONAL_ID_LABEL_RE = (
    r"(?:ssn|dni|curp|rfc|nie|nif|nss|nir|cni"
    r"|national\s+id(?:entity)?|social\s+security|seguridad\s+social|seguro\s+social|s[eé]curit[eé]\s+sociale"
    r"|c[eé]dula(?:\s+de\s+(?:identidad|ciudadan[ií]a))?"
    r"|documento\s+(?:nacional\s+)?de\s+identidad"
    r"|carte\s+(?:nationale\s+)?d['\u2019\s]identit[eé]|pi[eè]ce\s+d['\u2019\s]identit[eé]"
    r"|passport|pasaporte|passeport)"
)

FR_NIR_RE = (
    r"[12](?:"
    r"[ \t\u00a0\u202f]+\d{2}[ \t\u00a0\u202f]+(?:0[1-9]|1[0-2]|20)[ \t\u00a0\u202f]+(?:(?:\d{2}|2[AB])[ \t\u00a0\u202f]+\d{3}|9[78]\d[ \t\u00a0\u202f]+\d{2})[ \t\u00a0\u202f]+\d{3}(?:[ \t\u00a0\u202f]+\d{2})?"
    r"|[.-]\d{2}[.-](?:0[1-9]|1[0-2]|20)[.-](?:(?:\d{2}|2[AB])[.-]\d{3}|9[78]\d[.-]\d{2})[.-]\d{3}(?:[.-]\d{2})?"
    r"|\d{2}(?:0[1-9]|1[0-2]|20)(?:\d{2}|2[AB])\d{6}(?:\d{2})?"
    r")"
)

NATIONAL_ID_TEXT_RE = re.compile(
    rf"\b{NATIONAL_ID_LABEL_RE}\s*[:=]\s*\S"
    rf"|\b(?!cni\b|nir\b){NATIONAL_ID_LABEL_RE}\s*#\s*\S"
    rf"|(?<![+\dA-Za-z-]){FR_NIR_RE}\b"
    r"|\b(?:s[eé]cu|ss)\s*(?:[:=#]\s*|\s+)(?:\d{3}-\d{2}-\d{4}|[12](?:[\s.-]+\d{2}){2,}\b|\d{9,})\b"
    rf"|\b{NATIONAL_ID_LABEL_RE}\s+"
    r"(?:no(?:\.|\b)|n\.?\s*[º°]\.?|n\.?o(?:\.|\b)|num(?:ber)?(?:\.|\b)|n[uú]m[eé]ro\b|n[uú]m(?:\.|\b)|id\b)"
    r"\s*(?:[:=#]\s*\S|(?:-\s*)?(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]+)"
    r"|\b(?:n\.?\s*[º°]\.?\s*|(?:n[uú]m[eé]ro|n[uú]m\.?|n\.?o\.|no(?=\s+(?:de\b|(?:s[eé]cu|ss|nir|cni|insee)\s*(?:[:=#]|\d{5}))))\s+)"
    r"(?:de\s+|d['\u2019])?"
    r"(?:pasaporte|passeport|seguridad\s+social|seguro\s+social|s[eé]curit[eé]\s+sociale|s[eé]cu|ss|"
    r"documento\s+(?:nacional\s+)?de\s+identidad|carte\s+(?:nationale\s+)?d['\u2019\s]identit[eé]|"
    r"pi[eè]ce\s+d['\u2019\s]identit[eé]|identidad|identit[eé]|c[eé]dula|dni|nie|nif|nss|nir|cni|insee|rfc|curp)\b"
    r"\s*(?:[:=#]\s*\S|(?:-\s*)?(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]+)"
    r"|\b(?:ssn|dni|curp|nie|nif|nss)\s+(?:#\s*)?(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]+\b"
    r"|\bnir\s+(?:#\s*)?(?:[12][\s.-]?\d{2}[\s.-]?(?:0[1-9]|1[0-2])[\s.-]?(?:\d{2}|2[AB])[\s.-]?\d{3}[\s.-]?\d{3}(?:[\s.-]?\d{2})?|(?:\d[\s.]?){10,}\d)\b"
    r"|\bcni\s+(?:#\s*)?(?:(?:\d[ -]?){8,}\d|(?-i:(?=[A-Z0-9]*\d)[A-Z0-9]{9,12}))\b"
    r"|\brfc\s+(?:#\s*)?(?:[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{2,3}|\d{6,})\b"
    r"|\b(?:passport|pasaporte|passeport)\s+(?:#\s*)?(?=[A-Z0-9-]*\d)[A-Z0-9-]{5,}\b"
    r"|\b(?:national\s+id(?:entity)?|social\s+security|seguridad\s+social|seguro\s+social|s[eé]curit[eé]\s+sociale|"
    r"c[eé]dula(?:\s+de\s+(?:identidad|ciudadan[ií]a))?|documento\s+(?:nacional\s+)?de\s+identidad|"
    r"carte\s+(?:nationale\s+)?d['\u2019\s]identit[eé]|pi[eè]ce\s+d['\u2019\s]identit[eé])"
    r"\s+(?:#\s*)?(?:[12]\s+\d{2}\s+\d{2}\b|(?!(?:19|20)\d{2}\b\s+[A-Za-z])(?=[A-Za-z0-9./-]*\d)[A-Za-z0-9./-]{2,}\b)",
    re.IGNORECASE,
)

CONTACT_NATIONAL_ID_RE = re.compile(
    rf"^\s*(?:(?:(?:n\.?\s*[º°]\.?\s*|(?:n[uú]m[eé]ro|n\.?o\.?|n[uú]m\.?)\s+)(?:de\s+|d['\u2019])?)?(?:{NATIONAL_ID_LABEL_RE}|s[eé]cu)(?:\b.*)?|"
    r"(?:n\.?\s*[º°]\.?\s*|(?:n[uú]m[eé]ro|n\.?o\.|n[uú]m\.?)\s+)(?:de\s+)?ss(?:\b.*)?|"
    r"\d{3}-\d{2}-\d{4}|"
    r"\d{8}[-\s]?[A-HJ-NP-TV-Z]|"
    r"[XYZ][-\s]?\d{7}[-\s]?[A-Z]|"
    r"[A-ZÑ&]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d|"
    r"[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}|"
    r"[12][\s.-]?\d{2}[\s.-]?(?:0[1-9]|1[0-2])[\s.-]?(?:\d{2}|2[AB])[\s.-]?\d{3}[\s.-]?\d{3}(?:[\s.-]?\d{2})?)\s*$",
    re.IGNORECASE,
)

APPROX_MARKER_PREFIX_RE = re.compile(
    r"(?:"
    r"(?:^|(?<!\w))~(?:\s+(?:a|un)\b)?"
    r"|\b(?:about|around|approximately|aproximadamente|cerca\s+de|alrededor\s+de|unos|unas|environ|pr[eè]s\s+de|autour\s+de)\b(?:\s+(?:a|un)\b)?"
    r"|\b(?:pr[eè]s|autour)\s+d['\u2019](?:un\b)?"
    r"|\b(?:approx|aprox)(?:\.|(?=\s))(?:\s+(?:a|un)\b)?"
    r")"
    r"\s*$",
    re.IGNORECASE,
)

BOUND_MARKER_PREFIX_RE = re.compile(
    r"(?:"
    r"(?P<lt>(?<![-=<>!])<|\b(?:under|less\s+than|fewer\s+than|menos\s+(?:de(?:\s+un)?|del))\b|\bmoins\s+(?:de(?:\s+un)?\b|d['\u2019](?:un\b)?))"
    r"|(?P<gt>(?<![-=<>!])>|\b(?:over|more\s+than|m[aá]s\s+(?:de(?:\s+un)?|del))\b|\bplus\s+(?:de(?:\s+un)?\b|d['\u2019](?:un\b)?))"
    r")\s*$",
    re.IGNORECASE,
)

BOUND_CLAUSE_SPLIT_RE = re.compile(r"[.;:!?,()\n\u2013\u2014]")
BOUND_NEGATION_RE = re.compile(
    r"\b(?:no|not|never|nothing|nowhere|nobody|none|neither|nor|without|hardly|barely|scarcely|\w+n['\u2019]t"
    r"|pas|non|ne|jamais|rien|aucune?|gu[eè]re|sans"
    r"|ni|nunca|jam[aá]s|nada|nadie|ning[uú]n[oa]?|tampoco|sin|apenas)\b"
    r"|\bn['\u2019](?=[a-zà-öø-ÿœ])",
    re.IGNORECASE,
)
OVER_PARTICLE_VERB_RE = re.compile(
    r"\b(?:"
    r"take|takes|took|taken|taking"
    r"|hand|hands|handed|handing"
    r"|turn|turns|turned|turning"
    r"|carry|carries|carried|carrying"
    r"|roll|rolls|rolled|rolling"
    r"|cut|cuts|cutting"
    r"|fail|fails|failed|failing"
    r"|switch|switches|switched|switching"
    r"|port|ports|ported|porting"
    r"|copy|copies|copied|copying"
    r"|bring|brings|brought|bringing"
    r"|send|sends|sent|sending"
    r"|pass|passes|passed|passing"
    r"|win|wins|won|winning"
    r"|hold|holds|held|holding"
    r"|look|looks|looked|looking"
    r"|watch|watches|watched|watching"
    r"|preside|presides|presided|presiding"
    r")\s*$",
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
    r"[^\s@]+@\S+|https?://\S+|\b(?:www\.|linkedin\.com/|github\.com/)\S+",
    re.IGNORECASE,
)

STREET_APT_RE = re.compile(
    r"\b(?:p\.?\s*o\.?\s*box|apt\.?|apartment|suite|ste\.?|unit)(?:\s+(?:#\s*)?|#\s*)[A-Za-z0-9-]+\b",
    re.IGNORECASE,
)
STREET_EN_RE = re.compile(
    r"\b\d+[A-Za-z]?(?!st\b|nd\b|rd\b|th\b)\s+"
    r"(?:[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9.'-]+\s+){1,4}"
    r"(?:street|st\.?|avenue|ave\.?|av\.?|road|rd\.?|boulevard|blvd\.?|bd\.?|lane|ln\.?|"
    r"drive|dr\.?|court|ct\.?|way|place|pl\.?|terrace|ter\.?|parkway|pkwy\.?|"
    r"circle|cir\.?|highway|hwy\.?)(?=\b|[\s.,;)]|$)",
    re.IGNORECASE,
)
STREET_ES_RE = re.compile(
    r"(?:\b(?:calle|avenida|avda|av|bulevar|boulevard|blvd|bd|paseo|plaza|carrera|camino|pasaje|carretera|calzada|calz|prolongaci[oó]n|prol|rambla|ronda|traves[ií]a)\.?(?=\s)|(?:^|\s)c/)"
    r"\s*[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9.'-](?:[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9.' -]{0,58}[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9.'-])?(?:,?\s*(?:(?:n\.?[º°o]?|n[uú]m\.?|#)\s*)?\d+)\b",
    re.IGNORECASE,
)
STREET_FR_RE = re.compile(
    r"\b\d+(?:\s*(?i:bis|ter))?\b,?[ \t\u00a0\u202f]+"
    r"(?:"
    r"(?i:rue|boulevard|impasse|faubourg|bld)\b\.?[ \t\u00a0\u202f]+[A-Za-zÀ-ÖØ-öø-ÿŒœŸ0-9]"
    r"|(?i:grand(?:e)?(?:[-\s]|['\u2019])rue)\b"
    r"|(?i:av|ave|bd|bld|blvd|boul)\.[ \t\u00a0\u202f]+[A-Za-zÀ-ÖØ-öø-ÿŒœŸ0-9]"
    r"|(?:(?i:avenue|cours|place|quai|chemin|all[eé]e|route|blvd|boul)|(?-i:[Aa]ve?|bd))\b"
    r"(?:"
    r"[ \t\u00a0\u202f]+(?:(?i:(?:de[ \t\u00a0\u202f]+la|de|du|des|la)[ \t\u00a0\u202f]+|(?:de[ \t\u00a0\u202f]+)?l['\u2019][ \t\u00a0\u202f]*|d['\u2019][ \t\u00a0\u202f]*))?[A-ZÀ-ÖØ-ÞŒŸ]"
    r"|(?:[ \t\u00a0\u202f]+\S(?:[^.;\n]{0,48}\S)?)?(?:,[ \t\u00a0\u202f]*|[ \t\u00a0\u202f]+)\d{5}\b"
    r")"
    r")"
)

EDU_YEAR_RE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}(?!\d)"
    r"|(?<!\w)['\u2018\u2019]\d{2}\b"
    r"|\b(?:class(?:\s+of)?|graduated(?:\s+in)?|promoci[oó]n(?:\s+del?)?|promo(?:tion)?(?:\s+de)?|generaci[oó]n(?:\s+del?)?)\s+['\u2018\u2019]?\d{2}\b",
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
        [1-9]\d{{0,2}}(?:[\x20\u00a0\u202f]\d{{3}})+(?:[.,]\d+)?(?!(?:[.,]\d|\d))
        | \d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?(?!\d)
        | \d{{1,3}}(?:\.\d{{3}}){{2,}}(?:,\d+)?(?!\d)
        | \d{{1,3}}\.\d{{3}},\d+(?!\d)
        | \d{{1,3}}\.\d{{3}}(?!(?:\.\d|\d))
        | \d+,\d+(?!(?:,\d|\d))
        | \d+\.\d+(?!\d)
        | \d+
    )
    (?:
        \s*(?P<attached_mult>(?-i:MDS?)(?=\s*(?:[$€£¥](?!\s*\d)|{CURRENCY_CODES_RE}\b))|(?-i:[Mm]ds?)|mrds?|[mM]{{2}}|[bB][nN]|[kKmMbB])(?:(?={CURRENCY_CODES_RE}\b)|(?![A-Za-z0-9_&]))
        | \s+(?P<word_mult>
            mil\s+millones
            | (?:milles?|milliers?)\s+(?:de\s+)?milliards?
            | (?:milles?|milliers?)\s+(?:de\s+)?millions?
            | centaines?\s+de\s+milliards?
            | centaines?\s+de\s+millions?
            | centaines?\s+de\s+milliers?
            | millardos?
            | millones|mill[oó]n
            | milles?
            | milliers?
            | centaines?
            | mil
            | trillions?
            | billions?
            | milliards?
            | millions?|mln|mn
            | thousands?
        )\b
    )?
    (?P<pct>\s*%)?
    """,
    re.IGNORECASE | re.VERBOSE,
)

MULTIPLIERS = {
    "centaine": Decimal("100"),
    "centaines": Decimal("100"),
    "k": Decimal("1000"),
    "thousand": Decimal("1000"),
    "thousands": Decimal("1000"),
    "mil": Decimal("1000"),
    "mille": Decimal("1000"),
    "milles": Decimal("1000"),
    "millier": Decimal("1000"),
    "milliers": Decimal("1000"),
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
    "md": Decimal("1000000000"),
    "mds": Decimal("1000000000"),
    "mrd": Decimal("1000000000"),
    "mrds": Decimal("1000000000"),
    "billion": Decimal("1000000000"),
    "billions": Decimal("1000000000"),
    "millardo": Decimal("1000000000"),
    "millardos": Decimal("1000000000"),
    "milliard": Decimal("1000000000"),
    "milliards": Decimal("1000000000"),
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
    cv_lang = data.get("cv_language")
    if not isinstance(cv_lang, str) or cv_lang not in VALID_CV_LANGUAGES:
        _add(problems, "config.json (cv_language)", "cv_language must be 'en', 'es' or 'fr'; set a valid language")
    chat_lang = data.get("chat_language")
    if not isinstance(chat_lang, str) or chat_lang not in VALID_CHAT_LANGUAGES:
        _add(problems, "config.json (chat_language)", "chat_language must be 'en' or 'es'; set a valid language")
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
        if any(sep in num_str for sep in (" ", "\u00a0", "\u202f")):
            cleaned = num_str.replace(" ", "").replace("\u00a0", "").replace("\u202f", "").replace(",", ".")
            out.add(Decimal(cleaned))
        elif "," in num_str and "." in num_str:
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
        if mult_key in MULTIPLIERS:
            return {MULTIPLIERS[mult_key]}
        prod = Decimal("1")
        for part in mult_key.split():
            if part != "de":
                prod *= MULTIPLIERS[part]
        return {prod}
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


def _emit_quote_warn(fid: str, raw: str, warned: set[str]) -> None:
    msg = " ".join(
        f"warning: {fid}: number '{raw}' in fact text is absent from quote; verify the number against the quote".splitlines()
    )
    if msg not in warned:
        warned.add(msg)
        print(msg, file=sys.stderr)


def _warn_fact_numbers(fid: str, text: str, quote: str, is_contact: bool, warned: set[str]) -> None:
    if is_contact:
        quote_digits = {digits for _, digits in _extract_contact_digits(quote)}
        warned_digits: set[str] = set()
        for raw, digits in _extract_contact_digits(text):
            if digits not in quote_digits and digits not in warned_digits:
                warned_digits.add(digits)
                _emit_quote_warn(fid, raw, warned)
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
                _emit_quote_warn(fid, raw, warned)

    if spans:
        chars = list(text)
        for start, end in spans:
            for idx in range(start, end):
                chars[idx] = " "
        remainder = "".join(chars)
    else:
        remainder = text

    warned_vals: set[Decimal] = set()
    for raw, vals in _extract_numbers(remainder):
        if not (vals & quote_nums) and not (vals & warned_vals):
            warned_vals |= vals
            _emit_quote_warn(fid, raw, warned)


def _check_fact_entry(
    entry: object,
    index: int,
    seen_ids: set[str],
    norm_original: str | None,
    unconfirmed_ids: list[str],
    warned: set[str],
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
        _add(problems, fid, "source must be 'cv', 'user' or 'file'; set a valid source")

    if source == "file":
        if not _is_nonempty_str(entry.get("file")):
            _add(problems, fid, "source 'file' requires a non-empty 'file' name; set 'file'")
        file_entry = entry.get("entry")
        if file_entry is not None and not _is_nonempty_str(file_entry):
            _add(problems, fid, "'entry' must be a non-empty string id; fix or omit 'entry'")
    else:
        for key in ("file", "entry"):
            if key in entry:
                _add(problems, fid, f"'{key}' is only allowed when source is 'file'; remove '{key}'")

    status = entry.get("status")
    if not isinstance(status, str) or status not in VALID_FACT_STATUSES:
        _add(problems, fid, "status must be 'unconfirmed', 'confirmed' or 'rejected'; set a valid status")
    elif status == "unconfirmed":
        unconfirmed_ids.append(fid)

    quote = entry.get("quote")
    if not _is_nonempty_str(quote):
        _add(problems, fid, "quote is missing or empty; include the exact quote from original.md, the source file or the user")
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
        _warn_fact_numbers(fid, str(text), str(quote), "contact" in valid_topics, warned)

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
    warned: set[str],
    problems: list[str],
) -> tuple[list[dict[str, object]] | None, dict[str, dict[str, object]] | None, list[str]]:
    ok, data = _read_json(ws / "facts.json", "facts.json", problems)
    if not ok:
        return None, None, []
    if not isinstance(data, list):
        _add(problems, "facts.json", "root value must be a JSON array; replace with [...]")
        return None, None, []
    if not data:
        _add(problems, "facts.json", "facts.json is empty; extract facts at intake before running check")
        return [], {}, []

    norm_original = " ".join(original_text.split()) if original_text is not None else None
    seen_ids: set[str] = set()
    unconfirmed_ids: list[str] = []
    parsed: list[dict[str, object]] = []
    by_id: dict[str, dict[str, object]] = {}
    for idx, entry in enumerate(data):
        item = _check_fact_entry(entry, idx, seen_ids, norm_original, unconfirmed_ids, warned, problems)
        if item is not None:
            parsed.append(item)
            fid = item["id"]
            if isinstance(fid, str) and fid not in by_id:
                by_id[fid] = item
    return parsed, by_id, unconfirmed_ids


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
        before_len = len(problems)
        item = _check_gap_entry(entry, idx, seen_ids, facts_by_id, problems)
        if item is not None:
            item["had_problem"] = len(problems) > before_len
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
        if any(g.get("topic") == topic and g.get("had_problem") for g in gaps):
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
            if any(g.get("topic") == topic and g.get("role") == role and g.get("had_problem") for g in gaps):
                continue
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


def _strip_accents(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch))


# French/Swiss/Belgian contact and location street patterns (case-insensitive and number-last forms).
STREET_FR_CONTACT_RE = re.compile(
    r"\b\d+(?:\s*(?:bis|ter))?\b,?[ \t\u00a0\u202f]+"
    r"(?:(?:rue|avenue|av\.?|ave\.?|boulevard|bd\.?|bld\.?|blvd\.?|boul\.?|impasse|chemin|quai|place|all[eé]e|cours|route|faubourg)\b[ \t\u00a0\u202f]+[A-Za-zÀ-ÖØ-öø-ÿŒœŸ0-9]"
    r"|grand(?:e)?(?:[-\s]|['\u2019])rue\b)",
    re.IGNORECASE,
)
STREET_FR_NUMBER_LAST_RE = re.compile(
    r"\b(?:(?:rue|avenue|av\.?|ave\.?|boulevard|bd\.?|bld\.?|blvd\.?|boul\.?|impasse|chemin|quai|place|all[eé]e|cours|route|faubourg)\s+[^\s,:;|()\n](?:[^,:;|()\n]{0,38}[^\s,:;|()\n])?"
    r"|grand(?:e)?(?:[-\s]|['\u2019])rue)"
    r"(?:,\s*|\s+)\d{1,4}(?:\s*(?:bis|ter|[a-d]))?\b",
    re.IGNORECASE,
)


def _has_french_street_address(text: str) -> bool:
    scrubbed = EMAIL_OR_URL_RE.sub(" ", unicodedata.normalize("NFC", text))
    probe = re.sub(r"\bBd\b", "bd", scrubbed.title()) if not any(ch.islower() for ch in scrubbed) else scrubbed
    return bool(STREET_FR_RE.search(probe))


def _has_street_address(text: str) -> bool:
    scrubbed = EMAIL_OR_URL_RE.sub(" ", unicodedata.normalize("NFC", text))
    return bool(
        STREET_APT_RE.search(scrubbed)
        or STREET_EN_RE.search(scrubbed)
        or STREET_ES_RE.search(scrubbed)
        or _has_french_street_address(text)
        or STREET_FR_CONTACT_RE.search(scrubbed)
        or STREET_FR_NUMBER_LAST_RE.search(scrubbed)
    )


def _key_tokens(key: str) -> tuple[str, set[str]]:
    plain = _strip_accents(key)
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", plain)
    normalized = " ".join(re.split(r"[^0-9a-z]+", spaced.casefold())).strip()
    return normalized, set(normalized.split())


def _report_unexpected_cv_key(loc: str, key: str, problems: list[str], in_education: bool = False) -> None:
    low = _strip_accents(key).casefold()
    norm, tokens = _key_tokens(key)
    if any(word in low for word in PHOTO_KEY_WORDS):
        _add(problems, loc, f"photo or image field '{key}' is refused; remove '{key}'")
    elif any(word in low for word in ADDRESS_KEY_WORDS) or (tokens & ADDRESS_KEY_TOKENS):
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
    norm_text = unicodedata.normalize("NFC", text_str)
    scrubbed_all = EMAIL_OR_URL_RE.sub("", norm_text)
    scrubbed_contact = scrubbed_all if is_contact else ""
    if DOB_TEXT_RE.search(norm_text):
        _add(problems, loc, "date of birth in CV item is refused; remove personal birth data")
    if (
        MARITAL_TEXT_RE.search(norm_text)
        or (scrubbed_all.strip() and ITEM_MARITAL_RE.match(scrubbed_all))
        or (is_contact and scrubbed_contact.strip() and CONTACT_MARITAL_RE.match(scrubbed_contact))
    ):
        _add(problems, loc, "marital status in CV item is refused; remove personal marital status")
    if NATIONAL_ID_TEXT_RE.search(norm_text) or (
        is_contact and scrubbed_contact.strip() and CONTACT_NATIONAL_ID_RE.match(scrubbed_contact)
    ):
        _add(problems, loc, "national ID in CV item is refused; remove personal identification numbers")


def _bound_marker_direction(prefix: str) -> str | None:
    match = BOUND_MARKER_PREFIX_RE.search(prefix)
    if match is None:
        return None
    before = prefix[: match.start()]
    clause = BOUND_CLAUSE_SPLIT_RE.split(before)[-1]
    if BOUND_NEGATION_RE.search(clause):
        return None
    if match.group(0).strip().casefold() == "over" and OVER_PARTICLE_VERB_RE.search(clause):
        return None
    return "lt" if match.group("lt") is not None else "gt"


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
        if ((is_contact or is_location) and _has_street_address(text_str)) or _has_french_street_address(text_str):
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
    lt_nums: set[Decimal] = set()
    gt_nums: set[Decimal] = set()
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
            is_approx = bool(fact.get("approximate"))
            for fmatch, _, vals in _iter_numbers(ftext):
                if is_approx:
                    approx_nums |= vals
                    bdir = _bound_marker_direction(unicodedata.normalize("NFC", ftext[: fmatch.start()]))
                    if bdir == "lt":
                        lt_nums |= vals
                    elif bdir == "gt":
                        gt_nums |= vals
                else:
                    exact_nums |= vals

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
                prefix = unicodedata.normalize("NFC", text_str[: match.start()])
                bound_dir = _bound_marker_direction(prefix)
                bound_ok = (bound_dir == "lt" and bool(vals & lt_nums)) or (
                    bound_dir == "gt" and bool(vals & gt_nums)
                )
                if not APPROX_MARKER_PREFIX_RE.search(prefix) and not bound_ok and key not in seen_unmarked_approx:
                    seen_unmarked_approx.add(key)
                    if bound_dir is not None:
                        _add(
                            problems,
                            loc,
                            f"number '{raw}' comes from an approximate fact {fact_ids} without a matching bound; use an approximation marker or match the fact's bound",
                        )
                    else:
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
        if "break" in entry:
            tag = f"experience[{idx}]"
            for key in entry:
                if key not in BREAK_ALLOWED_KEYS:
                    _report_unexpected_cv_key(f"cv.json ({tag}.{key})", str(key), problems)
            _check_cv_item(entry["break"], f"cv.json ({tag}.break)", facts_by_id, problems)
            if "dates" not in entry:
                _add(problems, f"cv.json ({tag}.dates)", "missing required field 'dates'; add an item")
            else:
                _check_cv_item(entry["dates"], f"cv.json ({tag}.dates)", facts_by_id, problems)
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

        if "about" in entry:
            _check_cv_item(
                entry["about"],
                f"cv.json ({role_tag}.about)",
                facts_by_id,
                problems,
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
            if isinstance(entry, dict) and "break" not in entry and _is_nonempty_str(entry.get("role")):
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
    warned: set[str] = set()
    facts, facts_by_id, unconfirmed_ids = _check_facts(ws_path, original_text, warned, problems)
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

    if len(unconfirmed_ids) == 1:
        _add(problems, unconfirmed_ids[0], "fact is still 'unconfirmed'; confirm it with the user or mark it 'rejected'")
    elif len(unconfirmed_ids) > 1:
        shown = ", ".join(unconfirmed_ids[:3]) + (", ..." if len(unconfirmed_ids) > 3 else "")
        _add(
            problems,
            "facts.json",
            f"{len(unconfirmed_ids)} facts are still unconfirmed ({shown}); confirm them with the user or mark them 'rejected'",
        )

    if has_cv:
        problems.extend(cv_problems)
        if cv_ok:
            _check_cv_data(cv_data, facts_by_id, education_declined, gaps is not None, problems)

    return problems


FONT_STEPS = (10.5, 10.0, 9.5, 9.0)
PDF_CREATOR = "cv-polish"
HTML_GENERATOR_META = '<meta name="generator" content="cv-polish">'
HTML_GENERATOR_RE = re.compile(
    r"<meta\b[^>]*\b(?:name=[\"']generator[\"'][^>]*\bcontent=[\"']cv-polish[\"']"
    r"|content=[\"']cv-polish[\"'][^>]*\bname=[\"']generator[\"'])[^>]*>",
    re.IGNORECASE,
)
CHANGE_TYPES = ("changed", "added", "removed", "kept")
STAT_TYPES = ("changed", "format_only", "added", "removed", "kept")
CHANGE_KEYS = {"type", "section", "before", "after", "reason", "fact_ids"}
SLUG_TRANSLATE = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ß": "ss", "æ": "ae", "œ": "oe"})
TTF_SEARCH_DIRS = (
    "/System/Library/Fonts/Supplemental", "/System/Library/Fonts", "/Library/Fonts",
    str(Path.home() / "Library" / "Fonts"), "/usr/share/fonts", "/usr/local/share/fonts",
    str(Path.home() / ".local" / "share" / "fonts"),
)
PREFERRED_TTF_NAMES = (
    "arial.ttf", "liberationsans-regular.ttf", "dejavusans.ttf", "notosans-regular.ttf",
    "verdana.ttf", "tahoma.ttf", "trebuchet ms.ttf", "freesans.ttf", "arial unicode.ttf",
)
DEPRIORITIZED_TTF_TOKENS = ("italic", "oblique", "bold", "webdings", "wingdings", "zapf", "symbol", "ornament", "braille")
SECTION_HEADINGS = {
    "en": {"summary": "SUMMARY", "impact": "KEY IMPACT", "experience": "EXPERIENCE", "earlier_career": "EARLIER CAREER",
           "skills": "SKILLS", "education": "EDUCATION", "certifications": "CERTIFICATIONS", "publications": "PUBLICATIONS", "languages": "LANGUAGES"},
    "es": {"summary": "RESUMEN", "impact": "IMPACTO CLAVE", "experience": "EXPERIENCIA", "earlier_career": "EXPERIENCIA ANTERIOR",
           "skills": "HABILIDADES", "education": "EDUCACIÓN", "certifications": "CERTIFICACIONES", "publications": "PUBLICACIONES", "languages": "IDIOMAS"},
    "fr": {"summary": "RÉSUMÉ", "impact": "IMPACT CLÉ", "experience": "EXPÉRIENCE", "earlier_career": "EXPÉRIENCE ANTÉRIEURE",
           "skills": "COMPÉTENCES", "education": "FORMATION", "certifications": "CERTIFICATIONS", "publications": "PUBLICATIONS", "languages": "LANGUES"},
}
DIFF_LABELS = {
    "en": {"title": "CV Changes", "subtitle": "Comparison of original CV vs. updated CV", "legend_intro": "Highlighting guide:",
           "legend_del": "Removed words (strikethrough)", "legend_ins": "Added words (underlined)", "changed": "Changed",
           "format_only": "Format only", "added": "Added", "removed": "Removed", "kept": "Kept",
           "before": "Before (original, removed highlighted)", "after": "After (updated, added highlighted)",
           "empty_before": "Not in original CV", "reason": "Reason",
           "user_source": "New information from your answers", "file_source": "From your files", "removed_heading": "Removed from Original CV"},
    "es": {"title": "Cambios del CV", "subtitle": "Comparación entre el CV original y el CV actualizado", "legend_intro": "Guía de resaltado:",
           "legend_del": "Palabras eliminadas (tachado)", "legend_ins": "Palabras añadidas (subrayado)", "changed": "Modificado",
           "format_only": "Solo formato", "added": "Añadido", "removed": "Eliminado", "kept": "Sin cambios",
           "before": "Antes (original, eliminado resaltado)", "after": "Después (actualizado, añadido resaltado)",
           "empty_before": "No figuraba en el CV original", "reason": "Motivo",
           "user_source": "Información nueva de tus respuestas", "file_source": "De tus archivos", "removed_heading": "Eliminado del CV original"},
}
DIFF_CSS = (
    ":root{color-scheme:light dark;--bg:#f8fafc;--card:#fff;--fg:#0f172a;--muted:#475569;--line:#cbd5e1;"
    "--del-bg:#fee2e2;--del-fg:#7f1d1d;--del-bd:#dc2626;--ins-bg:#dcfce7;--ins-fg:#14532d;--ins-bd:#16a34a;--q-bg:#eff6ff;--q-bd:#2563eb;--badge-bg:#e2e8f0}"
    "@media(prefers-color-scheme:dark){:root{--bg:#0b1120;--card:#111827;--fg:#f1f5f9;--muted:#94a3b8;--line:#334155;"
    "--del-bg:#450a0a;--del-fg:#fecaca;--del-bd:#f87171;--ins-bg:#052e16;--ins-fg:#bbf7d0;--ins-bd:#4ade80;--q-bg:#172554;--q-bd:#60a5fa;--badge-bg:#1e293b}}"
    '*{box-sizing:border-box}body{margin:0;padding:16px 12px 32px;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;overflow-wrap:anywhere}'
    "main{max-width:860px;margin:0 auto}h1{font-size:1.35rem;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 14px;font-size:.92rem}"
    ".stats{display:grid;grid-template-columns:repeat(2,1fr);gap:8px;margin:0 0 14px}@media(min-width:560px){.stats{grid-template-columns:repeat(5,1fr)}}"
    ".stat{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px 12px}.stat b{display:block;font-size:1.3rem}.stat span{color:var(--muted);font-size:.85rem}"
    ".legend{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:0 0 18px;font-size:.88rem}"
    "section{margin:0 0 22px}h2{font-size:1.08rem;margin:0 0 10px;padding-bottom:4px;border-bottom:2px solid var(--line)}"
    ".entry{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;margin:0 0 10px}.ehdr{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0 0 8px}"
    ".badge{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--badge-bg);border:1px solid var(--line);font-size:.78rem;font-weight:700;text-transform:uppercase;letter-spacing:.03em}"
    ".pair{display:grid;grid-template-columns:1fr;gap:8px}@media(min-width:640px){.pair{grid-template-columns:1fr 1fr}}.pane{border:1px solid var(--line);border-radius:6px;padding:8px 10px}"
    ".plbl{display:block;font-size:.76rem;font-weight:700;color:var(--muted);text-transform:uppercase;margin:0 0 4px}.empty{color:var(--muted);font-style:italic}"
    "del{background:var(--del-bg);color:var(--del-fg);border-bottom:1.5px dashed var(--del-bd);text-decoration:line-through;padding:0 2px;border-radius:3px}"
    "ins{background:var(--ins-bg);color:var(--ins-fg);border-bottom:2px solid var(--ins-bd);text-decoration:underline;font-weight:600;padding:0 2px;border-radius:3px}"
    ".meta{margin:8px 0 0;font-size:.9rem}.meta b{color:var(--muted)}blockquote{margin:6px 0 0;padding:6px 10px;background:var(--q-bg);border-left:3px solid var(--q-bd);border-radius:4px;font-size:.88rem}"
)
_HELVETICA_CPS_CACHE: frozenset[int] | None = None
_TTF_CMAP_CACHE: dict[str, frozenset[int] | None] = {}


def _esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def _name_slug(name_text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name_text.lower().translate(SLUG_TRANSLATE))
    words = re.findall(r"[a-z0-9]+", "".join(ch for ch in decomposed if not unicodedata.combining(ch)))
    return "_".join(words) if words else "candidate"


def _unlink_quiet(path: Path | None) -> None:
    if path is not None:
        try:
            path.unlink()
        except OSError:
            pass


def _is_own_pdf(path: Path) -> bool:
    logger = logging.getLogger("pypdf")
    prev_level = logger.level
    logger.setLevel(logging.CRITICAL + 1)
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            meta = pypdf.PdfReader(str(path)).metadata
        return bool(meta and getattr(meta, "creator", meta.get("/Creator")) == PDF_CREATOR)
    except Exception:
        return False
    finally:
        logger.setLevel(prev_level)


def _is_own_html(path: Path) -> bool:
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as fh:
            head = re.split(r"</head\s*>|<body\b", fh.read(8192), maxsplit=1, flags=re.IGNORECASE)[0]
        return bool(HTML_GENERATOR_RE.search(head))
    except OSError:
        return False


def _is_marked_output(path: Path, checker: object) -> bool:
    return not path.is_symlink() and path.is_file() and bool(checker(path))  # type: ignore[operator]


def _cleanup_own_outputs(ws_path: Path, suffix: str) -> None:
    if not ws_path.is_dir():
        return
    checker = _is_own_pdf if suffix.endswith(".pdf") else _is_own_html
    try:
        entries = list(ws_path.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name.lower().endswith(suffix) and _is_marked_output(entry, checker):
            _unlink_quiet(entry)


def _iter_cv_items(cv_data: dict[str, object]) -> list[str]:
    items = [str(cv_data["name"]["text"])] + [str(it["text"]) for it in cv_data["contact"]]  # type: ignore[index,attr-defined]
    items.extend([str(cv_data["headline"]["text"]), str(cv_data["summary"]["text"])])  # type: ignore[index]
    items.extend(str(it["text"]) for it in cv_data.get("impact", []))  # type: ignore[index,attr-defined]
    for role in cv_data["experience"]:  # type: ignore[attr-defined]
        if "break" in role:  # type: ignore[operator]
            items.extend([str(role["break"]["text"]), str(role["dates"]["text"])])  # type: ignore[index]
            continue
        items.extend([str(role["title"]["text"]), str(role["employer"]["text"])])  # type: ignore[index]
        if "location" in role:  # type: ignore[operator]
            items.append(str(role["location"]["text"]))  # type: ignore[index]
        items.append(str(role["dates"]["text"]))  # type: ignore[index]
        if "about" in role:  # type: ignore[operator]
            items.append(str(role["about"]["text"]))  # type: ignore[index]
        items.extend(str(b["text"]) for b in role["bullets"])  # type: ignore[index]
    if "earlier_career" in cv_data:
        items.append(str(cv_data["earlier_career"]["text"]))  # type: ignore[index]
    for key in ("skills", "education", "certifications", "publications", "languages"):
        items.extend(str(it["text"]) for it in cv_data.get(key, []))  # type: ignore[index,attr-defined]
    return items


def _helvetica_cps() -> frozenset[int]:
    global _HELVETICA_CPS_CACHE
    if _HELVETICA_CPS_CACHE is None:
        rl_codecs.RL_Codecs.register()
        fonts = [pdfmetrics.getFont(n) for n in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique")]
        allowed: set[int] = set()
        for b in range(32, 256):
            if b in (0x7F, 0xAD):
                continue
            try:
                ch = bytes([b]).decode("cp1252")
                if ch != "\u2022" and ch.encode("winansi") == bytes([b]) and all(f.encoding.vector[b] in f.face.glyphWidths for f in fonts):
                    allowed.add(ord(ch))
            except UnicodeError:
                continue
        _HELVETICA_CPS_CACHE = frozenset(allowed)
    return _HELVETICA_CPS_CACHE


def _ttf_cmap(path: Path) -> frozenset[int] | None:
    key = str(path)
    if key not in _TTF_CMAP_CACHE:
        try:
            _TTF_CMAP_CACHE[key] = frozenset(cp for cp, gid in ttfonts.TTFontFile(key, validate=0).charToGlyph.items() if gid != 0)
        except Exception:
            _TTF_CMAP_CACHE[key] = None
    return _TTF_CMAP_CACHE[key]


def _bold_sibling(ttf_path: Path, needed: set[int]) -> Path | None:
    stem = ttf_path.stem
    base = stem[:-8] if stem.endswith("-Regular") else stem[:-2] if stem.endswith("-R") else stem
    names = [f"{stem}{sep}" for sep in (" Bold", "-Bold", "_Bold", "Bold", "bd")] + [f"{base}-Bold", f"{base}-B"]
    cands = (ttf_path.with_name(n + ttf_path.suffix) for n in names)
    return next((c for c in cands if c.is_file() and (_ttf_cmap(c) or frozenset()) >= needed), None)


def _select_fonts(all_text: str, problems: list[str]) -> tuple[str, str] | None:
    needed = {ord(ch) for ch in all_text if ch not in " \t\n\r"}
    helv_cps = _helvetica_cps()
    helv_ok = needed <= helv_cps
    found, seen = [], set()
    for root_dir in TTF_SEARCH_DIRS:
        if Path(root_dir).is_dir():
            for dirpath, _, filenames in os.walk(root_dir):
                for fn in filenames:
                    full = Path(dirpath) / fn
                    if fn.lower().endswith(".ttf") and str(full) not in seen:
                        seen.add(str(full))
                        found.append(full)
    found.sort(key=lambda p: (
        (0, PREFERRED_TTF_NAMES.index(p.name.lower()), p.name.lower()) if p.name.lower() in PREFERRED_TTF_NAMES
        else (2 if any(t in p.name.lower() for t in DEPRIORITIZED_TTF_TOKENS) else 1, 0, p.name.lower())
    ))
    if helv_ok:
        # Embed a real font when possible: built-in Helvetica is not embedded and some viewers drop its bold.
        found = [p for p in found if p.name.lower() in PREFERRED_TTF_NAMES]
    cmaps = [(p, cm) for p in found if (cm := _ttf_cmap(p)) is not None]
    pairs = [(p, _bold_sibling(p, needed)) for p, cm in cmaps if needed <= cm]
    # Fonts with a real bold first; a regular-only font only when Helvetica cannot write the text.
    pairs = [(p, b) for p, b in pairs if b] + ([] if helv_ok else [(p, p) for p, b in pairs if not b])
    for ttf_path, bold_path in pairs:
        h_r, h_b = f"{abs(hash(str(ttf_path))) & 0xFFFFFF:06x}", f"{abs(hash(str(bold_path))) & 0xFFFFFF:06x}"
        reg_id = f"CVR_{h_r}_{h_b}"
        bold_id = reg_id if bold_path == ttf_path else f"CVB_{h_r}_{h_b}"
        try:
            reg_names = set(pdfmetrics.getRegisteredFontNames())
            if reg_id not in reg_names:
                pdfmetrics.registerFont(ttfonts.TTFont(reg_id, str(ttf_path)))
            if bold_id not in reg_names:
                pdfmetrics.registerFont(ttfonts.TTFont(bold_id, str(bold_path)))
            pdfmetrics.registerFontFamily(reg_id, normal=reg_id, bold=bold_id, italic=reg_id, boldItalic=bold_id)
            return reg_id, bold_id
        except Exception:
            continue
    if helv_ok:
        return "Helvetica", "Helvetica-Bold"
    non_helv = needed - helv_cps
    unmatched = {cp for cp in needed if not any(cp in cm for _, cm in cmaps)}
    bad_cps = sorted((unmatched & non_helv) or unmatched or non_helv)
    _add(problems, "cv.json", "no available font can encode characters: " + ", ".join(f"'{chr(c)}' (U+{c:04X})" for c in bad_cps))
    return None


class _BulletParagraph(Paragraph):
    def draw(self) -> None:
        super().draw()
        self.canv.saveState()
        self.canv.setFillColor(colors.HexColor("#334155"))
        self.canv.circle(3.8, self.height - self.style.leading * 0.58, 1.35, stroke=0, fill=1)
        self.canv.restoreState()


class _RoleHeader(Flowable):
    def __init__(self, title: str, employer: str | None, location: str | None, dates: str, reg_font: str, bold_font: str, size: float, leading: float, sb: float, sa: float, keep_next: bool = True) -> None:
        super().__init__()
        self.title, self.employer, self.location, self.dates = title, employer, location, dates
        self.reg_font, self.bold_font, self.size, self.leading = reg_font, bold_font, size, leading
        self.spaceBefore, self.spaceAfter, self.keepWithNext = sb, sa, keep_next
        self._fallback: Paragraph | None = None
        self._avail_w = 0.0

    def _heading(self) -> str:
        return f"{self.title}, {self.employer}" if self.employer is not None else self.title

    def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
        self._avail_w = availWidth
        heading = self._heading()
        loc_part = f", {self.location}" if self.location else ""
        total_w = pdfmetrics.stringWidth(heading, self.bold_font, self.size) + pdfmetrics.stringWidth(loc_part, self.reg_font, self.size) + 14.0 + pdfmetrics.stringWidth(self.dates, self.reg_font, self.size)
        if total_w <= availWidth:
            self._fallback = None
            return availWidth, self.leading
        loc_html = f", <font color='#475569'>{_esc(self.location)}</font>" if self.location else ""
        markup = f"<b>{_esc(heading)}</b>{loc_html}  ·  <font color='#475569'>{_esc(self.dates)}</font>"
        self._fallback = Paragraph(markup, ParagraphStyle("RW", fontName=self.reg_font, fontSize=self.size, leading=self.leading, textColor=colors.HexColor("#111827")))
        return self._fallback.wrap(availWidth, availHeight)

    def draw(self) -> None:
        if self._fallback is not None:
            self._fallback.canv = self.canv
            self._fallback.draw()
            return
        c, y = self.canv, self.leading - self.size * 0.82
        c.saveState()
        c.setFillColor(colors.HexColor("#111827"))
        c.setFont(self.bold_font, self.size)
        heading = self._heading()
        c.drawString(0, y, heading)
        x = pdfmetrics.stringWidth(heading, self.bold_font, self.size)
        c.setFont(self.reg_font, self.size)
        c.setFillColor(colors.HexColor("#475569"))
        if self.location:
            c.drawString(x, y, f", {self.location}")
        c.drawString(self._avail_w - pdfmetrics.stringWidth(self.dates, self.reg_font, self.size), y, self.dates)
        c.restoreState()


def _build_flowables(cv_data: dict[str, object], headings: dict[str, str], reg_font: str, bold_font: str, base_size: float) -> tuple[list[Flowable], float]:
    s, leading = base_size / 10.0, round(base_size * 1.28, 2)
    ink, slate, muted = colors.HexColor("#111827"), colors.HexColor("#1E293B"), colors.HexColor("#475569")
    contact_sz = max(9.0, round(base_size - 0.5, 2))
    name_st = ParagraphStyle("Name", fontName=bold_font, fontSize=round(base_size + 7.0, 2), leading=round((base_size + 7.0) * 1.16, 2), textColor=colors.HexColor("#0F172A"), spaceAfter=2.0 * s)
    contact_st = ParagraphStyle("Contact", fontName=reg_font, fontSize=contact_sz, leading=round(contact_sz * 1.26, 2), textColor=muted, spaceAfter=2.5 * s)
    head_st = ParagraphStyle("Headline", fontName=bold_font, fontSize=round(base_size + 1.3, 2), leading=round((base_size + 1.3) * 1.22, 2), textColor=slate, spaceAfter=3.0 * s)
    sec_st = ParagraphStyle("Sec", fontName=bold_font, fontSize=base_size, leading=leading, textColor=slate, spaceBefore=7.5 * s, spaceAfter=1.5 * s, keepWithNext=True)
    body_st = ParagraphStyle("Body", fontName=reg_font, fontSize=base_size, leading=leading, textColor=ink, spaceAfter=2.2 * s)
    about_st = ParagraphStyle("About", fontName=reg_font, fontSize=contact_sz, leading=round(contact_sz * 1.26, 2), textColor=muted, spaceAfter=2.0 * s, keepWithNext=True)
    bullet_st = ParagraphStyle("Bullet", fontName=reg_font, fontSize=base_size, leading=leading, textColor=ink, leftIndent=10.5, spaceAfter=2.0 * s)

    flow: list[Flowable] = [
        Paragraph(_esc(cv_data["name"]["text"]), name_st),  # type: ignore[index]
        Paragraph("  ·  ".join(_esc(it["text"]) for it in cv_data["contact"]), contact_st),  # type: ignore[attr-defined,index]
        Paragraph(_esc(cv_data["headline"]["text"]), head_st),  # type: ignore[index]
    ]

    def _add_sec(sec_key: str) -> None:
        flow.append(Paragraph(_esc(headings[sec_key]), sec_st))
        hr = HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#CBD5E1"), spaceBefore=0, spaceAfter=3.8 * s)
        hr.keepWithNext = True
        flow.append(hr)

    _add_sec("summary")
    flow.append(Paragraph(_esc(cv_data["summary"]["text"]), body_st))  # type: ignore[index]
    if cv_data.get("impact"):
        _add_sec("impact")
        for it in cv_data["impact"]:  # type: ignore[attr-defined]
            flow.append(_BulletParagraph(_esc(it["text"]), bullet_st))  # type: ignore[index]
    _add_sec("experience")
    for idx, role in enumerate(cv_data["experience"]):  # type: ignore[arg-type]
        sb = 0.5 * s if idx == 0 else 9.0 * s
        if "break" in role:  # type: ignore[operator]
            flow.append(_RoleHeader(str(role["break"]["text"]), None, None, str(role["dates"]["text"]), reg_font, bold_font, base_size, leading, sb, 2.0 * s, False))  # type: ignore[index]
            continue
        loc_txt = str(role["location"]["text"]) if "location" in role else None  # type: ignore[index,operator]
        has_about = "about" in role  # type: ignore[operator]
        flow.append(_RoleHeader(str(role["title"]["text"]), str(role["employer"]["text"]), loc_txt, str(role["dates"]["text"]), reg_font, bold_font, base_size, leading, sb, (1.2 if has_about else 2.0) * s))  # type: ignore[index]
        if has_about:
            flow.append(Paragraph(_esc(role["about"]["text"]), about_st))  # type: ignore[index]
        for b in role["bullets"]:  # type: ignore[index]
            flow.append(_BulletParagraph(_esc(b["text"]), bullet_st))  # type: ignore[index]
    if "earlier_career" in cv_data:
        _add_sec("earlier_career")
        flow.append(Paragraph(_esc(cv_data["earlier_career"]["text"]), body_st))  # type: ignore[index]
    for key in ("skills", "education", "certifications", "publications", "languages"):
        entries = cv_data.get(key)
        if isinstance(entries, list) and entries:
            _add_sec(key)
            texts = [str(it["text"]) for it in entries]  # type: ignore[index]
            if key == "languages" or (key == "skills" and not any(":" in t for t in texts)):
                flow.append(Paragraph("  ·  ".join(_esc(t) for t in texts), body_st))
            else:
                for t in texts:
                    flow.append(Paragraph(_esc(t), body_st))
    return flow, leading


def _build_pdf_bytes(cv_data: dict[str, object], headings: dict[str, str], paper_size: tuple[float, float], reg_font: str, bold_font: str, base_size: float) -> tuple[bytes | None, int, int]:
    s = base_size / 10.0
    lr, tb = round(43.0 * s, 2), round(37.0 * s, 2)
    usable_w, usable_h = paper_size[0] - 2 * lr, paper_size[1] - 2 * tb
    flow, leading = _build_flowables(cv_data, headings, reg_font, bold_font, base_size)
    total_h = sum((fl.getSpaceBefore() if i else 0.0) + fl.wrap(usable_w, 100000.0)[1] + fl.getSpaceAfter() for i, fl in enumerate(flow))
    flow_build, _ = _build_flowables(cv_data, headings, reg_font, bold_font, base_size)
    buf = io.BytesIO()
    try:
        SimpleDocTemplate(buf, pagesize=paper_size, leftMargin=lr, rightMargin=lr, topMargin=tb, bottomMargin=tb, creator=PDF_CREATOR).build(flow_build)
    except LayoutError:
        return None, 2, max(1, math.ceil(max(total_h - usable_h, leading) / leading))
    pdf_bytes = buf.getvalue()
    pages = len(pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)
    return (pdf_bytes, 1, 0) if pages == 1 else (pdf_bytes, pages, max(1, math.ceil(max(total_h - usable_h, (pages - 1) * leading) / leading)))


def _verify_pdf(pdf_path: Path, expected_items: list[str], problems: list[str]) -> bool:
    try:
        reader = pypdf.PdfReader(str(pdf_path))
    except Exception as exc:
        _add(problems, "render", f"pypdf failed to read generated PDF ({exc})")
        return False
    if len(reader.pages) != 1:
        _add(problems, "render", f"verified PDF has {len(reader.pages)} pages instead of 1")
        return False
    meta = reader.metadata
    if not (meta and getattr(meta, "creator", meta.get("/Creator")) == PDF_CREATOR):
        _add(problems, "render", "verified PDF is missing cv-polish Creator metadata")
        return False
    page = reader.pages[0]
    img_count = len(getattr(page, "images", ()))
    res = page.get("/Resources")
    res = res.get_object() if hasattr(res, "get_object") else res
    if isinstance(res, dict) and "/XObject" in res:
        xobjs = res["/XObject"]
        xobjs = xobjs.get_object() if hasattr(xobjs, "get_object") else xobjs
        if isinstance(xobjs, dict):
            img_count = max(img_count, sum(1 for v in xobjs.values() if getattr(v.get_object() if hasattr(v, "get_object") else v, "get", lambda *_: None)("/Subtype") == "/Image"))
    if img_count != 0:
        _add(problems, "render", "verified PDF contains image(s); photos and images are refused")
        return False
    norm_pdf, cursor = " ".join((page.extract_text() or "").split()), 0
    for item_text in expected_items:
        needle = " ".join(item_text.split())
        idx = norm_pdf.find(needle, cursor)
        if idx == -1:
            _add(problems, "render", f"verified PDF is missing item text in reading order: '{needle}'")
            return False
        cursor = idx + len(needle)
    return True


def render(ws: str | os.PathLike[str]) -> list[str]:
    ws_path = Path(ws)
    problems = check(ws_path)
    if ws_path.is_dir() and not os.path.lexists(ws_path / "cv.json"):
        _add(problems, "cv.json", "file is missing; write cv.json before running render")
    if problems:
        _cleanup_own_outputs(ws_path, "_cv.pdf")
        return problems

    cfg = json.loads((ws_path / "config.json").read_text(encoding="utf-8"))
    cv_data = json.loads((ws_path / "cv.json").read_text(encoding="utf-8"))
    out_pdf = ws_path / f"{_name_slug(str(cv_data['name']['text']))}_cv.pdf"
    if os.path.lexists(out_pdf) and not _is_marked_output(out_pdf, _is_own_pdf):
        _add(problems, out_pdf.name, f"'{out_pdf.name}' exists without the cv-polish marker; move or rename it before running render")
        return problems
    headings = SECTION_HEADINGS[str(cfg["cv_language"])]
    paper_size = pagesizes.A4 if cfg["paper"] == "A4" else pagesizes.LETTER
    expected_items = _iter_cv_items(cv_data)
    active_headings = [headings["summary"], headings["experience"]] + [headings[k] for k in ("impact", "earlier_career", "skills", "education", "certifications", "publications", "languages") if cv_data.get(k)]
    font_pair = _select_fonts("\n".join(expected_items + active_headings) + " ·,", problems)
    if font_pair is None:
        _cleanup_own_outputs(ws_path, "_cv.pdf")
        return problems

    if font_pair[0] == "Helvetica" or font_pair[0] == font_pair[1]:
        print("warning: fonts: no embeddable font with a real bold was found; bold may not show in every viewer. Install Liberation Sans or DejaVu Sans and render again", file=sys.stderr)

    chosen_bytes, last_pages, last_lines = None, 2, 1
    for step in FONT_STEPS:
        pdf_bytes, page_count, lines_to_cut = _build_pdf_bytes(cv_data, headings, paper_size, font_pair[0], font_pair[1], step)
        if page_count == 1 and pdf_bytes is not None:
            chosen_bytes = pdf_bytes
            break
        last_pages, last_lines = page_count, lines_to_cut
    if chosen_bytes is None:
        _add(problems, "cv.json", f"CV overflows one {cfg['paper']} page at the 9pt floor ({last_pages} pages); cut at least {last_lines} {'line' if last_lines == 1 else 'lines'} and record removals in changes.json")
        _cleanup_own_outputs(ws_path, "_cv.pdf")
        return problems

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=ws_path, prefix=".tmp_cv_", suffix=".pdf", delete=False) as tf:
            tmp_path = Path(tf.name)
            tf.write(chosen_bytes)
        if not _verify_pdf(tmp_path, expected_items, problems):
            _unlink_quiet(tmp_path)
            _cleanup_own_outputs(ws_path, "_cv.pdf")
            return problems
        os.replace(tmp_path, out_pdf)
    except OSError as exc:
        _add(problems, "render", f"cannot write PDF output ({exc}); check workspace permissions")
        _unlink_quiet(tmp_path)
        _cleanup_own_outputs(ws_path, "_cv.pdf")
        return problems
    return []


def _nonblank_lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _norm_heading_token(text: str) -> str:
    cleaned = re.sub(r"^[\s#*_\-–—]+|[\s:*_\-–—]+$", "", text)
    return " ".join(_strip_accents(cleaned).casefold().split())


HEADING_KEY_BY_NAME = {
    _norm_heading_token(h): k for lang_map in SECTION_HEADINGS.values() for k, h in lang_map.items()
}
EXTRA_DROPPED_HEADINGS = frozenset({
    "projects", "proyectos", "projets", "objective", "career objective", "objetivo",
    "references", "referencias", "hobbies", "interests", "intereses", "centres d'interet",
    "awards", "honors", "volunteering", "volunteer", "courses", "cursos",
    "work experience", "professional experience", "experiencia laboral", "experiencia profesional",
    "experience professionnelle", "technical skills", "core competencies", "professional summary",
    "profile", "perfil", "profil", "additional information", "informacion adicional",
})
BULLET_LINE_RE = re.compile(r"^(?:[•◦▪▫‣⁃·→»]+\s*|[-*+–—]\s+)+")
WORD_TOKEN_RE = re.compile(
    r"(?:[hH][tT][tT][pP][sS]?://|[wW][wW][wW]\.)[^\s<>()\"']*[^\s<>()\"'.,;:!?\]\}]"
    r"|\b[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.(?:com|org|net|io|dev|app|ai|edu|gov|co|me|es|fr|uk|eu|de|ca|au|ch|nl|it|pt|br|mx|ar|cl|pe|info|biz|tech|cloud|site|xyz)/[^\s<>()\"']*[^\s<>()\"'.,;:!?\]\}]"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|(?<![0-9A-Za-z])[+\u2212~-][$€£¥]?\d+(?:[.,/]\d+)*[A-Za-z]*(?:%|[$€£¥])?"
    r"|[$€£¥]?\d+(?:[.,/]\d+)*[A-Za-z]*(?:%|[$€£¥])?"
    r"|(?<!\w)\.[A-Za-z]\w*(?:\+\+\w*|#)?"
    r"|[^\W\d]\w*(?:[.'\u2019-]\w+)*(?:\+\+\w*|#)?"
    r"|\S"
)
PUNCT_TOKEN_RE = re.compile(r"^[,.;:|·•◦▪▫‣⁃—–\-()\[\]{}\"'«»“”‘’!?/]+$")


def _heading_key(line: str) -> str | None:
    return HEADING_KEY_BY_NAME.get(_norm_heading_token(line))


def _active_sections(cv_data: dict[str, object]) -> set[str]:
    return {"summary", "experience"} | {
        k for k in ("impact", "earlier_career", "skills", "education", "certifications", "publications", "languages")
        if cv_data.get(k)
    }


def _is_standalone_heading(line: str) -> bool:
    s = line.strip()
    return bool(s) and not BULLET_LINE_RE.match(s) and _heading_key(s) is not None


def _is_dropped_heading_line(line: str, section: str = "") -> bool:
    s = line.strip()
    if not s or BULLET_LINE_RE.match(s):
        return False
    norm = _norm_heading_token(s)
    if not norm:
        return False
    return (
        norm in HEADING_KEY_BY_NAME
        or norm in EXTRA_DROPPED_HEADINGS
        or (bool(section) and norm == _norm_heading_token(section))
    )


def _is_heading_entry(entry: dict[str, object]) -> bool:
    ctype = str(entry.get("type", ""))
    b_lines = _nonblank_lines(str(entry.get("before", "")))
    a_lines = _nonblank_lines(str(entry.get("after", "")))
    sec = str(entry.get("section", ""))
    if ctype == "removed":
        return bool(b_lines) and all(_is_dropped_heading_line(ln, sec) for ln in b_lines)
    if ctype == "added":
        return bool(a_lines) and all(_is_standalone_heading(ln) for ln in a_lines)
    return (
        bool(b_lines)
        and bool(a_lines)
        and all(_is_standalone_heading(ln) for ln in b_lines)
        and all(_is_standalone_heading(ln) for ln in a_lines)
        and [_heading_key(ln) for ln in b_lines] == [_heading_key(ln) for ln in a_lines]
    )


def _validate_changes(
    ws_path: Path,
    original_text: str,
    cv_items: list[str],
    facts_map: dict[str, dict[str, object]],
    problems: list[str],
    active_sections: set[str] | None = None,
) -> list[dict[str, object]] | None:
    ok, data = _read_json(ws_path / "changes.json", "changes.json", problems)
    if not ok or not isinstance(data, list) or not data:
        if ok and not isinstance(data, list):
            _add(problems, "changes.json", "root value must be a JSON array; replace with [...]")
        elif ok:
            _add(problems, "changes.json", "changes.json is empty; explain every original line and CV item")
        return None

    active_secs = active_sections or set()
    orig_lines, cv_lines = _nonblank_lines(original_text), [ln for item in cv_items for ln in _nonblank_lines(item)]
    orig_set, cv_set, covered_before, covered_after = set(orig_lines), set(cv_lines), set(), set()
    valid_entries: list[dict[str, object]] = []

    for idx, entry in enumerate(data):
        loc = f"changes.json[{idx}]"
        if not isinstance(entry, dict):
            _add(problems, loc, "entry must be a JSON object; replace with {...}")
            continue
        for key in entry:
            if key not in CHANGE_KEYS:
                _add(problems, loc, f"unexpected key '{key}'; remove it")
        ctype = entry.get("type")
        ctype_str = ctype if isinstance(ctype, str) and ctype in CHANGE_TYPES else None
        if ctype_str is None:
            _add(problems, loc, "type must be 'changed', 'added', 'removed' or 'kept'")
        if not _is_nonempty_str(entry.get("section")):
            _add(problems, loc, "missing or empty 'section'")

        before, after = entry.get("before"), entry.get("after")
        b_lines = _nonblank_lines(before) if isinstance(before, str) else []
        a_lines = _nonblank_lines(after) if isinstance(after, str) else []
        if not isinstance(before, str):
            _add(problems, loc, "'before' must be a string")
        if not isinstance(after, str):
            _add(problems, loc, "'after' must be a string")

        if ctype_str == "added":
            if isinstance(before, str) and b_lines:
                _add(problems, loc, "'added' entry must have an empty 'before'")
            if isinstance(after, str) and not a_lines:
                _add(problems, loc, "'added' entry requires non-empty 'after'")
        elif ctype_str == "removed":
            if isinstance(after, str) and a_lines:
                _add(problems, loc, "'removed' entry must have an empty 'after'")
            if isinstance(before, str) and not b_lines:
                _add(problems, loc, "'removed' entry requires non-empty 'before'")
        elif ctype_str == "kept" and isinstance(before, str) and isinstance(after, str):
            kept_ok = len(b_lines) == len(a_lines) > 0 and all(
                bl == al or ((hk := _heading_key(bl)) is not None and hk == _heading_key(al) and hk in active_secs)
                for bl, al in zip(b_lines, a_lines)
            )
            if not kept_ok:
                _add(problems, loc, "'kept' entry requires non-empty identical 'before' and 'after'")
        elif ctype_str == "changed":
            if isinstance(before, str) and not b_lines:
                _add(problems, loc, "'changed' entry requires non-empty 'before'")
            if isinstance(after, str) and not a_lines:
                _add(problems, loc, "'changed' entry requires non-empty 'after'")

        for bl in b_lines:
            if bl not in orig_set:
                _add(problems, loc, f"before line '{bl}' does not exist in original.md")
            else:
                covered_before.add(bl)
        for al in a_lines:
            if al in cv_set:
                covered_after.add(al)
            elif _heading_key(al) not in active_secs:
                _add(problems, loc, f"after line '{al}' does not exist in cv.json")

        reason = entry.get("reason")
        if ctype_str in ("changed", "added", "removed") and not _is_nonempty_str(reason):
            _add(problems, loc, f"'{ctype_str}' entry requires a non-empty 'reason'")
        elif ctype_str == "kept" and reason is not None and not isinstance(reason, str):
            _add(problems, loc, "'reason' must be a string")

        fact_ids = entry.get("fact_ids")
        req_facts = ctype_str in ("changed", "added")
        if req_facts and (not isinstance(fact_ids, list) or not fact_ids or not all(_is_nonempty_str(f) for f in fact_ids)):
            _add(problems, loc, f"'{ctype_str}' entry requires a non-empty 'fact_ids' list")
        elif fact_ids is not None:
            if not isinstance(fact_ids, list) or not all(_is_nonempty_str(f) for f in fact_ids):
                _add(problems, loc, "'fact_ids' must be a list of non-empty fact id strings")
            else:
                for fid in fact_ids:
                    if facts_map.get(str(fid), {}).get("status") != "confirmed":
                        _add(problems, loc, f"cites unknown or non-confirmed fact '{fid}'")
        valid_entries.append(entry)

    for ol in orig_lines:
        if ol not in covered_before:
            _add(problems, "changes.json (original.md)", f"uncovered original.md line '{ol}'")
    for cl in cv_lines:
        if cl not in covered_after:
            _add(problems, "changes.json (cv.json)", f"uncovered cv.json item '{cl}'")
    return valid_entries if not problems else None


def _tokenize_words(text: str) -> tuple[list[str], list[str]]:
    matches = list(WORD_TOKEN_RE.finditer(text))
    seps = [
        ("" if m.end() == matches[i + 1].start() else ("<br>" if "\n" in text[m.end() : matches[i + 1].start()] else " "))
        if i + 1 < len(matches)
        else ""
        for i, m in enumerate(matches)
    ]
    return [m.group(0) for m in matches], seps


def _join_span(words: list[str], seps: list[str], start: int, end: int, tag: str | None) -> str:
    if start >= end:
        return ""
    inner = "".join(_esc(words[i]) + (seps[i] if i + 1 < end else "") for i in range(start, end))
    return (f"<{tag}>{inner}</{tag}>{seps[end - 1]}") if tag else (inner + seps[end - 1])


def _emit_diff_span(words: list[str], seps: list[str], start: int, end: int, tag: str) -> str:
    lo, hi = start, end
    while lo < hi and PUNCT_TOKEN_RE.match(words[lo]):
        lo += 1
    while hi > lo and PUNCT_TOKEN_RE.match(words[hi - 1]):
        hi -= 1
    if lo >= hi:
        return _join_span(words, seps, start, end, None)
    return _join_span(words, seps, start, lo, None) + _join_span(words, seps, lo, hi, tag) + _join_span(words, seps, hi, end, None)


def _word_diff_html(before_text: str, after_text: str) -> tuple[str, str]:
    b_words, b_seps = _tokenize_words(before_text)
    a_words, a_seps = _tokenize_words(after_text)
    b_parts, a_parts = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, b_words, a_words, autojunk=False).get_opcodes():
        if op == "equal":
            b_parts.append(_join_span(b_words, b_seps, i1, i2, None))
            a_parts.append(_join_span(a_words, a_seps, j1, j2, None))
        else:
            if i1 < i2:
                b_parts.append(_emit_diff_span(b_words, b_seps, i1, i2, "del"))
            if j1 < j2:
                a_parts.append(_emit_diff_span(a_words, a_seps, j1, j2, "ins"))
    return "".join(b_parts), "".join(a_parts)


def _norm_format_tokens(text: str) -> list[str]:
    cleaned_lines: list[str] = []
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or _is_standalone_heading(ln):
            continue
        ln = BULLET_LINE_RE.sub("", ln).strip()
        if ln:
            cleaned_lines.append(ln)
    tokens, _ = _tokenize_words(" ".join(cleaned_lines))
    out: list[str] = []
    for tok in tokens:
        if PUNCT_TOKEN_RE.match(tok):
            continue
        if tok == "%" and out and out[-1][-1].isdigit():
            out[-1] = out[-1] + "%"
        else:
            out.append(tok)
    return out


def _standalone_heading_keys(text: str) -> list[str]:
    out: list[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if s and not BULLET_LINE_RE.match(s):
            hk = _heading_key(s)
            if hk is not None:
                out.append(hk)
    return out


def _classify_change(entry: dict[str, object]) -> tuple[str, bool]:
    ctype = str(entry["type"])
    if _is_heading_entry(entry):
        return ("format_only" if ctype == "changed" else ctype), False
    if ctype == "changed":
        before_str, after_str = str(entry["before"]), str(entry["after"])
        b_hks, a_hks = _standalone_heading_keys(before_str), _standalone_heading_keys(after_str)
        if not (b_hks and a_hks and b_hks != a_hks) and _norm_format_tokens(before_str) == _norm_format_tokens(after_str):
            return "format_only", True
    return ctype, True


def _plain_html(text: str) -> str:
    words, seps = _tokenize_words(text)
    return _join_span(words, seps, 0, len(words), None)


def _build_diff_html(
    name_text: str,
    chat_lang: str,
    entries: list[dict[str, object]],
    facts_map: dict[str, dict[str, object]],
    gaps: list[dict[str, object]] | None = None,
) -> str:
    L = DIFF_LABELS[chat_lang]
    counts = {t: 0 for t in STAT_TYPES}
    classified: list[tuple[dict[str, object], str]] = []
    for entry in entries:
        disp_type, counted = _classify_change(entry)
        if counted:
            counts[disp_type] += 1
        classified.append((entry, disp_type))

    gaps_by_fact: dict[str, list[dict[str, object]]] = {}
    for g in gaps or []:
        if isinstance(g, dict) and _is_nonempty_str(g.get("question")) and isinstance(g.get("fact_ids"), list):
            for gfid in g["fact_ids"]:
                gaps_by_fact.setdefault(str(gfid), []).append(g)

    sections: dict[str, list[tuple[dict[str, object], str]]] = {}
    removed_entries: list[dict[str, object]] = []
    for entry, disp_type in classified:
        if entry["type"] == "removed":
            removed_entries.append(entry)
        else:
            sections.setdefault(str(entry["section"]).strip(), []).append((entry, disp_type))

    stats_html = "".join(f'<div class="stat"><b>{counts[t]}</b><span>{_esc(L[t])}</span></div>' for t in STAT_TYPES)
    out = [
        f'<!DOCTYPE html>\n<html lang="{_esc(chat_lang)}"><head><meta charset="utf-8">',
        HTML_GENERATOR_META,
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_esc(L['title'])}: {_esc(name_text)}</title><style>{DIFF_CSS}</style></head><body><main>",
        f"<h1>{_esc(L['title'])}: {_esc(name_text)}</h1><p class=\"sub\">{_esc(L['subtitle'])}</p><div class=\"stats\">{stats_html}</div>",
        f'<div class="legend"><b>{_esc(L["legend_intro"])}</b> <del>{_esc(L["legend_del"])}</del> · <ins>{_esc(L["legend_ins"])}</ins></div>',
    ]
    for sec_name, sec_entries in sections.items():
        out.append(f"<section><h2>{_esc(sec_name)}</h2>")
        for e, disp_type in sec_entries:
            before_str, after_str = str(e["before"]), str(e["after"])
            if disp_type == "changed":
                b_html, a_html = _word_diff_html(before_str, after_str)
            elif disp_type == "added":
                b_html = f'<span class="empty">{_esc(L["empty_before"])}</span>'
                a_w, a_s = _tokenize_words(after_str)
                a_html = _join_span(a_w, a_s, 0, len(a_w), "ins")
            else:
                b_html, a_html = _plain_html(before_str), _plain_html(after_str)
            out.append(
                f'<article class="entry"><div class="ehdr"><span class="badge">{_esc(L[disp_type])}</span></div>'
                f'<div class="pair"><div class="pane"><span class="plbl">{_esc(L["before"])}</span><div>{b_html}</div></div>'
                f'<div class="pane"><span class="plbl">{_esc(L["after"])}</span><div>{a_html}</div></div></div>'
            )
            if _is_nonempty_str(e.get("reason")):
                out.append(f'<p class="meta"><b>{_esc(L["reason"])}:</b> {_esc(e["reason"])}</p>')
            user_quotes: list[tuple[str, str]] = []
            file_quotes: list[tuple[str, str]] = []
            for fid in e.get("fact_ids") or []:  # type: ignore[union-attr]
                f = facts_map.get(str(fid))
                if not f or not _is_nonempty_str(f.get("quote")):
                    continue
                q = str(f["quote"])
                if f.get("source") == "user":
                    cands = gaps_by_fact.get(str(fid), [])
                    mgap = next(
                        (g for g in cands if str(g.get("answer") or "").strip() == q.strip()),
                        next((g for g in cands if g.get("status") in ("answered", "declined")), cands[0] if cands else None),
                    )
                    ctx = str(mgap["question"]).strip() if mgap is not None else str(f.get("text") or e.get("after") or fid).strip()
                    pair = (ctx, q)
                    if pair not in user_quotes:
                        user_quotes.append(pair)
                elif f.get("source") == "file":
                    pair = (str(f.get("file") or ""), q)
                    if pair not in file_quotes:
                        file_quotes.append(pair)
            if user_quotes:
                out.append(
                    f'<div class="meta"><b>{_esc(L["user_source"])}:</b>'
                    + "".join(
                        (f'<blockquote><b>{_esc(ctx)}{"" if ctx.endswith(("?", ":")) else ":"}</b> “{_esc(q)}”</blockquote>'
                         if ctx.casefold() != q.strip().casefold() else f"<blockquote>“{_esc(q)}”</blockquote>")
                        for ctx, q in user_quotes
                    )
                    + "</div>"
                )
            if file_quotes:
                out.append(
                    f'<div class="meta"><b>{_esc(L["file_source"])}:</b>'
                    + "".join(
                        f'<blockquote><b>{_esc(fn)}:</b> “{_esc(q)}”</blockquote>' if fn else f'<blockquote>“{_esc(q)}”</blockquote>'
                        for fn, q in file_quotes
                    )
                    + "</div>"
                )
            out.append("</article>")
        out.append("</section>")

    if removed_entries:
        out.append(f"<section><h2>{_esc(L['removed_heading'])}</h2>")
        for e in removed_entries:
            r_w, r_s = _tokenize_words(str(e["before"]))
            out.append(
                f'<article class="entry"><div class="ehdr"><span class="badge">{_esc(L["removed"])}</span> <span>{_esc(e["section"])}</span></div>'
                f'<div class="pane"><span class="plbl">{_esc(L["before"])}</span><div>{_join_span(r_w, r_s, 0, len(r_w), "del")}</div></div>'
                f'<p class="meta"><b>{_esc(L["reason"])}:</b> {_esc(e["reason"])}</p></article>'
            )
        out.append("</section>")
    out.append("</main></body></html>\n")
    return "\n".join(out)


def diff(ws: str | os.PathLike[str]) -> list[str]:
    ws_path = Path(ws)
    problems = check(ws_path)
    if ws_path.is_dir() and not os.path.lexists(ws_path / "cv.json"):
        _add(problems, "cv.json", "file is missing; write cv.json before running diff")
    if problems:
        _cleanup_own_outputs(ws_path, "_cv_changes.html")
        return problems

    cfg = json.loads((ws_path / "config.json").read_text(encoding="utf-8"))
    original_text = (ws_path / "original.md").read_text(encoding="utf-8")
    cv_data = json.loads((ws_path / "cv.json").read_text(encoding="utf-8"))
    facts_map = {str(f["id"]): f for f in json.loads((ws_path / "facts.json").read_text(encoding="utf-8")) if isinstance(f, dict) and "id" in f}
    gaps_data = [g for g in json.loads((ws_path / "gaps.json").read_text(encoding="utf-8")) if isinstance(g, dict)]
    name_text = str(cv_data["name"]["text"])
    out_html = ws_path / f"{_name_slug(name_text)}_cv_changes.html"
    entries = _validate_changes(ws_path, original_text, _iter_cv_items(cv_data), facts_map, problems, _active_sections(cv_data))
    if entries is None or problems:
        _cleanup_own_outputs(ws_path, "_cv_changes.html")
        return problems
    if os.path.lexists(out_html) and not _is_marked_output(out_html, _is_own_html):
        _add(problems, out_html.name, f"'{out_html.name}' exists without the cv-polish marker; move or rename it before running diff")
        return problems

    html_doc = _build_diff_html(name_text, str(cfg["chat_language"]), entries, facts_map, gaps_data)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=ws_path, prefix=".tmp_diff_", suffix=".html", delete=False, mode="w", encoding="utf-8") as tf:
            tmp_path = Path(tf.name)
            tf.write(html_doc)
        os.replace(tmp_path, out_html)
    except OSError as exc:
        _add(problems, "diff", f"cannot write HTML diff output ({exc}); check workspace permissions")
        _unlink_quiet(tmp_path)
        _cleanup_own_outputs(ws_path, "_cv_changes.html")
        return problems
    return []


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in ("init", "check", "render", "diff"):
        print("usage: cv.py <init|check|render|diff> <ws>", file=sys.stderr)
        return 1
    cmd, ws = args
    if cmd == "init":
        try:
            init(ws)
        except OSError as exc:
            print(" ".join(f"workspace ({ws}): cannot initialize workspace ({exc}); check the path".splitlines()), file=sys.stderr)
            return 1
        return 0
    problems = {"check": check, "render": render, "diff": diff}[cmd](ws)
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
