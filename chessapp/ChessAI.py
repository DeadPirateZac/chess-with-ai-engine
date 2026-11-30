"""
ChessAI.py - evaluation and search for Chess with AI.

Search: negamax with alpha-beta pruning. Optional, individually switchable
techniques (see SearchOptions): move ordering, killer moves, iterative
deepening, quiescence search and a transposition table.

Scores are centipawns from the point of view of the side to move. A mate in N
plies is scored MATE - N, so faster mates are preferred and slower losses are
preferred over faster ones.

This module has no pygame dependency.
"""
from __future__ import annotations

import random
import sys
import time
import traceback
from dataclasses import dataclass

# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
DEPTH = 3              # default search depth; the UI overrides this per difficulty level
TIME_LIMIT = None      # optional seconds per move (needs iterative deepening); None = no limit

MATE = 100_000
MATE_THRESHOLD = MATE - 1000   # scores beyond this are forced mates
INF = MATE + 1000
QUIESCENCE_DEPTH = 6


@dataclass(frozen=True)
class SearchOptions:
    ordering: bool = True        # try captures (MVV-LVA) and promotions first
    killers: bool = True         # quiet moves that caused cutoffs at the same ply
    quiescence: bool = True      # resolve captures at the horizon instead of evaluating mid-exchange
    iterative: bool = True       # search depth 1, 2, ... D; reuse the best move for ordering
    transposition: bool = True   # cache results by position


DEFAULT_OPTIONS = SearchOptions()


# ----------------------------------------------------------------------------
# Evaluation tables (centipawns, from white's point of view; row 0 = rank 8)
# ----------------------------------------------------------------------------
PIECE_VALUE = {"p": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 0}
NON_PAWN_MATERIAL = {"N": 320, "B": 330, "R": 500, "Q": 900}

_PST = {
    "p": [[0, 0, 0, 0, 0, 0, 0, 0],
          [50, 50, 50, 50, 50, 50, 50, 50],
          [10, 10, 20, 30, 30, 20, 10, 10],
          [5, 5, 10, 25, 25, 10, 5, 5],
          [0, 0, 0, 20, 20, 0, 0, 0],
          [5, -5, -10, 0, 0, -10, -5, 5],
          [5, 10, 10, -20, -20, 10, 10, 5],
          [0, 0, 0, 0, 0, 0, 0, 0]],
    "N": [[-50, -40, -30, -30, -30, -30, -40, -50],
          [-40, -20, 0, 0, 0, 0, -20, -40],
          [-30, 0, 10, 15, 15, 10, 0, -30],
          [-30, 5, 15, 20, 20, 15, 5, -30],
          [-30, 0, 15, 20, 20, 15, 0, -30],
          [-30, 5, 10, 15, 15, 10, 5, -30],
          [-40, -20, 0, 5, 5, 0, -20, -40],
          [-50, -40, -30, -30, -30, -30, -40, -50]],
    "B": [[-20, -10, -10, -10, -10, -10, -10, -20],
          [-10, 0, 0, 0, 0, 0, 0, -10],
          [-10, 0, 5, 10, 10, 5, 0, -10],
          [-10, 5, 5, 10, 10, 5, 5, -10],
          [-10, 0, 10, 10, 10, 10, 0, -10],
          [-10, 10, 10, 10, 10, 10, 10, -10],
          [-10, 5, 0, 0, 0, 0, 5, -10],
          [-20, -10, -10, -10, -10, -10, -10, -20]],
    "R": [[0, 0, 0, 0, 0, 0, 0, 0],
          [5, 10, 10, 10, 10, 10, 10, 5],
          [-5, 0, 0, 0, 0, 0, 0, -5],
          [-5, 0, 0, 0, 0, 0, 0, -5],
          [-5, 0, 0, 0, 0, 0, 0, -5],
          [-5, 0, 0, 0, 0, 0, 0, -5],
          [-5, 0, 0, 0, 0, 0, 0, -5],
          [0, 0, 0, 5, 5, 0, 0, 0]],
    "Q": [[-20, -10, -10, -5, -5, -10, -10, -20],
          [-10, 0, 0, 0, 0, 0, 0, -10],
          [-10, 0, 5, 5, 5, 5, 0, -10],
          [-5, 0, 5, 5, 5, 5, 0, -5],
          [0, 0, 5, 5, 5, 5, 0, -5],
          [-10, 5, 5, 5, 5, 5, 0, -10],
          [-10, 0, 5, 0, 0, 0, 0, -10],
          [-20, -10, -10, -5, -5, -10, -10, -20]],
}
_KING_MIDDLEGAME = [[-30, -40, -40, -50, -50, -40, -40, -30],
                    [-30, -40, -40, -50, -50, -40, -40, -30],
                    [-30, -40, -40, -50, -50, -40, -40, -30],
                    [-30, -40, -40, -50, -50, -40, -40, -30],
                    [-20, -30, -30, -40, -40, -30, -30, -20],
                    [-10, -20, -20, -20, -20, -20, -20, -10],
                    [20, 20, 0, 0, 0, 0, 20, 20],
                    [20, 30, 10, 0, 0, 10, 30, 20]]
