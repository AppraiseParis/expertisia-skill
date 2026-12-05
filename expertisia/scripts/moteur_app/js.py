"""Sémantique JavaScript dont dépendent les chiffres du moteur de l'application.

Le moteur résidentiel est porté ligne pour ligne depuis le JavaScript de l'application
(`calculerExpertise` et ses dépendances). Pour rendre les mêmes euros, il faut aussi rendre
les mêmes arrondis et les mêmes lectures de champ que le navigateur : `Math.round` (demi vers
le haut, pas l'arrondi bancaire de Python), `parseFloat` / `parseInt` (lecture du préfixe
numérique d'une chaîne), `Number.prototype.toFixed`, `String(nombre)`, `Date.parse` et le
format `Intl.NumberFormat("fr-FR")`. Chaque fonction ci-dessous en reproduit une.
"""
import calendar
import datetime as dt
import math
import re
from decimal import Decimal, ROUND_HALF_UP

NAN = float("nan")

_RE_FLOAT = re.compile(r"^[\t\n\v\f\r    ﻿]*([+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?))")
_RE_INT = re.compile(r"^\s*([+-]?\d+)")


def est_fini(x):
    """`isFinite(x)` sur un nombre (None compte pour NaN)."""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def vrai(x):
    """Valeur de vérité JavaScript : 0, NaN, "", None et False sont faux."""
    if x is None or x is False:
        return False
    if isinstance(x, float) and math.isnan(x):
        return False
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return x != 0
    if isinstance(x, str):
        return x != ""
    return True


def ou(*valeurs):
    """`a || b || c` : la première valeur vraie, sinon la dernière."""
    for v in valeurs[:-1]:
        if vrai(v):
            return v
    return valeurs[-1]


def parse_float(v):
    """`parseFloat(v)` : lit le préfixe numérique d'une chaîne, NaN sinon."""
    if v is None or isinstance(v, bool):
        return NAN
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, (list, tuple)):
        v = ",".join("" if x is None else str(x) for x in v)
    m = _RE_FLOAT.match(str(v))
    if not m:
        return NAN
    t = m.group(1)
    if t.lstrip("+-") == "Infinity":
        return -math.inf if t.startswith("-") else math.inf
    return float(t)


def parse_int(v):
    """`parseInt(v, 10)` : NaN si aucun chiffre en tête."""
    if v is None or isinstance(v, bool):
        return NAN
    if isinstance(v, float):
        if not math.isfinite(v):
            return NAN
        v = js_str(v)
    m = _RE_INT.match(str(v))
    return float(int(m.group(1))) if m else NAN


def arrondi(x):
    """`Math.round(x)` : demi vers +∞, exact (pas d'erreur sur 0,49999999999999994)."""
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return x
    r = math.floor(x)
    if x - r >= 0.5:
        r += 1
    return int(r)


def to_fixed(x, n):
    """`x.toFixed(n)` : arrondi au plus proche sur la valeur binaire exacte, demi vers le haut."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "NaN"
    d = Decimal(float(x)).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)
    s = f"{d:.{n}f}"
    if s.startswith("-") and float(x) == 0 and not math.copysign(1, float(x)) < 0:
        s = s[1:]
    return s


def js_str(x):
    """`String(x)` pour un nombre : entier sans « .0 », sinon l'écriture la plus courte."""
    if x is None:
        return "undefined"
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        if math.isnan(x):
            return "NaN"
        if math.isinf(x):
            return "Infinity" if x > 0 else "-Infinity"
        if x == int(x) and abs(x) < 1e21:
            return str(int(x))
        s = repr(x)
        if "e" in s:   # 1e-07 → 1e-7, comme JavaScript
            m, e = s.split("e")
            s = f"{m}e{int(e):+d}" if int(e) < 0 else f"{m}e+{int(e)}"
        return s
    return str(x)


def fmt(v, suf=""):
    """`fmt` de l'application : `Intl.NumberFormat("fr-FR", {maximumFractionDigits: 0})` + suffixe.

    Intl arrondit le demi en s'éloignant de zéro et groupe les milliers par une espace fine
    insécable (U+202F)."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    x = float(v)
    n = int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    s = f"{abs(n):,}".replace(",", " ")
    if n < 0 or (n == 0 and x < 0 and math.copysign(1, x) < 0 and x != 0):
        s = "-" + s
    return s + suf


def fmt_e(v):
    """`fmtE` de l'application : montant en euros."""
    return "—" if v is None or (isinstance(v, float) and math.isnan(v)) else fmt(v) + " €"


def date_parse(s):
    """`Date.parse(s)` en millisecondes : « AAAA-MM-JJ » est lu en UTC, comme en JavaScript."""
    if s is None or s == "":
        return NAN
    s = str(s).strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        try:
            d = dt.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=dt.timezone.utc)
        except ValueError:
            return NAN
        return float(calendar.timegm(d.timetuple()) * 1000)
    m = re.match(r"^(\d{4})-(\d{2})$", s)
    if m:
        return date_parse(f"{s}-01")
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return NAN
    if d.tzinfo is None:   # date et heure sans fuseau : heure locale (Paris)
        d = d.replace(tzinfo=PARIS)
    return d.timestamp() * 1000


def _paris():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Paris")
    except Exception:   # pragma: no cover
        return dt.timezone(dt.timedelta(hours=1))


PARIS = _paris()


def date_locale(ms):
    """`new Date(ms)` lu en heure de Paris (getFullYear, getMonth…)."""
    return dt.datetime.fromtimestamp(ms / 1000, tz=PARIS)


def mediane(arr):
    """`medianeArr` de l'application : médiane, moyenne des deux valeurs centrales si le nombre est pair."""
    if not arr:
        return 0
    s = sorted(arr)
    mid = len(s) // 2
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2
