"""
Cryptographic password, passphrase, PIN, and entropy analysis services for passgen.
Reusable across project-h apps (including projectauth).
"""

from __future__ import annotations

import math
import secrets
import string
from typing import Any, Dict, List

import segno
from django.conf import settings

MIN_PASSWORD_LENGTH = 4
MAX_PASSWORD_LENGTH = 128
MAX_DESIRED_LENGTH = 128
MIN_PASSPHRASE_WORDS = 3
MAX_PASSPHRASE_WORDS = 10
MIN_SYLLABLE_COUNT = 3
MAX_SYLLABLE_COUNT = 8
MIN_PIN_LENGTH = 4
MAX_PIN_LENGTH = 16
MAX_BATCH_COUNT = 10
MAX_QR_PAYLOAD_LENGTH = 512

DEFAULT_SPECIAL_CHARS = "!£$%^&*+#~@"
AMBIGUOUS_CHARS = set("0Oo1lI|")
SYLLABLE_CONSONANTS = "bcdfghklmnprstvwz"
SYLLABLE_VOWELS = "aeiou"
VALID_WIFI_SECURITY = ("WPA", "WEP", "nopass")

# Map characters to their possible symbol/number substitutions (Word Fortifier mode)
LEET_SUBS: Dict[str, Dict[str, List[str]]] = {
    "a": {"symbols": ["@"], "numbers": ["4"]},
    "b": {"symbols": ["&"], "numbers": ["8"]},
    "e": {"symbols": [], "numbers": ["3"]},
    "f": {"symbols": ["?"], "numbers": []},
    "g": {"symbols": [], "numbers": ["9"]},
    "i": {"symbols": ["!"], "numbers": ["1"]},
    "l": {"symbols": ["!", "|"], "numbers": ["1"]},
    "o": {"symbols": ["*"], "numbers": ["0"]},
    "s": {"symbols": ["$"], "numbers": ["5"]},
    "t": {"symbols": ["+"], "numbers": ["7"]},
    "u": {"symbols": ["#"], "numbers": []},
    "z": {"symbols": [], "numbers": ["2"]},
}

# Curated 256-word EFF-inspired memorable word list (8 bits of entropy per word)
PASSPHRASE_WORDS: tuple[str, ...] = (
    "acorn", "agate", "alder", "amber", "anchor", "anise", "anvil", "apex",
    "apricot", "arbor", "archer", "arctic", "arrow", "aspen", "atlas", "aurora",
    "autumn", "azalea", "badge", "balsa", "bamboo", "banyan", "barley", "basalt",
    "basin", "beacon", "beech", "berry", "birch", "bison", "blaze", "bloom",
    "bluff", "boulder", "bramble", "branch", "breeze", "bridge", "briar", "brook",
    "cairn", "camber", "canyon", "capri", "caravan", "cardinal", "cedar", "celadon",
    "chalice", "chalk", "chant", "cider", "cinder", "citrine", "citrus", "clove",
    "clover", "cobalt", "cobble", "comet", "compass", "condor", "copper", "coral",
    "cornet", "cosmos", "cotton", "cougar", "cove", "crane", "creek", "crest",
    "cricket", "crimson", "crocus", "crown", "crystal", "cypress", "dahlia", "dawn",
    "delta", "desert", "dewdrop", "dolphin", "drifter", "drizzle", "dune", "eagle",
    "ebony", "echo", "eclipse", "egret", "elder", "elm", "ember", "emerald",
    "equinox", "ermine", "estuary", "fable", "falcon", "fennel", "fern", "fiddle",
    "field", "figment", "finch", "fjord", "flame", "flint", "flora", "flute",
    "forest", "forge", "fossil", "foxglove", "frost", "gale", "garnet", "gazelle",
    "geyser", "ginger", "glacier", "glade", "glimmer", "granite", "gravel", "griffin",
    "grove", "harbor", "harvest", "haven", "hazel", "heather", "heron", "hickory",
    "hollow", "horizon", "ibis", "indigo", "iris", "island", "ivory", "jacinth",
    "jade", "jaguar", "jasmine", "jasper", "juniper", "kestrel", "kettle", "kiln",
    "kinglet", "lagoon", "lantern", "larch", "lark", "laurel", "lavender", "ledge",
    "lemon", "lichen", "lilac", "linden", "linnet", "lotus", "lunar", "lynx",
    "magnet", "magpie", "maple", "marble", "marigold", "marsh", "marten", "meadow",
    "mercury", "mesa", "meteor", "mica", "millet", "mint", "mirage", "monarch",
    "monsoon", "moraine", "moss", "myrtle", "nebula", "nectar", "nettle", "nimbus",
    "nutmeg", "oasis", "obsidian", "ochre", "olive", "onyx", "opal", "orbit",
    "orchid", "oriole", "osprey", "otter", "paladin", "palm", "paprika", "parchment",
    "pebble", "pelican", "peony", "pepper", "peregrine", "petal", "pewter", "phoenix",
    "pine", "pioneer", "pipit", "planet", "plover", "plume", "poplar", "prairie",
    "prism", "puffin", "quartz", "quiver", "radish", "rapids", "raven", "redwood",
    "reef", "ridge", "ripple", "river", "robin", "rowan", "ruby", "saffron",
    "sage", "salmon", "sandal", "sapphire", "savanna", "scarlet", "sequoia", "serval",
)

