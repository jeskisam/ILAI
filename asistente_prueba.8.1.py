# asistente_prueba.8.py — versión baja latencia y corrección de sintaxis
# Mantiene la MISMA lógica y UX de tu asistente, con ajustes de escucha rápidos.
# Compatible con tus módulos actuales.

import os
import json
import sys
import time
import traceback
from datetime import datetime
import re

import pygame
import speech_recognition as sr

from utils import *
from funciones_asistente import *
from llama_integration import *
import utils as utils_mod
import visualizacion_pantalla
from curiosidad import (
    ensure_pool_on_startup,
    ensure_pool,
    siguiente_pregunta,
    ultimo_target,
    registrar_respuesta_usuario,
)
from ipc import send_event

# ======== Helpers de saludo dinámico (LLaMA) ========
_CACHE_SALUDOS = "cache_saludos.json"

def _leer_cache_saludos():
    data = manejar_archivo_json(_CACHE_SALUDOS) or {}
    return data.get("ultimos", [])

def _guardar_cache_saludos(lista):
    manejar_archivo_json(_CACHE_SALUDOS, {"ultimos": lista[-10:]})

def _tramo_horario(now=None):
    now = (now or datetime.now()).time()
    h = now.hour
    if 6 <= h < 12:   return "mañana"
    if 12 <= h < 21:  return "tarde"
    return "noche"

def _limpiar_una_linea(s: str) -> str:
    if not s: return ""
    s = s.strip().splitlines()[0]
    s = s.strip(" \"'“”‘’")
    s = re.sub(r"[\U00010000-\U0010FFFF]", "", s)  # quita emojis/símbolos fuera BMP
    return s

def generar_saludo_dinamico():
    tramo = _tramo_horario()
    nombre = cargar_nombre_usuario() or ""
    ultimos = _leer_cache_saludos()

    prompt = f"""
Eres el asistente de un robot personal. Escribe UN ÚNICO saludo breve (máximo 12 palabras),
en español de España, adecuado para la {tramo}. Tono cercano, natural y variado.
Opcional: incluye el nombre del usuario si se te proporciona.
No te presentes, no uses emojis, no añadas nada más.

Usuario: {nombre if nombre else "(sin nombre disponible)"}.
Saludo:
""".strip()

    try:
        resp = consulta_llama(prompt)
    except Exception:
        resp = ""
    texto = _limpiar_una_linea(resp)

    if (not texto) or texto.lower().startswith("error de conexión") or len(texto) > 80:
        now = datetime.now().time()
        if datetime.strptime("06:00", "%H:%M").time() <= now < datetime.strptime("12:00", "%H:%M").time():
            texto = "Buenos días"
        elif datetime.strptime("12:00", "%H:%M").time() <= now < datetime.strptime("21:00", "%H:%M").time():
            texto = "Buenas tardes"
        else:
            texto = "Buenas noches"

    if ultimos and texto.lower() == ultimos[-1].lower():
        prompt2 = f"""
Da una variación sinónima del saludo "{texto}" para la {tramo},
una sola frase (≤12 palabras), tono cercano, español de España, sin emojis.
""".strip()
        try:
            alt = _limpiar_una_linea(consulta_llama(prompt2))
            if alt and not alt.lower().startswith("error de conexión"):
                texto = alt
        except Exception:
            pass

    ultimos.append(texto)
    _guardar_cache_saludos(ultimos)
    return texto

# 🧩 Plugins (cargados una sola vez)
try:
    from plugins.plugin_loader import cargar_plugins, despachar
    from plugins.base import Context
except Exception:  # fallback si no hay sistema de plugins
    cargar_plugins = lambda: []
    def despachar(_pl, _q, _ctx): return False
    class Context:
        def __init__(self, **k): pass

# Init mixer como en tu versión (no alteramos UX)
try:
    pygame.mixer.init()
except Exception:
    pass

