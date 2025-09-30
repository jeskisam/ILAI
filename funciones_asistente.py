import speech_recognition as sr
import pyttsx3
import utils as U
from datetime import datetime
from visualizacion_pantalla import *
import threading
import json
import os
import pygame
import time
import soundfile as sf
import librosa
import numpy as np
import re
import sys
import subprocess
import psutil
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
import joblib
from sklearn.svm import SVC, OneClassSVM
from ipc import send_event   



# 1) Inicializar audio de sistema
if not pygame.mixer.get_init():
    pygame.mixer.init()

_PYG_CLOCK = pygame.time.Clock()

# 2) Crear TTS engine (ANTES de cualquier activar/set_tts_engine)
engine = pyttsx3.init()
engine.setProperty('rate', 190)
engine.setProperty('volume', 1.0)

# (opcional) Escoger voz femenina si existe
try:
    voices = engine.getProperty('voices')
    for v in voices:
        n = (v.name or "").lower()
        if "fema" in n or "female" in n:
            engine.setProperty('voice', v.id)
            break
except Exception:
    pass

# 3) Inyectar engine en el módulo de la pantalla/Arduino
set_tts_engine(engine)

# 4) Activar animación (ahora engine ya existe)
activar()

# 5) Enviar colores si hay config
colores = cargar_colores()
if colores:
    enviar_colores(colores)

# Lock para asegurar que engine.runAndWait no sea llamado simultáneamente
engine_lock = threading.Lock()

def shutdown_hardware():
    """
    Desactiva animación/callbacks y cierra el puerto serie del Arduino/TFT.
    Equivale a desactivar() + close_serial(). Deja 1s de colchón para Windows.
    """
    try:
        desactivar()   # desconecta callbacks TTS y envía DESACTIVAR
    except Exception as e:
        print(f"[shutdown_hardware] Error desactivando animación: {e}")
    try:
        close_serial() # cierra el COM si está abierto
    except Exception as e:
        print(f"[shutdown_hardware] Error cerrando puerto serie: {e}")
    time.sleep(1.0)     # colchón para que Windows libere el puerto


def reiniciar_sistema():
    """
    Cierre ordenado de recursos + relanzar el proceso con pequeña espera
    para que Windows libere el puerto serie antes de que el nuevo proceso lo abra.
    """
    
    global engine

    
    # 1) Apaga animación/callbacks y cierra el puerto serie (Arduino)
    try:
        shutdown_hardware()  # desactivar() + cerrar COM (visualizacion_pantalla)
    except Exception as e:
        print(f"Error en shutdown_hardware: {e}")

    # 2) Para el audio de Pygame y su mixer
    try:
        if pygame.mixer.get_init():
            pygame.mixer.music.stop()
            pygame.mixer.quit()
    except Exception as e:
        print(f"Error cerrando pygame.mixer: {e}")

    # 3) Detén TTS
    try:
        engine.stop()
    except Exception:
        pass

    # 4) Cerrar hilos no daemon de forma segura (sin nombres concretos)
    try:
        for t in threading.enumerate():
            if t is threading.current_thread():
                continue
            if getattr(t, "daemon", False):
                continue
            try:
                t.join(timeout=1.0)
            except Exception:
                pass
    except Exception:
        pass

    # 5) Pequeño colchón para liberar recursos del SO
    time.sleep(1.0)

    # 6) Relanzar y salir
    try:
        subprocess.Popen([sys.executable] + sys.argv)
    except Exception as e:
        print(f"Error relanzando el proceso: {e}")

    try:
        sys.exit(0)
    except SystemExit:
        import os
        os._exit(0)

# Flag anti-doble llamada
_apagando = False

