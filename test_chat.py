"""
Automated test cases for AlfaisalChat (SE239).

Starts a fresh server for every test on a free port, talks to it with raw sockets (so we can send
bad input the normal client would never send), and prints a PASS/FAIL table.
The same table is saved to test_results.md - use it as the basis of the report's test-case table.

Run:  python test_chat.py
"""

import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))


# ------------------------------------------------------------------ helpers
class Server:
    """Context manager: runs server.py on a free port."""

    def __enter__(self):
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        self.port = probe.getsockname()[1]
        probe.close()
        self.keep = []
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "server.py"), "--port", str(self.port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):  # wait until it accepts connections
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        return self

    def alive(self):
        return self.proc.poll() is None

    def __exit__(self, *exc):
        if self.alive():
            self.proc.kill()
        self.proc.wait()


class Client:
    """A bare TCP client that can send anything and read back lines."""

    def __init__(self, server):
        self.sock = socket.create_connection(("127.0.0.1", server.port), timeout=2)
        self.buffer = b""
        server.keep.append(self)  # keep a reference so the socket is not closed by garbage collection

    def send(self, text):
        self.sock.sendall((text + "\n").encode("utf-8"))

    def send_raw(self, data):
        self.sock.sendall(data)

    def read_line(self, timeout=1.5):
        """Return the next line, or None on timeout, or '<closed>' if the server closed the socket."""
        self.sock.settimeout(timeout)
        while b"\n" not in self.buffer:
            try:
                data = self.sock.recv(1024)
            except socket.timeout:
                return None
            except OSError:
                return "<closed>"
            if not data:
                return "<closed>"
            self.buffer += data
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode("utf-8", errors="replace")

    def join(self, name):
        self.send(f"JOIN {name}")
        return self.read_line()

    def silent(self, timeout=0.4):
        return self.read_line(timeout) is None

    def close(self):
        self.sock.close()

    def reset(self):
        """Sudden disconnect: send a TCP RST instead of a normal close."""
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        self.sock.close()


def three_clients(server):
    """alice, bob, carol all joined; their join notices are consumed. Returns (alice, bob, carol, notices)."""
    alice, bob, carol = Client(server), Client(server), Client(server)
    alice.join("alice")
    bob.join("bob")
    alice.read_line()                       # SYSTEM bob joined
    carol.join("carol")
    notices = (alice.read_line(), bob.read_line())  # SYSTEM carol joined (seen by alice and bob)
    return alice, bob, carol, notices


# ------------------------------------------------------------------ test cases
# Each returns (what was tried, expected, actual, passed).
def t_join_ok():
    with Server() as s:
        got = Client(s).join("alice")
        return "JOIN alice", "OK Welcome ...", got, bool(got) and got.startswith("OK Welcome")


def t_duplicate_name():
    with Server() as s:
        Client(s).join("alice")
        got = Client(s).join("alice")
        return "Second client sends JOIN alice", "ERROR Username already taken.", got, got == "ERROR Username already taken."


def t_duplicate_case():
    with Server() as s:
        Client(s).join("alice")
        got = Client(s).join("ALICE")
        return "Second client sends JOIN ALICE", "ERROR Username already taken.", got, got == "ERROR Username already taken."


def t_empty_name():
    with Server() as s:
        got = Client(s).join("")
        return "JOIN with no username", "ERROR Invalid username ...", got, bool(got) and got.startswith("ERROR Invalid username")


def t_name_with_space():
    with Server() as s:
        got = Client(s).join("bad name")
        return "JOIN bad name (space in name)", "ERROR Invalid username ...", got, bool(got) and got.startswith("ERROR Invalid username")


def t_before_join():
    with Server() as s:
        c = Client(s)
        c.send("MSG hello")
        got = c.read_line()
        return "MSG before JOIN", "ERROR You must JOIN <username> first.", got, got == "ERROR You must JOIN <username> first."


def t_unknown_command():
    with Server() as s:
        c = Client(s)
        c.join("alice")
        c.send("HELLO")
        got = c.read_line()
        return "Unknown command HELLO", "ERROR Unknown command 'HELLO'.", got, got == "ERROR Unknown command 'HELLO'."


