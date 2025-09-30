# curiosidad.py — v3.1 (optimizada sin cambiar la lógica)
# - Mantiene EXACTAMENTE la API pública y comportamiento de v3: ensure_pool_on_startup,
#   ensure_pool, siguiente_pregunta, ultimo_target, registrar_respuesta_usuario.
# - Optimizaciones:
#   • Regex precompiladas y funciones puras con LRU cache (normalización/tokenizado).
#   • Menos lecturas de memoria/JSON repetidas; early‑exit en ensure_pool.
#   • Dedupe más barato: índice de tokens y poda previa por intersección.
#   • Reutilización de claves conocidas y string para prompts.
#   • Escritura atómica intacta y misma estructura en disco.
#
#   >>> Drop‑in: sustituye tu curiosidad.py por éste.

from __future__ import annotations

import json, re, os, unicodedata, time
from functools import lru_cache
from typing import List, Optional, Dict, Any, Tuple, Set

from llama_integration import consulta_llama
import Diccionario as D
import utils as U

# ------------------------- archivos usados -------------------------
F_PREG = "diccionario_usuario.json"     # {"pendientes":[], "hechas":[]}
F_LOG  = "respuestas_curiosas.jsonl"    # log append-only de respuestas
_LAST_TARGET: Optional[str] = None       # target de la última pregunta servida

# ---------------------- parámetros de funcionamiento ----------------
MIN_POOL = 10          # mínimo garantizado de preguntas pendientes
MAX_PEND = 50          # cap de pendientes
MAX_HECHAS = 400       # tope de historial
SIM_UMBRAL = 0.72      # similitud jaccard para dedupe semántico

# --------------------------- Regex precompiladas ---------------------------
_RE_WS              = re.compile(r"\s+")
_RE_NUM             = re.compile(r"(\d{1,3})")
_RE_DATE            = re.compile(r"\b(\d{1,2}/\d{1,2}/\d{2,4})\b")
_RE_NON_ALNUM_ES    = re.compile(r"[^a-z0-9áéíóúñ ]")
_RE_CODE_FENCE_BOTH = re.compile(r"^```.*?\n|\n```$", re.S)
_RE_JSON_BRACES     = re.compile(r"\{.*?\}", re.S)  # solo como fallback rápido

# ---------------------- catálogo / normalización ----------------------
@lru_cache(maxsize=1)
def _known_keys() -> List[str]:
    keys = list(D.PATRONES_DATOS.keys())
    out, seen = [], set()
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out

@lru_cache(maxsize=1)
def _known_keys_str() -> str:
    return ", ".join(_known_keys()[:60])

@lru_cache(maxsize=8192)
def _strip_accents(s: str) -> str:
    try:
        return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")
    except Exception:
        return s

@lru_cache(maxsize=8192)
def _norm_text(s: str) -> str:
    s = (s or "").strip().lower()
    s = _strip_accents(s)
    s = _RE_WS.sub(" ", s)
    s = s.strip("[]{}() \"'“”‘’")
    return s

def _normalize_value(key: str, val: Any):
    if val is None:
        return None
    if isinstance(val, str):
        s = _norm_text(val)
        if s in {"null", "none", "na", "n/a"}:
            return None
    s = val if isinstance(val, str) else str(val)
    s = s.strip().strip('"').strip("'").strip()
    if key.lower() == "edad":
        m = _RE_NUM.search(s)
        if m:
            n = int(m.group(1))
            if 0 < n < 120:
                return n
    if "fecha" in key.lower():
        m = _RE_DATE.search(s)
        if m:
            return m.group(1)
    return s

