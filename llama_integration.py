import os, requests

MODEL = os.getenv("LLM_MODEL", "llama-3.2-3b-instruct")
BASE_URL = os.getenv("LLAMA_API_URL", "http://192.168.1.13:1234/v1")  # IP de tu PC Windows

def consulta_llama(prompt: str) -> str:
    """
    Llama al servidor OpenAI-compatible (LM Studio / Ollama) en tu PC.
    """
    url = f"{BASE_URL}/chat/completions"
    data = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": "Responde siempre en español (castellano)."},
            {"role": "user", "content": prompt}
        ]
    }
    try:
        r = requests.post(url, json=data, timeout=30)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"].strip()
    except requests.exceptions.RequestException as e:
        return f"Error de conexión con {url}: {e}"