_KING_ENDGAME = [[-50, -40, -30, -20, -20, -30, -40, -50],
                 [-30, -20, -10, 0, 0, -10, -20, -30],
                 [-30, -10, 20, 30, 30, 20, -10, -30],
                 [-30, -10, 30, 40, 40, 30, -10, -30],
                 [-30, -10, 30, 40, 40, 30, -10, -30],
                 [-30, -10, 20, 30, 30, 20, -10, -30],
                 [-30, -30, 0, 0, 0, 0, -30, -30],
                 [-50, -30, -30, -30, -30, -30, -30, -50]]


def _mirror(table):
    """Black sees the board upside down: reflect the table vertically."""
    return [row[:] for row in reversed(table)]


# PIECE_TABLE["wN"][r][c] = material + position value of that piece on that square (>0 for both colours).
PIECE_TABLE = {}
for _kind, _table in _PST.items():
    for _color, _t in (("w", _table), ("b", _mirror(_table))):
        PIECE_TABLE[_color + _kind] = [[PIECE_VALUE[_kind] + v for v in row] for row in _t]
KING_MG = {"w": _KING_MIDDLEGAME, "b": _mirror(_KING_MIDDLEGAME)}
KING_EG = {"w": _KING_ENDGAME, "b": _mirror(_KING_ENDGAME)}

BISHOP_PAIR = 30
DOUBLED_PAWN = 15
ISOLATED_PAWN = 15
PASSED_PAWN = (5, 10, 20, 35, 60, 100)   # by number of ranks advanced from the start rank
ROOK_SEMI_OPEN = 12                      # no friendly pawn on the file
ROOK_OPEN = 12                           # additionally no enemy pawn


def evaluate(gs):
    """Static evaluation in centipawns. Positive favours white."""
    board = gs.board
    pawns = {"w": [[] for _ in range(8)], "b": [[] for _ in range(8)]}
    rooks = []
    bishops = {"w": 0, "b": 0}
    score = 0
    npm = 0
    for r in range(8):
        row = board[r]
        for c in range(8):
            sq = row[c]
            if sq == "--":
                continue
            kind = sq[1]
            if kind == "K":
                continue
            color = sq[0]
            value = PIECE_TABLE[sq][r][c]
            score += value if color == "w" else -value
            if kind == "p":
                pawns[color][c].append(r)
            else:
                npm += NON_PAWN_MATERIAL[kind]
                if kind == "R":
                    rooks.append((color, c))
                elif kind == "B":
                    bishops[color] += 1

    # King: blend a safety table with an activity table as material leaves the board.
    mg = min(1.0, max(0.0, (npm - 1000) / 3000))
    for color, (kr, kc), sign in (("w", gs.whiteKingLocation, 1), ("b", gs.blackKingLocation, -1)):
        score += sign * (mg * KING_MG[color][kr][kc] + (1 - mg) * KING_EG[color][kr][kc])

    if bishops["w"] >= 2:
        score += BISHOP_PAIR
    if bishops["b"] >= 2:
        score -= BISHOP_PAIR

    wp, bp = pawns["w"], pawns["b"]
    for f in range(8):
        left, right = max(0, f - 1), min(7, f + 1)
        for color, mine, theirs, sign in (("w", wp, bp, 1), ("b", bp, wp, -1)):
            rows = mine[f]
            if not rows:
                continue
            if len(rows) > 1:
                score -= sign * DOUBLED_PAWN * (len(rows) - 1)
            if not any(mine[x] for x in range(left, right + 1) if x != f):
                score -= sign * ISOLATED_PAWN
            for r in rows:
                if color == "w":
                    passed = all(br >= r for x in range(left, right + 1) for br in theirs[x])
                    advance = 6 - r
                else:
                    passed = all(wr <= r for x in range(left, right + 1) for wr in theirs[x])
                    advance = r - 1
                if passed and 0 <= advance < 6:
                    score += sign * PASSED_PAWN[advance]

    for color, f in rooks:
        sign = 1 if color == "w" else -1
        if not pawns[color][f]:
            score += sign * ROOK_SEMI_OPEN
            if not pawns["b" if color == "w" else "w"][f]:
                score += sign * ROOK_OPEN
    return int(score)


