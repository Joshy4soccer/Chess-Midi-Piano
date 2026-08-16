"""
chess_mapping.py

Single source of truth for MIDI note <-> chess square / special-action mapping.
Keep this in sync with MIDI_Chess_Key_Mapping.xlsx -- if you change one, change the other.
"""

NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

# ---- Board mapping: MIDI 33 (A1) .. MIDI 96 (C7) -> a1..h8, linear by rank ----
BOARD_START_MIDI = 33  # A1
FILES = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h']

NOTE_TO_SQUARE = {}
SQUARE_TO_NOTE = {}
for rank in range(1, 9):
    for f in FILES:
        midi_num = BOARD_START_MIDI + (rank - 1) * 8 + FILES.index(f)
        square = f"{f}{rank}"
        NOTE_TO_SQUARE[midi_num] = square
        SQUARE_TO_NOTE[square] = midi_num

# ---- Special action keys: low zone (21-32) and high zone (97-108) ----
SPECIAL_ACTIONS = {
    21: "RESIGN",
    22: "OFFER_DRAW",
    23: "CASTLE_BLACK_KINGSIDE",
    24: "CASTLE_BLACK_QUEENSIDE",
    25: "UNDO",
    28: "CONFIRM_MOVE",
    29: "CAPTURE_FLAG",
    31: "CASTLE_WHITE_KINGSIDE",
    32: "CASTLE_WHITE_QUEENSIDE",
    97: "PROMOTE_QUEEN",
    98: "PROMOTE_ROOK",
    99: "PROMOTE_BISHOP",
    100: "PROMOTE_KNIGHT",
}


def note_name(midi_num: int) -> str:
    octave = (midi_num // 12) - 1
    return f"{NOTE_NAMES[midi_num % 12]}{octave}"


def midi_to_label(midi_num: int) -> str:
    """
    Translate a MIDI note number into a human-readable label:
    a chess square, a named special action, or 'UNMAPPED' if outside all ranges.
    """
    if midi_num in NOTE_TO_SQUARE:
        return NOTE_TO_SQUARE[midi_num]
    if midi_num in SPECIAL_ACTIONS:
        return SPECIAL_ACTIONS[midi_num]
    return "UNMAPPED"


def square_to_midi(square: str) -> int:
    return SQUARE_TO_NOTE[square]


if __name__ == "__main__":
    # quick self-test when run directly
    assert NOTE_TO_SQUARE[33] == "a1"
    assert NOTE_TO_SQUARE[96] == "h8"
    assert len(NOTE_TO_SQUARE) == 64
    assert SPECIAL_ACTIONS[31] == "CASTLE_WHITE_KINGSIDE"
    print("chess_mapping.py self-test passed.")
    print(f"Lowest board key: MIDI 33 = {note_name(33)} -> {NOTE_TO_SQUARE[33]}")
    print(f"Highest board key: MIDI 96 = {note_name(96)} -> {NOTE_TO_SQUARE[96]}")