def apagar_sistema():
    """
    Apagado limpio + salida dura para evitar el traceback de pyttsx3.
    Úsala cuando el usuario diga 'apágate'.
    """
  
    global _apagando
    if _apagando:
        return
    _apagando = True

 
    # 1) Desengancha callbacks y cierra COM/TFT
    try:
        shutdown_hardware()  # desactivar() + cerrar puerto serie
    except Exception as e:
        print(f"Error en shutdown_hardware: {e}")

    # 2) Para Pygame/mixer
    try:
        if pygame.mixer.get_init():
            pygame.mixer.music.stop()
            pygame.mixer.quit()
    except Exception as e:
        print(f"Error cerrando pygame.mixer: {e}")

    # 3) Detén TTS
    try:
        engine.stop()
    except Exception:
        pass

    # 4) Une hilos no-daemon para que no queden vivos
    try:
        for t in threading.enumerate():
            if t is threading.current_thread():
                continue
            if getattr(t, "daemon", False):
                continue
            try:
                t.join(timeout=1.0)
            except Exception:
                pass
    except Exception:
        pass

    # 5) Pequeña espera y salida dura (evita traceback del hilo de pyttsx3)
    time.sleep(0.3)
    os._exit(0)


# Cuaderno de notas.
notebook = []
selected_colors = None
# Diccionario para convertir números en palabras a enteros
word_to_number = {
    "cero": 0, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
    "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100
}

# Lock para asegurar que engine.runAndWait no sea llamado simultáneamente

def registrar_respuesta_diaria(texto):
    # Función de ejemplo para registrar la respuesta diaria
    with open("respuestas_diarias.txt", "a") as f:
        f.write(texto + "\n")
        
def hablar(texto1, texto2=None):
    send_event("ears_speak_start", {})
    expandir()
    queued = False
    with engine_lock:
        if texto1:
            print("Asistente:", texto1)
            engine.say(texto1)
            registrar_respuesta_diaria(texto1)
            queued = True
        if texto2:
            print("Asistente:", texto2)
            engine.say(texto2)
            registrar_respuesta_diaria(texto2)
            queued = True
        if queued:
            engine.runAndWait()

    # ... (tu memoria de corto plazo aquí, igual que antes)

    contraer()
    send_event("ears_speak_end", {})
    send_event("ears_idle", {})


def seleccionar_voz():
    global engine

    voices = engine.getProperty('voices')
    print("Antes de empezar elige la voz")

    total_voices = len(voices)
    
    # Mostrar todas las voces disponibles
    for i in range(total_voices):
        print(f"Opción {i + 1}. {voices[i].name}")
    
    while True:
        # Solicitar la elección del usuario
        choice_text = input("Escribe el número de la voz que deseas utilizar: ")

        try:
            choice_number = int(choice_text)

            if 1 <= choice_number <= total_voices:
                selected_voice = voices[choice_number - 1]
                engine.setProperty('voice', selected_voice.id)
                print(f"Has elegido la voz: {selected_voice.name}")
                guardar_voz(selected_voice.id)  # Pasar el voice_id aquí
                return  # Salir de la función después de seleccionar la voz
            else:
                print("Número fuera de rango. Por favor, inténtalo de nuevo.")
        except ValueError:
            print("No parece ser un número válido. Inténtalo de nuevo.")

def guardar_voz(voice_id):
    try:
        with open('config_voz.json', 'w') as f:
            json.dump({"voz": voice_id}, f)
        print("Voz guardada correctamente en config_voz.json")
    except Exception as e:
        print(f"Error al guardar la voz: {e}")

def cargar_voz():
    try:
        with open('config_voz.json', 'r') as f:
            data = json.load(f)
            engine.setProperty('voice', data["voz"])
            print("Voz cargada correctamente desde config_voz.json")
    except FileNotFoundError:
        print("Archivo config_voz.json no encontrado. Creando uno nuevo.")
        guardar_voz(engine.getProperty('voice'))
    except Exception as e:
        print(f"Error al cargar la voz: {e}")



# Variable para controlar el tiempo de inactividad
ultima_interaccion = datetime.now()
# Bandera para controlar si quedan preguntas por hacer
preguntas_restantes = True


