"""Espelho dos padroes de redacao do guardiao, para hooks FORA do gatekeeper.py.

P11 (painel, ressalva 1): o stop_verifier redigia o transcript com `redact_value`
(feito para valores de config) enquanto o gatekeeper usa SECRET_REDACTION_PATTERNS
(~27 ancoras medidas) — o mesmo texto saia redigido por um gancho e vazado pelo
outro. O gatekeeper e arquivo unico por desenho e nao pode importar daqui; este
modulo e a COPIA, e o teste de espelho (tests/test_live_mirror.py) compara
pattern-a-pattern com a fonte, como o i18n ja faz com _FALLBACK_PT.

GERADO a partir de gatekeeper.SECRET_REDACTION_PATTERNS — nao editar a mao;
regenere alterando a fonte e rodando o teste de espelho.
"""
from __future__ import annotations

import re
from typing import List, Tuple

SECRET_REDACTION_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (re.compile('(Bearer\\s+)[A-Za-z0-9_\\-\\.=/+]{8,}', 34),
     '\\1[REDACTED]'),
    (re.compile('(://[^:/\\s]+:)[^@\\s]+(@)', 32),
     '\\1[REDACTED]\\2'),
    (re.compile('((?:api[_-]?key|secret|token|password|credential|access[_-]?key)["\\\']?\\s*[=:]\\s*["\\\']?)([A-Za-z0-9_\\-/+=]{12,})', 34),
     '\\1[REDACTED]'),
    (re.compile('\\b(?:AKIA|ASIA|AROA|AIDA|APKA|ANPA|ANVA|AGPA)[0-9A-Z]{16}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bxox[a-z]-[A-Za-z0-9%_\\-]{20,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bAIza[A-Za-z0-9_\\-]{30,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bsk-(?:ant|proj|svcacct|admin)-[A-Za-z0-9_\\-]{20,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bsk-[A-Za-z0-9]{32,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bcsk-[A-Za-z0-9]{20,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bsk-or-v1-[A-Za-z0-9]{20,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bgsk_[A-Za-z0-9]{20,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{10,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bwhsec_[A-Za-z0-9]{32,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bgithub_pat_[A-Za-z0-9_]{20,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bgl(?:pat|rt|dt|ptt|cbt|soat|oas|agent|ft|imt)-[A-Za-z0-9_\\-]{16,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b(?:npm|hf)_[A-Za-z0-9]{28,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bPMAK-[A-Za-z0-9]{24,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bdp\\.(?:st|pt|ct|sa|scim|audit)\\.(?:[a-zA-Z0-9_\\-]{2,35}\\.)?[A-Za-z0-9]{40,44}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\bSG\\.[A-Za-z0-9_\\-]{16,32}\\.[A-Za-z0-9_\\-]{32,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b(?:SK|AC)[0-9a-fA-F]{32}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\beyJ[A-Za-z0-9_\\-]{6,}\\.[A-Za-z0-9_\\-]{6,}\\.[A-Za-z0-9_\\-]{6,}', 32),
     '[JWT_REDACTED]'),
    (re.compile('\\bbot\\d{8,12}:[A-Za-z0-9_\\-]{30,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b\\d{8,12}:(?=[A-Za-z0-9_\\-]{30,})(?=[A-Za-z0-9_\\-]*[a-z])(?=[A-Za-z0-9_\\-]*[A-Z])[A-Za-z0-9_\\-]{30,}', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b[0-9a-fA-F]{32}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b(?:sk|pk|rk|ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\\b|\\bATATT[A-Za-z0-9_\\-=]{20,}\\b', 32),
     '[KEY_LIKE_REDACTED]'),
    (re.compile('\\b[A-Za-z0-9+/]{60,}={0,2}\\b', 32),
     '[BASE64_LIKE_REDACTED]'),
    (re.compile('(\\[(?:KEY_LIKE|BASE64_LIKE|JWT)_REDACTED\\])[A-Za-z0-9+/=]{12,}', 32),
     '\\1'),
]


def redact_text(text: str) -> str:
    """Mesma semantica do `redact` do gatekeeper: aplica todos, na mesma ordem."""
    if not text:
        return text
    for pattern, replacement in SECRET_REDACTION_PATTERNS:
        text = pattern.sub(replacement, text)
    return text
