"""Engine tests. Run from the project root:  python -m pytest -v"""
import pickle
import time

import pytest

from chessapp.ChessEngine import GameState, Move, START_FEN


def perft(gs, depth):
    moves = gs.getValidMoves()
    if depth == 1:
        return len(moves)
    total = 0
    for m in moves:
        gs.makeMove(m)
        total += perft(gs, depth - 1)
        gs.undoMove()
    return total


def find(gs, uci):
    for m in gs.getValidMoves():
        if m.uci() == uci:
            return m
    raise AssertionError(f"{uci} is not legal in {gs.toFen()}")


def play(gs, *ucis):
    for u in ucis:
        gs.makeMove(find(gs, u))


# (name, fen, {depth: nodes}) - reference counts from chessprogramming.org
PERFT = [
    ("start", START_FEN, {1: 20, 2: 400, 3: 8902}),
    ("kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", {1: 48, 2: 2039, 3: 97862}),
    ("position3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", {1: 14, 2: 191, 3: 2812, 4: 43238}),
    ("position4", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", {1: 6, 2: 264, 3: 9467}),
    ("position5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", {1: 44, 2: 1486, 3: 62379}),
    ("position6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", {1: 46, 2: 2079, 3: 89890}),
]


@pytest.mark.parametrize("name,fen,counts", PERFT, ids=[p[0] for p in PERFT])
def test_perft(name, fen, counts):
    for depth, expected in counts.items():
        gs = GameState.fromFen(fen)
        before = gs.toFen()
        assert perft(gs, depth) == expected, f"{name} depth {depth}"
        assert gs.toFen() == before, "perft must leave the position unchanged"


def test_initial_position():
    gs = GameState()
    assert gs.toFen() == START_FEN
    assert len(gs.getValidMoves()) == 20
    assert not (gs.checkmate or gs.stalemate or gs.draw)


def test_illegal_moves_rejected():
    gs = GameState()
    ids = {m.uci() for m in gs.getValidMoves()}
    for bad in ("e2e5", "e1e2", "a1a3", "b1b3", "e7e5"):
        assert bad not in ids


def test_fools_mate():
    gs = GameState()
    play(gs, "f2f3", "e7e5", "g2g4", "d8h4")
    assert gs.getValidMoves() == []
    assert gs.checkmate and not gs.stalemate


def test_stalemate():
    gs = GameState.fromFen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert gs.getValidMoves() == []
    assert gs.stalemate and not gs.checkmate


def test_pinned_piece_cannot_move():
    gs = GameState.fromFen("4r2k/8/8/8/8/8/4N3/4K3 w - - 0 1")
    assert not any(m.pieceMoved == "wN" for m in gs.getValidMoves())


def test_double_check_only_king_moves():
    gs = GameState.fromFen("4k3/8/8/8/1b6/5n2/8/4K2R w - - 0 1")
    assert gs.inCheck()
    assert all(m.pieceMoved == "wK" for m in gs.getValidMoves())


def test_castling_both_sides_and_undo():
    gs = GameState.fromFen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    ids = {m.uci() for m in gs.getValidMoves()}
    assert {"e1g1", "e1c1"} <= ids
    before = gs.toFen()
    play(gs, "e1g1")
    assert gs.board[7][6] == "wK" and gs.board[7][5] == "wR" and gs.board[7][7] == "--"
    assert gs.castlingRights == (False, False, True, True)
    gs.undoMove()
    assert gs.toFen() == before
    play(gs, "e1c1")
    assert gs.board[7][2] == "wK" and gs.board[7][3] == "wR" and gs.board[7][0] == "--"


def test_cannot_castle_through_pawn_attacked_square():
    # black pawn on g2 attacks f1 (empty), so white cannot castle king side
    gs = GameState.fromFen("4k3/8/8/8/8/8/6p1/4K2R w K - 0 1")
    assert "e1g1" not in {m.uci() for m in gs.getValidMoves()}


def test_cannot_castle_out_of_check_or_through_attack():
    gs = GameState.fromFen("4k3/8/8/8/8/8/4r3/R3K2R w KQ - 0 1")
    assert not any(m.isCastleMove for m in gs.getValidMoves())
    gs = GameState.fromFen("4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1")      # f1 attacked
    ids = {m.uci() for m in gs.getValidMoves()}
    assert "e1g1" not in ids and "e1c1" in ids


def test_castling_rights_lost_when_rook_captured():
    gs = GameState.fromFen("r3k2r/8/8/8/8/8/6b1/R3K2R b KQkq - 0 1")
    play(gs, "g2h1")
    assert gs.castlingRights[0] is False


def test_en_passant_and_expiry():
    gs = GameState()
    play(gs, "e2e4", "a7a6", "e4e5", "d7d5")
    ep = find(gs, "e5d6")
    assert ep.isEnpassantMove
    before = gs.toFen()
    gs.makeMove(ep)
    assert gs.board[3][3] == "--" and gs.board[2][3] == "wp"
    gs.undoMove()
    assert gs.toFen() == before and gs.board[3][3] == "bp"
    play(gs, "h2h3", "h7h6")                    # the chance is gone after one move
    assert "e5d6" not in {m.uci() for m in gs.getValidMoves()}


def test_en_passant_exposing_king_is_illegal():
    gs = GameState.fromFen("8/8/8/KPp4r/8/8/8/7k w - c6 0 1")
    assert "b5c6" not in {m.uci() for m in gs.getValidMoves()}


def test_promotion_choices_and_undo():
    gs = GameState.fromFen("8/P6k/8/8/8/8/8/K7 w - - 0 1")
    promos = {m.uci() for m in gs.getValidMoves() if m.isPawnPromotion}
    assert promos == {"a7a8q", "a7a8r", "a7a8b", "a7a8n"}
    before = gs.toFen()
    play(gs, "a7a8n")
    assert gs.board[0][0] == "wN"
    gs.undoMove()
    assert gs.toFen() == before and gs.board[1][0] == "wp"


def test_default_move_matches_queen_promotion():
    gs = GameState.fromFen("8/P6k/8/8/8/8/8/K7 w - - 0 1")
    clicked = Move((1, 0), (0, 0), gs.board)    # what the UI builds from two clicks
    assert any(clicked == m for m in gs.getValidMoves())


def test_undo_everything_restores_state():
    gs = GameState.fromFen(PERFT[1][1])
    start = gs.toFen()
    import random
    rng = random.Random(1)
    for _ in range(60):
        moves = gs.getValidMoves()
        if not moves:
            break
        gs.makeMove(rng.choice(moves))
    while gs.moveLog:
        gs.undoMove()
    assert gs.toFen() == start
    assert gs.getValidMoves() and sum(gs._positionCounts.values()) == 1


def test_fifty_move_rule():
    gs = GameState.fromFen("4k3/8/8/8/8/8/8/R3K3 w - - 99 80")
    gs.getValidMoves()
    assert not gs.draw
    play(gs, "a1a2")
    gs.getValidMoves()
    assert gs.draw and gs.drawReason == "Fifty-move rule"


def test_threefold_repetition():
    gs = GameState.fromFen("4k3/8/8/8/8/8/8/R3K3 w - - 0 1")
    for _ in range(2):
        play(gs, "a1a2", "e8e7", "a2a1", "e7e8")
    gs.getValidMoves()
    assert gs.draw and gs.drawReason == "Threefold repetition"
    gs.undoMove()
    gs.getValidMoves()
    assert not gs.draw


@pytest.mark.parametrize("fen,expected", [
    ("4k3/8/8/8/8/8/8/4K3 w - - 0 1", True),             # K v K
    ("4k3/8/8/8/8/8/8/3BK3 w - - 0 1", True),            # K+B v K
    ("4k3/8/8/8/8/8/8/3NK3 w - - 0 1", True),            # K+N v K
    ("2b1k3/8/8/8/8/8/8/3BK3 w - - 0 1", True),          # bishops on the same colour
    ("2b1k3/8/8/8/8/8/8/2B1K3 w - - 0 1", False),        # bishops on opposite colours
    ("4k3/8/8/8/8/8/8/2BBK3 w - - 0 1", False),          # two bishops, opposite colours
    ("4k3/p7/8/8/8/8/8/4K3 w - - 0 1", False),           # a pawn can still promote
])
def test_insufficient_material(fen, expected):
    gs = GameState.fromFen(fen)
    gs.getValidMoves()
    assert gs.draw == expected


def test_pickle_roundtrip_for_multiprocessing():
    gs = GameState()
    play(gs, "e2e4", "e7e5")
    clone = pickle.loads(pickle.dumps(gs))
    assert clone.toFen() == gs.toFen()
    assert [m.uci() for m in clone.getValidMoves()] == [m.uci() for m in gs.getValidMoves()]


def test_matches_python_chess_on_random_games():
    chess = pytest.importorskip("chess")
    import random
    rng = random.Random(7)
    for game in range(15):
        gs = GameState()
        ref = chess.Board()
        for _ in range(120):
            ours = sorted(m.uci() for m in gs.getValidMoves())
            theirs = sorted(m.uci() for m in ref.legal_moves)
            assert ours == theirs, f"game {game}: {gs.toFen()}"
            assert gs.checkmate == ref.is_checkmate()
            assert gs.stalemate == ref.is_stalemate()
            if not ours:
                break
            pick = rng.choice(ours)
            gs.makeMove(next(m for m in gs.getValidMoves() if m.uci() == pick))
            ref.push_uci(pick)