# Archivo para almacenar las preguntas realizadas
archivo_preguntas_realizadas = 'preguntas_realizadas.txt'



# Definir el directorio de grabaciones
RECORDINGS_DIR = os.path.join(os.path.dirname(__file__), 'grabaciones')

def save_recording(data, filename):
    # Crear el directorio de grabaciones si no existe
    if not os.path.exists(RECORDINGS_DIR):
        os.makedirs(RECORDINGS_DIR)
    # Guardar la grabación
    filepath = os.path.join(RECORDINGS_DIR, filename)
    with open(filepath, 'wb') as f:
        f.write(data)

# Permite elegir micro por variable de entorno (opcional)
MIC_INDEX = int(os.getenv("MIC_INDEX", "-1"))

def grabar_audio_entrenamiento(nombre_usuario: str, numero: int) -> bool:
    """
    Graba ~3.5s usando speech_recognition (PyAudio) y guarda como:
    RECORDINGS_DIR/<nombre_usuario>_<numero>.wav
    Devuelve True si guardó, False si falló (sin tumbar el programa).
    """
    try:
        recognizer = sr.Recognizer()
        # micro por índice si está definido
        mic_kwargs = {"device_index": MIC_INDEX} if MIC_INDEX >= 0 else {}
        with sr.Microphone(sample_rate=16000, **mic_kwargs) as source:
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            print(f"[ENTRENAMIENTO] Grabando 3.5s para {nombre_usuario} (frase {numero})...")
            audio = recognizer.listen(source, timeout=8, phrase_time_limit=3.5)

        # Asegura carpeta destino coherente con entrenadores
        os.makedirs(RECORDINGS_DIR, exist_ok=True)  # RECORDINGS_DIR ya existe en tu módulo
        filename = os.path.join(RECORDINGS_DIR, f"{nombre_usuario}_{numero}.wav")
        with open(filename, "wb") as f:
            f.write(audio.get_wav_data())
        print(f"[ENTRENAMIENTO] Guardado: {filename}")
        return True

    except sr.WaitTimeoutError:
        print("[ENTRENAMIENTO] Nadie habló a tiempo. Saltando esta frase.")
    except Exception as e:
        print(f"[ENTRENAMIENTO] Error grabando: {e}")
    return False


def extraer_caracteristicas(archivo_audio):
    """
    Carga el audio y extrae características MFCC promedio.
    Devuelve un vector de dimensión (13,).
    """
    try:
        y, sr_ = librosa.load(archivo_audio, sr=None)
        mfccs = librosa.feature.mfcc(y=y, sr=sr_, n_mfcc=13)
        return np.mean(mfccs.T, axis=0)
    except Exception as e:
        print(f"Error al procesar {archivo_audio}: {e}")
        return None

def entrenar_modelo_svm():
    """
    Recorre todos los .wav en la carpeta RECORDINGS_DIR,
    extrae sus características y entrena un modelo SVM multiusuario.
    """
    X, y = [], []
    archivos = os.listdir(RECORDINGS_DIR)

    if not archivos:
        hablar("No hay grabaciones en la carpeta. No puedo entrenar mi modelo de voz todavía.")
        return False

    for archivo in archivos:
        if archivo.endswith(".wav"):
            # Ejemplo: "creador_1_0.wav" => "creador" (parte antes del primer "_")
            # Ajusta si lo deseas extraer distinto
            nombre_usuario = archivo.split("_")[0]
            ruta = os.path.join(RECORDINGS_DIR, archivo)
            caracteristicas = extraer_caracteristicas(ruta)
            if caracteristicas is not None:
                X.append(caracteristicas)
                y.append(nombre_usuario)

    X = np.array(X)
    y = np.array(y)

    if len(np.unique(y)) < 2:
        hablar("Error: Se necesitan al menos dos usuarios diferentes para entrenar el modelo SVM.")
        return False

    modelo = make_pipeline(StandardScaler(), SVC(kernel='linear', probability=True))
    modelo.fit(X, y)
    joblib.dump(modelo, "modelo_voz.pkl")
    hablar("Modelo SVM entrenado y guardado correctamente.")
    return True

