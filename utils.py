import random
import json
import os
import re
from Diccionario import *
# Ruta del archivo de memoria y configuraciones
ruta_memoria = "memoria.json"
ruta_nombre_usuario = "nombre_usuario.json"
ruta_nombre_asistente = "config_nombre_asistente.json"  # Nuevo archivo JSON para el nombre del asistente

# Nombres disponibles para el asistente
nombres_disponibles = [
    "Espectro", "Aurora", "Titania", "Eco", 
    "Pandora", "Perseo", "Osiris", "Petra", 
    "Luna", "Artemis", "Conchita"
]

# Función genérica para manejar archivos JSON
def manejar_archivo_json(ruta, datos=None):
    """
    Maneja la lectura y escritura de un archivo JSON.
    Si se proporciona 'datos', escribe en el archivo.
    Si 'datos' es None, lee el archivo.
    """
    try:
        if datos is not None:  # Guardar datos
            with open(ruta, 'w') as f:
                json.dump(datos, f, indent=4)
            return True
        else:  # Leer datos
            if os.path.exists(ruta):
                with open(ruta, 'r') as f:
                    return json.load(f)
            else:
                return None
    except Exception as e:
        print(f"Error manejando el archivo {ruta}: {e}")
        return None

# -------------------------
# Gestión del asistente
# -------------------------

# Elegir y guardar el nombre del asistente
def elegir_nombre_asistente():
    """
    Elige un nombre aleatorio para el asistente, lo guarda en un archivo JSON 
    y también lo almacena en la memoria centralizada.
    """
    nombre_asistente = random.choice(nombres_disponibles)
    
    # Guardar en el archivo específico
    manejar_archivo_json(ruta_nombre_asistente, {"nombre_asistente": nombre_asistente})
    
    # Guardar en la memoria centralizada
    memoria = cargar_memoria()
    memoria["largo_plazo"]["nombre_asistente"] = nombre_asistente
    guardar_memoria(memoria)
    
    return nombre_asistente
# Cargar el nombre del asistente desde archivo JSON
def cargar_nombre_asistente():
    """
    Carga el nombre del asistente desde el archivo específico o desde la memoria centralizada.
    Si no está definido, se elige uno nuevo.
    """
    # Intentar cargar desde el archivo específico
    data = manejar_archivo_json(ruta_nombre_asistente)
    if data and "nombre_asistente" in data:
        return data["nombre_asistente"]
    
    # Intentar cargar desde la memoria centralizada
    memoria = cargar_memoria()
    nombre_asistente = memoria["largo_plazo"].get("nombre_asistente", None)
    if nombre_asistente:
        return nombre_asistente
    
    # Si no existe, elegir y guardar uno nuevo
    return elegir_nombre_asistente()
def guardar_nombre_asistente():
    """
    Guarda el nombre del asistente en un archivo JSON y en la memoria centralizada.
    """
    # Llamada correcta: con paréntesis
    nombre_asistente = cargar_nombre_asistente()

    # Guardar en la memoria centralizada
    memoria = cargar_memoria()
    memoria["largo_plazo"]["nombre_asistente"] = nombre_asistente
    guardar_memoria(memoria)


# -------------------------
# Gestión del usuario
# -------------------------

def guardar_nombre_usuario(nombre):
    """
    Guarda el nombre del usuario en:
      1) El archivo específico nombre_usuario.json, en un formato que cargue cargar_nombre_usuario().
      2) La memoria centralizada (memoria.json).
    """
    # 1) Guardar en nombre_usuario.json en la forma { "usuario": { "nombre_usuario": nombre } }
    #    (cargar_nombre_usuario iterará sobre los items y extraerá "nombre_usuario")
    manejar_archivo_json(
        ruta_nombre_usuario,
        { "usuario": { "nombre_usuario": nombre } }
    )

    # 2) Guardar también en la memoria centralizada
    memoria = cargar_memoria()
    memoria["largo_plazo"]["nombre_usuario"] = nombre
    guardar_memoria(memoria)
