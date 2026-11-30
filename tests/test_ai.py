"""AI tests. Run from the project root:  python -m pytest -v"""
import multiprocessing
import queue

import pytest

from chessapp import ChessAI
from chessapp.ChessAI import MATE, SearchOptions, evaluate, search
from chessapp.ChessEngine import GameState, START_FEN

PLAIN = SearchOptions(ordering=False, killers=False, quiescence=False, iterative=False, transposition=False)

POSITIONS = [
    START_FEN,
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
]


def mirrorFen(fen):
    """Swap colours and flip the board vertically: the evaluation must negate."""
    board, side, castling, ep, *rest = fen.split()
    rows = [r.swapcase() for r in reversed(board.split("/"))]
    side = "b" if side == "w" else "w"
    castling = "".join(sorted(castling.swapcase(), key=lambda ch: "KQkq".index(ch))) if castling != "-" else "-"
    if ep != "-":
        ep = ep[0] + str(9 - int(ep[1]))
    return " ".join(["/".join(rows), side, castling, ep, *rest])


@pytest.mark.parametrize("fen", POSITIONS)
def test_evaluation_is_colour_symmetric(fen):
    assert evaluate(GameState.fromFen(fen)) == -evaluate(GameState.fromFen(mirrorFen(fen)))


def test_start_position_is_balanced():
    assert evaluate(GameState()) == 0


def test_search_returns_legal_move_and_restores_state():
    for fen in POSITIONS:
        gs = GameState.fromFen(fen)
        before = gs.toFen()
        legal = gs.getValidMoves()
        result = search(gs, 3, legal)
        assert result.move in legal
        assert gs.toFen() == before and not gs.moveLog


def test_finds_back_rank_mate():
    gs = GameState.fromFen("6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1")
    result = search(gs, 2)
    assert result.move.uci() == "a1a8" and result.score == MATE - 1


def test_prefers_mate_over_stalemate():
    gs = GameState.fromFen("k7/8/1K6/8/8/8/8/7Q w - - 0 1")
    result = search(gs, 2)
    gs.makeMove(result.move)
    gs.getValidMoves()
    assert gs.checkmate and not gs.stalemate


def test_returns_a_move_when_every_move_loses():
    gs = GameState.fromFen("k7/2K5/8/8/8/8/8/1R6 b - - 0 1")
    result = search(gs, 3)
    assert result.move is not None and result.move.uci() == "a8a7"
    assert result.score <= -(MATE - 5)


def test_avoids_hanging_the_queen():
    # The pawn on e6 guards d5, so Qd5 would simply lose the queen.
    gs = GameState.fromFen("4k3/8/4p3/8/8/8/3Q4/4K3 w - - 0 1")
    for depth in (1, 2, 3):
        assert search(gs, depth).move.uci() != "d2d5"


def test_takes_free_queen():
    gs = GameState.fromFen("4k3/8/8/3q4/8/8/8/3RK3 w - - 0 1")
    assert search(gs, 2).move.uci() == "d1d5"


def test_finds_mate_instead_of_stalemating_move():
    gs = GameState.fromFen("7k/8/5K2/8/8/8/8/6Q1 w - - 0 1")
    result = search(gs, 2)
    gs.makeMove(result.move)
    gs.getValidMoves()
    assert gs.checkmate


@pytest.mark.parametrize("fen", POSITIONS)
def test_pruning_options_do_not_change_the_score(fen):
    """Ordering, killers and iterative deepening only change speed, never the result."""
    ref = search(GameState.fromFen(fen), 3, options=PLAIN).score
    fast = SearchOptions(ordering=True, killers=True, quiescence=False, iterative=True, transposition=False)
    assert search(GameState.fromFen(fen), 3, options=fast).score == ref


def test_time_limit_stops_search_and_still_returns_a_legal_move():
    gs = GameState.fromFen(POSITIONS[1])
    legal = gs.getValidMoves()
    result = search(gs, 20, legal, timeLimit=0.3)
    assert result.move in legal and result.seconds < 3 and result.depth < 20
    assert not gs.moveLog


def test_fifty_move_draw_is_scored_as_zero():
    # Every quiet queen move makes the halfmove clock 100, which draws the game immediately.
    gs = GameState.fromFen("4k3/8/8/8/8/8/8/Q3K3 w - - 99 80")
    assert search(gs, 1).score == 0


def test_find_best_move_worker_interface():
    gs = GameState()
    legal = gs.getValidMoves()
    q = queue.Queue()
    ChessAI.DEPTH = 2
    ChessAI.findBestMove(gs, legal, q)
    assert q.get_nowait() in legal


def _child(gs, legal, q):
    ChessAI.DEPTH = 2
    ChessAI.findBestMove(gs, legal, q)


def test_worker_process_roundtrip():
    gs = GameState()
    legal = gs.getValidMoves()
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    proc = ctx.Process(target=_child, args=(gs, legal, q))
    proc.start()
    move = q.get(timeout=60)
    proc.join(timeout=10)
    assert move in legal