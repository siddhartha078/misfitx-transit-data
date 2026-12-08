"""Shared helpers for the misfitx's transit data packs.

phon() and bkey() must match lib/data/phon.dart and lib/data/tt.dart in the app.
"""
import gzip
import hashlib
import json
import os
import re

# ------------------------------------------------------------------ phonetic key
# Folds Indian-English spelling variants: secundrabad = secunderabad, vijaywada = vijayawada,
# qazipet = kazipet. Vowels after the first letter are dropped, repeats collapsed.
_PAIRS = [('ph', 'f'), ('bh', 'b'), ('dh', 'd'), ('th', 't'), ('kh', 'k'), ('gh', 'g'), ('jh', 'j'),
          ('sh', 's'), ('ch', 'C'), ('ck', 'k'), ('c', 'k'), ('C', 'c'), ('q', 'k'), ('x', 'ks'),
          ('w', 'v'), ('z', 'j'), ('y', 'i')]


def phon(s: str) -> str:
    s = re.sub(r'[^a-z]', '', (s or '').lower())
    for a, b in _PAIRS:
        s = s.replace(a, b)
    if not s:
        return ''
    out = s[0]
    for ch in s[1:]:
        if ch in 'aeiouh':
            continue
        if out[-1] != ch:
            out += ch
    return out


def phon_words(s: str) -> str:
    """Phonetic key of every word, space separated (for an FTS column)."""
    return ' '.join(p for p in (phon(w) for w in re.split(r'[^A-Za-z]+', s or '')) if len(p) >= 2)


# ------------------------------------------------------------------ bus stop keys
_BALIAS = [('HANUMAKONDA', 'HANAMKONDA'), ('HANMAKONDA', 'HANAMKONDA'), ('HANAMAKONDA', 'HANAMKONDA'),
           ('SECUNDRABAD', 'SECUNDERABAD'), ('JUBILEEBUSSTATION', 'JBS'), ('MAHATMAGANDHIBUSSTATION', 'MGBS'),
           ('KARIMNAGARAM', 'KARIMNAGAR')]


def bbase(n: str) -> str:
    """Drop the 'twd X' (towards) suffix TGSRTC adds to stop names."""
    return re.split(r'\s+twd\s+', n or '', flags=re.I)[0].strip()


def bkey(n: str) -> str:
    k = re.sub(r'[^A-Z]', '', bbase(n).upper())
    for a, b in _BALIAS:
        k = k.replace(a, b)
    return k


# ------------------------------------------------------------------ Telugu → Latin (for matching English queries)
_V = {'అ': 'a', 'ఆ': 'aa', 'ఇ': 'i', 'ఈ': 'ee', 'ఉ': 'u', 'ఊ': 'oo', 'ఋ': 'ru',
      'ఎ': 'e', 'ఏ': 'e', 'ఐ': 'ai', 'ఒ': 'o', 'ఓ': 'o', 'ఔ': 'au'}
_M = {'ా': 'aa', 'ి': 'i', 'ీ': 'ee', 'ు': 'u', 'ూ': 'oo', 'ృ': 'ru', 'ె': 'e',
      'ే': 'e', 'ై': 'ai', 'ొ': 'o', 'ో': 'o', 'ౌ': 'au'}
_C = {'క': 'k', 'ఖ': 'kh', 'గ': 'g', 'ఘ': 'gh', 'ఙ': 'ng', 'చ': 'ch', 'ఛ': 'chh',
      'జ': 'j', 'ఝ': 'jh', 'ఞ': 'ny', 'ట': 't', 'ఠ': 'th', 'డ': 'd', 'ఢ': 'dh',
      'ణ': 'n', 'త': 't', 'థ': 'th', 'ద': 'd', 'ధ': 'dh', 'న': 'n', 'ప': 'p',
      'ఫ': 'ph', 'బ': 'b', 'భ': 'bh', 'మ': 'm', 'య': 'y', 'ర': 'r', 'ఱ': 'r',
      'ల': 'l', 'ళ': 'l', 'వ': 'v', 'శ': 'sh', 'ష': 'sh', 'స': 's', 'హ': 'h'}


def te_to_latin(t: str) -> str:
    out, i, n = [], 0, len(t or '')
    while i < n:
        ch = t[i]
        nxt = t[i + 1] if i + 1 < n else ''
        if ch in _C:
            out.append(_C[ch])
            if nxt == '్':
                i += 2
                continue
            if nxt in _M:
                out.append(_M[nxt])
                i += 2
                continue
            out.append('a')
        elif ch in _V:
            out.append(_V[ch])
        elif ch == 'ం':
            out.append('n' if nxt in _C else 'm')
        elif ch == 'ః':
            out.append('h')
        elif ch in '‌‍':
            pass
        else:
            out.append(ch)
        i += 1
    return ''.join(out).lower()


def has_telugu(s: str) -> bool:
    return any('ఀ' <= c <= '౿' for c in s or '')


# ------------------------------------------------------------------ files
def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def gz_write(path: str, data: bytes):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(gzip.compress(data, 9, mtime=0))


def asset(path: str) -> dict:
    return {'file': os.path.basename(path), 'bytes': os.path.getsize(path), 'sha256': sha256(path)}


def slug(name: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


def load_json(p, d=None):
    try:
        with open(p) as f:
            return json.load(f)
    except (OSError, ValueError):
        return d