# ======== Constantes y estado de orejas ========
_TILDE_TBL = str.maketrans("áéíóúÁÉÍÓÚñÑ", "aeiouAEIOUnN")
_CMD_APAGAR    = ("apagate", "apagar", "apaga", "apagado")
_CMD_REINICIAR = ("reiniciate", "reiniciar", "reinicio", "reinicia")
_TRIGGERS_LLM  = ("oye", "dime")

_SPEAKING  = False
_LISTENING = False

def ears_listen_on():
    global _LISTENING
    if not _LISTENING:
        _LISTENING = True
        send_event("ears_listen_start", {})

def ears_listen_off():
    global _LISTENING
    if _LISTENING:
        _LISTENING = False
        send_event("ears_listen_end", {})

def ears_speak_on():
    global _SPEAKING
    if not _SPEAKING:
        _SPEAKING = True
        ears_listen_off()
        send_event("ears_speak_start", {})

def ears_speak_off():
    global _SPEAKING
    if _SPEAKING:
        send_event("speaking_end", {})  # beep al final
        send_event("ears_speak_end", {})
        _SPEAKING = False
    ears_listen_on()

def speak(text: str):
    ears_speak_on()
    try:
        hablar(text)
    finally:
        ears_speak_off()

# ======== Helpers locales ========
_DEF_TBL = _TILDE_TBL

def _sin_tildes(s: str) -> str:
    return s.translate(_DEF_TBL)

def _es_respuesta_corta(txt: str) -> bool:
    s = (txt or "").lower().strip()
    if not s or "?" in s:
        return False
    if len(s) <= 18 and s.count(" ") <= 2:
        return True
    H = (
        "me gusta", "me encant", "prefiero", "no me gusta", "odio",
        "mi color", "mi comida", "mi peli", "mi película", "mi serie", "mi libro",
        "mi ciudad", "quiero viajar a", "viajar a", "ir a",
        "me ha gustado", "me gustaría volver a", "me gustaria volver a",
    )
    return any(h in s for h in H)

def _limpiar_pregunta_llm(q: str) -> str:
    if not q:
        return q
    s = q.strip()
    s = re.sub(r"^```.*?\n|\n```$", "", s, flags=re.S).strip(" \"'“”‘’")
    m = re.search(r'\"q\"\s*:\s*\"([^"]{5,200}?)\"', s)
    if m:
        s = m.group(1)
    if "{" in s and "}" in s and ("q" in s.lower()):
        m2 = re.search(r'¿[^?]{5,200}\?', s)
        if m2:
            s = m2.group(0)
    s = s.replace("\\n", " ").strip()
    s = re.sub(r"\s+", " ", s)
    if "¿" in s and not s.endswith("?"):
        s = s + "?"
    if len(s) > 180:
        m3 = re.search(r'^¿[^?]{5,200}\?', s)
        s = m3.group(0) if m3 else (s[:160].rstrip() + "…")
    return s

def _dedupe_bolsa():
    try:
        path = "diccionario_usuario.json"
        if not os.path.exists(path):
            return
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        pend = data.get("pendientes", []) or []
        hechas = data.get("hechas", []) or []
        def _txt(it):
            if isinstance(it, dict):
                return (it.get("q") or "").strip().lower()
            return str(it or "").strip().lower()
        hechas_set = {_txt(h) for h in hechas if _txt(h)}
        nueva_pend = [p for p in pend if _txt(p) and _txt(p) not in hechas_set]
        if len(nueva_pend) != len(pend):
            data["pendientes"] = nueva_pend[:50]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

# =============================
#            MAIN
# =============================