def t_empty_message():
    with Server() as s:
        c = Client(s)
        c.join("alice")
        c.send("MSG")
        got = c.read_line()
        return "MSG with no text", "ERROR Message cannot be empty.", got, got == "ERROR Message cannot be empty."


def t_long_message():
    with Server() as s:
        c = Client(s)
        c.join("alice")
        c.send("MSG " + "x" * 600)
        got = c.read_line()
        return "MSG with 600 characters", "ERROR Message too long ...", got, bool(got) and got.startswith("ERROR Message too long")


def t_join_twice():
    with Server() as s:
        c = Client(s)
        c.join("alice")
        c.send("JOIN other")
        got = c.read_line()
        return "JOIN again after joining", "ERROR You already joined as alice.", got, got == "ERROR You already joined as alice."


def t_join_notice():
    with Server() as s:
        *_, notices = three_clients(s)
        want = "SYSTEM carol joined the chat."
        return "carol joins while alice and bob are online", f"alice and bob both get '{want}'", str(notices), notices == (want, want)


def t_broadcast():
    with Server() as s:
        alice, bob, carol, _ = three_clients(s)
        alice.send("MSG hi all")
        got = (bob.read_line(), carol.read_line(), "(nothing)" if alice.silent() else "alice got an echo")
        want = ("MSG alice: hi all", "MSG alice: hi all", "(nothing)")
        return "alice sends 'hi all' with 3 clients online", "bob and carol receive it; alice does not", str(got), got == want


def t_list():
    with Server() as s:
        alice, *_ = three_clients(s)
        alice.send("LIST")
        got = alice.read_line() or ""
        names = set(got.replace("ONLINE ", "").split(", "))
        return "LIST (the /online command) with 3 clients", "ONLINE alice, bob, carol", got, names == {"alice", "bob", "carol"}


def t_quit():
    with Server() as s:
        alice, bob, carol, _ = three_clients(s)
        carol.send("QUIT")
        got = (carol.read_line(), alice.read_line(), bob.read_line())
        want = ("OK Goodbye!", "SYSTEM carol left the chat.", "SYSTEM carol left the chat.")
        return "carol sends QUIT", "carol gets goodbye; alice and bob get a leave notice", str(got), got == want


def t_sudden_disconnect():
    with Server() as s:
        alice, bob, carol, _ = three_clients(s)
        carol.reset()  # no QUIT, connection reset
        notice = alice.read_line()
        bob.read_line()
        alice.send("MSG still here?")
        relay = bob.read_line()
        newcomer = Client(s).join("dave")
        ok = (notice == "SYSTEM carol left the chat." and relay == "MSG alice: still here?"
              and newcomer.startswith("OK") and s.alive())
        return ("carol's connection is reset without QUIT", "server stays up, others get a leave notice and keep chatting, new clients can join",
                f"{notice} / {relay} / {newcomer}", ok)


def t_two_in_one():
    with Server() as s:
        alice, bob, _, _ = three_clients(s)
        alice.send_raw(b"MSG one\nMSG two\n")
        got = (bob.read_line(), bob.read_line())
        return "two commands in one TCP segment", "both delivered, in order", str(got), got == ("MSG alice: one", "MSG alice: two")


def t_split_command():
    with Server() as s:
        alice, bob, _, _ = three_clients(s)
        alice.send_raw(b"MSG hel")
        time.sleep(0.3)
        alice.send_raw(b"lo\n")
        got = bob.read_line()
        return "one command split across two TCP segments", "delivered once, as 'hello'", got, got == "MSG alice: hello"


def t_bad_bytes():
    with Server() as s:
        alice, bob, _, _ = three_clients(s)
        alice.send_raw(b"MSG \xff\xfe broken bytes\n")
        got = bob.read_line() or ""
        alice.send("LIST")
        still = (alice.read_line() or "").startswith("ONLINE")
        return "message containing invalid UTF-8 bytes", "server survives and keeps relaying", got, got.startswith("MSG alice:") and still and s.alive()


