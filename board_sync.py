"""
board_sync.py

Reads chess.com's live board state from the DOM and detects when the
opponent (bot) plays a move, so the internal python-chess board stays
synchronized without the user having to input both sides.

How it works:
    1. After the user's move is relayed, take a snapshot of all piece
       positions on the board (by reading every .piece element's classes).
    2. Poll the DOM every 200ms until the snapshot changes.
    3. Diff before/after to determine which squares changed.
    4. Translate the diff into a chess.Move and push it onto the engine's
       internal board.

Confirmed DOM structure (from live inspection):
    <div class="piece wp square-54" style></div>
    <div class="piece bp square-44" style></div>

    - "piece" is the shared base class
    - color+type: "wp","wn","wb","wr","wq","wk" / "bp","bn","bb","br","bq","bk"
    - "square-{file}{rank}" where file=1(a)..8(h), rank=1..8
    - The square-XX class reflects CURRENT position, not starting position
"""

import time
import chess
from playwright.sync_api import Page

# How long to wait between DOM snapshots while polling for the bot's move
POLL_INTERVAL_MS = 200

# Maximum time to wait for the bot to respond before giving up (ms)
# Set generously since some bots (especially higher difficulty) may think longer
POLL_TIMEOUT_MS = 60_000

# chess.com piece-class suffix -> python-chess piece type
PIECE_TYPE_MAP = {
    "p": chess.PAWN,
    "n": chess.KNIGHT,
    "b": chess.BISHOP,
    "r": chess.ROOK,
    "q": chess.QUEEN,
    "k": chess.KING,
}


def read_board_snapshot(page: Page) -> dict:
    """
    Read all piece positions currently shown on chess.com's board.

    Returns a dict mapping square name -> (color, piece_type), e.g.:
        {"e4": (chess.WHITE, chess.PAWN), "d4": (chess.BLACK, chess.PAWN), ...}
    """
    snapshot = {}

    # Grab the class attribute of every element with class "piece"
    piece_classes = page.evaluate("""
        () => Array.from(document.querySelectorAll('.piece'))
                   .map(el => el.className)
    """)

    for class_str in piece_classes:
        classes = class_str.split()
        square_class = None
        color = None
        piece_type = None

        for cls in classes:
            if cls.startswith("square-") and len(cls) == 9:
                # square-{file}{rank} e.g. "square-54"
                file_num = int(cls[7])
                rank_num = int(cls[8])
                file_char = "abcdefgh"[file_num - 1]
                square_class = f"{file_char}{rank_num}"
            elif len(cls) == 2 and cls[0] in "wb" and cls[1] in "pnbrqk":
                color = chess.WHITE if cls[0] == "w" else chess.BLACK
                piece_type = PIECE_TYPE_MAP[cls[1]]

        if square_class and color is not None and piece_type is not None:
            snapshot[square_class] = (color, piece_type)

    return snapshot


def snapshots_differ(before: dict, after: dict) -> bool:
    """Return True if any piece position changed between two snapshots."""
    return before != after


def diff_snapshots(before: dict, after: dict) -> dict:
    """
    Return a dict of squares that changed between two snapshots.
    Format: {square: ("before", before_value), ("after", after_value)}
    where values are (color, piece_type) tuples or None if the square
    was empty in that snapshot.
    """
    all_squares = set(before.keys()) | set(after.keys())
    changes = {}
    for sq in all_squares:
        b = before.get(sq)
        a = after.get(sq)
        if b != a:
            changes[sq] = {"before": b, "after": a}
    return changes


def infer_move_from_diff(changes: dict, board: chess.Board) -> chess.Move:
    """
    Translate a position diff into a chess.Move.

    Handles normal moves, captures, castling, en passant, and promotion
    by reasoning about which squares gained/lost pieces and what the
    python-chess board says is legal from the resulting position.

    Returns the inferred chess.Move, or None if inference fails.
    """
    # Squares that lost a piece (candidate origins)
    lost = {sq: info["before"] for sq, info in changes.items() if info["before"] is not None and info["after"] is None}
    # Squares that gained a piece (candidate destinations)
    gained = {sq: info["after"] for sq, info in changes.items() if info["after"] is not None and info["before"] is None}
    # Squares where the piece changed (e.g. promotion: pawn -> queen on same square, unlikely but safe to check)
    changed = {sq: (info["before"], info["after"]) for sq, info in changes.items()
               if info["before"] is not None and info["after"] is not None}

    side_to_move = board.turn  # who just moved (opponent from our perspective)

    # ---- Normal move (1 lost, 1 gained, same piece type) ----
    if len(lost) == 1 and len(gained) == 1 and len(changed) == 0:
        origin = list(lost.keys())[0]
        dest = list(gained.keys())[0]
        move = chess.Move(chess.parse_square(origin), chess.parse_square(dest))
        if move in board.legal_moves:
            return move

    # ---- Capture (1 lost on origin, destination changed from enemy to mover's piece) ----
    if len(lost) == 1 and len(gained) == 0 and len(changed) == 1:
        origin = list(lost.keys())[0]
        dest = list(changed.keys())[0]
        move = chess.Move(chess.parse_square(origin), chess.parse_square(dest))
        if move in board.legal_moves:
            return move

    # ---- Promotion (pawn lost on 7th rank, any piece gained on 8th rank) ----
    if len(lost) == 1 and len(gained) == 1:
        origin = list(lost.keys())[0]
        dest = list(gained.keys())[0]
        gained_piece = gained[dest]
        if gained_piece is not None and gained_piece[1] != chess.PAWN:
            promotion_type = gained_piece[1]
            move = chess.Move(
                chess.parse_square(origin),
                chess.parse_square(dest),
                promotion=promotion_type
            )
            if move in board.legal_moves:
                return move

    # ---- Castling (king + rook both move) ----
    if len(lost) == 2 and len(gained) == 2:
        # Find which lost square had the king
        king_origin = None
        for sq, piece in lost.items():
            if piece is not None and piece[1] == chess.KING:
                king_origin = sq
                break
        if king_origin:
            # Try all legal castling moves from the king's origin
            for move in board.legal_moves:
                if board.is_castling(move) and chess.square_name(move.from_square) == king_origin:
                    return move

    # ---- En passant (pawn moves diagonally, captured pawn disappears from different rank) ----
    if len(lost) == 2 and len(gained) == 1:
        for move in board.legal_moves:
            if board.is_en_passant(move):
                if chess.square_name(move.to_square) in gained:
                    return move

    # Fallback: try all legal moves and find one that matches the gained squares
    for move in board.legal_moves:
        if chess.square_name(move.to_square) in gained:
            if chess.square_name(move.from_square) in lost:
                return move

    return None