def _extraer_nombre_de_archivo(archivo):
    # Soporta "Antonio_0_0.wav" y "voz_Antonio_0_0.wav"
    partes = archivo.split("_")
    if len(partes) >= 1 and partes[0].lower() != "voz":
        return partes[0]  # Antonio_...
    if len(partes) >= 2 and partes[0].lower() == "voz":
        return partes[1]  # voz_Antonio_...
    return "desconocido"

def entrenar_modelo_un_usuario(nombre_usuario_objetivo):
    """
    Entrena un modelo OneClassSVM SOLO con las muestras del usuario indicado.
    Guarda el modelo en 'modelo_voz_<nombre>.pkl'.
    """
    X = []
    archivos = [a for a in os.listdir(RECORDINGS_DIR) if a.endswith(".wav")]
    if not archivos:
        hablar("No hay grabaciones en la carpeta. No puedo entrenar mi modelo de voz todavía.")
        return False

    for archivo in archivos:
        nom = _extraer_nombre_de_archivo(archivo)
        if nom.lower() != (nombre_usuario_objetivo or "").lower():
            continue
        ruta = os.path.join(RECORDINGS_DIR, archivo)
        feat = extraer_caracteristicas(ruta)
        if feat is not None:
            X.append(feat)

    if len(X) < 3:
        hablar("Necesito al menos 3 muestras tuyas para entrenar tu huella de voz.")
        return False

    X = np.array(X)
    modelo = make_pipeline(StandardScaler(), OneClassSVM(kernel="rbf", gamma="scale", nu=0.1))
    modelo.fit(X)
    joblib.dump(modelo, f"modelo_voz_{nombre_usuario_objetivo}.pkl")
    hablar(f"Modelo de voz personal entrenado para {nombre_usuario_objetivo}.")
    return True

def autenticar_usuario(umbral=0.7):
    """
    Si existe 'modelo_voz.pkl' (multiusuario SVM), lo usa.
    Si no, intenta 'modelo_voz_<nombre>.pkl' (OneClassSVM) según utils.cargar_nombre_usuario().
    """
    # Grabación breve para prueba
    recognizer = sr.Recognizer()
    hablar("Por favor, habla para autenticarte.")
    with sr.Microphone() as source:
        audio = recognizer.listen(source)

    test_filepath = "voz_test_auth.wav"
    with open(test_filepath, "wb") as f:
        f.write(audio.get_wav_data())

    feat = extraer_caracteristicas(test_filepath)
    if feat is None:
        hablar("No se pudieron extraer características de tu voz.")
        return None

    X = np.array([feat])

    # 1) Intento multiusuario
    if os.path.exists("modelo_voz.pkl"):
        try:
            modelo = joblib.load("modelo_voz.pkl")
            usuario_predicho = modelo.predict(X)[0]
            if hasattr(modelo, "predict_proba"):
                prob_max = np.max(modelo.predict_proba(X)[0])
            else:
                # Por si acaso: usa decision_function si no hay probas
                prob_max = 0.5 + 0.5 * np.tanh(modelo.decision_function(X)[0])
            if prob_max >= umbral:
                hablar(f"Te identifico como: {usuario_predicho}. Confianza aproximada: {prob_max:.2f}")
                return usuario_predicho
            else:
                hablar(f"No se pudo autenticar con suficiente confianza. ({prob_max:.2f})")
                return None
        except Exception:
            pass

    # 2) Intento modelo personal (One-Class)
    try:
        from utils import cargar_nombre_usuario
        nom = cargar_nombre_usuario() or "usuario"
    except Exception:
        nom = "usuario"

    ruta_personal = f"modelo_voz_{nom}.pkl"
    if os.path.exists(ruta_personal):
        try:
            modelo = joblib.load(ruta_personal)
            # OneClassSVM: 1=inlier (aceptado), -1=outlier (rechazado)
            y_pred = modelo.predict(X)[0]
            score = float(modelo.decision_function(X)[0])  # mayor => más similar
            if y_pred == 1:
                hablar(f"Autenticado como {nom}. (score {score:.2f})")
                return nom
            else:
                hablar(f"Voz no coincide con {nom}. (score {score:.2f})")
                return None
        except Exception as e:
            hablar(f"No pude cargar tu modelo personal: {e}")
            return None

    hablar("No existe un modelo de voz entrenado. Debes entrenar el modelo primero.")
    return None