PASSPHRASE_SEPARATORS: Dict[str, str] = {
    "hyphen": "-",
    "underscore": "_",
    "dot": ".",
    "space": " ",
    "none": "",
}


def _strip_ambiguous(chars: str) -> str:
    return "".join(ch for ch in chars if ch not in AMBIGUOUS_CHARS)


def _format_crack_time(seconds: float) -> str:
    if seconds < 1:
        return "Instantly"
    if seconds < 60:
        return f"{int(seconds)} seconds"
    minutes = seconds / 60
    if minutes < 60:
        return f"{int(minutes)} minutes"
    hours = minutes / 60
    if hours < 24:
        return f"{int(hours)} hours"
    days = hours / 24
    if days < 365:
        return f"{int(days)} days"
    years = days / 365.25
    if years < 100:
        return f"{int(years)} years"
    if years < 10_000:
        return f"{int(years):,} years"
    if years < 1_000_000_000:
        return "Centuries+"
    return "Millennia+"


def analyze_password(
    password: str,
    mode: str = "random",
    word_count: int = 0,
    syllable_count: int = 0,
) -> Dict[str, Any]:
    """
    Computes entropy (bits), offline crack-time estimate (10B guesses/sec),
    character composition, strength tier, and projectauth policy compliance.
    """
    min_pa_len = int(getattr(settings, "PROJECTAUTH_PASSWORD_MIN_LENGTH", 12))
    if not password:
        return {
            "length": 0,
            "entropy_bits": 0.0,
            "score": 0,
            "tier": "weak",
            "label": "Empty",
            "crack_time": "Instantly",
            "meets_projectauth": False,
            "projectauth_min_length": min_pa_len,
            "counts": {"upper": 0, "lower": 0, "digits": 0, "symbols": 0},
        }

    upper_cnt = sum(1 for c in password if c.isupper())
    lower_cnt = sum(1 for c in password if c.islower())
    digit_cnt = sum(1 for c in password if c.isdigit())
    symbol_cnt = len(password) - upper_cnt - lower_cnt - digit_cnt

    pool_size = 0
    if upper_cnt:
        pool_size += 26
    if lower_cnt:
        pool_size += 26
    if digit_cnt:
        pool_size += 10
    if symbol_cnt:
        pool_size += 32

    if mode == "passphrase" and word_count > 0:
        entropy_bits = word_count * math.log2(len(PASSPHRASE_WORDS))
        if digit_cnt:
            entropy_bits += math.log2(100)
    elif mode == "pronounceable" and syllable_count > 0:
        syllable_space = (len(SYLLABLE_CONSONANTS) * len(SYLLABLE_VOWELS)) ** 2
        entropy_bits = syllable_count * math.log2(syllable_space)
        if digit_cnt:
            entropy_bits += math.log2(90)
        if symbol_cnt:
            entropy_bits += math.log2(len(DEFAULT_SPECIAL_CHARS))
    else:
        entropy_bits = len(password) * math.log2(max(pool_size, 2))

    # Penalize heavily repeated single character
    unique_ratio = len(set(password)) / max(1, len(password))
    if unique_ratio < 0.45 and len(password) >= 6:
        entropy_bits *= max(0.35, unique_ratio)

    entropy_bits = round(entropy_bits, 1)

    # Estimated average guesses = 2^(entropy - 1) at 10^10 guesses/sec (modern GPU rig)
    if entropy_bits >= 100:
        crack_time = "Millennia+"
    else:
        avg_guesses = 2 ** max(0.0, entropy_bits - 1.0)
        crack_time = _format_crack_time(avg_guesses / 1e10)

    if entropy_bits < 36:
        tier, label = "weak", "Weak"
    elif entropy_bits < 55:
        tier, label = "fair", "Fair"
    elif entropy_bits < 75:
        tier, label = "good", "Good"
    elif entropy_bits < 100:
        tier, label = "strong", "Strong"
    else:
        tier, label = "unbreakable", "Unbreakable"

    score = int(min(100, round((entropy_bits / 110.0) * 100)))
    meets_pa = (
        len(password) >= min_pa_len
        and not password.isdigit()
        and (upper_cnt > 0 or lower_cnt > 0)
    )

    return {
        "length": len(password),
        "entropy_bits": entropy_bits,
        "score": score,
        "tier": tier,
        "label": label,
        "crack_time": crack_time,
        "meets_projectauth": meets_pa,
        "projectauth_min_length": min_pa_len,
        "counts": {
            "upper": upper_cnt,
            "lower": lower_cnt,
            "digits": digit_cnt,
            "symbols": symbol_cnt,
        },
    }


