# AlfaisalChat – SE239 Network Programming Project

A concurrent multi-client TCP chatroom built in Python using `socket` and `threading` for SE239 (Network Programming) at Alfaisal University.

## Team Members
* **Alfahdah Alhaqbani** (202402606) – Protocol & Quality Lead
* **Ruhma Waleed** (202502425) – Server & Concurrency Lead
* **Yara Alshareef** (202402390) – Client & Interface Lead

## Project Features & Milestones
* **Week 6 Milestone:** Single-client TCP connection (`127.0.0.1:5555`) with UTF-8 newline-delimited message framing.
* **Week 8 Milestone:** Multi-threaded server supporting 3+ simultaneous clients, unique username validation (`JOIN`), live message broadcasting (`MSG`), active user roster queries (`/online`), and graceful disconnect handling (`/quit`).

## How to Run
1. Start the server in one terminal:
   ```bash
   python server.py
Open 3 or more separate terminals and launch clients:

2. Open 3 or more separate terminals and launch clients:
   ```bash
python client.py

3. Enter a unique username when prompted, then type messages to broadcast, /online to view active users, or /quit to disconnect.


Repository Contents

server.py – Multi-threaded TCP chat server

client.py – Interactive multi-threaded TCP chat client

SE239 Phase 2 Project Proposal - AlfaisalChat.pdf – Project proposal and Week 6 & Week 8 milestone evidence