def main():
    # 1) Carga inicial
    PLUGINS = cargar_plugins()
    print("Cargando voz.");  cargar_voz()
    print("Cargando estado.");  estado = cargar_estado2()
    print("Cargando nombre asistente.");  nombre_asistente = cargar_nombre_asistente()
    print("Cargando nombre usuario.");    nombre_usuario = cargar_nombre_usuario()
    print("Estado cargado:", estado)

    # Curiosidad: reseed si hace falta
    try:
        ensure_pool_on_startup(target_pending=10)
    except Exception as e:
        print("[curiosidad] ensure_pool_on_startup error:", e)

    print("Reproduciendo sonido de inicio.")
    reproducir_sonido("./Sounds/sonido_inicio.mp3")

    print("Saludando.")
    try:
        saludo = generar_saludo_dinamico()
    except Exception:
        now = datetime.now().time()
        if datetime.strptime("06:00", "%H:%M").time() <= now < datetime.strptime("12:00", "%H:%M").time():
            saludo = "Buenos días"
        elif datetime.strptime("12:00", "%H:%M").time() <= now < datetime.strptime("21:00", "%H:%M").time():
            saludo = "Buenas tardes"
        else:
            saludo = "Buenas noches"
    speak(saludo)

    if estado.get("primera_ejecucion", True):
        print("Ejecutando protocolo de inicio.")
        protocolo_inicio()

    # Contexto para plugins
    ctx = Context(
        hablar=speak,
        reiniciar_sistema=reiniciar_sistema,
        apagar_sistema=apagar_sistema,
        reproducir_sonido=reproducir_sonido,
        elegir_colores=utils_mod.elegir_colores,
        guardar_colores=utils_mod.guardar_colores,
        consulta_llama=consulta_llama,
        utils=utils_mod,
    )

    # 2) Reconocimiento: baja latencia
    r = sr.Recognizer()
    # Ajustes de corte por silencio rápidos
    r.pause_threshold = 0.5            # < por defecto
    r.non_speaking_duration = 0.25     # < por defecto
    r.phrase_threshold = 0.1           # arranca antes
    try:
        with sr.Microphone(sample_rate=16000) as src:  # 16 kHz = menos CPU
            r.adjust_for_ambient_noise(src, duration=0.4)
            base_thr = r.energy_threshold
        r.dynamic_energy_threshold = False
        r.energy_threshold = base_thr
    except Exception:
        r.dynamic_energy_threshold = False

    # Ventana de réplica corta tras curiosidad
    esperando_respuesta_hasta = 0.0
    ultima_resp_guardada = ""
    ultima_resp_ts = 0.0

    # 3) Bucle principal
    try:
        with sr.Microphone(sample_rate=16000) as source:
            # Lookups locales calientes
            _manejar_pref   = manejar_preferencias
            _manejar_datos  = manejar_datos_usuario
            _consulta_llama = consulta_llama
            _despachar      = despachar
            _ensure_pool    = ensure_pool
            _sig_llm_trigs  = _TRIGGERS_LLM
            _cmd_apagar     = _CMD_APAGAR
            _cmd_reiniciar  = _CMD_REINICIAR

            while True:
                # refresco nombres por si cambian en caliente
                nombre_usuario   = cargar_nombre_usuario()
                nombre_asistente = cargar_nombre_asistente()
                name_lower = (nombre_asistente or "").lower()

                ears_listen_on()
                try:
                    audio = r.listen(source, timeout=1.0, phrase_time_limit=6)
                except sr.WaitTimeoutError:
                    ears_listen_on();  continue
                finally:
                    ears_listen_off()

                # STT
                try:
                    query = r.recognize_google(audio, language="es-ES")
                except sr.UnknownValueError:
                    ears_listen_on();  continue
                except Exception as e:
                    print("Error de STT:", e)
                    ears_listen_on();  continue

                if not query:
                    ears_listen_on();  continue

                q_lower = query.lower()
                q_nt = _sin_tildes(q_lower)

                # 1) Ventana de réplica corta (no obliga a decir el nombre)
                if time.time() < esperando_respuesta_hasta and _es_respuesta_corta(q_lower) and ultimo_target() is not None:
                    norm = q_lower.strip()
                    if not (norm == ultima_resp_guardada and (time.time() - ultima_resp_ts) < 3):
                        try:
                            registrar_respuesta_usuario(norm, target=ultimo_target())
                            speak("¡Anotado!")
                            _ensure_pool(min_size=10, refill=10)
                            _dedupe_bolsa()
                            ultima_resp_guardada = norm
                            ultima_resp_ts = time.time()
                        except Exception as e:
                            print("[curiosidad] error registrando réplica:", e)
                            speak("He tenido un problema guardando eso, pero seguimos.")
                    esperando_respuesta_hasta = 0.0
                    ears_listen_on();  continue

                # 2) Gating por nombre (tu regla)
                if name_lower not in q_lower:
                    ears_listen_on();  continue

                q_clean = q_lower.replace(name_lower, "", 1).strip()
                if not q_clean:
                    ears_listen_on();  continue

                # 3) Preferencias / datos de usuario
                if _manejar_pref(q_clean):
                    ears_listen_on();  continue
                if _manejar_datos(q_clean):
                    ears_listen_on();  continue

                # 4) Energía
                if any(k in q_nt for k in _cmd_apagar):
                    hablar("Apagando sistemas.")
                    speak(f"Adiós {nombre_usuario}.")
                    desactivar()
                    reproducir_sonido("./Sounds/sonido_apagado.mp3")
                    print("Asistente apagado por comando.")
                    apagar_sistema()
                    break

                if any(k in q_nt for k in _cmd_reiniciar):
                    speak("Reiniciando sistemas...")
                    speak(f"Adiós {nombre_usuario}.")
                    desactivar()
                    reproducir_sonido("./Sounds/sonido_reinicio.mp3")
                    print("Asistente reiniciado por comando.")
                    reiniciar_sistema()
                    break

                # 5) Plugins
                try:
                    if _despachar(PLUGINS, q_clean, ctx):
                        continue
                except Exception as e:
                    print(f"Error al despachar plugins: {e}")

                # 6) Curiosidad
                if any(k in q_nt for k in ("preguntame", "pregúntame", "preguntáme", "curiosidad", "sorprendeme", "sorprend", "que quieres saber", "qué quieres saber")):
                    try:
                        _ensure_pool(min_size=10, refill=10)
                        pregunta_raw = siguiente_pregunta()
                        _dedupe_bolsa()
                    except Exception as e:
                        print("[curiosidad] al obtener pregunta:", e)
                        pregunta_raw = None

                    if not pregunta_raw:
                        speak("Ahora mismo no tengo preguntas. Dime un tema y tiro del hilo.")
                        ears_listen_on();  continue

                    pregunta = _limpiar_pregunta_llm(pregunta_raw)
                    speak(pregunta)

                    respuesta = transcribir_audio(prompt="Te escucho...", timeout=10, phrase_time_limit=7)
                    if respuesta:
                        try:
                            registrar_respuesta_usuario(respuesta, target=ultimo_target())
                            speak("¡Anotado!")
                            _ensure_pool(min_size=10, refill=10)
                            _dedupe_bolsa()
                            ultima_resp_guardada = (respuesta or "").lower().strip()
                            ultima_resp_ts = time.time()
                        except Exception as e:
                            print("[curiosidad] registrando respuesta inmediata:", e)
                            speak("He tenido un problema guardando eso, pero seguimos.")
                        esperando_respuesta_hasta = 0.0  # ya aportó
                    else:
                        speak("Vale, lo dejamos aquí.")
                        esperando_respuesta_hasta = time.time() + 20  # abre ventana de réplica breve

                    ears_listen_on();  continue

                # 7) Fallback a LLaMA
                if any(t in q_clean for t in _sig_llm_trigs):
                    speak("Procesando la consulta...")
                    try:
                        respuesta_llama = _consulta_llama(q_clean)
                    except Exception as e:
                        respuesta_llama = f"He tenido un problema consultando el LLM: {e}"
                    speak(respuesta_llama)
                    continue

                # 8) Por defecto
                speak("No tengo un módulo para eso todavía. ¿Quieres que lo añada como plugin?")

    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"Error en el bucle principal: {e}")
        try:
            reproducir_sonido("./Sounds/Corto_circuito.mp3")
        except Exception:
            pass
        try:
            speak("¡Aayy! Eso duele, parece que algo no va bien.")
        except Exception:
            pass
    finally:
        sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    except Exception as e:
        print(f"Error en el programa principal: {e}")
        traceback.print_exc()
    finally:
        print("Programa terminado.")
