"""
main.py

The combined live pipeline: listens to a MIDI keyboard, validates moves
through python-chess, and relays confirmed moves to chess.com via Playwright.

BEFORE RUNNING:
    1. Launch Chrome with a dedicated debug profile (PowerShell):
       & "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" `
           --remote-debugging-port=9222 `
           --user-data-dir="C:\\chrome-debug-profile"
    2. In that Chrome window, log into chess.com and start a game
       (vs. computer or a consenting human opponent).
    3. Open loopMIDI and make sure your virtual/real MIDI port is active.
    4. Run this script:
           py main.py
    5. Pick your MIDI port from the list, then start playing.

Controls (from chess_mapping.py / your spreadsheet):
    - Press any square key to select origin, then destination
    - Press Confirm Move (MIDI 28) to submit a staged move
    - Press a Castle key to stage castling, then Confirm Move to submit
    - Press a Promote key after a pawn reaches the back rank (auto-confirms)
    - Press Undo (MIDI 25) at any time to clear the current selection
    - Press Resign (MIDI 21) to resign the game on chess.com (works for
      bot games; human-game resign uses a different button and isn't
      wired up yet)
    - Press Offer Draw (MIDI 22) -- not automated yet (chess.com bots
      don't support draw offers); handle this manually for human games
"""

import sys
from typing import Optional
import mido
import chess

from chess_mapping import midi_to_label, note_name
from move_engine import MoveEngine
from chesscom_relay import ChessComRelay, attach_to_existing_browser
from board_sync import wait_for_opponent_move

CDP_URL = "http://localhost:9222"

# Game-level actions that are handled as messages only, not board moves.
# (Resign/draw automation on chess.com is left for a future enhancement.)
GAME_LEVEL_ACTIONS = {"RESIGN", "OFFER_DRAW"}


def list_and_choose_port() -> Optional[str]:
    ports = mido.get_input_names()
    if not ports:
        print("No MIDI input ports found.")
        print("Make sure loopMIDI is running (or your keyboard is plugged in).")
        return None
    print("Available MIDI input ports:")
    for i, p in enumerate(ports):
        print(f"  [{i}] {p}")
    while True:
        choice = input("\nEnter port number to open: ").strip()
        if choice.isdigit() and 0 <= int(choice) < len(ports):
            return ports[int(choice)]
        print("Invalid choice, try again.")


def main():
    # ---- Step 1: Connect to chess.com via Playwright ----
    print(f"Connecting to Chrome at {CDP_URL} ...")
    try:
        playwright, browser, chess_page = attach_to_existing_browser(CDP_URL)
    except Exception as e:
        print(f"\nERROR connecting to Chrome: {e}")
        print("Make sure Chrome was launched with --remote-debugging-port=9222")
        print("and chess.com is open in that window.")
        sys.exit(1)

    print(f"Connected to chess.com tab: {chess_page.url}")
    relay = ChessComRelay(chess_page)

    # ---- Step 2: Open MIDI port ----
    port_name = list_and_choose_port()
    if port_name is None:
        playwright.stop()
        sys.exit(1)

    # ---- Step 3: Initialize move engine + decide which side the user plays ----
    engine = MoveEngine()

    print("\nWhich color are you playing?")
    color_input = input("Enter w (white) or b (black): ").strip().lower()
    playing_as = chess.WHITE if color_input == "w" else chess.BLACK
    opponent_color = chess.BLACK if playing_as == chess.WHITE else chess.WHITE
    print(f"Playing as {'White' if playing_as == chess.WHITE else 'Black'}.")
    print("The program will auto-detect the bot's moves and keep the board in sync.\n")

    # ---- If playing as black, wait for the bot's opening move first ----
    if playing_as == chess.BLACK:
        print("Playing as Black -- waiting for the bot to make its opening move...")
        opening_move = wait_for_opponent_move(chess_page, engine.board, debug=True)
        if opening_move is not None:
            opening_san = engine.board.san(opening_move)
            engine.board.push(opening_move)
            print(f"  -> Bot opened with: {opening_san} -- board synced. Your turn.")
        else:
            print("  -> Could not detect bot's opening move. Board may be out of sync.")
            print("     You can continue playing, but check the board state carefully.")

    print(f"\nOpening MIDI port: {port_name}")
    print("Ready. Start playing -- Ctrl+C to quit.\n")
    print(f"{'KEY':<8} {'NOTE':>5}  {'LABEL':<26} {'ENGINE RESULT'}")
    print("-" * 70)

    # ---- Step 4: Live loop ----
    with mido.open_input(port_name) as inport:
        try:
            for msg in inport:
                # Only act on note_on events with velocity > 0
                # (velocity=0 note_on is equivalent to note_off on many keyboards)
                if not (msg.type == "note_on" and msg.velocity > 0):
                    continue

                label = midi_to_label(msg.note)
                result = engine.handle_label(label)

                print(
                    f"{note_name(msg.note):<8} {msg.note:>5}  "
                    f"{label:<26} {result}"
                )

                # Resign is a game-level action, not a move -- it never sets
                # engine.last_move, so it's handled here directly.
                if label == "RESIGN":
                    try:
                        relay.resign()
                        print("  -> Resignation submitted on chess.com.")
                    except Exception as e:
                        print(f"  -> ERROR submitting resignation: {e}")
                        print("     You may need to resign manually in the browser.")
                    continue

                if label == "OFFER_DRAW":
                    print("  -> Draw offers aren't automated yet (not supported for bot games).")
                    print("     Offer/accept the draw manually in the browser if needed.")
                    continue

                # If a move was just pushed by the engine, relay it to chess.com
                if engine.last_move is not None:
                    move = engine.last_move
                    color = engine.last_color

                    # Clear immediately so we don't relay the same move twice
                    # if a non-move key is pressed before the next real move
                    engine.last_move = None
                    engine.last_color = None

                    # (resign/draw are handled earlier via 'continue', so
                    # this block only ever runs for genuine board moves)
                    try:
                        relay.play_move(move, color)
                        print(f"  -> Relayed to chess.com: {chess.Move.uci(move)}")

                        # Wait for opponent (bot) to respond and sync
                        # internal board -- only if the game isn't over
                        if (not engine.board.is_game_over() and
                                engine.board.turn == opponent_color):
                            print("  -> Waiting for opponent move...")
                            opp_move = wait_for_opponent_move(chess_page, engine.board, debug=True)
                            if opp_move is not None:
                                opp_san = engine.board.san(opp_move)
                                engine.board.push(opp_move)
                                print(f"  -> Opponent played: {opp_san} -- board synced.")
                            else:
                                print("  -> Could not detect opponent move. Board may be out of sync.")
                                print("     Press Undo to reset selection if needed.")

                    except Exception as e:
                        print(f"  -> ERROR relaying to chess.com: {e}")
                        print("     (Move was accepted by the engine but not clicked on the board.)")

        except KeyboardInterrupt:
            print("\n\nStopped.")
            print("\nFinal board state:")
            print(engine.board)
            print(f"\nFEN: {engine.board.fen()}")
            print(f"Move history: {' '.join(str(m) for m in engine.board.move_stack)}")

    playwright.stop()


if __name__ == "__main__":
    main()