"""
move_engine.py

State machine that turns a stream of square/action labels (from chess_mapping.py /
midi_listener.py) into validated chess moves, using python-chess for board state,
legality checking, check/checkmate detection, etc.

States:
    IDLE              - no origin square selected yet
    ORIGIN_SELECTED    - origin chosen, waiting for a destination square or a castle key
    AWAITING_PROMOTION - a pawn move to the back rank was chosen, waiting for piece choice
    AWAITING_CONFIRM   - a move is staged, waiting for the Confirm Move key

Rules implemented (per project decisions):
    - Illegal destination square -> clear selection entirely, back to IDLE
    - Promotion piece key -> auto-submits the move immediately (no Confirm needed)
    - Castle key -> still requires Confirm Move afterward
    - Undo key -> clears any in-progress selection/staged move at any time
"""

import chess

PROMOTION_PIECE_MAP = {
    "PROMOTE_QUEEN": chess.QUEEN,
    "PROMOTE_ROOK": chess.ROOK,
    "PROMOTE_BISHOP": chess.BISHOP,
    "PROMOTE_KNIGHT": chess.KNIGHT,
}

CASTLE_UCI_MAP = {
    "CASTLE_WHITE_KINGSIDE": "e1g1",
    "CASTLE_WHITE_QUEENSIDE": "e1c1",
    "CASTLE_BLACK_KINGSIDE": "e8g8",
    "CASTLE_BLACK_QUEENSIDE": "e8c8",
}

IDLE = "IDLE"
ORIGIN_SELECTED = "ORIGIN_SELECTED"
AWAITING_PROMOTION = "AWAITING_PROMOTION"
AWAITING_CONFIRM = "AWAITING_CONFIRM"


