# Chess with AI

![tests](https://github.com/zaczac/chess-with-ai-engine/actions/workflows/tests.yml/badge.svg)

A chess game written in Python with Pygame. Play against an AI at four difficulty levels, or play a friend on the same screen.

The engine follows the full rules of chess, and its move generation is verified with perft counts and against the [python-chess](https://python-chess.readthedocs.io/) library.

## Features

- **Game modes:** play White against the AI, play Black against the AI, or two players on one computer.
- **Four AI levels:** Easy, Medium, Hard and Expert (search depth 1 to 4).
- **Full rules:** castling, en passant, promotion with a piece picker, check, checkmate, stalemate, threefold repetition, the fifty-move rule and insufficient material.
- **Interface:** click to select and move, legal-move dots, last-move and check highlighting, rank and file labels, move list, smooth piece animation, board flip.
- **Undo and restart:** undo takes back your move and the AI's reply. Restart and return-to-menu ask for confirmation.
- **Responsive window:** the AI thinks in a separate process, so the window never freezes while it searches.

## Installation

Requires Python 3.11 or newer. It was developed and tested on Python 3.12. At the time of testing, pygame 2.6.1 had no prebuilt package for Python 3.14 and failed to install there, so use 3.12 or 3.13.

```
git clone https://github.com/zaczac/chess-with-ai-engine.git
cd chess-with-ai-engine
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
python -m pip install -r requirements.txt
```

## Running

```
python main.py
```

## Controls

| Input | Action |
|---|---|
| Click a piece, then a square | Select and move |
| `Z` | Undo (against the AI this undoes both your move and the reply) |
| `R` | Restart (asks `Y` / `N`) |
| `F` | Flip the board |
| `M` | Back to the menu (asks `Y` / `N`) |
| `Q` `R` `B` `N` or click | Choose the promotion piece |
| `Esc` | Cancel a promotion choice |

## How the AI works

The AI lives in `chessapp/ChessAI.py` and uses a negamax search with alpha-beta pruning. Each technique below is a switchable option in `SearchOptions`, and each was kept only because the benchmarks in `benchmarks/` showed a benefit.

| Technique | What it does |
|---|---|
| Move ordering | Tries captures (most valuable victim first) and promotions first, so pruning cuts more |
| Killer moves | Remembers quiet moves that caused cutoffs at the same depth |
| Iterative deepening | Searches depth 1, 2, 3... and reuses the best move to order the next pass. Also allows a time limit |
| Transposition table | Caches results by position, so a position reached by different move orders is searched once |
| Quiescence search | Keeps searching captures at the horizon, so it doesn't misjudge positions in the middle of an exchange |

Evaluation uses material, piece-square tables, a king table that changes between middlegame and endgame, the bishop pair, doubled, isolated and passed pawns, and rooks on open files. Mate scores prefer faster mates, and draws score zero.

Measurements from one development machine (your timings will differ):

- Ordering, killers, iterative deepening and the transposition table return exactly the same scores as plain alpha-beta, only faster. At depth 4, over five test positions, node counts fell from about 960,000 to about 18,000, and the time from 147 s to 2.3 s.
- Quiescence search changes the scores on purpose. In a 12-game match at depth 2 against the same search without it, it won 11, lost 0 and drew 1.
- Average time per move in self-play: about 0.01 s at depth 1, 0.1 s at depth 2, 0.3 s at depth 3 and 1.4 s at depth 4, with some depth-4 moves taking around 4 s.

To reproduce the numbers:

```
python benchmarks/bench_ai.py 3
python benchmarks/match.py 2 12
```

## Evaluation weights and tuning parameters

All values are centipawns (100 = one pawn). They live at the top of `chessapp/ChessAI.py`, so they are easy to change and re-benchmark.

**Piece values**

| Piece | Value |
|---|---|
| Pawn | 100 |
| Knight | 320 |
| Bishop | 330 |
| Rook | 500 |
| Queen | 900 |
| King | not counted (it cannot be captured) |

**Positional features**

| Feature | Weight | Notes |
|---|---|---|
| Piece-square tables | see below | Added to each piece's value, per square. Black uses the same tables flipped vertically |
| Bishop pair | +30 | For a side that still has two bishops |
| Doubled pawns | -15 | For each extra pawn on the same file |
| Isolated pawn | -15 | No friendly pawn on either neighbouring file |
| Passed pawn | 5, 10, 20, 35, 60, 100 | Bonus by how many ranks the pawn has advanced from its start rank (0 to 5, left to right). A passed pawn has no enemy pawn ahead of it on its own or a neighbouring file |
| Rook on a half-open file | +12 | No friendly pawn on the file |
| Rook on an open file | +24 | No pawns of either colour (the half-open bonus plus 12 more) |
| King position | blended | Safety table in the middlegame, activity table in the endgame (see below) |

**King phase blend.** The game phase is measured by the total non-pawn material of both sides (knights, bishops, rooks and queens). The middlegame weight is `clamp((material - 1000) / 3000, 0, 1)`, so it is 1.0 with plenty of pieces on the board, falls linearly, and reaches 0 when 1000 or less is left. The king score is `weight * middlegame_table + (1 - weight) * endgame_table`.

**Search parameters**

| Parameter | Value | Meaning |
|---|---|---|
| Difficulty levels | Easy 1, Medium 2, Hard 3, Expert 4 | Search depth in plies |
| Mate score | 100,000 | A mate in N plies scores `100,000 - N`, so faster mates are preferred |
| Draw score | 0 | Stalemate, threefold repetition, fifty-move rule, insufficient material |
| Quiescence depth limit | 6 plies | How far capture-only search can extend past the horizon. When in check, all moves are searched |
| Move ordering | transposition move, then captures, then promotions, then killers | Captures are ordered by `10 * victim value - attacker value / 10`, so a pawn taking a queen goes first |
| Killer moves | 2 per ply | Quiet moves that caused a cutoff at the same depth |
| Transposition table | depth-preferred | Keyed by the exact position (board, side to move, castling rights, en passant). Stores exact, lower-bound and upper-bound scores. A new result replaces an old one only if it was searched at least as deep |
| Time limit | off by default | `TIME_LIMIT` in seconds, used with iterative deepening. The last completed depth's move is returned |
| Root move shuffle | on | Equal moves are shuffled so the AI doesn't always play the same game |

<details>
<summary>Piece-square tables (centipawns, white's point of view, top row = rank 8)</summary>

The tables follow the widely used "Simplified Evaluation Function" values from the Chess Programming Wiki. For black, each table is flipped vertically, which is verified by a test that mirrors positions and checks the evaluation changes sign exactly.

**Pawn**

```
       0    0    0    0    0    0    0    0
      50   50   50   50   50   50   50   50
      10   10   20   30   30   20   10   10
       5    5   10   25   25   10    5    5
       0    0    0   20   20    0    0    0
       5   -5  -10    0    0  -10   -5    5
       5   10   10  -20  -20   10   10    5
       0    0    0    0    0    0    0    0
```

**Knight**

```
     -50  -40  -30  -30  -30  -30  -40  -50
     -40  -20    0    0    0    0  -20  -40
     -30    0   10   15   15   10    0  -30
     -30    5   15   20   20   15    5  -30
     -30    0   15   20   20   15    0  -30
     -30    5   10   15   15   10    5  -30
     -40  -20    0    5    5    0  -20  -40
     -50  -40  -30  -30  -30  -30  -40  -50
```

**Bishop**

```
     -20  -10  -10  -10  -10  -10  -10  -20
     -10    0    0    0    0    0    0  -10
     -10    0    5   10   10    5    0  -10
     -10    5    5   10   10    5    5  -10
     -10    0   10   10   10   10    0  -10
     -10   10   10   10   10   10   10  -10
     -10    5    0    0    0    0    5  -10
     -20  -10  -10  -10  -10  -10  -10  -20
```

**Rook**

```
       0    0    0    0    0    0    0    0
       5   10   10   10   10   10   10    5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
      -5    0    0    0    0    0    0   -5
       0    0    0    5    5    0    0    0
```

**Queen**

```
     -20  -10  -10   -5   -5  -10  -10  -20
     -10    0    0    0    0    0    0  -10
     -10    0    5    5    5    5    0  -10
      -5    0    5    5    5    5    0   -5
       0    0    5    5    5    5    0   -5
     -10    5    5    5    5    5    0  -10
     -10    0    5    0    0    0    0  -10
     -20  -10  -10   -5   -5  -10  -10  -20
```

**King, middlegame**

```
     -30  -40  -40  -50  -50  -40  -40  -30
     -30  -40  -40  -50  -50  -40  -40  -30
     -30  -40  -40  -50  -50  -40  -40  -30
     -30  -40  -40  -50  -50  -40  -40  -30
     -20  -30  -30  -40  -40  -30  -30  -20
     -10  -20  -20  -20  -20  -20  -20  -10
      20   20    0    0    0    0   20   20
      20   30   10    0    0   10   30   20
```

**King, endgame**

```
     -50  -40  -30  -20  -20  -30  -40  -50
     -30  -20  -10    0    0  -10  -20  -30
     -30  -10   20   30   30   20  -10  -30
     -30  -10   30   40   40   30  -10  -30
     -30  -10   30   40   40   30  -10  -30
     -30  -10   20   30   30   20  -10  -30
     -30  -30    0    0    0    0  -30  -30
     -50  -30  -30  -30  -30  -30  -30  -50
```

</details>

## Move generation

`chessapp/ChessEngine.py` generates moves that follow piece rules and then discards any that leave the mover's king attacked, using a direct "is this square attacked" scan rather than building the opponent's move list. Castling checks the squares the king crosses, pins and en passant discovered checks are handled by the same test, and promotion generates all four piece choices.

## Testing

```
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

The suite has 58 tests:

- **Engine (32):** perft counts on six standard positions, special moves, undo restoring exact state, draw rules, and a cross-check of every legal move list and the checkmate and stalemate flags against python-chess over random games.
- **AI (20):** colour-symmetric evaluation, finding mates, preferring mate over stalemate, returning a move when every move loses, never returning an illegal move, search leaving the position unchanged, the time limit, and the worker process.
- **UI logic (6):** the promotion picker and click handling, run with a mocked pygame so no window is needed.

GitHub Actions runs the suite on Python 3.11, 3.12 and 3.13 for every push.

## Project layout

```
main.py              launcher
chessapp/
  ChessMain.py       Pygame interface, menu and AI worker process
  ChessEngine.py     board state, legal moves, rules
  ChessAI.py         evaluation and search
  images/            piece images
tests/               pytest suite
benchmarks/          search benchmark and self-play match
```

## Known limitations

- The AI is written in pure Python, so it searches far fewer positions per second than a compiled engine. It plays reasonable chess but is not a strong engine, and its rating has not been measured.
- There is no opening book, no endgame tablebase, and the evaluation does not count mobility.
- The move list uses simple notation: no check or mate symbols, and no disambiguation when two identical pieces can reach a square.
- No save or load, no clocks, no sound, and no drag-and-drop.
- The transposition table can occasionally reuse a score for a position reached by a different path, which may hide a repetition draw. This is standard in engines and has not been measured here.
- The graphical interface was checked by hand. Its drawing code has no automated tests, only the click and keyboard logic does.

## Credits

- This project started from Eddie Sharick's chess programming tutorial series on YouTube. The engine, AI and interface have since been substantially rewritten and tested.
- The piece-square table values come from the "Simplified Evaluation Function" on the Chess Programming Wiki.
- Move generation is cross-checked against the [python-chess](https://python-chess.readthedocs.io/) library, which is used only in the tests.

## License

MIT. See [LICENSE](LICENSE).