def wait_for_opponent_move(page: Page, board: chess.Board,
                           timeout_ms: int = POLL_TIMEOUT_MS,
                           poll_interval_ms: int = POLL_INTERVAL_MS,
                           settle_delay_ms: int = 600,
                           debug: bool = False) -> chess.Move:
    """
    Poll the DOM until the opponent's move appears, then infer and return
    the chess.Move that was played.

    Should be called immediately after relaying the user's move to chess.com.
    Returns the opponent's chess.Move, or None if timeout is reached or
    inference fails.

    settle_delay_ms: how long to wait after first detecting ANY change before
    taking the final snapshot for diffing. This is critical -- chess.com
    animates piece movement, and polling mid-animation produces partial
    snapshots that break inference. We wait for the animation to fully
    settle before comparing before vs after.
    """
    before = read_board_snapshot(page)
    elapsed = 0

    while elapsed < timeout_ms:
        time.sleep(poll_interval_ms / 1000)
        elapsed += poll_interval_ms

        interim = read_board_snapshot(page)
        if not snapshots_differ(before, interim):
            continue

        # Something changed -- wait for the animation to fully settle
        # before taking the definitive "after" snapshot for diffing.
        time.sleep(settle_delay_ms / 1000)
        elapsed += settle_delay_ms
        after = read_board_snapshot(page)

        # Diff against the original "before" state, not the mid-animation
        # interim state -- this gives us the complete picture of what changed.
        changes = diff_snapshots(before, after)

        if debug:
            print(f"\n  [sync debug] Detected {len(changes)} changed squares:")
            for sq, info in changes.items():
                b = info['before']
                a = info['after']
                b_str = f"{'W' if b[0]==chess.WHITE else 'B'}{chess.piece_symbol(b[1]).upper()}" if b else "empty"
                a_str = f"{'W' if a[0]==chess.WHITE else 'B'}{chess.piece_symbol(a[1]).upper()}" if a else "empty"
                print(f"    {sq}: {b_str} -> {a_str}")
            lost = {sq: info["before"] for sq, info in changes.items() if info["before"] is not None and info["after"] is None}
            gained = {sq: info["after"] for sq, info in changes.items() if info["after"] is not None and info["before"] is None}
            changed = {sq: (info["before"], info["after"]) for sq, info in changes.items()
                       if info["before"] is not None and info["after"] is not None}
            print(f"  [sync debug] lost={list(lost.keys())} gained={list(gained.keys())} changed={list(changed.keys())}")

        move = infer_move_from_diff(changes, board)

        if move is not None:
            return move

        # Inference failed even after settling -- update baseline and keep
        # watching in case we caught something unrelated (e.g. UI animation,
        # highlight overlay briefly affecting the DOM).
        before = after
        print(f"  [sync debug] Inference failed after settling -- watching for further changes.")

    print("  [sync] Timeout waiting for opponent move -- board may be out of sync.")
    return None


if __name__ == "__main__":
    # Offline self-test: confirm the snapshot parser handles class strings correctly
    test_cases = [
        ("piece wp square-54", "e4", chess.WHITE, chess.PAWN),
        ("piece bp square-44", "d4", chess.BLACK, chess.PAWN),
        ("piece wr square-81", "h1", chess.WHITE, chess.ROOK),
        ("piece bk square-58", "e8", chess.BLACK, chess.KING),
    ]

    print("Testing snapshot parser...")
    for class_str, expected_sq, expected_color, expected_type in test_cases:
        classes = class_str.split()
        square_class = color = piece_type = None
        for cls in classes:
            if cls.startswith("square-") and len(cls) == 9:
                file_num = int(cls[7])
                rank_num = int(cls[8])
                file_char = "abcdefgh"[file_num - 1]
                square_class = f"{file_char}{rank_num}"
            elif len(cls) == 2 and cls[0] in "wb" and cls[1] in "pnbrqk":
                color = chess.WHITE if cls[0] == "w" else chess.BLACK
                piece_type = PIECE_TYPE_MAP[cls[1]]

        sq_ok = square_class == expected_sq
        color_ok = color == expected_color
        type_ok = piece_type == expected_type
        status = "OK" if (sq_ok and color_ok and type_ok) else "FAIL"
        print(f"  [{status}] '{class_str}' -> {square_class} "
              f"({'W' if color == chess.WHITE else 'B'}{chess.piece_symbol(piece_type).upper() if piece_type else '?'})"
              f" (expected {expected_sq} {'W' if expected_color == chess.WHITE else 'B'}{chess.piece_symbol(expected_type).upper()})")
