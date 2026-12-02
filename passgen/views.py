import json

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import services

# Preserved module-level constants for backward compatibility
MIN_PASSWORD_LENGTH = services.MIN_PASSWORD_LENGTH
MAX_PASSWORD_LENGTH = services.MAX_PASSWORD_LENGTH
MAX_DESIRED_LENGTH = services.MAX_DESIRED_LENGTH
LEET_SUBS = services.LEET_SUBS


def _apply_no_store(response):
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    return response


def _parse_int(val, default, lo, hi):
    try:
        parsed = int(val)
    except (ValueError, TypeError):
        parsed = default
    return max(lo, min(hi, parsed))


def _parse_bool(val, default=False):
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    return str(val).strip().lower() in ("on", "true", "1", "yes")


def _generate_from_params(params: dict):
    mode = str(params.get("mode") or "random").strip().lower()
    if mode not in ("random", "passphrase", "pronounceable", "desired", "pin"):
        mode = "random"

    desired = str(params.get("desired") or "")[:MAX_DESIRED_LENGTH]
    # Backward-compatible: posting "desired" in default mode runs desired fortifier
    if desired and mode == "random":
        mode = "desired"

    length = _parse_int(params.get("length"), 16, MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH)
    include_upper = _parse_bool(params.get("upper"), False)
    include_lower = _parse_bool(params.get("lower"), False)
    include_numbers = _parse_bool(params.get("numbs"), False)
    include_symbols = _parse_bool(params.get("symbols"), False)
    exclude_ambiguous = _parse_bool(params.get("exclude_ambiguous"), False)
    custom_symbols = str(params.get("custom_symbols") or "")[:64]

    word_count = _parse_int(params.get("word_count"), 4, services.MIN_PASSPHRASE_WORDS, services.MAX_PASSPHRASE_WORDS)
    separator = str(params.get("separator") or "hyphen").strip().lower()
    capitalize = _parse_bool(params.get("capitalize"), True)
    include_number = _parse_bool(params.get("include_number"), True)

    syllable_count = _parse_int(
        params.get("syllable_count"),
        4,
        services.MIN_SYLLABLE_COUNT,
        services.MAX_SYLLABLE_COUNT,
    )
    pronounceable_separator = str(
        params.get("pronounceable_separator") or separator or "hyphen"
    ).strip().lower()
    pronounceable_capitalize = _parse_bool(
        params.get("pronounceable_capitalize")
        if "pronounceable_capitalize" in params
        else params.get("capitalize"),
        True,
    )
    pronounceable_number = _parse_bool(
        params.get("pronounceable_number")
        if "pronounceable_number" in params
        else params.get("include_number"),
        True,
    )
    pronounceable_symbol = _parse_bool(
        params.get("pronounceable_symbol")
        if "pronounceable_symbol" in params
        else params.get("include_symbol"),
        True,
    )

    pin_length = _parse_int(params.get("pin_length"), 6, services.MIN_PIN_LENGTH, services.MAX_PIN_LENGTH)
    avoid_repeating = _parse_bool(params.get("avoid_repeating"), True)
    batch_count = _parse_int(params.get("batch_count"), 1, 1, services.MAX_BATCH_COUNT)

    passwords = []
    for _ in range(batch_count):
        if mode == "passphrase":
            pw = services.generate_passphrase(
                word_count=word_count,
                separator_key=separator,
                capitalize=capitalize,
                include_number=include_number,
            )
        elif mode == "pronounceable":
            pw = services.generate_pronounceable_password(
                syllable_count=syllable_count,
                separator_key=pronounceable_separator,
                capitalize=pronounceable_capitalize,
                include_number=pronounceable_number,
                include_symbol=pronounceable_symbol,
            )
        elif mode == "pin":
            pw = services.generate_pin(length=pin_length, avoid_repeating=avoid_repeating)
        elif mode == "desired" and desired:
            pw = services.generate_desired_password(
                desired=desired,
                length=length,
                include_upper=include_upper,
                include_lower=include_lower,
                include_numbers=include_numbers,
                include_symbols=include_symbols,
                exclude_ambiguous=exclude_ambiguous,
                custom_symbols=custom_symbols,
            )
        else:
            pw = services.generate_random_password(
                length=length,
                include_upper=include_upper,
                include_lower=include_lower,
                include_numbers=include_numbers,
                include_symbols=include_symbols,
                exclude_ambiguous=exclude_ambiguous,
                custom_symbols=custom_symbols,
            )
        passwords.append(pw)

    primary = passwords[0]
    analysis = services.analyze_password(
        primary,
        mode=mode,
        word_count=word_count if mode == "passphrase" else 0,
        syllable_count=syllable_count if mode == "pronounceable" else 0,
    )
    return {
        "mode": mode,
        "password": primary,
        "passwords": passwords,
        "analysis": analysis,
        "length": length,
        "desired": desired,
        "upper": include_upper,
        "lower": include_lower,
        "numbs": include_numbers,
        "symbols": include_symbols,
        "exclude_ambiguous": exclude_ambiguous,
        "custom_symbols": custom_symbols,
        "word_count": word_count,
        "separator": separator,
        "capitalize": capitalize,
        "include_number": include_number,
        "syllable_count": syllable_count,
        "pronounceable_separator": pronounceable_separator,
        "pronounceable_capitalize": pronounceable_capitalize,
        "pronounceable_number": pronounceable_number,
        "pronounceable_symbol": pronounceable_symbol,
        "pin_length": pin_length,
        "avoid_repeating": avoid_repeating,
    }