# ----------------- Mapeos y helpers de tema/similitud -----------------
_ALIAS = {
    "color": "color favorito",
    "música": "música favorita", "musica": "música favorita",
    "comida": "comida favorita", "comer": "comida favorita", "plato": "comida favorita",
    "película": "película favorita", "pelicula": "película favorita",
    "cine": "película favorita", "peliculas": "película favorita",
    "series": "serie favorita",
    "libro": "libro favorito",
    "deporte": "deporte favorito",
    "ciudad": "ciudad favorita",
    "lugar": "lugar favorito",
    "hobby": "hobby favorito", "pasatiempo": "hobby favorito",
    "nombre": "nombre",
    "edad": "edad",
    "viaje": "viaje"
}

_STOP_ES: Set[str] = {
    "a","al","del","de","la","las","el","los","un","una","unos","unas",
    "y","o","u","que","qué","como","cómo","cual","cuál","cuando","cuándo",
    "donde","dónde","por","para","con","sin","en","mi","tu","su","sus",
    "te","se","me"
}

@lru_cache(maxsize=8192)
def _infer_target_from_text(q: str) -> Optional[str]:
    if not q: return None
    qc = q.lower()
    for k, v in _ALIAS.items():
        if k in qc:
            return v
    if "viaj" in qc:
        return "viaje"
    return None

@lru_cache(maxsize=8192)
def _tokenize(s: str) -> Tuple[str, Tuple[str, ...]]:
    s_norm = _norm_text(s)
    s_clean = _RE_NON_ALNUM_ES.sub(" ", s_norm)
    toks = tuple(t for t in s_clean.split() if t and t not in _STOP_ES)
    return s_norm, toks

def _jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b: return 0.0
    i = len(a & b); u = len(a | b)
    return i / u if u else 0.0

def _sim_ratio(q1: str, q2: str) -> float:
    _, t1 = _tokenize(q1); _, t2 = _tokenize(q2)
    return _jaccard(set(t1), set(t2))

def _canonical_topic(q: str, target: Optional[str]) -> Optional[str]:
    if target:
        return target.strip().lower()
    t = _infer_target_from_text(q)
    return t.strip().lower() if t else None

def _has_value_in_mem(mem: dict, key: Optional[str]) -> bool:
    if not key: return False
    v = mem.get("perfil", {}).get(key)
    return v not in (None, "", [], {})

def _valid_q(q: str) -> bool:
    if not q: return False
    s = q.strip()
    if s in {"{","}","[","]","\"preguntas\": [","\"preguntas\":[","\"preguntas\":"}:
        return False
    if "?" not in s: return False
    if len(s) < 8 or len(s) > 120: return False
    return True

def _strip_code_fences(s: str) -> str:
    return _RE_CODE_FENCE_BOTH.sub("", (s or ""))

# Nota: mantenemos el extractor JSON robusto de v3 (balanceo de llaves)
def _first_json_object(s: str) -> Optional[str]:
    s = _strip_code_fences((s or "")).strip()
    n = len(s)
    i = 0
    while i < n:
        if s[i] == '{' or s[i] == '[':
            open_ch = s[i]
            close_ch = '}' if open_ch == '{' else ']'
            depth, j, in_str, esc = 0, i, False, False
            while j < n:
                ch = s[j]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == '\\':
                        esc = True
                    elif ch == '"':
                        in_str = False
                else:
                    if ch == '"':
                        in_str = True
                    elif ch == open_ch:
                        depth += 1
                    elif ch == close_ch:
                        depth -= 1
                        if depth == 0:
                            block = s[i:j+1]
                            if '"preguntas"' in block or '"q"' in block:
                                return block
                            break
                j += 1
        i += 1
    # Fallback rápido (menos robusto, pero O(1) en tiempo)
    m = _RE_JSON_BRACES.search(s)
    return m.group(0) if m else None

# ----------------- migración esquema antiguo -----------------
def _leer_json(path, default):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return default

def _escribir_json(path, data):
    """Escritura atómica para evitar corrupción (igual que v3)."""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, path)