# Cargar el nombre del usuario
def cargar_nombre_usuario():
    """
    Carga el nombre del usuario desde el archivo específico en el nuevo formato.
    """
    try:
        # Cargar el archivo JSON
        data = manejar_archivo_json(ruta_nombre_usuario)
        if isinstance(data, dict):
            # Verificar que el archivo tenga al menos un usuario registrado
            for id_usuario, info_usuario in data.items():
                if "nombre_usuario" in info_usuario:
                    return info_usuario["nombre_usuario"]
            print("No se encontró ningún 'nombre_usuario' en el archivo.")
            return None
        else:
            print(f"Formato inesperado en el archivo: {ruta_nombre_usuario}.")
            return None

    except Exception as e:
        print(f"Error al cargar el nombre del usuario: {e}")
        return None

# -------------------------
# Respuestas y utilidades
# -------------------------

# Obtener una respuesta aleatoria
def obtener_respuesta_aleatoria(respuestas):
    if not respuestas:
        return "Lo siento, no tengo una respuesta para eso."
    return random.choice(respuestas)

# Convertir palabras a números (ejemplo: "tres" -> 3)
word_to_number = {
    "cero": 0, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4,
    "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, 
    "diez": 10, "veinte": 20, "treinta": 30, "cuarenta": 40, 
    "cincuenta": 50, "sesenta": 60, "setenta": 70, 
    "ochenta": 80, "noventa": 90, "cien": 100
}

def convert_word_to_number(word):
    return word_to_number.get(word, -1)

def extraer_numero_de_texto(texto):
    palabras = texto.split()
    for palabra in palabras:
        if palabra.isdigit():
            return int(palabra)
        elif palabra in word_to_number:
            return word_to_number[palabra]
    return None

ruta_colores = "config_colores.json"  # Archivo JSON para los colores personalizados

def guardar_colores(colores):
    """
    Guarda una lista de colores en el archivo JSON.
    """
    manejar_archivo_json(ruta_colores, {"colores": colores})
    print("Colores guardados correctamente.")

def cargar_colores():
    """
    Carga la lista de colores desde el archivo JSON.
    Si no existe, devuelve una lista predeterminada.
    """
    default_colors = [
        (255, 69, 0), (255, 140, 0), (255, 165, 0),
        (255, 215, 0), (255, 255, 255)
    ]
    data = manejar_archivo_json(ruta_colores)
    return data.get("colores") if data else default_colors

_rng = random.SystemRandom()  # aleatoriedad de alta calidad

def _dist2_rgb(a, b):
    dr = a[0]-b[0]; dg = a[1]-b[1]; db = a[2]-b[2]
    return dr*dr + dg*dg + db*db


