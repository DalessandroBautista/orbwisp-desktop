"""Palabras de voz: activar la escucha («oye OrbWisp»), pausarla y reanudarla.

El reconocedor escribe «OrbWisp» de muchas maneras (orb wisp, orbuisp, or wisp…); se compara con tolerancia."""
import re
import unicodedata
from difflib import SequenceMatcher

BRAND = "orbwisp"
WAKE_S = 25  # después de una charla sigue atento este tiempo sin que repitas la palabra

PHRASES = {
    "es": {
        "wake": ["oye OrbWisp", "hola OrbWisp", "ey OrbWisp", "che OrbWisp", "OrbWisp"],
        "pause": ["pausá la escucha", "pausar la escucha", "dejá de escuchar", "OrbWisp pausa", "OrbWisp dormite"],
        "resume": ["OrbWisp despertate", "OrbWisp despertá", "volvé a escuchar", "retomá la escucha", "OrbWisp activate"],
    },
    "en": {
        "wake": ["hey OrbWisp", "ok OrbWisp", "hi OrbWisp", "hello OrbWisp", "OrbWisp"],
        "pause": ["pause listening", "stop listening", "OrbWisp pause", "OrbWisp sleep"],
        "resume": ["OrbWisp wake up", "resume listening", "start listening", "OrbWisp resume"],
    },
    "pt": {
        "wake": ["ei OrbWisp", "oi OrbWisp", "olá OrbWisp", "OrbWisp"],
        "pause": ["pausar a escuta", "parar de ouvir", "OrbWisp pausa"],
        "resume": ["OrbWisp acorda", "voltar a ouvir", "retomar a escuta"],
    },
    "fr": {
        "wake": ["salut OrbWisp", "hey OrbWisp", "ok OrbWisp", "OrbWisp"],
        "pause": ["mets l'écoute en pause", "arrête d'écouter", "OrbWisp pause"],
        "resume": ["OrbWisp réveille-toi", "reprends l'écoute", "recommence à écouter"],
    },
    "de": {
        "wake": ["hey OrbWisp", "hallo OrbWisp", "OrbWisp"],
        "pause": ["Zuhören pausieren", "hör auf zuzuhören", "OrbWisp Pause"],
        "resume": ["OrbWisp wach auf", "hör wieder zu", "Zuhören fortsetzen"],
    },
    "it": {
        "wake": ["ehi OrbWisp", "ciao OrbWisp", "OrbWisp"],
        "pause": ["metti in pausa l'ascolto", "smetti di ascoltare", "OrbWisp pausa"],
        "resume": ["OrbWisp svegliati", "riprendi l'ascolto", "ricomincia ad ascoltare"],
    },
}


def tokens(text):
    """[(palabra sin acentos ni signos, posición de la palabra original)]"""
    out = []
    for i, word in enumerate(text.split()):
        flat = unicodedata.normalize("NFKD", word.lower())
        flat = "".join(c for c in flat if not unicodedata.combining(c))
        for t in re.findall(r"[^\W_]+", flat):
            out.append((t, i))
    return out


def canon(toks):
    """Une «orb wisp» y lleva cualquier variante parecida a «orbwisp»."""
    out, i = [], 0
    while i < len(toks):
        word, at = toks[i]
        pair = toks[i + 1][0] if i + 1 < len(toks) else ""
        if (pair and len(word) <= 4 and SequenceMatcher(None, pair, BRAND).ratio() < 0.75
                and SequenceMatcher(None, word + pair, BRAND).ratio() >= 0.8):
            out.append((BRAND, toks[i + 1][1]))
            i += 2
        elif len(word) >= 4 and SequenceMatcher(None, word, BRAND).ratio() >= 0.75:
            out.append((BRAND, at))
            i += 1
        else:
            out.append((word, at))
            i += 1
    return out


def prepare(phrases):
    return [[t for t, _ in canon(tokens(p))] for p in phrases if p.strip()]


def words(language, custom=None):
    """Frases de este idioma (o inglés) más las que cada uno agregó en su configuración."""
    table = PHRASES.get(language, PHRASES["en"])
    out = {}
    for kind in ("wake", "pause", "resume"):
        extra = [p for p in (custom or {}).get(kind, []) if isinstance(p, str)]
        out[kind] = list(table[kind]) + extra
    return out


def lead(text, phrases, slack=None):
    """Si el texto empieza con alguna frase devuelve lo que sigue (str); si no, None.

    slack: palabras de más que se aceptan después de la frase (None = todas)."""
    toks = canon(tokens(text))
    best = None
    for p in prepare(phrases):
        n = len(p)
        if len(toks) < n or (slack is not None and len(toks) > n + slack):
            continue
        head = [t for t, _ in toks[:n]]
        if head == p or SequenceMatcher(None, " ".join(head), " ".join(p)).ratio() >= 0.86:
            if best is None or n > best[0]:
                best = (n, toks[n - 1][1])
    if best is None:
        return None
    return " ".join(text.split()[best[1] + 1:]).lstrip(" ,.;:!¡¿?-—")


def command(text, phrases):
    """Una orden corta (pausar / reanudar): la frase sola, a lo sumo con dos palabras más."""
    return lead(text, phrases, slack=2) is not None


def call(text, phrases):
    """La palabra de activación: la frase completa o, si el reconocedor perdió el saludo, el nombre en las primeras palabras."""
    rest = lead(text, phrases)
    if rest is not None or not any(BRAND in prepare([p])[0] for p in phrases if prepare([p])):
        return rest
    toks = canon(tokens(text))
    for i, (word, at) in enumerate(toks[:3]):
        if word == BRAND:
            return " ".join(text.split()[at + 1:]).lstrip(" ,.;:!¡¿?-—")
    return None
