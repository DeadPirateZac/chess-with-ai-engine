"""
ChessEngine.py - game state, legal move generation and rules for Chess with AI.

Board: 8x8 list of lists of 2-character strings. First character is the colour
('w' or 'b'), second is the piece type ('K','Q','R','B','N','p'). "--" is an
empty square. Row 0 is rank 8 (black's back rank); row 7 is rank 1.

Legal moves are produced by generating pseudo-legal moves and discarding the
ones that leave the mover's own king attacked. King safety is checked with a
direct "is this square attacked?" scan, so no opponent move lists are built.

This module has no pygame dependency.
"""
from __future__ import annotations

KNIGHT_OFFSETS = ((-2, -1), (-2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2), (2, -1), (2, 1))
KING_OFFSETS = ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1))
ROOK_DIRS = ((-1, 0), (0, -1), (1, 0), (0, 1))
BISHOP_DIRS = ((-1, -1), (-1, 1), (1, 1), (1, -1))
PROMOTION_PIECES = ("Q", "R", "B", "N")

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


class GameState:
    def __init__(self):
        self.board = [
            ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
            ["bp", "bp", "bp", "bp", "bp", "bp", "bp", "bp"],
            ["--", "--", "--", "--", "--", "--", "--", "--"],
            ["--", "--", "--", "--", "--", "--", "--", "--"],
            ["--", "--", "--", "--", "--", "--", "--", "--"],
            ["--", "--", "--", "--", "--", "--", "--", "--"],
            ["wp", "wp", "wp", "wp", "wp", "wp", "wp", "wp"],
            ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"],
        ]
        self.whiteToMove = True
        self.moveLog = []
        self.whiteKingLocation = (7, 4)
        self.blackKingLocation = (0, 4)
        self.castlingRights = (True, True, True, True)  # white king side, white queen side, black king side, black queen side
        self.enpassantPossible = ()                     # square a pawn could capture onto en passant, or ()
        self.halfmoveClock = 0                          # plies since last capture or pawn move
        # Result flags, refreshed by every call to getValidMoves().
        self.checkmate = False
        self.stalemate = False
        self.draw = False          # fifty-move rule, threefold repetition or insufficient material
        self.drawReason = ""
        self._history = []         # per-move (castlingRights, enpassantPossible, halfmoveClock) for undo
        self._keyLog = [self._positionKey()]
        self._positionCounts = {self._keyLog[0]: 1}
        self.moveFunctions = {"p": self.getPawnMoves, "R": self.getRookMoves, "N": self.getKnightMoves,
                              "B": self.getBishopMoves, "Q": self.getQueenMoves, "K": self.getKingMoves}

    # ------------------------------------------------------------------ setup
    @classmethod
    def fromFen(cls, fen):
        """Build a GameState from a FEN string (used by tests and the AI benchmark)."""
        parts = fen.split()
        if len(parts) < 2:
            raise ValueError(f"Invalid FEN: {fen!r}")
        board = []
        for row in parts[0].split("/"):
            line = []
            for ch in row:
                if ch.isdigit():
                    line += ["--"] * int(ch)
                else:
                    kind = ch.upper()
                    line.append(("w" if ch.isupper() else "b") + ("p" if kind == "P" else kind))
            board.append(line)
        if len(board) != 8 or any(len(line) != 8 for line in board):
            raise ValueError(f"Invalid FEN board: {fen!r}")
        gs = cls()
        gs.board = board
        gs.whiteToMove = parts[1] == "w"
        castling = parts[2] if len(parts) > 2 else "-"
        gs.castlingRights = ("K" in castling, "Q" in castling, "k" in castling, "q" in castling)
        ep = parts[3] if len(parts) > 3 else "-"
        gs.enpassantPossible = () if ep == "-" else (Move.ranksToRows[ep[1]], Move.filesToCols[ep[0]])
        gs.halfmoveClock = int(parts[4]) if len(parts) > 4 else 0
        for r in range(8):
            for c in range(8):
                if board[r][c] == "wK":
                    gs.whiteKingLocation = (r, c)
                elif board[r][c] == "bK":
                    gs.blackKingLocation = (r, c)
        gs.moveLog = []
        gs._history = []
        gs._keyLog = [gs._positionKey()]
        gs._positionCounts = {gs._keyLog[0]: 1}
        return gs

    def toFen(self):
        rows = []
        for row in self.board:
            text, empty = "", 0
            for sq in row:
                if sq == "--":
                    empty += 1
                    continue
                if empty:
                    text, empty = text + str(empty), 0
                letter = "P" if sq[1] == "p" else sq[1]
                text += letter if sq[0] == "w" else letter.lower()
            rows.append(text + (str(empty) if empty else ""))
        rights = "".join(ch for ch, on in zip("KQkq", self.castlingRights) if on) or "-"
        ep = "-" if not self.enpassantPossible else Move.colsToFiles[self.enpassantPossible[1]] + Move.rowsToRanks[self.enpassantPossible[0]]
        return f"{'/'.join(rows)} {'w' if self.whiteToMove else 'b'} {rights} {ep} {self.halfmoveClock} {len(self.moveLog) // 2 + 1}"

    # ------------------------------------------------------- make / undo move
    def makeMove(self, move):
        """Execute a move. The move must come from getValidMoves()."""
        board = self.board
        sr, sc, er, ec = move.startRow, move.startCol, move.endRow, move.endCol
        piece = move.pieceMoved
        self._history.append((self.castlingRights, self.enpassantPossible, self.halfmoveClock))

        board[sr][sc] = "--"
        board[er][ec] = piece[0] + move.promotionChoice if move.isPawnPromotion else piece
        if move.isEnpassantMove:
            board[sr][ec] = "--"                       # remove the captured pawn
        if move.isCastleMove:
            if ec > sc:                                # king side: rook h -> f
                board[er][ec - 1] = board[er][7]
                board[er][7] = "--"
            else:                                      # queen side: rook a -> d
                board[er][ec + 1] = board[er][0]
                board[er][0] = "--"

        if piece == "wK":
            self.whiteKingLocation = (er, ec)
        elif piece == "bK":
            self.blackKingLocation = (er, ec)

        if piece[1] == "p" and abs(sr - er) == 2:
            self.enpassantPossible = ((sr + er) // 2, sc)
        else:
            self.enpassantPossible = ()

        self.halfmoveClock = 0 if (piece[1] == "p" or move.isCapture) else self.halfmoveClock + 1
        self._updateCastlingRights(move)
        self.moveLog.append(move)
        self.whiteToMove = not self.whiteToMove

        key = self._positionKey()
        self._keyLog.append(key)
        self._positionCounts[key] = self._positionCounts.get(key, 0) + 1

    def undoMove(self):
        if not self.moveLog:
            return
        move = self.moveLog.pop()
        board = self.board
        sr, sc, er, ec = move.startRow, move.startCol, move.endRow, move.endCol

        key = self._keyLog.pop()
        if self._positionCounts[key] == 1:
            del self._positionCounts[key]
        else:
            self._positionCounts[key] -= 1

        self.whiteToMove = not self.whiteToMove
        board[sr][sc] = move.pieceMoved
        if move.isEnpassantMove:
            board[er][ec] = "--"
            board[sr][ec] = move.pieceCaptured
        else:
            board[er][ec] = move.pieceCaptured
        if move.isCastleMove:
            if ec > sc:
                board[er][7] = board[er][ec - 1]
                board[er][ec - 1] = "--"
            else:
                board[er][0] = board[er][ec + 1]
                board[er][ec + 1] = "--"

        if move.pieceMoved == "wK":
            self.whiteKingLocation = (sr, sc)
        elif move.pieceMoved == "bK":
            self.blackKingLocation = (sr, sc)

        self.castlingRights, self.enpassantPossible, self.halfmoveClock = self._history.pop()
        self.checkmate = self.stalemate = self.draw = False
        self.drawReason = ""

    def _updateCastlingRights(self, move):
        """Any move from or to a rook/king home square permanently removes that right."""
        wk, wq, bk, bq = self.castlingRights
        if move.pieceMoved == "wK":
            wk = wq = False
        elif move.pieceMoved == "bK":
            bk = bq = False
        for r, c in ((move.startRow, move.startCol), (move.endRow, move.endCol)):
            if r == 7:
                if c == 0:
                    wq = False
                elif c == 7:
                    wk = False
            elif r == 0:
                if c == 0:
                    bq = False
                elif c == 7:
                    bk = False
        self.castlingRights = (wk, wq, bk, bq)

    def positionKey(self):
        """Hashable identity of the current position (already computed by makeMove, so this is free)."""
        return self._keyLog[-1]

    def _positionKey(self):
        """Hashable identity of a position for repetition detection."""
        ep = ()
        if self.enpassantPossible:
            r, c = self.enpassantPossible
            pawn, pr = ("wp", r + 1) if self.whiteToMove else ("bp", r - 1)
            board = self.board
            if (c > 0 and board[pr][c - 1] == pawn) or (c < 7 and board[pr][c + 1] == pawn):
                ep = self.enpassantPossible    # only counts when a capture is actually possible
        return ("".join(["".join(row) for row in self.board]), self.whiteToMove, self.castlingRights, ep)

    # --------------------------------------------------------- legal moves
    def getValidMoves(self):
        """All legal moves for the side to move. Also refreshes checkmate/stalemate/draw flags."""
        self.checkmate = self.stalemate = self.draw = False
        self.drawReason = ""
        legal = [m for m in self.getAllPossibleMoves() if self._keepsKingSafe(m)]
        if not legal:
            if self.inCheck():
                self.checkmate = True
            else:
                self.stalemate = True
        else:
            self._checkDraw()
        return legal

    def _keepsKingSafe(self, move):
        """Temporarily play the move on the board only and test whether our king is attacked."""
        board = self.board
        sr, sc, er, ec = move.startRow, move.startCol, move.endRow, move.endCol
        piece = move.pieceMoved
        captured = board[er][ec]
        board[sr][sc] = "--"
        board[er][ec] = piece
        if move.isEnpassantMove:
            board[sr][ec] = "--"
        if piece[1] == "K":
            kr, kc = er, ec
        else:
            kr, kc = self.whiteKingLocation if self.whiteToMove else self.blackKingLocation
        safe = not self.squareAttacked(kr, kc, byWhite=not self.whiteToMove)
        board[sr][sc] = piece
        board[er][ec] = captured
        if move.isEnpassantMove:
            board[sr][ec] = move.pieceCaptured
        return safe

    def inCheck(self):
        kr, kc = self.whiteKingLocation if self.whiteToMove else self.blackKingLocation
        return self.squareAttacked(kr, kc, byWhite=not self.whiteToMove)

    def squareAttacked(self, r, c, byWhite):
        """True if any piece of the given colour attacks square (r, c). Pawn attacks are diagonal only."""
        board = self.board
        enemy = "w" if byWhite else "b"
        pr = r + 1 if byWhite else r - 1           # a white pawn attacks upward, so it sits one row below
        if 0 <= pr < 8:
            pawn = enemy + "p"
            if c > 0 and board[pr][c - 1] == pawn:
                return True
            if c < 7 and board[pr][c + 1] == pawn:
                return True
        knight = enemy + "N"
        for dr, dc in KNIGHT_OFFSETS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < 8 and 0 <= cc < 8 and board[rr][cc] == knight:
                return True
        king = enemy + "K"
        for dr, dc in KING_OFFSETS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < 8 and 0 <= cc < 8 and board[rr][cc] == king:
                return True
        for dirs, kinds in ((ROOK_DIRS, "RQ"), (BISHOP_DIRS, "BQ")):
            for dr, dc in dirs:
                rr, cc = r + dr, c + dc
                while 0 <= rr < 8 and 0 <= cc < 8:
                    sq = board[rr][cc]
                    if sq != "--":
                        if sq[0] == enemy and sq[1] in kinds:
                            return True
                        break
                    rr += dr
                    cc += dc
        return False

    # ---------------------------------------------------------- draw rules
    def _checkDraw(self):
        if self.halfmoveClock >= 100:
            self.draw, self.drawReason = True, "Fifty-move rule"
        elif self._positionCounts.get(self._keyLog[-1], 0) >= 3:
            self.draw, self.drawReason = True, "Threefold repetition"
        elif self._insufficientMaterial():
            self.draw, self.drawReason = True, "Insufficient material"

    def _insufficientMaterial(self):
        """K v K, K+minor v K, or only bishops that all stand on the same colour of square."""
        minors = []
        for r in range(8):
            for c in range(8):
                sq = self.board[r][c]
                if sq == "--" or sq[1] == "K":
                    continue
                if sq[1] in "pRQ":
                    return False
                minors.append((sq[1], (r + c) % 2))
        if len(minors) <= 1:
            return True
        return all(kind == "B" for kind, _ in minors) and len({shade for _, shade in minors}) == 1

    # ------------------------------------------------ pseudo-legal generators
    def getAllPossibleMoves(self):
        """Moves that follow piece movement rules but may leave the own king in check."""
        moves = []
        side = "w" if self.whiteToMove else "b"
        board = self.board
        for r in range(8):
            row = board[r]
            for c in range(8):
                sq = row[c]
                if sq[0] == side:
                    self.moveFunctions[sq[1]](r, c, moves)
        return moves

    def getPawnMoves(self, r, c, moves):
        board = self.board
        white = self.whiteToMove
        d = -1 if white else 1
        startRow = 6 if white else 1
        promoRow = 0 if white else 7
        enemy = "b" if white else "w"
        nr = r + d
        if board[nr][c] == "--":
            self._addPawnMove(r, c, nr, c, promoRow, moves)
            if r == startRow and board[nr + d][c] == "--":
                moves.append(Move((r, c), (nr + d, c), board))
        for dc in (-1, 1):
            nc = c + dc
            if 0 <= nc < 8:
                if board[nr][nc][0] == enemy:
                    self._addPawnMove(r, c, nr, nc, promoRow, moves)
                elif (nr, nc) == self.enpassantPossible:
                    moves.append(Move((r, c), (nr, nc), board, isEnpassantMove=True))

    def _addPawnMove(self, r, c, nr, nc, promoRow, moves):
        if nr == promoRow:
            for choice in PROMOTION_PIECES:
                moves.append(Move((r, c), (nr, nc), self.board, promotionChoice=choice))
        else:
            moves.append(Move((r, c), (nr, nc), self.board))

    def _slide(self, r, c, moves, directions):
        board = self.board
        enemy = "b" if self.whiteToMove else "w"
        for dr, dc in directions:
            rr, cc = r + dr, c + dc
            while 0 <= rr < 8 and 0 <= cc < 8:
                target = board[rr][cc]
                if target == "--":
                    moves.append(Move((r, c), (rr, cc), board))
                else:
                    if target[0] == enemy:
                        moves.append(Move((r, c), (rr, cc), board))
                    break
                rr += dr
                cc += dc

    def getRookMoves(self, r, c, moves):
        self._slide(r, c, moves, ROOK_DIRS)

    def getBishopMoves(self, r, c, moves):
        self._slide(r, c, moves, BISHOP_DIRS)

    def getQueenMoves(self, r, c, moves):
        self._slide(r, c, moves, ROOK_DIRS + BISHOP_DIRS)

    def _step(self, r, c, moves, offsets):
        board = self.board
        ally = "w" if self.whiteToMove else "b"
        for dr, dc in offsets:
            rr, cc = r + dr, c + dc
            if 0 <= rr < 8 and 0 <= cc < 8 and board[rr][cc][0] != ally:
                moves.append(Move((r, c), (rr, cc), board))

    def getKnightMoves(self, r, c, moves):
        self._step(r, c, moves, KNIGHT_OFFSETS)

    def getKingMoves(self, r, c, moves):
        self._step(r, c, moves, KING_OFFSETS)
        self._castleMoves(r, c, moves)

    def _castleMoves(self, r, c, moves):
        white = self.whiteToMove
        if (r, c) != ((7, 4) if white else (0, 4)):
            return
        kingSide, queenSide = self.castlingRights[0:2] if white else self.castlingRights[2:4]
        if not (kingSide or queenSide):
            return
        byWhite = not white
        if self.squareAttacked(r, c, byWhite):
            return                                  # cannot castle out of check
        board = self.board
        rook = ("w" if white else "b") + "R"
        if (kingSide and board[r][7] == rook and board[r][5] == "--" and board[r][6] == "--"
                and not self.squareAttacked(r, 5, byWhite) and not self.squareAttacked(r, 6, byWhite)):
            moves.append(Move((r, c), (r, 6), board, isCastleMove=True))
        if (queenSide and board[r][0] == rook and board[r][1] == "--" and board[r][2] == "--" and board[r][3] == "--"
                and not self.squareAttacked(r, 3, byWhite) and not self.squareAttacked(r, 2, byWhite)):
            moves.append(Move((r, c), (r, 2), board, isCastleMove=True))


class Move:
    ranksToRows = {"1": 7, "2": 6, "3": 5, "4": 4, "5": 3, "6": 2, "7": 1, "8": 0}
    rowsToRanks = {v: k for k, v in ranksToRows.items()}
    filesToCols = {"a": 0, "b": 1, "c": 2, "d": 3, "e": 4, "f": 5, "g": 6, "h": 7}
    colsToFiles = {v: k for k, v in filesToCols.items()}

    def __init__(self, startSq, endSq, board, isEnpassantMove=False, isCastleMove=False, promotionChoice="Q"):
        self.startRow, self.startCol = startSq
        self.endRow, self.endCol = endSq
        self.pieceMoved = board[self.startRow][self.startCol]
        self.pieceCaptured = board[self.endRow][self.endCol]
        self.isPawnPromotion = ((self.pieceMoved == "wp" and self.endRow == 0)
                                or (self.pieceMoved == "bp" and self.endRow == 7))
        self.promotionChoice = promotionChoice if self.isPawnPromotion else ""
        self.isCastleMove = isCastleMove
        self.isEnpassantMove = isEnpassantMove
        if isEnpassantMove:
            self.pieceCaptured = "wp" if self.pieceMoved == "bp" else "bp"
        self.isCapture = self.pieceCaptured != "--"
        promo = 1 + PROMOTION_PIECES.index(self.promotionChoice) if self.isPawnPromotion else 0
        self.moveID = ((((self.startRow * 8 + self.startCol) * 8 + self.endRow) * 8) + self.endCol) * 5 + promo

    def __eq__(self, other):
        return isinstance(other, Move) and self.moveID == other.moveID

    def __hash__(self):
        return self.moveID

    def getChessNotation(self):
        """Coordinate notation, e.g. e2e4 (promotions add the piece: e7e8q)."""
        text = self.getRankFile(self.startRow, self.startCol) + self.getRankFile(self.endRow, self.endCol)
        return text + self.promotionChoice.lower()

    uci = getChessNotation

    def getRankFile(self, r, c):
        return self.colsToFiles[c] + self.rowsToRanks[r]

    def __str__(self):
        if self.isCastleMove:
            return "O-O" if self.endCol == 6 else "O-O-O"
        end = self.getRankFile(self.endRow, self.endCol)
        promo = f"={self.promotionChoice}" if self.isPawnPromotion else ""
        if self.pieceMoved[1] == "p":
            if self.isCapture:
                return self.colsToFiles[self.startCol] + "x" + end + promo
            return end + promo
        text = self.pieceMoved[1]
        if self.isCapture:
            text += "x"
        return text + end

    __repr__ = __str__