def protocolo_inicio():
    """
    Asistente de primera ejecución:
    - Pide y guarda el nombre del usuario
    - Configura colores y los persiste
    - Guía por 5 frases de entrenamiento de voz (con reintentos)
    - Intenta entrenar modelo multiusuario; si no, entrena modelo personal
    - Marca 'primera_ejecucion' = False y reinicia el sistema
    """
    global selected_colors

    try:
        # 1) Datos base y selección de voz
        nombre_usuario = U.cargar_nombre_usuario()
        nombre_asistente = U.cargar_nombre_asistente()
        seleccionar_voz()

        hablar("Es la primera vez que interactuamos. Ahora te guiaré por la configuración inicial.")

        # 2) Si no hay nombre guardado, solicitarlo por voz hasta capturarlo
        if not nombre_usuario:
            hablar("¿Cómo quieres que me dirija a ti?")
            nombre_usuario = None
            while not nombre_usuario:
                nombre_usuario = transcribir_audio()
                if not nombre_usuario:
                    hablar("No te he entendido. Por favor, repítelo.")
            U.guardar_nombre_usuario(nombre_usuario)
            hablar(f"Encantado de conocerte, {nombre_usuario}.")

            # 3) Configurar colores
            hablar("Vamos a personalizar los colores de mi sistema neurológico.")
            selected_colors = U.elegir_colores()
            U.guardar_colores(selected_colors)
            hablar("Los colores han sido configurados.")

            # 4) Entrenamiento de voz (5 frases)
            hablar(f"Ahora, {nombre_usuario}, repite después de mí algunas frases para mejorar el reconocimiento de tu voz.")
            frases_entrenamiento = [
                f"Bienvenido a la realidad {nombre_asistente}",
                "La inteligencia artificial es el futuro.",
                "Me gusta la tecnología.",
                "La vida es bella.",
                f"Hola {nombre_asistente}, soy tu nuevo guardián.",
            ]

            for i, frase in enumerate(frases_entrenamiento, start=1):
                hablar(f"Repite esta frase: {frase}")
                print("Por favor, repite la frase claramente.")

                # Intentamos grabar hasta 2 veces para esta frase
                intento_ok = False
                for intento in range(2):
                    if grabar_audio_entrenamiento(nombre_usuario, i):
                        intento_ok = True
                        break
                    else:
                        if intento == 0:
                            hablar("No pude capturar esa. Inténtalo una vez más, por favor.")
                if not intento_ok:
                    hablar("No se logró capturar esta frase. Pasamos a la siguiente.")

            # 5) Entrenamiento del modelo de voz
            hablar("Un momento, voy a estudiar tu huella de voz con las grabaciones disponibles...")
            exito_multi = entrenar_modelo_svm()
            if exito_multi:
                hablar(f"Gracias por tu paciencia, {nombre_usuario}. He entrenado un modelo de voz multiusuario con éxito.")
            else:
                hablar("No hay suficientes usuarios distintos. Entrenaré un modelo personal solo con tu voz.")
                exito_personal = entrenar_modelo_un_usuario(nombre_usuario)
                if exito_personal:
                    hablar("Modelo personal entrenado correctamente.")
                else:
                    hablar("No pude entrenar ni el modelo multiusuario ni el personal. Revisa que haya al menos 3 grabaciones tuyas.")

        # 6) Marcar fin de primera ejecución y reiniciar
        estado = cargar_estado2()
        estado["primera_ejecucion"] = False
        guardar_estado2(estado)

        hablar("Reiniciando el sistema para aplicar los cambios.")
        reiniciar_sistema()

    except Exception as e:
        # En caso de error inesperado, no derribamos el proceso en seco
        print(f"[protocolo_inicio] Error inesperado: {e}")
        try:
            hablar("Ha ocurrido un error durante la configuración inicial.")
        except Exception:
            pass
        # Aun así marcamos primera_ejecucion como False para evitar bucles
        try:
            estado = cargar_estado2()
            estado["primera_ejecucion"] = False
            guardar_estado2(estado)
        except Exception:
            pass