@never_cache
def passgen(request):
    context = {
        "mode": "random",
        "password": "",
        "passwords": [],
        "analysis": services.analyze_password(""),
        "desired": "",
        "error_message": "",
        "length": 12,
        "upper": True,
        "lower": True,
        "numbs": True,
        "symbols": True,
        "exclude_ambiguous": False,
        "custom_symbols": services.DEFAULT_SPECIAL_CHARS,
        "word_count": 4,
        "separator": "hyphen",
        "capitalize": True,
        "include_number": True,
        "syllable_count": 4,
        "pronounceable_separator": "hyphen",
        "pronounceable_capitalize": True,
        "pronounceable_number": True,
        "pronounceable_symbol": True,
        "pin_length": 6,
        "avoid_repeating": True,
        "default_special_chars": services.DEFAULT_SPECIAL_CHARS,
        "projectauth_min_length": int(getattr(settings, "PROJECTAUTH_PASSWORD_MIN_LENGTH", 12)),
    }

    if request.method == "POST":
        params = {
            "mode": request.POST.get("mode", "random"),
            "length": request.POST.get("length", 12),
            "upper": request.POST.get("upper") == "on",
            "lower": request.POST.get("lower") == "on",
            "numbs": request.POST.get("numbs") == "on",
            "symbols": request.POST.get("symbols") == "on",
            "exclude_ambiguous": request.POST.get("exclude_ambiguous") == "on",
            "custom_symbols": request.POST.get("custom_symbols", ""),
            "desired": request.POST.get("desired", ""),
            "word_count": request.POST.get("word_count", 4),
            "separator": request.POST.get("separator", "hyphen"),
            "capitalize": request.POST.get("capitalize") == "on",
            "include_number": request.POST.get("include_number") == "on",
            "syllable_count": request.POST.get("syllable_count", 4),
            "pronounceable_separator": request.POST.get("pronounceable_separator", "hyphen"),
            "pronounceable_capitalize": request.POST.get("pronounceable_capitalize") == "on",
            "pronounceable_number": request.POST.get("pronounceable_number") == "on",
            "pronounceable_symbol": request.POST.get("pronounceable_symbol") == "on",
            "pin_length": request.POST.get("pin_length", 6),
            "avoid_repeating": request.POST.get("avoid_repeating") == "on",
            "batch_count": request.POST.get("batch_count", 1),
        }
        try:
            result = _generate_from_params(params)
            context.update(result)
            if not context["custom_symbols"]:
                context["custom_symbols"] = services.DEFAULT_SPECIAL_CHARS
        except ValueError as exc:
            context.update({
                "mode": params["mode"],
                "length": _parse_int(params["length"], 12, MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH),
                "upper": params["upper"],
                "lower": params["lower"],
                "numbs": params["numbs"],
                "symbols": params["symbols"],
                "exclude_ambiguous": params["exclude_ambiguous"],
                "desired": params["desired"][:MAX_DESIRED_LENGTH],
                "error_message": str(exc),
            })

    return _apply_no_store(render(request, "passgen.html", context))


@never_cache
@require_POST
def passgen_api_generate(request):
    """AJAX JSON endpoint for instant password/passphrase/pronounceable/PIN/batch generation."""
    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else {}
        if not isinstance(payload, dict):
            return _apply_no_store(JsonResponse({"success": False, "error": "Invalid JSON object."}, status=400))
    except (ValueError, UnicodeDecodeError):
        return _apply_no_store(JsonResponse({"success": False, "error": "Malformed JSON payload."}, status=400))

    try:
        result = _generate_from_params(payload)
    except ValueError as exc:
        return _apply_no_store(JsonResponse({"success": False, "error": str(exc)}, status=400))

    return _apply_no_store(JsonResponse({
        "success": True,
        "mode": result["mode"],
        "password": result["password"],
        "passwords": result["passwords"],
        "analysis": result["analysis"],
    }))


@never_cache
@require_POST
def passgen_api_qr(request):
    """Generates a transient SVG QR data URI for raw password or Wi-Fi transfer (never logged)."""
    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else {}
        if not isinstance(payload, dict):
            return _apply_no_store(JsonResponse({"success": False, "error": "Invalid JSON object."}, status=400))
    except (ValueError, UnicodeDecodeError):
        return _apply_no_store(JsonResponse({"success": False, "error": "Malformed JSON payload."}, status=400))

    qr_mode = str(payload.get("qr_mode") or "raw").strip().lower()
    if qr_mode not in ("raw", "wifi"):
        qr_mode = "raw"

    try:
        if qr_mode == "wifi":
            qr_payload = services.build_wifi_qr_payload(
                ssid=str(payload.get("ssid") or ""),
                password=str(payload.get("password") or ""),
                security=str(payload.get("security") or "WPA"),
                hidden=_parse_bool(payload.get("hidden"), False),
            )
        else:
            qr_payload = str(payload.get("password") or "")
            if not qr_payload:
                raise ValueError("Generate a password first before creating a QR code.")
        data_uri = services.generate_qr_svg_data_uri(qr_payload)
    except ValueError as exc:
        return _apply_no_store(JsonResponse({"success": False, "error": str(exc)}, status=400))

    return _apply_no_store(JsonResponse({
        "success": True,
        "qr_mode": qr_mode,
        "data_uri": data_uri,
    }))