def _migrar_f_preg_si_hace_falta():
    d = _leer_json(F_PREG, {})
    if isinstance(d, dict) and "preguntas" in d and "historial" in d and "pendientes" not in d:
        nuevo = {"pendientes": [], "hechas": []}
        for q in d.get("preguntas", [])[:10]:
            if isinstance(q, dict) and q.get("texto"):
                nuevo["pendientes"].append({"q": q["texto"], "target": None})
            elif isinstance(q, str):
                nuevo["pendientes"].append({"q": q, "target": None})
        _escribir_json(F_PREG, nuevo)

_migrar_f_preg_si_hace_falta()

# ---- Semillas de arranque (solo preguntas, nunca datos) ----
SEED_QUESTIONS = [
    {"q": "¿Cuál es tu color favorito?", "target": "color favorito"},
    {"q": "¿Qué género musical te acompaña más a menudo?", "target": "música favorita"},
    {"q": "¿Tienes alguna comida favorita que nunca te falla?", "target": "comida favorita"},
    {"q": "¿Qué película podrías ver mil veces sin cansarte?", "target": "película favorita"},
    {"q": "¿Qué serie te ha enganchado últimamente?", "target": "serie favorita"},
    {"q": "¿Hay un libro que recomiendes mucho?", "target": "libro favorito"},
    {"q": "¿Practicas o sigues algún deporte en especial?", "target": "deporte favorito"},
    {"q": "¿Qué hobby te relaja más en tu tiempo libre?", "target": "hobby favorito"},
    {"q": "¿Tienes una ciudad favorita a la que te guste volver?", "target": "ciudad favorita"},
    {"q": "¿Hay algún lugar que te inspire especialmente?", "target": "lugar favorito"},
    {"q": "¿Hay un destino al que te apetezca viajar pronto?", "target": "viaje"},
    {"q": "¿Qué estilo de música te viene mejor para concentrarte?", "target": "música favorita"},
    {"q": "Si hoy cocinas, ¿qué te apetecería preparar?", "target": "comida favorita"},
    {"q": "¿Qué peli te pondrías ahora mismo sin pensar?", "target": "película favorita"},
    {"q": "Cuando desconectas, ¿con qué hobby sueles empezar?", "target": "hobby favorito"},
    {"q": "¿Qué lugar te transmite paz nada más llegar?", "target": "lugar favorito"},
]


def _memoria_segura():
    mem = U.cargar_memoria() if hasattr(U, "cargar_memoria") else {}
    if not isinstance(mem, dict):
        mem = {}
    mem.setdefault("largo_plazo", {})
    mem.setdefault("perfil", {})
    mem.setdefault("historial", [])
    # --- Shim de unificación de memoria: perfil <-> largo_plazo.preferencias ---
    try:
        lp = mem.setdefault("largo_plazo", {})
        pref = lp.setdefault("preferencias", {})
        perfil = mem.setdefault("perfil", {})
        if perfil is not pref:
            if perfil and not pref:
                lp["preferencias"] = perfil
            elif pref and not perfil:
                mem["perfil"] = pref
    except Exception:
        pass
    return mem



    if not isinstance(mem, dict): mem = {}
    mem.setdefault("largo_plazo", {})
    mem.setdefault("perfil", {})
    mem.setdefault("historial", [])
    return mem


def _guardar_mem(mem):
    if hasattr(U, "guardar_memoria"):
        U.guardar_memoria(mem)
    else:
        U.manejar_archivo_json("memoria.json", mem)


def _seed_filtered_by_mem(mem: dict) -> list:
    perfil = (mem or {}).get("perfil", {})
    out = []
    for it in SEED_QUESTIONS:
        tgt = (it.get("target") or "").strip().lower()
        if not tgt:
            continue
        if perfil.get(tgt) in (None, "", [], {}):
            out.append(it)
    return out

# ----------------------------- prompts LLM -----------------------------