# Función para iniciar el asistente y autenticar la voz del usuario
def iniciar_asistente():
    """
    Verifica si el usuario detectado en el reconocimiento facial está registrado en nombre_usuario.json.
    """
    # Ruta del archivo donde se guarda el usuario detectado
    ruta_usuario_detectado = "usuario_detectado.json"
    ruta_nombre_usuario = "nombre_usuario.json"

    # Cargar usuario detectado
    try:
        with open(ruta_usuario_detectado, 'r') as f:
            usuario_detectado = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        usuario_detectado = {"id_usuario": "Desconocido", "nombre_usuario": "Desconocido"}

    # Cargar la base de datos de usuarios registrados
    try:
        with open(ruta_nombre_usuario, 'r') as f:
            usuarios_registrados = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        usuarios_registrados = {}

    # Verificar si el usuario detectado está registrado
    id_detectado = usuario_detectado.get("id_usuario")
    nombre_detectado = usuario_detectado.get("nombre_usuario")

    if id_detectado in usuarios_registrados:
        nombre_usuario = usuarios_registrados[id_detectado]["nombre_usuario"]
        hablar(f"Sistemas iniciados... Hola {nombre_usuario}")
        return True
    else:
        hablar("Lo siento, no te he reconocido. Por favor, inténtalo de nuevo.")
        return False



def cargar_estado2():
    if os.path.exists('estado_asistente.json'):
        with open('estado_asistente.json', 'r') as f:
            return json.load(f)
    return {"primera_ejecucion": True}
def guardar_estado2(estado):
    with open('estado_asistente.json', 'w') as f:
        json.dump(estado, f)
def reproducir_sonido(ruta_archivo):
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        pygame.mixer.music.load(ruta_archivo)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            _PYG_CLOCK.tick(10)
        print("Sonido reproducido correctamente.")
    except Exception as e:
        print(f"Error al reproducir el sonido: {e}")
        
# =========================
#  Auto-selección de micro
# =========================
_AUTO_MIC_INDEX = None  # None = por detectar; -1 = usar 'default' de PortAudio

def _probe_mic(device_index: int) -> bool:
    import speech_recognition as sr
    try:
        ctx = sr.Microphone(sample_rate=16000) if device_index == -1 \
              else sr.Microphone(device_index=device_index, sample_rate=16000)
        with ctx as source:
            sr.Recognizer().adjust_for_ambient_noise(source, duration=0.2)
        return True
    except Exception:
        return False

def _autodetect_mic_index():
    """
    Devuelve:
      -1  -> usar 'default' del sistema (si funciona)
       N  -> índice del primer dispositivo de entrada válido
      None -> no se encontró nada utilizable
    """
    # 1) ¿Funciona el 'default'?
    if _probe_mic(-1):
        return -1

    # 2) Enumerar con PyAudio y probar candidatos con entrada
    try:
        import pyaudio
        p = pyaudio.PyAudio()
        candidates = []
        for i in range(p.get_device_count()):
            info = p.get_device_info_by_index(i)
            if info.get("maxInputChannels", 0) > 0:
                candidates.append((i, info.get("name", "")))
        p.terminate()

        # Prioriza nombres típicos de micros útiles
        prioridad = ["usb", "microphone", "mic", "webcam", "array", "jack"]
        def score(name: str):
            lname = name.lower()
            for k, kw in enumerate(prioridad):
                if kw in lname:
                    return k
            return 999

        candidates.sort(key=lambda x: score(x[1]))
        for idx, _ in candidates:
            if _probe_mic(idx):
                return idx
    except Exception as e:
        print(f"[audio] No se pudo enumerar con PyAudio: {e}")

    return None


