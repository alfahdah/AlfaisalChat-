import socket
import threading

HOST = '127.0.0.1'  # Localhost (use '0.0.0.0' for campus LAN testing)
PORT = 5555

# Shared state: maps socket -> username
clients = {}
clients_lock = threading.Lock()


def send_line(sock, message):
    """Safely send a newline-delimited UTF-8 message."""
    try:
        sock.sendall((message + "\n").encode('utf-8'))
    except OSError:
        pass


def broadcast(message, exclude_sock=None):
    """Send a message to all registered clients except exclude_sock."""
    with clients_lock:
        targets = [sock for sock in clients if sock != exclude_sock]
    for sock in targets:
        send_line(sock, message)


def remove_client(sock):
    """Safely remove a client and notify the chatroom."""
    username = None
    with clients_lock:
        if sock in clients:
            username = clients.pop(sock)
    try:
        sock.close()
    except OSError:
        pass

    if username:
        print(f"[DISCONNECT] {username} left.")
        broadcast(f"SYSTEM {username} left the chat.")


def handle_client(conn, addr):
    """Handle one connected client in its own thread."""
    print(f"[NEW CONNECTION] {addr} connected.")
    buffer = ""
    registered = False

    try:
        while True:
            data = conn.recv(1024)
            if not data:
                break  # Client disconnected abruptly

            buffer += data.decode('utf-8', errors='replace')

            # Process complete newline-delimited commands
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                line = line.strip()
                if not line:
                    continue

                parts = line.split(" ", 1)
                command = parts[0].upper()
                arg = parts[1].strip() if len(parts) > 1 else ""

                # Step 1: Enforce JOIN before allowing other commands
                if not registered:
                    if command == "JOIN" and arg:
                        with clients_lock:
                            if arg in clients.values():
                                send_line(conn, "ERROR Username already taken.")
                            else:
                                clients[conn] = arg
                                registered = True
                                send_line(conn, f"OK Welcome to AlfaisalChat, {arg}!")
                                print(f"[JOIN] {addr} registered as '{arg}'")
                        if registered:
                            broadcast(f"SYSTEM {arg} joined the chat.", exclude_sock=conn)
                    else:
                        send_line(conn, "ERROR You must JOIN <username> first.")
                    continue

                # Step 2: Handle authenticated commands
                if command == "MSG":
                    if arg:
                        with clients_lock:
                            sender = clients.get(conn, "Unknown")
                        broadcast(f"MSG {sender}: {arg}", exclude_sock=conn)
                    else:
                        send_line(conn, "ERROR Message cannot be empty.")

                elif command == "LIST":
                    with clients_lock:
                        online_users = ", ".join(clients.values())
                    send_line(conn, f"ONLINE {online_users}")

                elif command == "QUIT":
                    send_line(conn, "OK Goodbye!")
                    return  # Exits loop and runs finally block

                else:
                    send_line(conn, f"ERROR Unknown command '{command}'.")

    except (ConnectionResetError, BrokenPipeError, OSError):
        pass
    finally:
        remove_client(conn)


def start_server():
    server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server_sock.bind((HOST, PORT))
    server_sock.listen(10)
    print(f"[LISTENING] AlfaisalChat server running on {HOST}:{PORT}")

    try:
        while True:
            conn, addr = server_sock.accept()
            thread = threading.Thread(target=handle_client, args=(conn, addr), daemon=True)
            thread.start()
    except KeyboardInterrupt:
        print("\n[SHUTDOWN] Closing server...")
    finally:
        server_sock.close()


if __name__ == "__main__":
    start_server()