def _prompt_preguntas(mem, n=3):
    perfil = mem.get("perfil", {})
    conocidos = [f"- {k}: {v}" for k, v in perfil.items() if len(str(v)) <= 60]
    known_txt = "\n".join(conocidos) if conocidos else "(sin datos)"
    keys_txt = _known_keys_str()
    return (
        "Eres un generador de preguntas EN ESPAÑOL para un robot personal.\n"
        "Objetivo: conocer mejor al usuario. Preguntas NATURALES y breves.\n"
        f"Datos que ya conocemos:\n{known_txt}\n\n"
        f"Genera EXACTAMENTE {n} preguntas NUEVAS. REGLAS:\n"
        "1) Devuelve JSON: {\"preguntas\": [{\"q\":\"¿...?\",\"target\":\"<clave>\"}, ...]}\n"
        "2) 'q' en español, 8–120 caracteres, termina en '?'.\n"
        f"3) 'target' DEBE ser UNA de: [{keys_txt}].\n"
        "4) No repitas datos ya conocidos ni temas ya respondidos.\n"
        "5) SIN texto adicional. SIN Markdown. SIN ```.\n"
    )

# ----------------- generación y dedup -----------------

def _dedupe_y_limpia(bolsa: dict) -> dict:
    """Elimina duplicados de pendientes y todo lo que ya esté en hechas."""
    pend_in = bolsa.get("pendientes", [])
    hechas  = bolsa.get("hechas", [])

    def _as_q(it): return (it.get("q") if isinstance(it, dict) else str(it) if it else "").strip()
    def _as_t(it): 
        if isinstance(it, dict):
            return (it.get("target") or "").strip().lower()
        return _infer_target_from_text(_as_q(it)) or ""

    # set por texto en hechas
    vistos_hechas = {_norm_text(_as_q(h)) for h in hechas if _as_q(h)}
    # set por texto en pend (para dedupe interno)
    nuevos_pend, vistos_pend = [], set()

    for it in pend_in:
        qtxt = _as_q(it)
        if not _valid_q(qtxt):
            continue
        nqt = _norm_text(qtxt)
        if nqt in vistos_hechas:
            continue  # ya fue hecha
        if nqt in vistos_pend:
            continue
        tgt = _as_t(it)
        nuevos_pend.append({"q": qtxt, "target": tgt})
        vistos_pend.add(nqt)

    bolsa["pendientes"] = nuevos_pend[:MAX_PEND]
    return bolsa


def _candidatos_llm(n: int) -> List[Dict[str, Optional[str]]]:
    mem = _memoria_segura()
    raw = consulta_llama(_prompt_preguntas(mem, n=n))
    preguntas: List[Dict[str, Optional[str]]] = []

    js = _first_json_object(raw)
    if js:
        try:
            data = json.loads(js)
            for it in data.get("preguntas", []):
                if isinstance(it, dict) and "q" in it:
                    q = (it.get("q") or "").strip()
                    tgt = (it.get("target") or "").strip() or _infer_target_from_text(q)
                    if _valid_q(q):
                        preguntas.append({"q": q, "target": tgt})
                elif isinstance(it, str):
                    q = it.strip()
                    if _valid_q(q):
                        preguntas.append({"q": q, "target": _infer_target_from_text(q)})
        except Exception:
            pass

    if not preguntas:
        for l in _strip_code_fences(raw).splitlines():
            s = l.strip("-• ").strip()
            if _valid_q(s):
                preguntas.append({"q": s, "target": _infer_target_from_text(s)})
            if len(preguntas) >= n:
                break

    return preguntas[:max(0, n)]


def _build_pend_index(pend: List[Dict[str, Optional[str]]]) -> Tuple[Dict[int, Set[int]], List[Tuple[str, Tuple[str, ...]]]]:
    """Crea un índice simple por primer token para podar comparaciones de similitud."""
    token_index: Dict[int, Set[int]] = {}
    tokenized: List[Tuple[str, Tuple[str, ...]]] = []
    for i, ex in enumerate(pend):
        q = (ex.get("q") or "").strip()
        norm, toks = _tokenize(q)
        tokenized.append((norm, toks))
        if toks:
            h = hash(toks[0])  # bucket por primer token
            token_index.setdefault(h, set()).add(i)
    return token_index, tokenized