# ----------------------------------------------------------------------------
# Search
# ----------------------------------------------------------------------------
EXACT, LOWER, UPPER = 0, 1, 2


class _Timeout(Exception):
    pass


@dataclass
class SearchResult:
    move: object        # best Move found, or None when there are no legal moves
    score: int          # centipawns for the side to move; +/-(MATE - n) for forced mate in n plies
    depth: int          # deepest fully completed iteration
    nodes: int
    seconds: float


class _Search:
    def __init__(self, gs, options, timeLimit):
        self.gs = gs
        self.opt = options
        self.deadline = None if timeLimit is None else time.perf_counter() + timeLimit
        self.nodes = 0
        self.tt = {}
        self.killers = [[0, 0] for _ in range(64)]

    # ---- driver -------------------------------------------------------------
    def run(self, maxDepth, validMoves):
        start = time.perf_counter()
        gs = self.gs
        moves = list(validMoves) if validMoves is not None else gs.getValidMoves()
        if not moves:
            return SearchResult(None, 0, 0, 0, 0.0)
        random.shuffle(moves)                      # variety between equal moves
        moves = self._order(moves, 0, 0)
        best, bestScore, done = moves[0], 0, 0
        baseLength = len(gs.moveLog)
        first = 1 if self.opt.iterative else maxDepth
        try:
            for depth in range(first, maxDepth + 1):
                score, move = self._root(moves, depth)
                best, bestScore, done = move, score, depth
                moves = [move] + [m for m in moves if m is not move]
                if abs(score) >= MATE_THRESHOLD:   # forced mate found, deeper search cannot improve it
                    break
        except _Timeout:
            pass
        finally:
            while len(gs.moveLog) > baseLength:     # restore the position if we were interrupted
                gs.undoMove()
        return SearchResult(best, bestScore, done, self.nodes, time.perf_counter() - start)

    def _root(self, moves, depth):
        gs = self.gs
        alpha, best, bestMove = -INF, -INF, moves[0]
        for move in moves:
            gs.makeMove(move)
            score = -self._negamax(depth - 1, -INF, -alpha, 1)
            gs.undoMove()
            if score > best:
                best, bestMove = score, move
            if best > alpha:
                alpha = best
        return best, bestMove

    # ---- helpers ------------------------------------------------------------
    def _tick(self):
        self.nodes += 1
        if self.deadline is not None and self.nodes & 1023 == 0 and time.perf_counter() > self.deadline:
            raise _Timeout

    def _static(self):
        return evaluate(self.gs) if self.gs.whiteToMove else -evaluate(self.gs)

    def _terminal(self, ply):
        gs = self.gs
        if gs.checkmate:
            return -(MATE - ply)
        if gs.stalemate or gs.draw:
            return 0
        return None

    def _order(self, moves, ttMoveId, ply):
        if not self.opt.ordering:
            if ttMoveId:
                moves = sorted(moves, key=lambda m: m.moveID != ttMoveId)
            return moves
        killers = self.killers[ply] if self.opt.killers and ply < 64 else (0, 0)

        def key(m):
            if m.moveID == ttMoveId:
                return -1_000_000
            s = 0
            if m.isCapture:
                s += 10 * PIECE_VALUE[m.pieceCaptured[1]] - PIECE_VALUE[m.pieceMoved[1]] // 10 + 10_000
            if m.isPawnPromotion:
                s += PIECE_VALUE[m.promotionChoice] + 9_000
            elif m.moveID in killers:
                s += 5_000
            return -s
        return sorted(moves, key=key)

    # ---- negamax ------------------------------------------------------------
    def _negamax(self, depth, alpha, beta, ply):
        self._tick()
        gs = self.gs
        alphaOrig = alpha
        ttMoveId = 0
        useTT = self.opt.transposition
        if useTT:
            key = gs.positionKey()
            entry = self.tt.get(key)
            if entry is not None:
                eDepth, flag, eScore, ttMoveId = entry
                if eDepth >= depth:
                    if eScore > MATE_THRESHOLD:
                        eScore -= ply
                    elif eScore < -MATE_THRESHOLD:
                        eScore += ply
                    if flag == EXACT:
                        return eScore
                    if flag == LOWER:
                        if eScore > alpha:
                            alpha = eScore
                    elif eScore < beta:
                        beta = eScore
                    if alpha >= beta:
                        return eScore

        moves = gs.getValidMoves()
        result = self._terminal(ply)
        if result is not None:
            return result
        if depth <= 0:
            if self.opt.quiescence:
                return self._quiesce(moves, alpha, beta, ply, QUIESCENCE_DEPTH)
            return self._static()

        best, bestMoveId = -INF, 0
        for move in self._order(moves, ttMoveId, ply):
            gs.makeMove(move)
            score = -self._negamax(depth - 1, -beta, -alpha, ply + 1)
            gs.undoMove()
            if score > best:
                best, bestMoveId = score, move.moveID
                if best > alpha:
                    alpha = best
                    if alpha >= beta:
                        if self.opt.killers and not move.isCapture and ply < 64:
                            k = self.killers[ply]
                            if k[0] != move.moveID:
                                k[1], k[0] = k[0], move.moveID
                        break
        if useTT:
            if best <= alphaOrig:
                flag = UPPER
            elif best >= beta:
                flag = LOWER
            else:
                flag = EXACT
            stored = best
            if stored > MATE_THRESHOLD:
                stored += ply
            elif stored < -MATE_THRESHOLD:
                stored -= ply
            old = self.tt.get(key)
            if old is None or old[0] <= depth:
                self.tt[key] = (depth, flag, stored, bestMoveId)
        return best

    # ---- quiescence ---------------------------------------------------------
    def _quiesce(self, moves, alpha, beta, ply, qdepth):
        """Search only captures and promotions (all moves when in check) until the position is quiet."""
        self._tick()
        gs = self.gs
        inCheck = gs.inCheck()
        if inCheck:
            if qdepth <= 0:
                return self._static()
            candidates = moves
            best = -INF
        else:
            best = self._static()
            if best >= beta:
                return best
            if best > alpha:
                alpha = best
            if qdepth <= 0:
                return best
            candidates = [m for m in moves if m.isCapture or m.isPawnPromotion]
        for move in self._order(candidates, 0, ply):
            gs.makeMove(move)
            childMoves = gs.getValidMoves()
            score = self._terminal(ply + 1)
            if score is None:
                score = -self._quiesce(childMoves, -beta, -alpha, ply + 1, qdepth - 1)
            else:
                score = -score
            gs.undoMove()
            if score > best:
                best = score
                if best > alpha:
                    alpha = best
                    if alpha >= beta:
                        break
        return best


def search(gs, depth, validMoves=None, options=DEFAULT_OPTIONS, timeLimit=None):
    """Search from gs and return a SearchResult. gs is left exactly as it was found."""
    return _Search(gs, options, timeLimit).run(depth, validMoves)


# ----------------------------------------------------------------------------
# Interface used by ChessMain
# ----------------------------------------------------------------------------
def findRandomMove(validMoves):
    """Picks and returns a random move."""
    return random.choice(validMoves)


def findBestMove(gs, validMoves, returnQueue):
    """Run in a worker process: search and put the best move (or None on failure) on returnQueue."""
    try:
        result = search(gs, DEPTH, validMoves, timeLimit=TIME_LIMIT)
        returnQueue.put(result.move)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        returnQueue.put(None)