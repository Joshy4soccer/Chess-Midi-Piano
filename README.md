# Piano-to-Chess MIDI Controller

Play chess on chess.com using a physical piano keyboard. Each key maps to a chess square — press your origin square, then your destination square, then Confirm Move, and the program validates the move against full chess rules and clicks it on chess.com automatically. The opponent's (bot's) moves are detected from the browser DOM and synced back to the internal board so you only need to input your own side.

---

## What You Need

### Hardware
- A piano keyboard with a MIDI Port
- A MIDI Cable
- A Windows PC (Python 3.12+ recommended)

### Software (one-time installs)
- **Python 3.12 or newer** — download from [python.org](https://python.org/downloads). During install, check **"Add Python to PATH"**
- **Google Chrome** — the project attaches to a live Chrome window
- **loopMIDI** (optional, for virtual keyboard testing without real hardware) — [tobias-erichsen.de/software/loopmidi.html](https://www.tobias-erichsen.de/software/loopmidi.html)
- **VMPK** (optional, virtual on-screen piano for testing) — [vmpk.sourceforge.net](https://vmpk.sourceforge.net)

### Python packages (install once, in a terminal)
```
py -m pip install -r requirements.txt
py -m playwright install chromium
```
Or install manually:
```
py -m pip install mido python-rtmidi chess playwright
py -m playwright install chromium
```

---

## Project Files

| File | Purpose |
|---|---|
| `main.py` | The combined live pipeline — run this to play |
| `chess_mapping.py` | Maps MIDI note numbers to chess squares and special actions |
| `move_engine.py` | Full chess rules engine (python-chess wrapper + state machine) |
| `chesscom_relay.py` | Playwright browser automation — clicks moves on chess.com |
| `board_sync.py` | Detects the opponent's moves from the DOM and syncs the board |
| `midi_listener.py` | Standalone MIDI listener for testing/debugging the keyboard |
| `MIDI_Chess_Key_Mapping.xlsx` | Reference spreadsheet — full key-to-square mapping |
| `requirements.txt` | Python package dependencies — install with `py -m pip install -r requirements.txt` |
| `.gitignore` | Prevents sensitive/generated files from being committed to Git |
| `test_single_move.py` | Isolated test: click one move on chess.com |
| `test_promotion.py` | Isolated test: click a promotion move on chess.com |

All files must be in the **same folder** to run correctly.

---

## Key Mapping Overview

The 88-key piano is divided into three zones:

**Board squares (64 keys): A1 → C7 (MIDI 33–96)**
Every key — white and black — maps to a chess square in order:
a1, b1, c1 ... h1, a2, b2 ... h8 (ascending pitch = ascending rank)

**Special actions — low zone (12 keys): A0 → G#1 (MIDI 21–32)**

| Key | MIDI | Action |
|---|---|---|
| A0 | 21 | Resign |
| A#0 | 22 | Offer / Accept Draw |
| B0 | 23 | Castle — Black Kingside (e8→g8) |
| C1 | 24 | Castle — Black Queenside (e8→c8) |
| C#1 | 25 | Undo / Cancel Selection |
| D#1 | 28 | Confirm Move |
| E1 | 29 | Capture Flag (informational) |
| G1 | 31 | Castle — White Kingside (e1→g1) |
| G#1 | 32 | Castle — White Queenside (e1→c1) |

**Special actions — high zone (12 keys): C#7 → C8 (MIDI 97–108)**

| Key | MIDI | Action |
|---|---|---|
| C#7 | 97 | Promote — Queen |
| D7 | 98 | Promote — Rook |
| D#7 | 99 | Promote — Bishop |
| E7 | 100 | Promote — Knight |

See `MIDI_Chess_Key_Mapping.xlsx` for the complete reference.

---

## How to Play a Move

**Normal move:**
1. Press the origin square key (e.g. E2 for your pawn)
2. Press the destination square key (e.g. E4)
3. Press **Confirm Move** (MIDI 28 / D#1 key)

**Castling:**
1. Press the appropriate castle key (e.g. White Kingside = G1 key)
2. Press **Confirm Move**

**Promotion:**
1. Press the pawn's origin square
2. Press the back-rank destination square
3. Press a **Promote** key (e.g. Promote Queen = C#7) — this auto-confirms, no Confirm Move needed

**Undo / cancel a selection:**  
Press **Undo** (MIDI 25 / C#1) at any time before confirming

**Resign:**  
Press the **Resign** key (MIDI 21 / A0) — the program clicks Resign on chess.com and confirms the popup automatically

---

## Per-Session Startup (Every Time You Play)

Follow these steps in order each session:

### Step 1 — Launch Chrome in debug mode

Open PowerShell and run:
```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\chrome-debug-profile"
```

> **Important:** This must be a fresh Chrome launch using the dedicated debug profile — not your normal Chrome window. Using a separate `--user-data-dir` prevents Chrome from silently merging into an existing session and failing to open the debug port.

### Step 2 — Verify the debug port is active (optional but recommended)

In the Chrome window that just opened, visit:
```
http://localhost:9222/json/version
```
If it returns a JSON response with browser info, the debug port is active and ready. If you see a connection error, Chrome didn't open the debug port — close all Chrome windows, kill any remaining `chrome.exe` processes in Task Manager, and retry Step 1.

### Step 3 — Log in to chess.com and start a game

In that same Chrome window:
1. Go to [chess.com](https://chess.com) and log in
2. Start a game against a computer opponent (or a consenting human)
3. Leave the game at the starting position — do not make any moves yet

### Step 4 — Power on your keyboard and plug it in

Connect your keyboard to your PC via the USB-A to USB-B cable. Windows should play its USB-connected chime. If you see "Unknown USB Device" or Code 43 in Device Manager, try a different USB port or a different cable (a bad data cable is the most common cause of this error).

### Step 5 — Run the program

Open a terminal, navigate to your project folder, and run:
```
cd path\to\your\chess_midi
py main.py
```

### Step 6 — Follow the startup prompts

The program will:
1. Connect to your chess.com tab automatically
2. List available MIDI input ports — type the number next to your keyboard's port and press Enter
3. Ask which color you're playing (`w` or `b`) — press Enter
4. If playing as **Black**: the program automatically waits for the bot's opening move before you play anything
5. If playing as **White**: start playing immediately

### Step 7 — Play

Press keys on your piano to make moves. The terminal prints every key press, the engine's response, and confirms when moves are relayed to chess.com and when the opponent's moves are detected.

To quit at any time: press **Ctrl+C** in the terminal. The final board state and move history will be printed.

---

## Testing Without a Real Keyboard (Virtual MIDI Setup)

If your keyboard isn't available, you can test using a virtual MIDI port:

1. Open **loopMIDI**, create a virtual port (e.g. `ChessKeyboard`)
2. Open **VMPK**, go to Edit → MIDI Connections, set Output to your loopMIDI port
3. In VMPK settings, make sure **"Enable Mouse Input"** is checked
4. Run `py main.py` and select the loopMIDI port when prompted
5. Click or press keys in VMPK to send MIDI notes

---

## Troubleshooting

**"pip is not recognized"**  
Use `py -m pip install ...` instead of `pip install ...` on Windows.

**Chrome debug port not connecting (ECONNREFUSED)**  
- Kill all Chrome processes: `taskkill /F /IM chrome.exe /T`
- Relaunch using the exact command in Step 1, including `--user-data-dir`
- Verify at `http://localhost:9222/json/version` before running the script

**Keyboard not showing up in MIDI port list**  
- Check Device Manager → "Sound, video and game controllers" for your keyboard
- If you see "Unknown USB Device" or Code 43, try a different USB port or cable
- A cable that is power-only (not data) will connect physically but produce Code 43 — try a cable confirmed to carry data (e.g. one from a printer)

**Board out of sync after opponent move**  
The program prints a warning if it can't detect the opponent's move. If this happens, the internal board has diverged from chess.com. You can continue playing but move validation may reject legal moves or allow illegal ones. Restarting `main.py` mid-game is not currently supported — restarting will reset the internal board to the starting position.

**"No piece of the side to move" when pressing a square**  
Either it's not your turn yet (the bot is still thinking), or the internal board is out of sync. Wait a moment and try again — if the bot's move wasn't detected, check the terminal for a sync warning.

---

## Known Limitations

- **Resign** is automated for bot games only. Human-game resign uses a different button on chess.com (not yet wired up).
- **Draw offers** are not automated — chess.com bots don't support draw offers, and the human-game draw button hasn't been inspected yet.
- **Restarting mid-game** resets the internal board to the starting position, causing sync issues. Always start `main.py` at the beginning of a new game.
- **Debug output** is currently enabled by default (verbose sync messages print after each opponent move). This can be disabled by changing `debug=True` to `debug=False` in the `wait_for_opponent_move` call in `main.py`.

---

## Project Summary

Built entirely from scratch over a single session, this project chains together:
- **mido + python-rtmidi** for live MIDI input from a physical piano keyboard
- A custom **88-key → chess-square mapping** (chromatic, linear by rank)
- A **move state machine** (origin → destination → confirm, with castling/promotion/undo)
- **python-chess** for full rules validation, board state, and game-end detection
- **Playwright** browser automation to click moves on chess.com's live board
- A **DOM-polling board sync** layer that detects opponent moves from chess.com's piece elements and pushes them onto the internal board automatically

