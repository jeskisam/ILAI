# ipc.py — Bus de eventos UDP mínimo
import socket, json, threading

HOST = "127.0.0.1"  # misma máquina; si están en red, pon IP del receptor
PORT = 8765

def send_event(event: str, data: dict | None = None):
    msg = {"event": str(event), "data": data or {}}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(json.dumps(msg).encode("utf-8"), (HOST, PORT))
    finally:
        s.close()

def start_listener(on_event, host: str = "0.0.0.0", port: int = PORT):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((host, port))
    sock.setblocking(True)
    def _loop():
        while True:
            try:
                data,_=sock.recvfrom(65535)
                msg=json.loads(data.decode("utf-8"))
                on_event(msg.get("event"),msg.get("data") or {})
            except Exception as e:
                print(f"[ipc] listener error: {e}")
    th=threading.Thread(target=_loop,daemon=True); th.start()
    return th