def _add_to_pendientes_filtrado(bolsa: dict, candidatos: List[Dict[str, Optional[str]]]) -> int:
    """Añade candidatos a pendientes con filtros (texto, tema, memoria, similitud). Devuelve cuántas añade."""
    mem = _memoria_segura()

    pend = bolsa.get("pendientes", [])
    hechas = bolsa.get("hechas", [])

    def _as_q(it): return (it.get("q") if isinstance(it, dict) else str(it) if it else "").strip()

    # conjuntos existentes
    existentes_txt = {_norm_text(_as_q(i)) for i in (pend + hechas) if _as_q(i)}
    existentes_topics = {_canonical_topic(_as_q(i), i.get("target") if isinstance(i, dict) else None) for i in pend}
    existentes_topics.discard(None)

    # índice para similitud (poda por primer token)
    tok_index, tok_list = _build_pend_index(pend)

    añadidas = 0
    for cand in candidatos:
        qtxt = (cand.get("q") or "").strip()
        tgt  = (cand.get("target") or "").strip() or _infer_target_from_text(qtxt)
        topic = _canonical_topic(qtxt, tgt)
        if not _valid_q(qtxt):
            continue
        if _has_value_in_mem(mem, topic):   # ya conocido
            continue
        nq = _norm_text(qtxt)
        if nq in existentes_txt:            # duplicado exacto
            continue
        if topic and topic in existentes_topics:   # mismo tema ya en pendientes
            continue

        # Poda por tokens compartidos
        _, cand_toks = _tokenize(qtxt)
        maybe: Set[int] = set()
        if cand_toks:
            maybe = tok_index.get(hash(cand_toks[0]), set())
        similar = False
        if maybe:
            cset = set(cand_toks)
            for idx in maybe:
                ex_norm, ex_toks = tok_list[idx]
                if not ex_toks or not (cset & set(ex_toks)):
                    continue
                if _jaccard(cset, set(ex_toks)) >= SIM_UMBRAL:
                    similar = True
                    break
        if similar:
            continue

        # aceptamos
        pend.append({"q": qtxt, "target": topic})
        existentes_txt.add(nq)
        if topic: existentes_topics.add(topic)
        # actualiza índice incrementalmente
        if cand_toks:
            h = hash(cand_toks[0])
            idx_new = len(tok_list)
            tok_list.append((_norm_text(qtxt), cand_toks))
            tok_index.setdefault(h, set()).add(idx_new)
        añadidas += 1
        if len(pend) >= MAX_PEND:
            break

    bolsa["pendientes"] = pend[:MAX_PEND]
    return añadidas

# ----------------- API pública: asegurar pool y servir preguntas -----------------

def ensure_pool_on_startup(target_pending: int = MIN_POOL, max_iters: int = 4):
    """En arranque: limpia duplicados y garantiza >= target_pending (usa semillas y luego LLM)."""
    ensure_pool(min_size=target_pending, refill=target_pending)