def t_endless_line():
    with Server() as s:
        alice, bob, carol, _ = three_clients(s)
        eve = Client(s)
        eve.join("eve")
        alice.read_line(), bob.read_line(), carol.read_line()  # eve joined notices
        eve.send_raw(b"x" * 5000)               # 5000 bytes, no newline
        got = eve.read_line()
        bob.read_line(), alice.read_line()      # eve left notices
        alice.send("LIST")
        still = (alice.read_line() or "").startswith("ONLINE")
        return "5000 bytes with no newline", "that client is rejected and dropped; server and others unaffected", got, bool(got) and got.startswith("ERROR Line too long") and still and s.alive()


def t_same_name_race():
    with Server() as s:
        a, b = Client(s), Client(s)
        results = []
        gate = threading.Barrier(2)

        def attempt(client):
            gate.wait()
            results.append(client.join("racer"))

        threads = [threading.Thread(target=attempt, args=(c,)) for c in (a, b)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        oks = sum(1 for r in results if r and r.startswith("OK"))
        return "two clients send JOIN racer at the same moment", "exactly one gets OK, the other gets ERROR", str(results), oks == 1


def t_shutdown_notice():
    if sys.platform == "win32":
        return "stop the server with Ctrl+C", "clients get 'SYSTEM Server is shutting down.'", "skipped on Windows (try it by hand)", True
    with Server() as s:
        alice, bob, _, _ = three_clients(s)
        s.proc.send_signal(signal.SIGINT)
        got = (alice.read_line(), bob.read_line())
        want = "SYSTEM Server is shutting down."
        return "stop the server with Ctrl+C", f"clients get '{want}'", str(got), got == (want, want)


TESTS = [
    ("Join with a valid username", t_join_ok),
    ("Duplicate username rejected", t_duplicate_name),
    ("Duplicate username, different letter case", t_duplicate_case),
    ("Empty username rejected", t_empty_name),
    ("Username with a space rejected", t_name_with_space),
    ("Command before JOIN rejected", t_before_join),
    ("Unknown command rejected", t_unknown_command),
    ("Empty message rejected", t_empty_message),
    ("Over-long message rejected", t_long_message),
    ("Second JOIN rejected", t_join_twice),
    ("Join notice reaches the others", t_join_notice),
    ("Broadcast with 3 clients (sender excluded)", t_broadcast),
    ("Online list (/online)", t_list),
    ("Clean disconnect (QUIT)", t_quit),
    ("Sudden disconnect (connection reset)", t_sudden_disconnect),
    ("Two commands in one segment", t_two_in_one),
    ("One command split in two segments", t_split_command),
    ("Invalid UTF-8 bytes", t_bad_bytes),
    ("Line that never ends", t_endless_line),
    ("Same username at the same moment", t_same_name_race),
    ("Server shutdown notice", t_shutdown_notice),
]


def main():
    rows, failed = [], 0
    for number, (name, test) in enumerate(TESTS, 1):
        try:
            tried, expected, actual, passed = test()
        except Exception as error:  # a crashing test counts as a failure
            tried, expected, actual, passed = "-", "-", f"test crashed: {error!r}", False
        failed += not passed
        rows.append((number, name, tried, expected, actual, "PASS" if passed else "FAIL"))
        print(f"{number:>2}. {'PASS' if passed else 'FAIL'}  {name}")
        if not passed:
            print(f"      expected: {expected}\n      actual:   {actual}")

    def cell(text):
        return str(text).replace("|", "\\|").replace("\n", " ")

    with open(os.path.join(HERE, "test_results.md"), "w", encoding="utf-8") as out:
        out.write("| # | Test case | What was tried | Expected | Actual | Result |\n|---|---|---|---|---|---|\n")
        for row in rows:
            out.write("| " + " | ".join(cell(c) for c in row) + " |\n")
    print(f"\n{len(rows) - failed}/{len(rows)} passed. Table saved to test_results.md")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