def elegir_colores(colores_disponibles=None, n=3, evitar_repetidos=True, semilla=None):
    """
    Devuelve n colores RGB aleatorios.
    - Sin interacción por consola.
    - Soporta listas de RGB [(r,g,b), ...] o listas con nombre [("Nombre",(r,g,b)), ...].
    """
    import random

    # Paleta por defecto (incluye los que ya viste: 255,153,51; 75,0,130; 192,192,192)
    if colores_disponibles is None:
        colores_disponibles = [
    ("Rojo", (255, 0, 0)),
    ("Verde", (0, 255, 0)),
    ("Azul", (0, 0, 255)),
    ("Amarillo", (255, 255, 0)),
    ("Cian", (0, 255, 255)),
    ("Magenta", (255, 0, 255)),
    ("Blanco", (255, 255, 255)),
    ("Negro", (0, 0, 0)),
    ("Naranja", (255, 165, 0)),
    ("Rosa", (255, 192, 203)),
    ("Lila", (182, 102, 210)),
    ("Turquesa", (64, 224, 208)),
    ("Lavanda", (230, 230, 250)),
    ("Marrón", (139, 69, 19)),
    ("Oro", (255, 215, 0)),
    ("Gris", (128, 128, 128)),
    ("Verde Oscuro", (0, 100, 0)),
    ("Azul Oscuro", (0, 0, 139)),
    ("Púrpura", (128, 0, 128)),
    ("Verde Lima", (50, 205, 50)),
    ("Rojo Oscuro", (139, 0, 0)),
    ("Azul Cielo", (135, 206, 235)),
    ("Coral", (255, 127, 80)),
    ("Plata", (192, 192, 192)),
    ("Verde Oliva", (128, 128, 0)),
    ("Chocolate", (210, 105, 30)),
    ("Salmón", (250, 128, 114)),
    ("Beige", (245, 245, 220)),
    ("Cobre", (184, 115, 51)),
    ("Zafiro", (15, 82, 186)),
    ("Rubí", (224, 17, 95)),
    ("Ámbar", (255, 191, 0)),
    ("Esmeralda", (80, 200, 120)),
    ("Esmeralda Oscura", (1, 50, 32)),
    ("Perla", (234, 224, 200)),
    ("Orquídea", (218, 112, 214)),
    ("Carmesí", (220, 20, 60)),
    ("Fucsia", (255, 0, 255)),
    ("Verde Neón", (57, 255, 20)),
    ("Azul Neón", (0, 255, 255)),
    ("Rosa Neón", (255, 20, 147)),
    ("Aguamarina", (127, 255, 212)),
    ("Mandarina", (255, 136, 77)),
    ("Mostaza", (255, 219, 88)),
    ("Lima", (0, 255, 0)),
    ("Menta", (189, 252, 201)),
    ("Ciruela", (221, 160, 221)),
    ("Malva", (224, 176, 255)),
    ("Granate", (128, 0, 0)),
    ("Tabaco", (139, 108, 66)),
    ("Champán", (247, 231, 206)),
    ("Té Verde", (208, 240, 192)),
    ("Azul Pizarra", (112, 128, 144)),
    ("Siena", (160, 82, 45)),
    ("Avena", (237, 234, 224)),
    ("Rojo Manzana", (255, 59, 48)),
    ("Verde Bosque", (34, 139, 34)),
    ("Azul Marino", (0, 0, 128)),
    ("Ceniza", (178, 190, 181)),
    ("Turquesa Oscuro", (0, 206, 209)),
    ("Luz Solar", (255, 250, 205)),
    ("Aguamarina Oscura", (102, 205, 170)),
    ("Caoba", (205, 92, 92)),
    ("Chocolate Oscuro", (123, 63, 0)),
    ("Malva Oscuro", (153, 102, 204)),
    ("Lavanda Oscura", (72, 61, 139)),
    ("Perla Oscura", (217, 217, 217)),
    ("Plomo", (119, 136, 153)),
    ("Amatista", (153, 102, 204)),
    ("Azafrán", (244, 196, 48)),
    ("Durazno", (255, 218, 185)),
    ("Piel", (255, 228, 196)),
    ("Marrón Oscuro", (92, 64, 51)),
    ("Crema", (255, 253, 208)),
    ("Ocre", (204, 119, 34)),
    ("Verde Hierba", (124, 252, 0)),
    ("Azul Eléctrico", (44, 117, 255)),
    ("Índigo", (75, 0, 130)),
    ("Carbón", (54, 69, 79)),
    ("Esmeralda Brillante", (0, 255, 127)),
    ("Dorado Oscuro", (184, 134, 11)),
    ("Oliva Oscuro", (85, 107, 47)),
    ("Rosa Bebé", (255, 182, 193)),
    ("Rosa Palo", (205, 140, 149)),
    ("Vino", (114, 47, 55)),
    ("Café", (111, 78, 55)),
    ("Arena", (194, 178, 128)),
    ("Lavanda Clara", (255, 240, 245)),
    ("Verde Primavera", (0, 255, 127)),
    ("Rojo Pastel", (255, 99, 71)),
    ("Crema Pastel", (255, 239, 213)),
    ("Rojo Neón", (255, 16, 60)),
    ("Verde Neón", (57, 255, 20)),
    ("Azul Neón", (0, 255, 255)),
    ("Rosa Neón", (255, 20, 147)),
    ("Naranja Neón", (255, 69, 0)),
    ("Amarillo Neón", (255, 255, 51)),
    ("Púrpura Neón", (191, 0, 255)),
    ("Cian Neón", (0, 255, 255)),
    ("Lima Neón", (50, 255, 50)),
    ("Violeta Neón", (143, 0, 255)),
    ("Magenta Neón", (255, 0, 255)),
    ("Celeste Neón", (125, 249, 255)),
    ("Verde Radioactivo", (118, 255, 3)),
    ("Azul Eléctrico", (44, 117, 255)),
    ("Turquesa Brillante", (64, 224, 208)),
    ("Fucsia Neón", (255, 77, 255)),
    ("Lavanda Neón", (204, 153, 255)),
    ("Coral Neón", (255, 102, 102)),
    ("Oro Neón", (255, 215, 0)),
    ("Aguamarina Neón", (127, 255, 212)),
    ("Gris Neón", (128, 128, 128)),
    ("Esmeralda Neón", (0, 255, 127)),
    ("Verde Láser", (0, 255, 0)),
    ("Rosa Chicle", (255, 182, 193)),
    ("Índigo Neón", (75, 0, 130)),
    ("Durazno Neón", (255, 218, 185)),
    ("Amatista Neón", (153, 102, 204)),
    ("Carmesí Neón", (220, 20, 60)),
    ("Chocolate Neón", (210, 105, 30)),
    ("Menta Neón", (152, 255, 152)),
    ("Champán Neón", (255, 250, 205)),
    ("Rosa Flamenco", (255, 204, 204)),
    ("Naranja Fluorescente", (255, 153, 51)),
    ("Verde Fosforescente", (173, 255, 47)),
    ("Aguamarina Brillante", (112, 219, 147)),
    ("Zafiro Neón", (8, 37, 103)),
    ("Rubí Neón", (224, 17, 95)),
    ("Ámbar Neón", (255, 191, 0)),
    ("Malva Brillante", (224, 176, 255)),
    ("Ciruela Neón", (221, 160, 221)),
    ("Orquídea Radiante", (218, 112, 214)),
    ("Esmeralda Brillante", (0, 250, 154)),
    ("Lavanda Fluorescente", (204, 204, 255)),
    ("Azul Gélido", (173, 216, 230)),
    ("Mandarina Eléctrica", (255, 136, 77)),
    ("Rosa Fosforescente", (255, 105, 180)),
    ("Verde Ácido", (69, 139, 0)),
    ("Rosa Intenso", (255, 0, 127)),
    ("Aguamarina Intensa", (102, 205, 170)),
    ("Luz Lunar", (255, 250, 250)),
    ("Pistacho Radiante", (190, 245, 116)),
    ("Naranja Solar", (255, 140, 0)),
    ("Gris Humo Neón", (192, 192, 192)),
    ("Plata Neón", (236, 236, 236)),
    ("Rosa Pastel Brillante", (255, 204, 229)),
    ("Carbón Brillante", (54, 69, 79)),
    ("Arena Neón", (237, 201, 175)),
    ("Beige Fosforescente", (245, 245, 220)),
    ("Piel Neón", (255, 228, 196)),
    ("Dorado Intenso", (255, 215, 30)),
    ("Café Neón", (111, 78, 55)),
    ("Rubor Neón", (255, 192, 203)),
    ("Perla Neón", (234, 224, 200)),
    ("Zafiro Brillante", (15, 82, 186)),
    ("Esmeralda Verde Intenso", (34, 139, 34)),
    ("Champán Dorado", (247, 231, 206)),
    ("Oro Antiguo", (184, 134, 11)),
    ("Malva Radiante", (224, 176, 255)),
    ("Esmeralda Claro", (0, 255, 120)),
    ("Plomo Luminoso", (119, 136, 153)),
    ("Turquesa Claro", (175, 238, 238)),
    ("Cobre Luminoso", (184, 115, 51)),
    ("Amarillo Solar", (255, 223, 0)),
    ("Aguamarina Eléctrica", (112, 219, 147))
]

    # Soporta formato [("Nombre",(r,g,b)), ...]
    if colores_disponibles and isinstance(colores_disponibles[0], tuple) \
       and len(colores_disponibles[0]) == 2 and isinstance(colores_disponibles[0][1], tuple):
        colores_disponibles = [rgb for _, rgb in colores_disponibles]

    if semilla is not None:
        random.seed(semilla)

    if evitar_repetidos and len(colores_disponibles) >= n:
        return random.sample(colores_disponibles, n)   # sin repetidos
    else:
        return [random.choice(colores_disponibles) for _ in range(n)]  # con repetidos si hiciera falta