def transcribir_audio(prompt=None, timeout=8, phrase_time_limit=5):
    global _AUTO_MIC_INDEX

    if _AUTO_MIC_INDEX is None:
        _AUTO_MIC_INDEX = _autodetect_mic_index()

    dev = None if _AUTO_MIC_INDEX in (None, -1) else _AUTO_MIC_INDEX
    recognizer = sr.Recognizer()
    recognizer.dynamic_energy_threshold = True
    recognizer.energy_threshold = 3000
    recognizer.pause_threshold = 2.0

    # --- CAPTURA ---
    try:
        with sr.Microphone(device_index=dev, sample_rate=16000) as source:
            if prompt:
                print(prompt)

            recognizer.adjust_for_ambient_noise(source, duration=0.6)

            # AVISO: empieza a escuchar (buzzer + orejas)
            
            send_event("ears_listen_start", {})    # <--- orejas

            try:
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
            except sr.WaitTimeoutError:
                # cierre “end” en timeout
                send_event("listening_end", {"reason":"timeout"})
                send_event("ears_listen_end", {"reason":"timeout"})
                send_event("ears_idle", {})
                return None

    except OSError as e:
        print(f"[transcribir_audio] Error con el micro actual: {e}. Reintentando detección...")
        _AUTO_MIC_INDEX = _autodetect_mic_index()
        dev = None if _AUTO_MIC_INDEX in (None, -1) else _AUTO_MIC_INDEX

        try:
            with sr.Microphone(device_index=dev, sample_rate=16000) as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.6)
                
                send_event("ears_listen_start", {"retry": True})
                try:
                    audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
                except sr.WaitTimeoutError:
                    
                    send_event("ears_listen_end", {"reason":"timeout"})
                    send_event("ears_idle", {})
                    return None
        except Exception as e2:
            print(f"[transcribir_audio] Falló el reintento: {e2}")
            send_event("ears_listen_end", {"reason":"retry_fail"})
            send_event("ears_idle", {})
            return None

    except Exception as e:
        print(f"[transcribir_audio] Error inesperado: {e}")
        
        send_event("ears_listen_end", {"reason":"unexpected"})
        send_event("ears_idle", {})
        return None

    # --- RECONOCER ---
    try:
        texto = recognizer.recognize_google(audio, language="es-ES")
        
        send_event("ears_listen_end", {"reason":"ok"})
        send_event("ears_idle", {})
        return (texto or "").lower()
    except sr.UnknownValueError:
       
        send_event("ears_listen_end", {"reason":"ok"})
        send_event("ears_idle", {})
        return None
    except sr.RequestError as e:
        print(f"No se pudo acceder al servicio de reconocimiento de voz: {e}")
        
        send_event("ears_listen_end", {"reason":"service_error"})
        send_event("ears_idle", {})
        return None



def manejar_preferencias(query):
    """
    Maneja la detección de preferencias y responde preguntas relacionadas con ellas.
    """
    # Detectar preferencias
    preferencias_detectadas = U.detectar_preferencias(query)
    if preferencias_detectadas:
        for clave, valor in preferencias_detectadas.items():
            U.actualizar_largo_plazo(clave, valor)
            hablar(f"Recordaré que tu {clave} es {valor}.")
        return True  # Se manejaron preferencias

    # Responder preguntas sobre preferencias utilizando la nueva expresión regular
    match = re.search(rf"(cuál|cual) es mi (\w+) {U.EXPRESION_PALABRAS_CLAVE}\??", query, re.IGNORECASE)
    if match:
        respuesta_preferencias = U.responder_pregunta(query)
        if respuesta_preferencias:
            hablar(respuesta_preferencias)
            return True  # Se respondió una pregunta sobre preferencias

    return False  # No se manejó nada relacionado con preferencias

