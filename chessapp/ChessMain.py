"""
ChessMain.py - Pygame front end for Chess with AI.

Handles the menu, input, rendering and the AI worker process. All chess rules
live in ChessEngine; all search logic lives in ChessAI.
"""
import queue
import sys
from dataclasses import dataclass
from multiprocessing import Process, Queue
from pathlib import Path

import pygame as p

from chessapp import ChessAI, ChessEngine

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
BOARD_SIZE = 512
PANEL_WIDTH = 260
WINDOW_W = BOARD_SIZE + PANEL_WIDTH
WINDOW_H = BOARD_SIZE
DIMENSION = 8
SQ_SIZE = BOARD_SIZE // DIMENSION
FPS = 60

IMAGE_DIR = Path(__file__).resolve().parent / "images"
PIECES = ["wp", "wR", "wN", "wB", "wK", "wQ", "bp", "bR", "bN", "bB", "bK", "bQ"]
BOARD_COLORS = (p.Color("white"), p.Color("gray"))
LEVELS = (("Easy", 1), ("Medium", 2), ("Hard", 3), ("Expert", 4))  # (label, search depth)
LEVEL_NAMES = {depth: name for name, depth in LEVELS}

BG = (30, 30, 30)
PANEL_BG = (24, 24, 24)
WHITE = (240, 240, 240)
GREY = (160, 160, 160)
RED = (235, 80, 80)
YELLOW = (240, 200, 60)

IMAGES = {}
OVERLAYS = {}
_labelCache = {}


# ----------------------------------------------------------------------------
# Asset loading
# ----------------------------------------------------------------------------
def loadImages():
    """Load piece images once. Files are named like wP.png / bK.png."""
    for piece in PIECES:
        path = IMAGE_DIR / (piece[0] + piece[1].upper() + ".png")
        try:
            image = p.image.load(str(path)).convert_alpha()
        except (FileNotFoundError, p.error) as exc:
            raise SystemExit(f"Could not load piece image '{path}': {exc}") from exc
        IMAGES[piece] = p.transform.smoothscale(image, (SQ_SIZE, SQ_SIZE))


