"""
Play two search configurations against each other. Run from the project root:
    python benchmarks/match.py [depth] [games]
Each opening is played twice with colours swapped. Games are capped at 120 plies and
adjudicated by material if still running.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chessapp.ChessAI import PIECE_VALUE, SearchOptions, search
from chessapp.ChessEngine import GameState

OPENINGS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 1",
    "rnbqkbnr/pppppppp/8/8/2P5/8/PP1PPPPP/RNBQKBNR b KQkq - 0 1",
    "rnbqkb1r/pppppppp/5n2/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 2 2",
    "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2",
]


def material(gs):
    total = 0
    for row in gs.board:
        for sq in row:
            if sq != "--" and sq[1] != "K":
                total += PIECE_VALUE[sq[1]] * (1 if sq[0] == "w" else -1)
    return total


def play(fen, whiteOpts, blackOpts, depth, maxPlies=120):
    gs = GameState.fromFen(fen)
    for _ in range(maxPlies):
        moves = gs.getValidMoves()
        if gs.checkmate:
            return "b" if gs.whiteToMove else "w"
        if gs.stalemate or gs.draw or not moves:
            return "d"
        opts = whiteOpts if gs.whiteToMove else blackOpts
        gs.makeMove(search(gs, depth, moves, options=opts).move)
    diff = material(gs)
    return "w" if diff >= 300 else "b" if diff <= -300 else "d"


def match(optsA, optsB, depth, games):
    a = b = d = 0
    for i in range(games):
        fen = OPENINGS[(i // 2) % len(OPENINGS)]
        aWhite = i % 2 == 0
        res = play(fen, optsA if aWhite else optsB, optsB if aWhite else optsA, depth)
        if res == "d":
            d += 1
        elif (res == "w") == aWhite:
            a += 1
        else:
            b += 1
        print(f"game {i + 1}: {'A' if aWhite else 'B'} white -> {res}   (A {a}  B {b}  draws {d})", flush=True)
    return a, b, d


if __name__ == "__main__":
    depth = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    games = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    withQ = SearchOptions()
    withoutQ = SearchOptions(quiescence=False)
    print(f"A = full search, B = same without quiescence, depth {depth}")
    print("result (A wins, B wins, draws):", match(withQ, withoutQ, depth, games))