def ensure_pool(min_size: int = MIN_POOL, refill: int = MIN_POOL):
    """
    Limpia y rellena para asegurar >= min_size pendientes.
    Estrategia:
      1) Limpia duplicados (y pendientes que ya estén en hechas).
      2) Si faltan X: añade semillas no usadas ni respondidas.
      3) Si siguen faltando Y: pide al LLM Y preguntas y añade filtrando.
    """
    if min_size < 1: min_size = 1

    bolsa = _leer_json(F_PREG, {"pendientes": [], "hechas": []})
    bolsa.setdefault("pendientes", [])
    bolsa.setdefault("hechas", [])

    # 1) limpieza
    bolsa = _dedupe_y_limpia(bolsa)

    # Early exit si ya está cubierto
    if len(bolsa["pendientes"]) >= min_size:
        _escribir_json(F_PREG, bolsa)
        return

    # 2) rellenar con semillas si faltan
    faltan = max(0, min_size - len(bolsa["pendientes"]))
    if faltan > 0:
        mem = _memoria_segura()
        semillas = _seed_filtered_by_mem(mem)

        # filtra semillas que ya estén en pendientes/hechas
        existentes_txt = {_norm_text(p["q"]) for p in bolsa["pendientes"] if p.get("q")}
        existentes_txt |= {_norm_text(h["q"]) for h in bolsa["hechas"] if isinstance(h, dict) and h.get("q")}
        nuevas_seed = []
        for it in semillas:
            qtxt = (it.get("q") or "").strip()
            tgt  = (it.get("target") or "").strip().lower()
            if not _valid_q(qtxt):
                continue
            if _norm_text(qtxt) in existentes_txt:
                continue
            nuevas_seed.append({"q": qtxt, "target": tgt})
            if len(nuevas_seed) >= faltan:
                break
        if nuevas_seed:
            _add_to_pendientes_filtrado(bolsa, nuevas_seed)

    # 3) si aún faltan, generamos con LLM en bloque
    faltan = max(0, min_size - len(bolsa["pendientes"]))
    if faltan > 0:
        cands = _candidatos_llm(faltan * 2)  # pedimos un poco más por si se filtran
        if cands:
            _add_to_pendientes_filtrado(bolsa, cands)

    # 4) guarda
    _escribir_json(F_PREG, bolsa)


def siguiente_pregunta() -> Optional[str]:
    """
    Saca la primera pendiente, la mueve a 'hechas', guarda y repone para mantener el mínimo.
    """
    global _LAST_TARGET
    ensure_pool(min_size=MIN_POOL)

    bolsa = _leer_json(F_PREG, {"pendientes": [], "hechas": []})
    if not bolsa.get("pendientes"):
        # último intento de rellenar
        ensure_pool(min_size=MIN_POOL)
        bolsa = _leer_json(F_PREG, {"pendientes": [], "hechas": []})
        if not bolsa.get("pendientes"):
            return None

    item = bolsa["pendientes"].pop(0)

    # normaliza item
    if isinstance(item, str):
        qtxt = item.strip()
        tgt = _infer_target_from_text(qtxt)
    else:
        qtxt = (item.get("q") or "").strip()
        tgt  = (item.get("target") or "").strip() or _infer_target_from_text(qtxt)

    _LAST_TARGET = (tgt or "").strip().lower()

    # Añadir a hechas evitando duplicado
    if "hechas" not in bolsa: bolsa["hechas"] = []
    nqt = _norm_text(qtxt)
    ya_hecha = any((_norm_text(h.get("q")) == nqt) for h in bolsa["hechas"] if isinstance(h, dict) and h.get("q"))
    if not ya_hecha:
        bolsa["hechas"].append({"q": qtxt, "target": _LAST_TARGET})
        if len(bolsa["hechas"]) > MAX_HECHAS:
            bolsa["hechas"] = bolsa["hechas"][-MAX_HECHAS:]

    _escribir_json(F_PREG, bolsa)

    # repone tras servir
    ensure_pool(min_size=MIN_POOL)

    return qtxt


def ultimo_target() -> Optional[str]:
    return _LAST_TARGET

# ----------------------- extracción / registro -----------------------

def _prompt_extract_target(target: str, respuesta_usuario: str):
    return (
        f"Eres un parser. Extrae SOLO el valor para la clave objetivo \"{target}\".\n"
        "REGLAS: responde ÚNICAMENTE con JSON, sin texto extra ni Markdown.\n"
        f'Formato: {{"{target}": <valor>}}. Si no aparece, devuelve {{"{target}": null}}.\n'
        "Si es numérico (edad), devuelve número.\n\n"
        f"Texto del usuario:\n{respuesta_usuario}\n"
    )