# (OPCIONAL) deja también una versión interactiva con otro nombre:
def elegir_colores_interactivo(colores_disponibles):
    """Versión antigua que pide por consola; útil si alguna vez la quieres."""
    seleccionados = []
    print("Elige 3 colores para la visualización:")
    for i, (nombre, color) in enumerate(colores_disponibles):
        print(f"{i + 1}. {nombre}")
    while len(seleccionados) < 3:
        try:
            eleccion = int(input(f"Selecciona el color {len(seleccionados) + 1}: "))
            if 1 <= eleccion <= len(colores_disponibles):
                seleccionados.append(colores_disponibles[eleccion - 1][1])
            else:
                print("Número fuera de rango. Intenta de nuevo.")
        except ValueError:
            print("Entrada no válida. Por favor, ingresa un número.")
    return seleccionados

def cargar_memoria():
    """Carga la memoria desde el archivo JSON o la crea si no existe."""
    if not os.path.exists(ruta_memoria):  # Verifica si el archivo existe
        memoria_inicial = {
            "corto_plazo": {"ultimo_tema": "", "contexto": []},
            "largo_plazo": {"nombre_usuario": "", "nombre_asistente": "", "preferencias": {}}
        }
        guardar_memoria(memoria_inicial)  # Crea el archivo con la estructura inicial
        return memoria_inicial
    try:
        with open(ruta_memoria, "r") as archivo:
            return json.load(archivo)  # Lee y devuelve los datos de memoria
    except json.JSONDecodeError:
        print("Error al leer el archivo de memoria.")
        return {
            "corto_plazo": {"ultimo_tema": "", "contexto": []},
            "largo_plazo": {"nombre_usuario": "", "preferencias": {}}
        }