def buildOverlays():
    """Pre-build the translucent highlight surfaces so we don't allocate per frame."""
    def square(color, alpha):
        s = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
        s.fill((*color, alpha))
        return s

    center = (SQ_SIZE // 2, SQ_SIZE // 2)
    dot = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
    p.draw.circle(dot, (0, 0, 0, 80), center, SQ_SIZE // 6)
    ring = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
    p.draw.circle(ring, (0, 0, 0, 80), center, SQ_SIZE // 2 - 3, 5)

    OVERLAYS["selected"] = square((0, 90, 255), 110)
    OVERLAYS["lastMove"] = square((255, 200, 0), 90)
    OVERLAYS["check"] = square((255, 0, 0), 150)
    OVERLAYS["dot"] = dot
    OVERLAYS["ring"] = ring


def loadFonts():
    return {
        "title": p.font.SysFont("arial", 34, True),
        "large": p.font.SysFont("arial", 22, True),
        "normal": p.font.SysFont("arial", 16),
        "small": p.font.SysFont("arial", 13),
        "log": p.font.SysFont("arial", 15),
    }


# ----------------------------------------------------------------------------
# Coordinate helpers
# ----------------------------------------------------------------------------
def boardToScreen(r, c, flipped):
    """Convert board (row, col) to screen (row, col). The mapping is its own inverse."""
    return (7 - r, 7 - c) if flipped else (r, c)


def squareOrigin(r, c, flipped):
    sr, sc = boardToScreen(r, c, flipped)
    return sc * SQ_SIZE, sr * SQ_SIZE


def promotionRects():
    """Screen rectangles of the four promotion choices, in the order Q, R, B, N."""
    x0 = BOARD_SIZE // 2 - 2 * SQ_SIZE
    y = BOARD_SIZE // 2 - SQ_SIZE // 2
    return [p.Rect(x0 + i * SQ_SIZE, y, SQ_SIZE, SQ_SIZE) for i in range(4)]


# ----------------------------------------------------------------------------
# AI worker (runs in a separate process so the UI never freezes)
# ----------------------------------------------------------------------------
def aiWorker(gs, validMoves, depth, returnQueue):
    """Must be a top-level function so multiprocessing can pickle it on Windows."""
    ChessAI.DEPTH = depth
    ChessAI.findBestMove(gs, validMoves, returnQueue)


@dataclass
class Animation:
    move: object
    start: int      # ms timestamp
    duration: int   # ms


# ----------------------------------------------------------------------------
# Game session: owns the GameState, selection, AI process and animation
# ----------------------------------------------------------------------------
class Game:
    def __init__(self, humanWhite, humanBlack, depth):
        self.humanWhite = humanWhite
        self.humanBlack = humanBlack
        self.depth = depth
        self.flipped = humanBlack and not humanWhite  # show the board from the human's side
        self.pendingConfirm = None                    # None, "reset" or "menu"
        self.aiProcess = None
        self.aiQueue = None
        self.aiSearchPly = 0
        self.animation = None
        self._newGame()

    # ---- state ------------------------------------------------------------
    def _newGame(self):
        self.gs = ChessEngine.GameState()
        self.validMoves = self.gs.getValidMoves()
        self.inCheck = self.gs.inCheck()
        self.sqSelected = ()
        self.promotion = None   # list of the four promotion moves while the player is choosing
        self.moveLines = []
        self.animation = None

    @property
    def gameOver(self):
        return self.gs.checkmate or self.gs.stalemate or self.gs.draw

    @property
    def aiThinking(self):
        return self.aiProcess is not None

    def hasAI(self):
        return not (self.humanWhite and self.humanBlack)

    def humanTurn(self):
        return self.humanWhite if self.gs.whiteToMove else self.humanBlack

    def turnColor(self):
        return "w" if self.gs.whiteToMove else "b"

    def _afterMove(self, animate):
        """Recompute everything that depends on the position. Called once per move."""
        self.validMoves = self.gs.getValidMoves()
        self.inCheck = self.gs.inCheck()
        log = self.gs.moveLog
        self.moveLines = []
        for i in range(0, len(log), 2):
            line = f"{i // 2 + 1}. {log[i]}"
            if i + 1 < len(log):
                line += f"   {log[i + 1]}"
            self.moveLines.append(line)
        if animate and log:
            m = log[-1]
            dist = max(abs(m.endRow - m.startRow), abs(m.endCol - m.startCol))
            self.animation = Animation(m, p.time.get_ticks(), min(350, 120 + 40 * dist))
        else:
            self.animation = None

    def _playMove(self, move):
        self.gs.makeMove(move)
        self.sqSelected = ()
        self.promotion = None
        self._afterMove(animate=True)

    # ---- input ------------------------------------------------------------
    def handleClick(self, pos):
        if self.gameOver or self.pendingConfirm or not self.humanTurn():
            return
        if self.promotion:
            self._choosePromotion(pos)
            return
        x, y = pos
        if x >= BOARD_SIZE or y >= BOARD_SIZE:
            return
        row, col = boardToScreen(y // SQ_SIZE, x // SQ_SIZE, self.flipped)
        square = (row, col)
        ownPiece = self.gs.board[row][col][0] == self.turnColor()

        if not self.sqSelected:
            if ownPiece:
                self.sqSelected = square
            return
        if square == self.sqSelected:
            self.sqSelected = ()
            return

        move = ChessEngine.Move(self.sqSelected, square, self.gs.board)
        for valid in self.validMoves:
            if move == valid:
                if valid.isPawnPromotion:
                    self.promotion = sorted(
                        (m for m in self.validMoves if m.startRow == valid.startRow and m.startCol == valid.startCol
                         and m.endRow == valid.endRow and m.endCol == valid.endCol),
                        key=lambda m: ChessEngine.PROMOTION_PIECES.index(m.promotionChoice))
                else:
                    self._playMove(valid)  # play the engine's own object (carries castle/en passant flags)
                return
        # Not a legal destination: switch selection to another own piece, otherwise deselect.
        self.sqSelected = square if ownPiece else ()

    def _choosePromotion(self, pos):
        """A click while the picker is open: choose a piece, or cancel by clicking elsewhere."""
        for move, rect in zip(self.promotion, promotionRects()):
            if rect.collidepoint(pos):
                self._playMove(move)
                return
        self.promotion = None

    def handleKey(self, key):
        """Returns "menu" when the player leaves the game, otherwise None."""
        if self.promotion:
            letters = {p.K_q: "Q", p.K_r: "R", p.K_b: "B", p.K_n: "N"}
            if key in letters:
                for move in self.promotion:
                    if move.promotionChoice == letters[key]:
                        self._playMove(move)
                        break
            elif key == p.K_ESCAPE:
                self.promotion = None
            return None
        if self.pendingConfirm:
            if key in (p.K_y, p.K_RETURN):
                action, self.pendingConfirm = self.pendingConfirm, None
                if action == "menu":
                    return "menu"
                self.reset()
            elif key in (p.K_n, p.K_ESCAPE):
                self.pendingConfirm = None
            return None

        if key == p.K_z:
            self.undo()
        elif key == p.K_f:
            self.flipped = not self.flipped
        elif key == p.K_r:
            if self.gs.moveLog and not self.gameOver:
                self.pendingConfirm = "reset"
            else:
                self.reset()
        elif key == p.K_m:
            if self.gs.moveLog and not self.gameOver:
                self.pendingConfirm = "menu"
            else:
                return "menu"
        return None

    # ---- commands ---------------------------------------------------------
    def undo(self):
        self.cancelAI()
        if not self.gs.moveLog:
            return
        self.gs.undoMove()
        # Against the AI, keep undoing until it is the human's turn again.
        while self.hasAI() and self.gs.moveLog and not self.humanTurn():
            self.gs.undoMove()
        self.sqSelected = ()
        self._afterMove(animate=False)

    def reset(self):
        self.cancelAI()
        self._newGame()

    # ---- AI ---------------------------------------------------------------
    def startAI(self):
        self.aiQueue = Queue()
        self.aiSearchPly = len(self.gs.moveLog)
        self.aiProcess = Process(
            target=aiWorker,
            args=(self.gs, self.validMoves, self.depth, self.aiQueue),
            daemon=True,
        )
        self.aiProcess.start()

    def cancelAI(self):
        """Stop any running search and discard its result."""
        if self.aiProcess is not None:
            if self.aiProcess.is_alive():
                self.aiProcess.terminate()
            self.aiProcess.join(timeout=1)
            self.aiProcess = None
        if self.aiQueue is not None:
            self.aiQueue.close()
            self.aiQueue = None

    def _pollAI(self):
        try:
            result = self.aiQueue.get_nowait()
        except queue.Empty:
            if self.aiProcess.is_alive():
                return  # still searching
            try:  # the process may have finished just after our first check
                result = self.aiQueue.get(timeout=0.2)
            except queue.Empty:
                print(f"AI process ended without a result (exit code "
                      f"{self.aiProcess.exitcode}); playing a random move.", file=sys.stderr)
                result = None

        samePosition = self.aiSearchPly == len(self.gs.moveLog)
        self.cancelAI()
        if not samePosition:
            return  # position changed while we searched; discard
        move = self._matchLegal(result)
        if move is None:
            move = ChessAI.findRandomMove(self.validMoves)
        self._playMove(move)

    def _matchLegal(self, candidate):
        if candidate is None:
            return None
        for valid in self.validMoves:
            if valid == candidate:
                return valid
        print("AI returned an illegal move; playing a random move instead.", file=sys.stderr)
        return None

    def update(self):
        if self.gameOver or self.humanTurn() or not self.validMoves:
            return
        if self.aiProcess is None:
            self.startAI()
        else:
            self._pollAI()

    def updateAnimation(self, now):
        if self.animation and now - self.animation.start >= self.animation.duration:
            self.animation = None

    # ---- status text ------------------------------------------------------
    def statusLines(self):
        gs = self.gs
        if gs.checkmate:
            return "Checkmate", ("Black wins" if gs.whiteToMove else "White wins"), RED
        if gs.stalemate:
            return "Stalemate", "Draw", YELLOW
        if gs.draw:
            return "Draw", gs.drawReason, YELLOW
        side = "White" if gs.whiteToMove else "Black"
        if self.aiThinking:
            return f"{side} to move", "AI is thinking" + "." * (p.time.get_ticks() // 400 % 4), GREY
        if self.inCheck:
            return f"{side} to move", "Check!", RED
        return f"{side} to move", "", WHITE

    def modeText(self):
        if self.humanWhite and self.humanBlack:
            return "Two players"
        you = "White" if self.humanWhite else "Black"
        return f"You: {you}   AI: {LEVEL_NAMES.get(self.depth, self.depth)}"


# ----------------------------------------------------------------------------
# Drawing
# ----------------------------------------------------------------------------
def drawText(screen, text, font, color, pos):
    surface = font.render(text, True, color)
    screen.blit(surface, pos)
    return surface.get_height()


def drawCentered(screen, text, font, color, centerX, y):
    surface = font.render(text, True, color)
    screen.blit(surface, (centerX - surface.get_width() // 2, y))
    return surface.get_height()


def cachedLabel(text, font, color):
    key = (text, id(font), tuple(color))
    if key not in _labelCache:
        _labelCache[key] = font.render(text, True, color)
    return _labelCache[key]


def drawBoard(screen):
    for r in range(DIMENSION):
        for c in range(DIMENSION):
            p.draw.rect(screen, BOARD_COLORS[(r + c) % 2],
                        p.Rect(c * SQ_SIZE, r * SQ_SIZE, SQ_SIZE, SQ_SIZE))


def drawCoords(screen, game, fonts):
    font = fonts["small"]
    for i in range(DIMENSION):
        fileLetter = chr(ord("a") + (7 - i if game.flipped else i))
        rankNumber = str(i + 1) if game.flipped else str(8 - i)
        # bottom row: file letters; left column: rank numbers; colour contrasts the square
        fileColor = BOARD_COLORS[1 - (7 + i) % 2]
        rankColor = BOARD_COLORS[1 - i % 2]
        label = cachedLabel(fileLetter, font, fileColor)
        screen.blit(label, (i * SQ_SIZE + SQ_SIZE - label.get_width() - 3, BOARD_SIZE - label.get_height() - 2))
        screen.blit(cachedLabel(rankNumber, font, rankColor), (3, i * SQ_SIZE + 2))


def drawHighlights(screen, game):
    gs, flipped = game.gs, game.flipped

    def put(name, r, c):
        screen.blit(OVERLAYS[name], squareOrigin(r, c, flipped))

    if gs.moveLog:
        last = gs.moveLog[-1]
        put("lastMove", last.startRow, last.startCol)
        put("lastMove", last.endRow, last.endCol)
    if game.inCheck:
        kr, kc = gs.whiteKingLocation if gs.whiteToMove else gs.blackKingLocation
        put("check", kr, kc)
    if game.sqSelected:
        r, c = game.sqSelected
        put("selected", r, c)
        for move in game.validMoves:
            if move.startRow == r and move.startCol == c:
                put("ring" if move.isCapture else "dot", move.endRow, move.endCol)


def drawPieces(screen, game):
    skip = None
    if game.animation:  # the moving piece is drawn separately while it slides
        skip = (game.animation.move.endRow, game.animation.move.endCol)
    for r in range(DIMENSION):
        for c in range(DIMENSION):
            piece = game.gs.board[r][c]
            if piece != "--" and (r, c) != skip:
                screen.blit(IMAGES[piece], squareOrigin(r, c, game.flipped))


def drawAnimation(screen, game, now):
    anim = game.animation
    if not anim:
        return
    move = anim.move
    t = min(1.0, (now - anim.start) / anim.duration)
    t = t * t * (3 - 2 * t)  # smoothstep easing
    if move.pieceCaptured != "--":
        capRow = move.startRow if move.isEnpassantMove else move.endRow
        screen.blit(IMAGES[move.pieceCaptured], squareOrigin(capRow, move.endCol, game.flipped))
    r = move.startRow + (move.endRow - move.startRow) * t
    c = move.startCol + (move.endCol - move.startCol) * t
    sr, sc = boardToScreen(r, c, game.flipped)  # works for fractional coordinates too
    screen.blit(IMAGES[move.pieceMoved], (sc * SQ_SIZE, sr * SQ_SIZE))


def drawPanel(screen, game, fonts):
    x = BOARD_SIZE + 12
    p.draw.rect(screen, PANEL_BG, p.Rect(BOARD_SIZE, 0, PANEL_WIDTH, WINDOW_H))

    title, sub, subColor = game.statusLines()
    drawText(screen, title, fonts["large"], WHITE, (x, 10))
    drawText(screen, sub, fonts["normal"], subColor, (x, 38))
    drawText(screen, game.modeText(), fonts["small"], GREY, (x, 62))
    p.draw.line(screen, (70, 70, 70), (BOARD_SIZE + 8, 84), (WINDOW_W - 8, 84))

    # Move log: show the most recent lines that fit.
    lineHeight = fonts["log"].get_height() + 3
    top, bottom = 92, WINDOW_H - 52
    visible = (bottom - top) // lineHeight
    y = top
    for line in game.moveLines[-visible:]:
        drawText(screen, line, fonts["log"], WHITE, (x, y))
        y += lineHeight

    p.draw.line(screen, (70, 70, 70), (BOARD_SIZE + 8, bottom + 6), (WINDOW_W - 8, bottom + 6))
    drawText(screen, "Z undo    R restart    F flip board", fonts["small"], GREY, (x, bottom + 14))
    drawText(screen, "M menu", fonts["small"], GREY, (x, bottom + 32))


def drawBanner(screen, fonts, title, sub, color):
    band = p.Surface((BOARD_SIZE, 100), p.SRCALPHA)
    band.fill((0, 0, 0, 190))
    top = BOARD_SIZE // 2 - 50
    screen.blit(band, (0, top))
    drawCentered(screen, title, fonts["title"], color, BOARD_SIZE // 2, top + 14)
    drawCentered(screen, sub, fonts["normal"], WHITE, BOARD_SIZE // 2, top + 62)


def drawPromotionPicker(screen, game, fonts):
    shade = p.Surface((BOARD_SIZE, BOARD_SIZE), p.SRCALPHA)
    shade.fill((0, 0, 0, 140))
    screen.blit(shade, (0, 0))
    rects = promotionRects()
    panel = p.Rect(rects[0].left - 14, rects[0].top - 46, 4 * SQ_SIZE + 28, SQ_SIZE + 78)
    p.draw.rect(screen, (40, 40, 40), panel, border_radius=8)
    p.draw.rect(screen, (90, 90, 90), panel, 2, border_radius=8)
    drawCentered(screen, "Promote to:", fonts["normal"], WHITE, panel.centerx, panel.top + 10)
    color = game.promotion[0].pieceMoved[0]
    mouse = p.mouse.get_pos()
    for move, rect in zip(game.promotion, rects):
        if rect.collidepoint(mouse):
            p.draw.rect(screen, (70, 110, 190), rect, border_radius=6)
        screen.blit(IMAGES[color + move.promotionChoice], rect)
    drawCentered(screen, "Click a piece, or press Q R B N   (Esc cancels)", fonts["small"], GREY,
                 panel.centerx, panel.bottom - 22)


def drawOverlays(screen, game, fonts):
    if game.promotion:
        drawPromotionPicker(screen, game, fonts)
    elif game.pendingConfirm:
        what = "Restart game?" if game.pendingConfirm == "reset" else "Return to menu?"
        drawBanner(screen, fonts, what, "Y = yes     N = no", YELLOW)
    elif game.gameOver:
        title, sub, color = game.statusLines()
        drawBanner(screen, fonts, title, sub + "   (Z undo, R new game)", color)


# ----------------------------------------------------------------------------
# Menu
# ----------------------------------------------------------------------------
def drawButton(screen, rect, text, font, selected, enabled=True):
    hover = enabled and rect.collidepoint(p.mouse.get_pos())
    fill = (70, 110, 190) if selected else ((70, 70, 70) if hover else (50, 50, 50))
    p.draw.rect(screen, fill, rect, border_radius=6)
    color = WHITE if enabled else (110, 110, 110)
    drawCentered(screen, text, font, color, rect.centerx, rect.centery - font.get_height() // 2)


def runMenu(screen, clock, fonts):
    """Returns (humanWhite, humanBlack, depth), or None if the window was closed."""
    modes = [("Play as White vs AI", (True, False)),
             ("Play as Black vs AI", (False, True)),
             ("Two players", (True, True))]
    mode, level = 0, 1
    cx = WINDOW_W // 2
    modeRects = [p.Rect(cx - 150, 120 + i * 56, 300, 46) for i in range(len(modes))]
    levelRects = [p.Rect(cx - 150 + i * 76, 350, 70, 42) for i in range(len(LEVELS))]
    startRect = p.Rect(cx - 150, 430, 300, 52)

    def result():
        return (*modes[mode][1], LEVELS[level][1])

    while True:
        for e in p.event.get():
            if e.type == p.QUIT:
                return None
            if e.type == p.KEYDOWN:
                if e.key == p.K_RETURN:
                    return result()
                if e.key == p.K_ESCAPE:
                    return None
            if e.type == p.MOUSEBUTTONDOWN and e.button == 1:
                for i, rect in enumerate(modeRects):
                    if rect.collidepoint(e.pos):
                        mode = i
                for i, rect in enumerate(levelRects):
                    if rect.collidepoint(e.pos):
                        level = i
                if startRect.collidepoint(e.pos):
                    return result()

        aiGame = modes[mode][1] != (True, True)
        screen.fill(BG)
        drawCentered(screen, "Chess with AI", fonts["title"], WHITE, cx, 50)
        drawCentered(screen, "Game mode", fonts["normal"], GREY, cx, 94)
        for i, rect in enumerate(modeRects):
            drawButton(screen, rect, modes[i][0], fonts["normal"], i == mode)
        drawCentered(screen, "AI difficulty (search depth)", fonts["normal"], GREY, cx, 322)
        for i, rect in enumerate(levelRects):
            drawButton(screen, rect, LEVELS[i][0], fonts["small"], i == level and aiGame, aiGame)
        drawButton(screen, startRect, "Start", fonts["large"], True)
        p.display.flip()
        clock.tick(FPS)


# ----------------------------------------------------------------------------
# Main loops
# ----------------------------------------------------------------------------
def runGame(screen, clock, fonts, config):
    """Returns "menu" or "quit"."""
    game = Game(*config)
    try:
        while True:
            for e in p.event.get():
                if e.type == p.QUIT:
                    return "quit"
                if e.type == p.MOUSEBUTTONDOWN and e.button == 1:
                    game.handleClick(e.pos)
                elif e.type == p.KEYDOWN:
                    if game.handleKey(e.key) == "menu":
                        return "menu"

            game.update()
            now = p.time.get_ticks()
            game.updateAnimation(now)

            drawBoard(screen)
            drawCoords(screen, game, fonts)
            drawHighlights(screen, game)
            drawPieces(screen, game)
            drawAnimation(screen, game, now)
            drawPanel(screen, game, fonts)
            drawOverlays(screen, game, fonts)

            p.display.flip()
            clock.tick(FPS)
    finally:
        game.cancelAI()  # never leave a search process running


def main():
    p.init()
    screen = p.display.set_mode((WINDOW_W, WINDOW_H))
    p.display.set_caption("Chess with AI")
    clock = p.time.Clock()
    fonts = loadFonts()
    loadImages()
    buildOverlays()

    while True:
        config = runMenu(screen, clock, fonts)
        if config is None:
            break
        if runGame(screen, clock, fonts, config) == "quit":
            break
    p.quit()


if __name__ == "__main__":
    main()