def _prompt_extract_general(respuesta_usuario: str):
    keys_txt = _known_keys_str()
    return (
        "Eres un parser. Detecta y extrae CUALQUIER dato personal estable.\n"
        "REGLAS: responde SOLO con JSON plano (0..3 claves), sin texto extra ni Markdown.\n"
        f"Usa nombres de clave en esta lista cuando apliquen: [{keys_txt}]. Si no, crea una clave clara y corta.\n"
        'Ejemplos: {"edad": 32, "color favorito": "azul"}\n\n'
        f"Texto del usuario:\n{respuesta_usuario}\n"
    )


def _llm_extract_target(target: str, texto: str) -> Dict[str, Any]:
    out = consulta_llama(_prompt_extract_target(target, texto))
    js = _first_json_object(out)
    if not js:
        return {}
    try:
        data = json.loads(js)
        if target in data:
            return {target: _normalize_value(target, data[target])}
    except Exception:
        pass
    return {}


def _llm_extract_general(texto: str) -> Dict[str, Any]:
    out = consulta_llama(_prompt_extract_general(texto))
    js = _first_json_object(out)
    if not js:
        return {}
    try:
        data = json.loads(js)
        result = {}
        for k, v in data.items():
            if isinstance(k, str):
                result[k] = _normalize_value(k, v)
        return result
    except Exception:
        return {}


def _aplica_patrones(texto: str) -> Dict[str, Any]:
    extraidos: Dict[str, Any] = {}
    txt = texto or ""
    for clave, patron in D.PATRONES_DATOS.items():
        try:
            m = re.search(patron, txt, flags=re.I)
            if not m:
                continue
            val = None
            if m.lastindex and m.lastindex >= 1:
                for gi in range(1, m.lastindex + 1):
                    g = m.group(gi)
                    if g and g.strip():
                        val = g.strip()
                        break
                if val is None:
                    val = " ".join([g for g in m.groups() if g]) or m.group(0)
            else:
                val = m.group(0)
            val = _normalize_value(clave, val)
            if val not in (None, ""):
                extraidos[clave] = val
        except Exception:
            continue
    return extraidos


def registrar_respuesta_usuario(texto_usuario: str, target: Optional[str] = None):
    mem = _memoria_segura()
    perfil = mem.setdefault("perfil", {})
    tgt = (target or ultimo_target() or "").strip().lower()
    nuevos: Dict[str, Any] = {}

    if tgt:
        llm = _llm_extract_target(tgt, texto_usuario)
        if llm.get(tgt) not in (None, "", []):
            nuevos.update(llm)
        else:
            rx_all = _aplica_patrones(texto_usuario)
            if tgt in rx_all and rx_all[tgt] not in (None, ""):
                nuevos[tgt] = rx_all[tgt]
            if tgt == "viaje" and "viaje" not in nuevos:
                m = re.search(r"(?:viajar|viaje|ir)\s+(?:a|al|a la|hacia)\s+([a-záéíóúñ\s]+)", texto_usuario, flags=re.I)
                if m:
                    nuevos["viaje"] = _normalize_value("viaje", m.group(1))

    if not nuevos:
        llm_gen = _llm_extract_general(texto_usuario)
        if llm_gen:
            nuevos.update(llm_gen)

    if not nuevos:
        rx_all = _aplica_patrones(texto_usuario)
        if rx_all:
            nuevos.update(rx_all)

    if nuevos:
        nuevos = {k: v for k, v in nuevos.items() if v not in (None, "", [], {})}
        if nuevos:
            perfil.update(nuevos)
            _guardar_mem(mem)

    # Log
    try:
        with open(F_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t":"resp", "texto": texto_usuario, "target": tgt, "nuevos": nuevos}, ensure_ascii=False) + "\n")
    except Exception:
        pass

    return nuevos