def guardar_memoria(memoria):
    """Guarda la memoria en el archivo JSON."""
    try:
        with open(ruta_memoria, "w") as archivo:
            json.dump(memoria, archivo, indent=4)  # Guarda los datos en formato JSON
    except Exception as e:
        print(f"Error al guardar la memoria: {e}")

def actualizar_corto_plazo(ultimo_tema, nuevo_contexto):
    """Actualiza la memoria de corto plazo."""
    memoria = cargar_memoria()

    if ultimo_tema != memoria["corto_plazo"]["ultimo_tema"]:
        # Si el tema cambia, reiniciar el contexto
        memoria["corto_plazo"]["ultimo_tema"] = ultimo_tema
        memoria["corto_plazo"]["contexto"] = nuevo_contexto
    else:
        # Si es el mismo tema, asegurarse de que el contexto sea una lista y agregar el nuevo contexto
        if not isinstance(memoria["corto_plazo"]["contexto"], list):
            memoria["corto_plazo"]["contexto"] = []
        memoria["corto_plazo"]["contexto"].extend(nuevo_contexto)

    guardar_memoria(memoria)

def actualizar_largo_plazo(clave, valor):
    """Actualiza un dato específico en la memoria de largo plazo."""
    memoria = cargar_memoria()
    if "preferencias" not in memoria["largo_plazo"]:
        memoria["largo_plazo"]["preferencias"] = {}

    # Actualiza el valor dentro de "preferencias"
    memoria["largo_plazo"]["preferencias"][clave] = valor
    guardar_memoria(memoria)

def detectar_preferencias(query):
    """
    Detecta preferencias basadas en patrones dinámicos en la frase del usuario.
    """
    query = query.lower().strip()  # Normaliza el texto
    print(f"Procesando consulta: {query}")  # Mensaje de depuración
    # Expresión regular mejorada para capturar palabras clave dinámicas
    matches = re.findall(rf"mi (\w+) {EXPRESION_PALABRAS_CLAVE} es (.+?)(?:\.|,|$)", query, re.IGNORECASE)
    preferencias = {}
    for categoria, palabra_detectada, valor in matches:
        categoria = categoria.lower().strip()
        valor = valor.strip()
        print(f"Detectado: {categoria} ({palabra_detectada}) = {valor}")  # Depuración
        # Actualiza la memoria sin clasificar por la palabra clave específica
        actualizar_largo_plazo(categoria, valor)
        preferencias[categoria] = valor
    return preferencias


def responder_pregunta(query):
    """
    Responde preguntas relacionadas con los datos almacenados en la memoria.
    """
    query = query.lower().strip()  # Normaliza el texto
    memoria = cargar_memoria()
    preferencias = memoria.get("largo_plazo", {}).get("preferencias", {})

    print(f"Consulta procesada: {query}")  # Depuración
    # Expresión regular para manejar palabras clave dinámicas
    match = re.search(rf"(cuál|cual) es mi (\w+) {EXPRESION_PALABRAS_CLAVE}\??", query, re.IGNORECASE)
    if match:
        categoria = match.group(2).lower()
        palabra_detectada = match.group(3).lower()  # Palabra clave detectada
        print(f"Buscando categoría: {categoria}, usando palabra clave: {palabra_detectada}")  # Depuración
        valor = preferencias.get(categoria)
        if valor:
            return f"Tu {categoria} {palabra_detectada} es {valor}."
        else:
            return f"No tengo información sobre tu {categoria} {palabra_detectada}. ¿Me lo dices?"

    return "No entiendo la pregunta. ¿Puedes reformularla?"