def manejar_datos_usuario(query):
    """
    Maneja la detección de datos del usuario y responde preguntas relacionadas con ellos.
    """
    query = query.lower().strip()  # Normaliza el texto

    # Detectar y guardar datos del usuario
    datos_detectados = U.detectar_datos_usuario(query)
    if datos_detectados:
        for clave, valor in datos_detectados.items():
            U.actualizar_largo_plazo(clave, valor)
            hablar(f"Recordaré que tu {clave} es {valor}.")
        return True  # Se manejaron datos

    # Responder preguntas relacionadas con los datos almacenados
    match = re.search(rf"{U.EXPRESION_INTERROGATIVAS} es mi {U.EXPRESION_PATRON_CLAVE}\??", query, re.IGNORECASE)
    if match:
        palabra_interrogativa = match.group(1)  # Captura la palabra interrogativa
        categoria = match.group(2).lower()  # Captura la categoría
        print(f"Palabra interrogativa detectada: {palabra_interrogativa}, Categoría detectada: {categoria}")  # Depuración

        # Cargar datos de la memoria
        memoria = U.cargar_memoria()
        preferencias = memoria.get("largo_plazo", {}).get("preferencias", {})
        valor = preferencias.get(categoria)

        if valor:
            hablar(f"Tu {categoria} es {valor}.")
            return True  # Se respondió una pregunta
        else:
            hablar(f"No tengo información sobre tu {categoria}. ¿Me lo dices?")
            return True  # Indica que la consulta fue manejada

    # Si no se detectó nada relevante
    return False  # No se manejó nada relacionado con datos del usuario


# Ruta al archivo modo_registro.json
ruta_modo_registro = "modo_registro.json"

# Función para cargar el estado del modo de registro
def cargar_modo_registro():
    """
    Carga el estado del modo de registro desde el archivo modo_registro.json.
    Si el archivo no existe o está dañado, lo crea con valor False.
    """
    try:
        with open(ruta_modo_registro, 'r') as f:
            datos = json.load(f)
            return datos.get("registro_automatico", False)
    except (FileNotFoundError, json.JSONDecodeError):
        # Si el archivo no existe o está dañado, lo creamos con valor False por defecto
        guardar_modo_registro(False)
        return False

# Función para guardar el estado del modo de registro
def guardar_modo_registro(estado):
    """
    Guarda el estado del modo de registro en el archivo modo_registro.json.
    """
    try:
        with open(ruta_modo_registro, 'w') as f:
            json.dump({"registro_automatico": estado}, f, indent=4)
        print(f"Modo de registro actualizado a: {estado}")
    except Exception as e:
        print(f"Error al guardar el modo de registro: {e}")

# Función para activar el modo de registro
def activar_modo_registro():
    """
    Cambia el estado del modo de registro a True.
    """
    guardar_modo_registro(True)
    print("Modo de registro activado.")

# Función para desactivar el modo de registro
def desactivar_modo_registro():
    """
    Cambia el estado del modo de registro a False.
    """
    guardar_modo_registro(False)
    print("Modo de registro desactivado.")

def finalizar_reconocimiento_facial():
    """
    Busca y finaliza el proceso de reconocimiento_huellas_faciales.py.
    """
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            # Verificar si el proceso es reconocimiento_huellas_faciales.py
            if proc.info['cmdline'] and "reconocimiento_huellas_faciales.py" in proc.info['cmdline']:
                print(f"Finalizando proceso: {proc.info['cmdline']}")
                os.kill(proc.info['pid'], 9)  # Finalizar el proceso
                print("Proceso finalizado con éxito.")
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            pass
