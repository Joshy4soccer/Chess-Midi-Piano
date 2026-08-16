"""
chesscom_relay.py

Relays validated chess moves (from move_engine.py / python-chess) onto a live
chess.com game in a real browser, using Playwright.

IMPORTANT - how this is meant to be used:
    - You open chess.com yourself, log in, and start a game manually.
    - This script ATTACHES to that already-open browser/page rather than
      launching a fresh automated session, so you stay in control of login,
      game setup, and choosing your opponent (computer or a consenting human).
    - It only clicks squares in response to YOUR validated key presses --
      it does not move on its own or play anything you didn't input.

Square ID format confirmed from chess.com's live DOM (as of this project):
    Each piece/square element carries a class like "square-81" where the
    first digit is the file (a=1 ... h=8) and the second digit is the rank.
    Example: e4 -> "square-54", h1 -> "square-81".

Requires:
    pip install playwright chess
    playwright install chromium   (one-time browser download for Playwright)
"""

import chess
from playwright.sync_api import sync_playwright, Page

FILE_TO_NUM = {f: i + 1 for i, f in enumerate("abcdefgh")}

PROMOTION_PIECE_TO_CHESSCOM = {
    chess.QUEEN: "q",
    chess.ROOK: "r",
    chess.BISHOP: "b",
    chess.KNIGHT: "n",
}


def square_to_css_id(square: str) -> str:
    """Convert a square like 'e4' to chess.com's element class id 'square-54'."""
    file_char, rank_char = square[0], square[1]
    return f"square-{FILE_TO_NUM[file_char]}{rank_char}"


def square_index_to_name(square_index: int) -> str:
    """Convert a python-chess square index (0-63) to 'e4' style notation."""
    return chess.square_name(square_index)


class ChessComRelay:
    def __init__(self, page: Page):
        self.page = page

    def play_move(self, move: chess.Move, color: bool):
        """
        Take a validated chess.Move (already confirmed legal by move_engine.py)
        and click it onto the chess.com board: origin square, then destination
        square. Handles promotion by clicking the appropriate piece in the
        promotion popup afterward, if needed.

        `color` should be chess.WHITE or chess.BLACK -- i.e. whichever side
        made this move (move_engine.py's board.turn *before* the move was
        pushed). This is needed to pick the right promotion-piece class
        ('wq' vs 'bq', etc.) if the move is a promotion.
        """
        origin = square_index_to_name(move.from_square)
        dest = square_index_to_name(move.to_square)

        self._click_square(origin)
        self._click_square(dest, is_destination=True)

        if move.promotion is not None:
            self._handle_promotion_popup(move.promotion, color)

    def _click_square(self, square: str, is_destination: bool = False):
        css_id = square_to_css_id(square)

        if is_destination:
            # chess.com renders a separate "hint" overlay div on legal
            # destination squares once a piece is selected (e.g. for moving
            # to an empty square). It only exists after the origin click,
            # so we check for it first. If the destination square already
            # has a piece on it (a capture), there's no hint div -- the
            # piece/square element itself is the click target instead.
            hint_selector = f".hint.{css_id}"
            hint_locator = self.page.locator(hint_selector)
            if hint_locator.count() > 0:
                # force=True: chess.com overlays a coordinate-label SVG
                # ("coordinates outside") across the board that Playwright's
                # normal actionability check sees as blocking the click,
                # even though it doesn't visually block a real user. We've
                # confirmed the resolved element is correct, so it's safe
                # to bypass that check here.
                hint_locator.first.click(force=True)
                return

        # fallback: click the plain square/piece element directly
        # (used for the origin square, and for destination squares that
        # are captures rather than moves to an empty square)
        selector = f".{css_id}"
        locator = self.page.locator(selector).first
        locator.click(force=True)

    def _handle_promotion_popup(self, promotion_piece: int, color: bool):
        """
        Click the correct piece in chess.com's promotion popup.

        Confirmed DOM structure:
            <div class="promotion-window top promotion-window--visible">
                <div class="promotion-piece wb"></div>
                <div class="promotion-piece wn"></div>
                <div class="promotion-piece wq"></div>
                <div class="promotion-piece wr"></div>
            </div>

        Each choice uses the same color+piece-letter convention as board
        pieces (e.g. 'wq' = white queen, 'bn' = black knight). The popup
        container carries a 'promotion-window--visible' class while open,
        which we wait for before trying to click a choice.
        """
        piece_letter = PROMOTION_PIECE_TO_CHESSCOM[promotion_piece]
        color_letter = "w" if color == chess.WHITE else "b"
        choice_class = f"{color_letter}{piece_letter}"

        # Wait for the popup to actually be visible before trying to click --
        # it may take a moment to render after the pawn reaches the back rank.
        self.page.locator(".promotion-window--visible").first.wait_for(state="visible", timeout=5000)

        selector = f".promotion-piece.{choice_class}"
        self.page.locator(selector).first.click(force=True)

    def resign(self):
        """
        Click the Resign button and confirm the resignation popup.

        Confirmed DOM (bot game variant):
            <button aria-label="Resign" class="cc-button-component ...">

        Confirmation popup distinguishes its two buttons by class:
            Cancel -> cc-button-secondary
            Resign -> cc-button-danger
        We target by aria-label / cc-button-danger rather than button text,
        since text could theoretically be localized for non-English users.

        NOTE: this targets the BOT-game resign button specifically
        (aria-label="Resign" on a cc-button-component). The human-game
        variant uses a different class ("resign-button-component") --
        if you're playing a human opponent, this method will need a
        fallback selector added for that case.
        """
        resign_button = self.page.locator('button[aria-label="Resign"]').first
        resign_button.click(force=True)

        # Confirm in the popup that appears
        confirm_button = self.page.locator("button.cc-button-danger").first
        confirm_button.wait_for(state="visible", timeout=5000)
        confirm_button.click(force=True)


def attach_to_existing_browser(cdp_url: str = "http://localhost:9222"):
    """
    Attaches to a browser YOU already launched with remote debugging enabled,
    rather than Playwright launching its own throwaway browser. This lets you
    log into chess.com and start the game manually first.

    To launch Chrome with debugging enabled (Windows example, PowerShell):
        & "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" `
            --remote-debugging-port=9222 `
            --user-data-dir="C:\\chrome-debug-profile"

    (A dedicated --user-data-dir is important -- if Chrome merges into an
    already-running session on your normal profile, the debug port silently
    never opens.)

    Searches open tabs for one already on chess.com, rather than assuming
    it's the first tab (a fresh debug launch may open a blank tab first).
    Raises RuntimeError if no chess.com tab is found.
    """
    playwright = sync_playwright().start()
    browser = playwright.chromium.connect_over_cdp(cdp_url)
    context = browser.contexts[0]

    chess_page = None
    for page in context.pages:
        if "chess.com" in page.url:
            chess_page = page
            break

    if chess_page is None:
        raise RuntimeError(
            "No chess.com tab found among open pages. "
            "Make sure chess.com is open in the debugged Chrome window."
        )

    return playwright, browser, chess_page


if __name__ == "__main__":
    # Quick offline self-test of the pure conversion logic (no browser needed)
    tests = [("e4", "square-54"), ("a1", "square-11"), ("h8", "square-88"), ("d1", "square-41")]
    for square, expected in tests:
        result = square_to_css_id(square)
        status = "OK" if result == expected else "FAIL"
        print(f"[{status}] {square} -> {result} (expected {expected})")