def generar_expresion_palabras_clave(palabras_clave):
    """
    Genera una expresión regular para capturar cualquier palabra clave de la lista.
    """
    if not isinstance(palabras_clave, list):
        raise ValueError("PALABRAS_CLAVE debe ser una lista de cadenas.")
    return r"(" + "|".join(map(re.escape, palabras_clave)) + r")"


EXPRESION_PALABRAS_CLAVE = generar_expresion_palabras_clave(PALABRAS_CLAVE)

def detectar_datos_usuario(query):
    """
    Detecta datos del usuario basados en frases dinámicas como 'mi nombre es' o 'mi edad es'.
    """
    query = query.lower().strip()  # Normaliza el texto
    print(f"Procesando consulta: {query}")  # Mensaje de depuración
    datos = {}
    for categoria, patron in PATRONES_DATOS.items():
        match = re.search(patron, query, re.IGNORECASE)
        if match:
            valor = match.group(1).strip()
            print(f"Detectado: {categoria} = {valor}")  # Depuración
            # Actualiza la memoria directamente
            actualizar_largo_plazo(categoria, valor)
            datos[categoria] = valor
    return datos

def generar_interrogativas():
    """
    Genera una expresión regular con todas las palabras interrogativas.
    """
    return r"(" + "|".join(palabras_interrogativas) + r")"

def generar_expresion_patrones_clave(patrones_datos):
    """
    Genera una expresión regular para capturar cualquier palabra clave basada en las claves del diccionario.
    """
    claves = patrones_datos.keys()
    return r"(" + "|".join(map(re.escape, claves)) + r")"

# Generar las expresiones regulares dinámicas
EXPRESION_INTERROGATIVAS = generar_interrogativas()
EXPRESION_PATRON_CLAVE = generar_expresion_patrones_clave(PATRONES_DATOS)

def responder_datos_usuario(query):
    """
    Responde preguntas relacionadas con los datos almacenados en la memoria.
    """
    query = query.lower().strip()  # Normaliza el texto
    memoria = cargar_memoria()
    preferencias = memoria.get("largo_plazo", {}).get("preferencias", {})

    print(f"Consulta procesada: {query}")  # Depuración
    # Usa las expresiones regulares generadas dinámicamente
    match = re.search(rf"{EXPRESION_INTERROGATIVAS} es mi {EXPRESION_PATRON_CLAVE}\??", query, re.IGNORECASE)
    if match:
        categoria = match.group(2).lower()
        print(f"Buscando categoría: {categoria}")  # Depuración
        valor = preferencias.get(categoria)
        if valor:
            return f"Tu {categoria} es {valor}."
        else:
            return f"No tengo información sobre tu {categoria}. ¿Me lo dices?"

    return "No entiendo la pregunta. ¿Puedes reformularla?"

def detectar_interrogativa(query):
    """
    Detecta cuál palabra interrogativa aparece en la consulta.
    """
    for palabra in palabras_interrogativas:
        if palabra in query:
            return palabra  # Devuelve la palabra interrogativa encontrada
    return None

def responder_datos_usuario(query):
    """
    Responde preguntas relacionadas con los datos almacenados en la memoria.
    """
    query = query.lower().strip()  # Normaliza el texto
    memoria = cargar_memoria()
    preferencias = memoria.get("largo_plazo", {}).get("preferencias", {})

    print(f"Consulta procesada: {query}")  # Depuración
    # Usa las expresiones regulares generadas dinámicamente
    match = re.search(rf"{EXPRESION_INTERROGATIVAS} es mi {EXPRESION_PATRON_CLAVE}\??", query, re.IGNORECASE)
    if match:
        palabra_interrogativa = match.group(1)  # Captura la palabra interrogativa
        categoria = match.group(2).lower()  # Captura la categoría
        print(f"Palabra interrogativa detectada: {palabra_interrogativa}, Categoría detectada: {categoria}")  # Depuración

        # Busca el valor en las preferencias almacenadas
        valor = preferencias.get(categoria)
        if valor:
            return f"Tu {categoria} es {valor}."
        else:
            return f"No tengo información sobre tu {categoria}. ¿Me lo dices?"

    return "Lo siento, no entendí tu pregunta. ¿Puedes reformularla?"
