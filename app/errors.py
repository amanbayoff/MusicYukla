"""Xatolarni tushunarli xabarga aylantirish."""
from __future__ import annotations

import socket

from .i18n import t


class UserError(Exception):
    """Foydalanuvchiga to'g'ridan-to'g'ri ko'rsatiladigan xato."""


def _chain(exc: BaseException):
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def error_text(exc: BaseException) -> str:
    return " | ".join(f"{type(e).__name__}: {e}" for e in _chain(exc)).lower()


# YouTube "sekinlashtiring" deydi: kutib, kamroq parallel bilan qayta urinish kerak
_THROTTLE = ("http error 429", "too many requests", "sign in to confirm", "not a bot")
# yt-dlp eskirgan bo'lishi mumkin (YouTube o'zgargan): yangilashni taklif qilish kerak
_OUTDATED = ("sign in to confirm", "nsig", "n challenge", "n-challenge", "signature extraction",
             "http error 403", "403: forbidden", "requested format is not available")


def is_throttle(exc: BaseException) -> bool:
    if isinstance(exc, UserError):
        return False
    text = error_text(exc)
    return any(w in text for w in _THROTTLE)


def is_outdated(exc: BaseException) -> bool:
    if isinstance(exc, UserError):
        return False
    text = error_text(exc)
    return any(w in text for w in _OUTDATED)


def friendly(exc: BaseException) -> str:
    if isinstance(exc, UserError):
        return str(exc)
    text = error_text(exc)

    # "Unable to download webpage: HTTP Error 429" - tarmoq xatosi emas, server javobi
    if "http error 429" in text or "too many requests" in text:
        return t("err_429")
    if "sign in to confirm" in text or "not a bot" in text:
        return t("err_bot")
    if "http error 403" in text:
        return t("err_403")

    net_types = (ConnectionError, socket.timeout, socket.gaierror, TimeoutError)
    try:
        import requests
        net_types += (requests.ConnectionError, requests.Timeout)
    except Exception:
        pass
    if any(isinstance(e, net_types) for e in _chain(exc)) or any(w in text for w in (
            "getaddrinfo", "name resolution", "nodename nor servname", "network is unreachable",
            "connection refused", "connection reset", "connection aborted", "timed out",
            "max retries exceeded", "unable to download webpage", "no route to host",
            "temporary failure", "urlopen error", "remote end closed", "ssl")):
        return t("err_network")
    if "unsupported url" in text:
        return t("err_unsupported")
    if "sign in to confirm" in text or "not a bot" in text:
        return t("err_bot")
    if any(w in text for w in ("login required", "log in", "cookies", "rate-limit reached", "empty media response")):
        return t("err_login")
    if "429" in text or "too many requests" in text:
        return t("err_429")
    if "403" in text or "forbidden" in text:
        return t("err_403")
    if any(w in text for w in ("video unavailable", "private video", "has been removed",
                               "this video is not available", "copyright", "blocked it in your country",
                               "not available in your country")):
        return t("err_unavailable")
    if "age" in text and ("restricted" in text or "confirm your age" in text):
        return t("err_age")
    if "ffmpeg" in text:
        return t("err_ffmpeg")
    if "no space left" in text or "errno 28" in text:
        return t("err_disk")
    if "permission denied" in text or "errno 13" in text or "access is denied" in text:
        return t("err_perm")
    if any(w in text for w in ("server returned http", "http error 5",
                               "keyerror", "invalid response", "server error", "unable to extract")):
        return t("err_youtube")
    msg = str(exc).strip() or type(exc).__name__
    return t("err_unknown", msg=msg[:200])
