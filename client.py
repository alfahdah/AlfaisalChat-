import socket
import threading
import sys

HOST = '127.0.0.1'
PORT = 5555


def receive_loop(sock):
    """Background thread to continuously listen for server messages."""
    buffer = ""
    try:
        while True:
            data = sock.recv(1024)
            if not data:
                print("\n[DISCONNECTED] Server closed the connection.")
                break

            buffer += data.decode('utf-8', errors='replace')
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                if line:
                    print(f"\r{line}\n> ", end="", flush=True)
    except OSError:
        pass
    finally:
        sys.exit(0)


def start_client():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((HOST, PORT))
    except ConnectionRefusedError:
        print(f"Could not connect to {HOST}:{PORT}. Make sure server.py is running.")
        return

    # Handshake / Username Registration
    while True:
        username = input("Enter a username to join: ").strip()
        if not username or " " in username:
            print("Username cannot be empty or contain spaces.")
            continue

        sock.sendall(f"JOIN {username}\n".encode('utf-8'))
        response = sock.recv(1024).decode('utf-8').strip()
        print(response)
        if response.startswith("OK"):
            break

    # Start listener thread after successful JOIN
    recv_thread = threading.Thread(target=receive_loop, args=(sock,), daemon=True)
    recv_thread.start()

    print("Commands: type a message to chat, /online to see users, /quit to exit.")

    try:
        while True:
            user_input = input("> ").strip()
            if not user_input:
                continue

            # Translate user slash-commands into protocol wire commands
            if user_input.lower() == "/online":
                sock.sendall(b"LIST\n")
            elif user_input.lower() == "/quit":
                sock.sendall(b"QUIT\n")
                break
            else:
                sock.sendall(f"MSG {user_input}\n".encode('utf-8'))
    except (KeyboardInterrupt, EOFError):
        sock.sendall(b"QUIT\n")
    finally:
        sock.close()


if __name__ == "__main__":
    start_client()