class MoveEngine:
    def __init__(self):
        self.board = chess.Board()
        self.state = IDLE
        self.origin_square = None       # e.g. "e2"
        self.staged_move = None         # a chess.Move, once fully formed
        self.log = []                   # human-readable event log
        self.last_move = None           # the most recently pushed chess.Move (or None)
        self.last_color = None          # chess.WHITE/BLACK -- who made last_move

    # ---- public entry point ----
    def handle_label(self, label: str):
        """
        Feed one label (e.g. 'e2', 'CONFIRM_MOVE', 'CASTLE_WHITE_KINGSIDE',
        'PROMOTE_QUEEN', 'UNDO', 'RESIGN', 'OFFER_DRAW') into the state machine.
        Returns a string describing what happened (for printing/logging).
        """
        if label == "UNMAPPED":
            return self._note("Key not mapped to any square or action -- ignored.")

        if label == "UNDO":
            return self._handle_undo()

        if label == "RESIGN":
            return self._note(f"{'White' if self.board.turn else 'Black'} resigns. (Game-level event -- not a board move.)")

        if label == "OFFER_DRAW":
            return self._note("Draw offered/accepted. (Game-level event -- not a board move.)")

        if label in CASTLE_UCI_MAP:
            return self._handle_castle_key(label)

        if label in PROMOTION_PIECE_MAP:
            return self._handle_promotion_key(label)

        if label == "CONFIRM_MOVE":
            return self._handle_confirm()

        if label == "CAPTURE_FLAG":
            return self._note("Capture flag pressed -- informational only; captures are auto-detected.")

        # otherwise, treat as a square label, e.g. "e2"
        if self._is_square(label):
            return self._handle_square(label)

        return self._note(f"Unrecognized label '{label}' -- ignored.")

    # ---- state handlers ----
    def _handle_square(self, square: str):
        if self.state not in (IDLE, ORIGIN_SELECTED):
            return self._note(f"Ignoring square '{square}' while awaiting promotion/confirm. Press Undo to cancel first.")

        if self.state == IDLE:
            piece = self.board.piece_at(chess.parse_square(square))
            if piece is None or piece.color != self.board.turn:
                return self._note(f"'{square}' has no piece of the side to move -- ignored.")
            self.origin_square = square
            self.state = ORIGIN_SELECTED
            return self._note(f"Origin selected: {square}")

        if self.state == ORIGIN_SELECTED:
            promotion_eligible = self._is_promotion_eligible(self.origin_square, square)

            if promotion_eligible:
                # python-chess requires a promotion piece on the move object itself
                # for it to ever appear in board.legal_moves -- use queen as a
                # placeholder just to confirm the underlying move is legal at all.
                move = self._build_move(self.origin_square, square, promotion=chess.QUEEN)
            else:
                move = self._build_move(self.origin_square, square)

            if move is None or move not in self.board.legal_moves:
                origin = self.origin_square
                self._reset_selection()
                return self._note(f"Illegal move {origin}->{square}. Selection cleared, start over.")

            if promotion_eligible:
                self.staged_move = move  # promotion field will be overwritten when chosen
                self.state = AWAITING_PROMOTION
                return self._note(f"Move {self.origin_square}->{square} staged. Awaiting promotion piece choice.")

            self.staged_move = move
            self.state = AWAITING_CONFIRM
            return self._note(f"Move {self.origin_square}->{square} staged. Press Confirm Move to submit.")

        return self._note("Unexpected state for square input.")

    def _handle_castle_key(self, label: str):
        if self.state == AWAITING_PROMOTION:
            return self._note("Ignoring castle key while awaiting promotion choice. Press Undo to cancel.")

        uci = CASTLE_UCI_MAP[label]
        move = chess.Move.from_uci(uci)
        if move not in self.board.legal_moves:
            self._reset_selection()
            return self._note(f"{label.replace('_', ' ').title()} is not legal right now. Selection cleared.")

        self.staged_move = move
        self.state = AWAITING_CONFIRM
        return self._note(f"{label.replace('_', ' ').title()} staged. Press Confirm Move to submit.")

    def _handle_promotion_key(self, label: str):
        if self.state != AWAITING_PROMOTION:
            return self._note(f"'{label}' pressed but no promotion is pending -- ignored.")

        piece_type = PROMOTION_PIECE_MAP[label]
        base = self.staged_move
        move = chess.Move(base.from_square, base.to_square, promotion=piece_type)
        if move not in self.board.legal_moves:
            self._reset_selection()
            return self._note("Promotion move turned out illegal (unexpected). Selection cleared.")

        # promotion auto-confirms
        result = self._push_move(move)
        self.state = IDLE
        self.origin_square = None
        self.staged_move = None
        return result

    def _handle_confirm(self):
        if self.state != AWAITING_CONFIRM:
            return self._note("Confirm Move pressed but nothing is staged -- ignored.")
        result = self._push_move(self.staged_move)
        self.state = IDLE
        self.origin_square = None
        self.staged_move = None
        return result

    def _handle_undo(self):
        if self.state == IDLE:
            return self._note("Nothing to undo.")
        self._reset_selection()
        return self._note("Selection cleared.")

    # ---- helpers ----
    def _build_move(self, origin: str, dest: str, promotion=None):
        try:
            uci = origin + dest
            move = chess.Move.from_uci(uci)
            if promotion is not None:
                move = chess.Move(move.from_square, move.to_square, promotion=promotion)
            return move
        except ValueError:
            return None

    def _is_promotion_eligible(self, origin: str, dest: str) -> bool:
        sq = chess.parse_square(origin)
        piece = self.board.piece_at(sq)
        if piece is None or piece.piece_type != chess.PAWN:
            return False
        dest_rank = chess.square_rank(chess.parse_square(dest))
        return dest_rank == 7 or dest_rank == 0  # back rank for either color

    def _push_move(self, move: chess.Move):
        san = self.board.san(move)
        # Record color and move BEFORE pushing -- board.turn flips after push
        self.last_color = self.board.turn
        self.last_move = move
        self.board.push(move)
        status = ""
        if self.board.is_checkmate():
            status = " -- CHECKMATE"
        elif self.board.is_check():
            status = " -- check"
        elif self.board.is_stalemate():
            status = " -- STALEMATE"
        elif self.board.is_insufficient_material():
            status = " -- DRAW (insufficient material)"
        return self._note(f"Move played: {san}{status}")

    def _reset_selection(self):
        self.state = IDLE
        self.origin_square = None
        self.staged_move = None

    def _is_square(self, label: str) -> bool:
        return len(label) == 2 and label[0] in "abcdefgh" and label[1] in "12345678"

    def _note(self, msg: str) -> str:
        self.log.append(msg)
        return msg


if __name__ == "__main__":
    # Quick smoke test: play 1. e4 e5 2. Nf3 and confirm board state updates
    engine = MoveEngine()
    sequence = ["e2", "e4", "CONFIRM_MOVE", "e7", "e5", "CONFIRM_MOVE", "g1", "f3", "CONFIRM_MOVE"]
    for label in sequence:
        print(f"  [{label:>14}] -> {engine.handle_label(label)}")
    print()
    print(engine.board)
    print()
    print("FEN:", engine.board.fen())