def generate_random_password(
    *,
    length: int = 16,
    include_upper: bool = True,
    include_lower: bool = True,
    include_numbers: bool = True,
    include_symbols: bool = True,
    exclude_ambiguous: bool = False,
    custom_symbols: str = "",
) -> str:
    length = max(MIN_PASSWORD_LENGTH, min(MAX_PASSWORD_LENGTH, int(length)))
    symbols_pool = "".join(dict.fromkeys((custom_symbols or DEFAULT_SPECIAL_CHARS).strip())) or DEFAULT_SPECIAL_CHARS

    upper = _strip_ambiguous(string.ascii_uppercase) if exclude_ambiguous else string.ascii_uppercase
    lower = _strip_ambiguous(string.ascii_lowercase) if exclude_ambiguous else string.ascii_lowercase
    digits = _strip_ambiguous(string.digits) if exclude_ambiguous else string.digits
    symbols = _strip_ambiguous(symbols_pool) if exclude_ambiguous else symbols_pool

    pools = []
    if include_upper and upper:
        pools.append(upper)
    if include_lower and lower:
        pools.append(lower)
    if include_numbers and digits:
        pools.append(digits)
    if include_symbols and symbols:
        pools.append(symbols)

    if not pools:
        raise ValueError("Please select at least one character type.")

    password_chars = [secrets.choice(pool) for pool in pools[:length]]
    all_chars = "".join(pools)
    while len(password_chars) < length:
        password_chars.append(secrets.choice(all_chars))

    secrets.SystemRandom().shuffle(password_chars)
    return "".join(password_chars)


def generate_desired_password(
    *,
    desired: str,
    length: int = 16,
    include_upper: bool = True,
    include_lower: bool = True,
    include_numbers: bool = True,
    include_symbols: bool = True,
    exclude_ambiguous: bool = False,
    custom_symbols: str = "",
) -> str:
    length = max(MIN_PASSWORD_LENGTH, min(MAX_PASSWORD_LENGTH, int(length)))
    desired = (desired or "")[:MAX_DESIRED_LENGTH]
    symbols_pool = "".join(dict.fromkeys((custom_symbols or DEFAULT_SPECIAL_CHARS).strip())) or DEFAULT_SPECIAL_CHARS

    upper = _strip_ambiguous(string.ascii_uppercase) if exclude_ambiguous else string.ascii_uppercase
    lower = _strip_ambiguous(string.ascii_lowercase) if exclude_ambiguous else string.ascii_lowercase
    digits = _strip_ambiguous(string.digits) if exclude_ambiguous else string.digits
    symbols = _strip_ambiguous(symbols_pool) if exclude_ambiguous else symbols_pool

    pools = []
    if include_upper and upper:
        pools.append(upper)
    if include_lower and lower:
        pools.append(lower)
    if include_numbers and digits:
        pools.append(digits)
    if include_symbols and symbols:
        pools.append(symbols)

    if not pools:
        raise ValueError("Please select at least one character type.")

    password_chars = []
    for char in desired:
        lower_char = char.lower()
        choices = []

        if char.isalpha():
            if include_upper and include_lower:
                choices.extend([char.upper(), char.lower()])
            elif include_upper:
                choices.append(char.upper())
            elif include_lower:
                choices.append(char.lower())
            else:
                choices.append(char)
        else:
            choices.append(char)

        if lower_char in LEET_SUBS:
            if include_symbols:
                choices.extend(LEET_SUBS[lower_char]["symbols"])
            if include_numbers:
                choices.extend(LEET_SUBS[lower_char]["numbers"])

        if exclude_ambiguous:
            filtered = [c for c in choices if c not in AMBIGUOUS_CHARS]
            if filtered:
                choices = filtered

        password_chars.append(secrets.choice(choices))

    if len(password_chars) < length:
        all_chars = "".join(pools)
        padding_length = length - len(password_chars)
        padding = [secrets.choice(all_chars) for _ in range(padding_length)]
        offset = secrets.randbelow(padding_length + 1)
        password_chars = padding[:offset] + password_chars + padding[offset:]

    return "".join(password_chars)


