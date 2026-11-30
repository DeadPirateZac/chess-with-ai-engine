"""
Tests the click/keyboard logic of the Pygame front end without opening a window.
pygame is replaced by a mock, so these also run on machines with no display (e.g. CI).
"""
import importlib
import sys
from contextlib import contextmanager
from unittest.mock import MagicMock

from chessapp.ChessEngine import GameState


class FakeRect:
    """Just enough of pygame.Rect for the click logic."""

    def __init__(self, left, top, width, height):
        self.left, self.top, self.width, self.height = left, top, width, height

    @property
    def center(self):
        return (self.left + self.width // 2, self.top + self.height // 2)

    def collidepoint(self, pos):
        x, y = pos
        return self.left <= x < self.left + self.width and self.top <= y < self.top + self.height


@contextmanager
def chessMain():
    saved = {name: sys.modules.get(name) for name in ("pygame", "chessapp.ChessMain")}
    fake = MagicMock()
    fake.Rect = FakeRect
    sys.modules["pygame"] = fake
    sys.modules.pop("chessapp.ChessMain", None)
    try:
        yield importlib.import_module("chessapp.ChessMain")
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def newGame(ui, fen):
    game = ui.Game(True, True, 1)
    game.gs = GameState.fromFen(fen)
    game.validMoves = game.gs.getValidMoves()
    return game


def squarePixel(ui, row, col):
    return (col * ui.SQ_SIZE + 5, row * ui.SQ_SIZE + 5)


PROMO_FEN = "8/P6k/8/8/8/8/8/K7 w - - 0 1"


def test_promotion_opens_picker_instead_of_auto_queening():
    with chessMain() as ui:
        game = newGame(ui, PROMO_FEN)
        game.handleClick(squarePixel(ui, 1, 0))      # a7
        game.handleClick(squarePixel(ui, 0, 0))      # a8
        assert game.promotion is not None and len(game.promotion) == 4
        assert [m.promotionChoice for m in game.promotion] == ["Q", "R", "B", "N"]
        assert not game.gs.moveLog


def test_clicking_a_choice_promotes_to_that_piece():
    with chessMain() as ui:
        for index, expected in enumerate(["wQ", "wR", "wB", "wN"]):
            game = newGame(ui, PROMO_FEN)
            game.handleClick(squarePixel(ui, 1, 0))
            game.handleClick(squarePixel(ui, 0, 0))
            game.handleClick(ui.promotionRects()[index].center)
            assert game.promotion is None
            assert game.gs.board[0][0] == expected


def test_clicking_outside_the_picker_cancels():
    with chessMain() as ui:
        game = newGame(ui, PROMO_FEN)
        game.handleClick(squarePixel(ui, 1, 0))
        game.handleClick(squarePixel(ui, 0, 0))
        game.handleClick((5, ui.BOARD_SIZE - 5))
        assert game.promotion is None and not game.gs.moveLog


def test_keyboard_choice_and_escape():
    with chessMain() as ui:
        game = newGame(ui, PROMO_FEN)
        game.handleClick(squarePixel(ui, 1, 0))
        game.handleClick(squarePixel(ui, 0, 0))
        game.handleKey(ui.p.K_ESCAPE)
        assert game.promotion is None and not game.gs.moveLog
        game.handleClick(squarePixel(ui, 0, 0))      # the pawn is still selected; click a8 again
        assert game.promotion is not None
        game.handleKey(ui.p.K_n)
        assert game.gs.board[0][0] == "wN"


def test_normal_moves_still_play_immediately():
    with chessMain() as ui:
        game = ui.Game(True, True, 1)
        game.handleClick(squarePixel(ui, 6, 4))      # e2
        game.handleClick(squarePixel(ui, 4, 4))      # e4
        assert game.promotion is None and len(game.gs.moveLog) == 1


def test_black_promotion_uses_black_pieces():
    with chessMain() as ui:
        game = newGame(ui, "k7/8/8/8/8/8/p6K/8 b - - 0 1")
        game.handleClick(squarePixel(ui, 6, 0))      # a2
        game.handleClick(squarePixel(ui, 7, 0))      # a1
        assert game.promotion and game.promotion[0].pieceMoved == "bp"
        game.handleClick(ui.promotionRects()[1].center)
        assert game.gs.board[7][0] == "bR"