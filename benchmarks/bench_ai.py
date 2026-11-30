"""
Benchmark the search. Run from the project root:  python benchmarks/bench_ai.py [depth]

Compares each technique added on top of plain alpha-beta: nodes searched, time, and the score found.
Techniques that only change speed (ordering, killers, iterative deepening) must return the same score.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chessapp.ChessAI import SearchOptions, search
from chessapp.ChessEngine import GameState, START_FEN

POSITIONS = {
    "start": START_FEN,
    "kiwipete": "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "endgame": "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
    "middlegame": "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10",
    "tactical": "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4",
}

CONFIGS = [
    ("plain alpha-beta", SearchOptions(False, False, False, False, False)),
    ("+ move ordering", SearchOptions(True, False, False, False, False)),
    ("+ killers", SearchOptions(True, True, False, False, False)),
    ("+ iterative deepening", SearchOptions(True, True, False, True, False)),
    ("+ transposition table", SearchOptions(True, True, False, True, True)),
    ("+ quiescence (full)", SearchOptions(True, True, True, True, True)),
]


def main(depth):
    print(f"depth {depth}\n")
    print(f"{'configuration':<24}{'nodes':>10}{'seconds':>10}   scores per position")
    for name, options in CONFIGS:
        nodes, seconds, scores = 0, 0.0, []
        for fen in POSITIONS.values():
            r = search(GameState.fromFen(fen), depth, options=options)
            nodes += r.nodes
            seconds += r.seconds
            scores.append(r.score)
        print(f"{name:<24}{nodes:>10}{seconds:>10.2f}   {scores}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 3)