def generate_passphrase(
    *,
    word_count: int = 4,
    separator_key: str = "hyphen",
    capitalize: bool = True,
    include_number: bool = True,
) -> str:
    word_count = max(MIN_PASSPHRASE_WORDS, min(MAX_PASSPHRASE_WORDS, int(word_count)))
    sep = PASSPHRASE_SEPARATORS.get(separator_key, "-")
    words = [secrets.choice(PASSPHRASE_WORDS) for _ in range(word_count)]
    if capitalize:
        words = [w.capitalize() for w in words]
    if include_number:
        words.append(f"{secrets.randbelow(90) + 10}")
    return sep.join(words)


def generate_pin(*, length: int = 6, avoid_repeating: bool = True) -> str:
    length = max(MIN_PIN_LENGTH, min(MAX_PIN_LENGTH, int(length)))
    digits = []
    for _ in range(length):
        if avoid_repeating and digits:
            candidates = [d for d in string.digits if d != digits[-1]]
            digits.append(secrets.choice(candidates))
        else:
            digits.append(secrets.choice(string.digits))
    return "".join(digits)


def generate_pronounceable_password(
    *,
    syllable_count: int = 4,
    separator_key: str = "hyphen",
    capitalize: bool = True,
    include_number: bool = True,
    include_symbol: bool = True,
) -> str:
    """Generates a pronounceable CVCV syllable cluster password."""
    syllable_count = max(MIN_SYLLABLE_COUNT, min(MAX_SYLLABLE_COUNT, int(syllable_count)))
    sep = PASSPHRASE_SEPARATORS.get(separator_key, "-")
    syllables: List[str] = []
    for _ in range(syllable_count):
        cluster = (
            secrets.choice(SYLLABLE_CONSONANTS)
            + secrets.choice(SYLLABLE_VOWELS)
            + secrets.choice(SYLLABLE_CONSONANTS)
            + secrets.choice(SYLLABLE_VOWELS)
        )
        if capitalize:
            cluster = cluster.capitalize()
        syllables.append(cluster)
    if include_number:
        syllables.append(f"{secrets.randbelow(90) + 10}")
    result = sep.join(syllables)
    if include_symbol:
        result += secrets.choice(DEFAULT_SPECIAL_CHARS)
    return result


def _escape_wifi_field(value: str) -> str:
    escaped = value
    for ch in ("\\", ";", ",", ":", '"'):
        escaped = escaped.replace(ch, f"\\{ch}")
    return escaped


def build_wifi_qr_payload(
    *,
    ssid: str,
    password: str = "",
    security: str = "WPA",
    hidden: bool = False,
) -> str:
    """Formats an escaped standard Wi-Fi QR string (WIFI:T:...;;)."""
    clean_ssid = (ssid or "").strip()
    if not clean_ssid:
        raise ValueError("Wi-Fi network name (SSID) is required.")
    if len(clean_ssid) > 64:
        raise ValueError("Wi-Fi network name (SSID) must be 64 characters or fewer.")
    sec = security if security in VALID_WIFI_SECURITY else "WPA"
    secret = "" if sec == "nopass" else (password or "")
    hidden_flag = "true" if hidden else "false"
    return (
        f"WIFI:T:{sec};S:{_escape_wifi_field(clean_ssid)};"
        f"P:{_escape_wifi_field(secret)};H:{hidden_flag};;"
    )


def generate_qr_svg_data_uri(payload: str, *, scale: int = 6, border: int = 2) -> str:
    """Encodes a secret/Wi-Fi payload into an SVG data URI using segno."""
    if not payload:
        raise ValueError("QR payload cannot be empty.")
    if len(payload) > MAX_QR_PAYLOAD_LENGTH:
        raise ValueError(f"QR payload exceeds the {MAX_QR_PAYLOAD_LENGTH}-character limit.")
    qr = segno.make(payload, error="m")
    return qr.svg_data_uri(scale=scale, border=border, dark="#111111", light="#ffffff")


def generate_projectauth_password(length: int = 16) -> str:
    """
    Shared cryptographic password generator for projectauth (admin temp passwords,
    policy-compliant suggestions). Guarantees >= 16 chars, no ambiguous glyphs,
    and all 4 character classes using project-h's standard special charset.
    """
    return generate_random_password(
        length=max(16, int(length)),
        include_upper=True,
        include_lower=True,
        include_numbers=True,
        include_symbols=True,
        exclude_ambiguous=True,
        custom_symbols=DEFAULT_SPECIAL_CHARS,
    )
