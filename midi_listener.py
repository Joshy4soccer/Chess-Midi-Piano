"""
midi_listener.py

Listens to a MIDI input port and translates note-on events into chess
squares or special actions using chess_mapping.py.

Run this on YOUR machine (not in a sandbox) once you have:
  pip install mido python-rtmidi

Usage:
    python midi_listener.py            # lists ports, then prompts you to pick one
    python midi_listener.py "Port Name" # opens a specific port by (partial) name
"""

import sys
from typing import Optional
import mido
from chess_mapping import midi_to_label, note_name
from move_engine import MoveEngine


def list_ports():
    ports = mido.get_input_names()
    if not ports:
        print("No MIDI input ports found.")
        print("- If using a real keyboard: check the USB cable and that the keyboard is powered on.")
        print("- If using a virtual port: make sure your virtual MIDI driver/app is running first.")
        return []
    print("Available MIDI input ports:")
    for i, p in enumerate(ports):
        print(f"  [{i}] {p}")
    return ports


def choose_port(requested_name: Optional[str]):
    ports = list_ports()
    if not ports:
        sys.exit(1)

    if requested_name:
        matches = [p for p in ports if requested_name.lower() in p.lower()]
        if not matches:
            print(f"\nNo port matched '{requested_name}'. Pick from the list above instead.")
        elif len(matches) == 1:
            return matches[0]
        else:
            print(f"\nMultiple ports matched '{requested_name}': {matches}. Pick one explicitly below.")

    # interactive fallback
    while True:
        choice = input("\nEnter port number to open: ").strip()
        if choice.isdigit() and 0 <= int(choice) < len(ports):
            return ports[int(choice)]
        print("Invalid choice, try again.")


def main():
    requested = sys.argv[1] if len(sys.argv) > 1 else None
    port_name = choose_port(requested)

    print(f"\nOpening port: {port_name}")
    print("Listening for notes. Press Ctrl+C to stop.\n")

    engine = MoveEngine()

    with mido.open_input(port_name) as inport:
        try:
            for msg in inport:
                if msg.type == "note_on" and msg.velocity > 0:
                    label = midi_to_label(msg.note)
                    result = engine.handle_label(label)
                    print(f"note_on  note={msg.note:>3} ({note_name(msg.note):>4})  velocity={msg.velocity:>3}  ->  {label:<24}  {result}")
                elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                    pass  # note_off events aren't used by the move engine -- moves are driven by note_on only
        except KeyboardInterrupt:
            print("\nStopped.")
            print("\nFinal board:")
            print(engine.board)
            print("\nFEN:", engine.board.fen())


if __name__ == "__main__":
    main()
