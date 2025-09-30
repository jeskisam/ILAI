
# visualizacion_pantalla_optimized.py
# Drop-in compatible with the original visualizacion_pantalla.py.
# Same UX and protocol, lower CPU:
# - Rate-limited serial (avoid repeated open+2s sleeps when device missing).
# - Coalesce EXPANDIR+CONTRAER into a single serial write inside pump/word callbacks.
# - Adaptive pump backs off when onWord events are flowing.
# - Uses time.monotonic() for timers.
# - All public functions and behavior preserved.

import serial
import time
import pyttsx3
import json
import threading
import glob
import sys

# ==========================
#   Serie (apertura perezosa)
# ==========================
puerto = next(iter(glob.glob("/dev/ttyACM*") or glob.glob("/dev/ttyUSB*")),
              "COM4" if sys.platform.startswith("win") else "/dev/ttyACM0")
baudrate = 9600
arduino = None  # se abrirá al primer uso

# Rate limit for failed open attempts (prevents repeated 2s sleeps)
_serial_lock = threading.Lock()
_last_open_attempt = 0.0
_OPEN_RETRY_INTERVAL = 3.0  # seconds

def ensure_serial():
    """Abre el puerto si no está abierto. Devuelve True si está OK (rate-limited)."""
    global arduino, _last_open_attempt
    if arduino and getattr(arduino, "is_open", False):
        return True

    now = time.monotonic()
    if now - _last_open_attempt < _OPEN_RETRY_INTERVAL:
        return False

    with _serial_lock:
        # re-check inside lock
        if arduino and getattr(arduino, "is_open", False):
            return True
        _last_open_attempt = time.monotonic()
        try:
            arduino = serial.Serial(puerto, baudrate, timeout=1)
            time.sleep(2)  # espera a que el Arduino reinicie
            print(f"Arduino: puerto {puerto} abierto.")
            return True
        except Exception as e:
            print(f"⚠️ No se pudo abrir {puerto}: {e}. Reintento en {_OPEN_RETRY_INTERVAL}s.")
            arduino = None
            return False


def close_serial():
    """Cierra el puerto serie si está abierto."""
    global arduino
    try:
        if arduino and getattr(arduino, "is_open", False):
            arduino.flush()
            arduino.close()
            print("Arduino: puerto cerrado.")
    except Exception as e:
        print(f"Error al cerrar el puerto: {e}")
    finally:
        arduino = None


# ==========================
#   Envío de comandos
# ==========================
def _write_bytes(data: bytes):
    """Helper: escribe bytes con flush si el puerto está disponible."""
    try:
        arduino.write(data)
        arduino.flush()
    except Exception as e:
        print(f"Error enviando bytes: {e}")

def enviar_comando(comando: str):
    """Envía un comando de texto (con salto de línea) al Arduino."""
    if not ensure_serial():
        return
    _write_bytes(f"{comando}\n".encode())

def enviar_comandos(*cmds: str):
    """Envía varios comandos en una sola escritura (misma semántica que varias enviar_comando)."""
    if not ensure_serial():
        return
    payload = "".join(f"{c}\n" for c in cmds)
    _write_bytes(payload.encode())


