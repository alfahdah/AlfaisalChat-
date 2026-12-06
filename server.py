"""
AlfaisalChat server - a multi-client TCP chatroom (SE239 Network Programming).

How it works (the short version):
  * The main thread only accepts new connections (accept loop).
  * Every client gets its own thread (handle_client) that reads that client's messages.
  * All threads share one dictionary, `clients` (socket -> username), protected by `clients_lock`.
  * Messages are plain UTF-8 text lines that end with "\\n":
        JOIN <username>   MSG <text>   LIST   QUIT          (client -> server)
        OK <info>   ERROR <reason>   ONLINE <names>           (server -> client)
        MSG <sender>: <text>   SYSTEM <notice>                (server -> client)

Run:  python server.py                 (127.0.0.1:5555)
      python server.py --host 0.0.0.0  (reachable from other computers on the LAN)
"""

import argparse
import socket
import threading
import time

HOST = "127.0.0.1"
PORT = 5555

MAX_LINE = 1024   # longest allowed line, in bytes
MAX_NAME = 20     # longest allowed username
MAX_TEXT = 500    # longest allowed chat message, in characters

clients = {}                      # socket -> username (shared by all threads)
clients_lock = threading.RLock()  # protects `clients` AND serialises sending, so lines never interleave
                                  # (RLock = the same thread may take it again, e.g. broadcast() inside a locked block)


def log(message):
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def send_line(sock, text):
    """Send one newline-terminated UTF-8 line. A dead socket is ignored (its own thread cleans it up)."""
    try:
        sock.sendall((text + "\n").encode("utf-8"))
    except OSError:
        pass


def broadcast(text, exclude=None):
    """Send a line to every registered client except `exclude`."""
    with clients_lock:
        for sock in list(clients):
            if sock is not exclude:
                send_line(sock, text)


def valid_username(name):
    """1-20 characters: letters, digits, '_' or '-'. No spaces."""
    return 0 < len(name) <= MAX_NAME and all(ch.isalnum() or ch in "_-" for ch in name)


def remove_client(sock):
    """Remove a client from the registry (if present), close its socket and tell the others."""
    with clients_lock:
        username = clients.pop(sock, None)
        if username:  # announce inside the lock so nobody who joins later sees a stale "left" notice
            log(f"[DISCONNECT] {username} left.")
            broadcast(f"SYSTEM {username} left the chat.")
    try:
        sock.close()
    except OSError:
        pass


def handle_line(conn, addr, text):
    """Process one complete command line. Returns False when the connection should be closed."""
    command, _, arg = text.partition(" ")
    command = command.upper()
    arg = arg.strip()

    with clients_lock:
        username = clients.get(conn)

    # ---- Not registered yet: only JOIN is allowed -------------------------------------------
    if username is None:
        if command != "JOIN":
            send_line(conn, "ERROR You must JOIN <username> first.")
        elif not valid_username(arg):
            send_line(conn, f"ERROR Invalid username (1-{MAX_NAME} letters, digits, _ or -, no spaces).")
        else:
            # Check, insert, reply and announce all happen under ONE lock. So two clients can never get
            # the same name, the OK is the first line the new client receives, and nobody sees a join
            # notice for someone who joined before them.
            with clients_lock:
                taken = any(name.lower() == arg.lower() for name in clients.values())
                if taken:
                    send_line(conn, "ERROR Username already taken.")
                else:
                    clients[conn] = arg
                    send_line(conn, f"OK Welcome to AlfaisalChat, {arg}!")
                    log(f"[JOIN] {addr} registered as '{arg}'")
                    broadcast(f"SYSTEM {arg} joined the chat.", exclude=conn)
        return True

    # ---- Registered: normal commands ---------------------------------------------------------
    if command == "MSG":
        if not arg:
            send_line(conn, "ERROR Message cannot be empty.")
        elif len(arg) > MAX_TEXT:
            send_line(conn, f"ERROR Message too long (max {MAX_TEXT} characters).")
        else:
            broadcast(f"MSG {username}: {arg}", exclude=conn)
    elif command == "LIST":
        with clients_lock:
            names = ", ".join(clients.values())
        send_line(conn, f"ONLINE {names}")
    elif command == "QUIT":
        send_line(conn, "OK Goodbye!")
        return False
    elif command == "JOIN":
        send_line(conn, f"ERROR You already joined as {username}.")
    else:
        send_line(conn, f"ERROR Unknown command '{command}'.")
    return True


def handle_client(conn, addr):
    """Runs in its own thread: read bytes from one client and split them into lines."""
    log(f"[NEW CONNECTION] {addr} connected.")
    buffer = b""  # TCP is a byte stream: a read can hold half a line or several lines
    try:
        while True:
            data = conn.recv(1024)
            if not data:
                break  # the client closed the connection (clean or sudden)
            buffer += data

            while b"\n" in buffer:
                raw_line, buffer = buffer.split(b"\n", 1)
                if len(raw_line) > MAX_LINE:
                    send_line(conn, "ERROR Line too long.")
                    continue
                text = raw_line.decode("utf-8", errors="replace").strip()
                if text and not handle_line(conn, addr, text):
                    return  # QUIT: the finally block below cleans up

            if len(buffer) > MAX_LINE:  # a "line" that never ends: drop this client
                send_line(conn, "ERROR Line too long. Disconnecting.")
                break
    except OSError:
        pass  # connection reset / broken pipe: treat like a disconnect
    except Exception as error:  # a bug here must never take the server down
        log(f"[ERROR] {addr}: {error!r}")
    finally:
        remove_client(conn)


def start_server(host, port):
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((host, port))
    server_sock.listen(10)
    server_sock.settimeout(1.0)  # wake up every second so Ctrl+C works on Windows too
    log(f"[LISTENING] AlfaisalChat server running on {host}:{port}")

    try:
        while True:
            try:
                conn, addr = server_sock.accept()
            except socket.timeout:
                continue
            threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
    except KeyboardInterrupt:
        log("[SHUTDOWN] Stopping server...")
        broadcast("SYSTEM Server is shutting down.")
        with clients_lock:
            for sock in list(clients):
                try:
                    sock.close()
                except OSError:
                    pass
    finally:
        server_sock.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AlfaisalChat server")
    parser.add_argument("--host", default=HOST, help=f"address to listen on (default {HOST})")
    parser.add_argument("--port", type=int, default=PORT, help=f"port to listen on (default {PORT})")
    args = parser.parse_args()
    start_server(args.host, args.port)