# ==========================
#   Utilidades de color (opcional)
# ==========================
def cargar_colores():
    """
    Carga 3 colores [R,G,B] desde config_colores.json con formato:
    {"colores": [[r,g,b], [r,g,b], [r,g,b]]}
    """
    try:
        with open("config_colores.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        colores = data.get("colores", [])
        if len(colores) < 3:
            print("Info: config_colores.json no tiene 3 colores. Se omitirá el envío.")
            return []
        return [list(map(int, c[:3])) for c in colores[:3]]
    except FileNotFoundError:
        return []
    except Exception as e:
        print(f"Error cargando config_colores.json: {e}")
        return []

def enviar_colores(colores=None, modo="COLORS"):
    """
    Envía colores al Arduino usando el protocolo del sketch:
    - "COLOR,r,g,b"  (uno por uno)
    - "COLORS r,g,b;r,g,b;r,g,b"  (los tres a la vez)  <-- por defecto
    """
    if colores is None:
        colores = cargar_colores()
    if not colores:
        return

    # Normaliza: 3 tríos [0..255]
    colores = [[max(0, min(255, int(c))) for c in trio[:3]] for trio in colores[:3]]
    while len(colores) < 3:
        colores.append([255, 255, 255])

    if modo == "COLOR":
        for r, g, b in colores:
            enviar_comando(f"COLOR,{r},{g},{b}")
            time.sleep(0.02)
    else:
        payload = ";".join(",".join(str(x) for x in (r, g, b)) for r, g, b in colores)
        enviar_comando(f"COLORS {payload}")
    print(f"Colores enviados a Arduino: {colores[:3]}")

# ==========================
#   Estado TTS + Animación
# ==========================
engine = None               # se inyecta desde fuera con set_tts_engine(...)
animacion_activa = False

# IDs de callbacks registrados en el engine
ev_word = None              # 'started-word'
ev_start = None             # 'started-utterance'
ev_end = None               # 'finished-utterance'

# Estado de locución + bomba de pulsos
speaking = False
pump_thread = None

# Antirrebote de pulsos
last_pulse = 0.0
MIN_INTERVAL = 0.08         # segundos entre EXPANDIR/CONTRAER (~12.5 Hz nominal)

# Señal de actividad de onWord para backoff del pump
_last_word_evt = 0.0

def expandir():
    if animacion_activa:
        enviar_comando("EXPANDIR")

def contraer():
    if animacion_activa:
        enviar_comando("CONTRAER")


# ==========================
#   Bomba de pulsos (fallback continuo)
# ==========================
def _pump():
    """Mientras el TTS esté hablando, alterna expandir/contraer a ritmo constante.
       Se vuelve más perezoso si hay eventos onWord recientes (ahorra CPU)."""
    global last_pulse
    while speaking and animacion_activa:
        now = time.monotonic()
        # Backoff si onWord ha pasado recientemente (usa eventos como "reloj")
        recent_word = (now - _last_word_evt) < 0.5
        if now - last_pulse >= MIN_INTERVAL:
            # En un único write para reducir tráfico serie
            enviar_comandos("EXPANDIR", "CONTRAER")
            last_pulse = now
        time.sleep(0.12 if recent_word else 0.04)  # menos chequeos si onWord está activo


# ==========================
#   Callbacks pyttsx3
# ==========================
def onWord(name, location, length):
    """Pulso por palabra (si el driver lo soporta en Linux)."""
    global last_pulse, _last_word_evt
    _last_word_evt = time.monotonic()
    now = _last_word_evt
    if now - last_pulse >= MIN_INTERVAL:
        # En un único write para reducir tráfico serie
        enviar_comandos("EXPANDIR", "CONTRAER")
        last_pulse = now


def onStart(name):
    """Comienza la locución (utterance). Arranca la bomba."""
    global speaking, pump_thread
    speaking = True
    if pump_thread is None or not pump_thread.is_alive():
        pump_thread = threading.Thread(target=_pump, daemon=True)
        pump_thread.start()


def onEnd(name, completed):
    """Termina la locución (utterance). Detiene la bomba."""
    global speaking
    speaking = False


# ==========================
#   API pública
# ==========================
def set_tts_engine(ext_engine):
    """Inyecta el engine de pyttsx3 y limpia conexiones previas."""
    global engine, ev_word, ev_start, ev_end
    engine = ext_engine
    try:
        engine.setProperty("rate", 160)
        engine.setProperty("volume", 1.0)
    except Exception:
        pass
    # Desconecta cualquier callback previo
    for ev in (ev_word, ev_start, ev_end):
        try:
            if engine and ev:
                engine.disconnect(ev)
        except Exception:
            pass
    ev_word = ev_start = ev_end = None


def activar():
    """
    Activa la animación y conecta callbacks de pyttsx3.
    Usa started-utterance/finished-utterance como señal maestra
    y started-word para refuerzo por palabra si existe.
    """
    global animacion_activa, ev_word, ev_start, ev_end
    if engine is None:
        print("⚠️ TTS engine no inicializado. Llama set_tts_engine(engine) antes de activar().")
        return
    # Conectar eventos (best-effort)
    try:
        if ev_start is None:
            ev_start = engine.connect('started-utterance', onStart)
    except Exception as e:
        print(f"(Info) No se pudo conectar 'started-utterance': {e}")
    try:
        if ev_end is None:
            ev_end = engine.connect('finished-utterance', onEnd)
    except Exception as e:
        print(f"(Info) No se pudo conectar 'finished-utterance': {e}")
    try:
        if ev_word is None:
            ev_word = engine.connect('started-word', onWord)
    except Exception as e:
        print(f"(Info) No se pudo conectar 'started-word': {e}")

    animacion_activa = True
    enviar_comando("ACTIVAR")
    # Opcional: enviar colores al activar (si existe config_colores.json)
    try:
        enviar_colores()
    except Exception:
        pass


def desactivar():
    """Desactiva la animación y desconecta callbacks."""
    global animacion_activa, ev_word, ev_start, ev_end, speaking
    animacion_activa = False
    speaking = False
    try:
        if engine:
            for ev in (ev_word, ev_start, ev_end):
                if ev:
                    engine.disconnect(ev)
    except Exception:
        pass
    ev_word = ev_start = ev_end = None
    enviar_comando("DESACTIVAR")


def shutdown_hardware():
    """Cierre ordenado: desactivar + cerrar serie."""
    try:
        desactivar()
    except Exception:
        pass
    close_serial()


# ==========================
#   Test rápido (opcional)
# ==========================
if __name__ == "__main__":
    e = pyttsx3.init()
    set_tts_engine(e)
    activar()
    e.say("Prueba de sincronización en Raspberry Pi. La animación debe expandirse y contraerse mientras hablo.")
    e.runAndWait()
    time.sleep(0.2)
    desactivar()
    shutdown_hardware()
