# Chess with AI

![tests](https://github.com/DeadPirateZac/chess-with-ai-engine/actions/workflows/tests.yml/badge.svg)

A chess game written in Python with Pygame. Play against an AI at four difficulty levels, or play a friend on the same screen.

The engine follows the full rules of chess, and its move generation is verified with perft counts and against the [python-chess](https://python-chess.readthedocs.io/) library.

## Features

- **Game modes:** Play White against the AI, play Black against the AI, or play two players on one computer.
- **Four AI levels:** Easy, Medium, Hard and Expert (search depth 1 to 4).
- **Full rules:** Castling, en passant, promotion with a piece picker, check, checkmate, stalemate, threefold repetition, the fifty-move rule and insufficient material.
- **Interface:** Click to select and move, legal-move dots, last-move and check highlighting, rank and file labels, move list, smooth piece animation and board flip.
- **Undo and restart:** Undo takes back your move and the AI's reply. Restart and return-to-menu ask for confirmation.
- **Responsive window:** The AI thinks in a separate process, so the window never freezes while it searches.

## Installation

Requires Python 3.11 or newer. Developed and tested using Python 3.12.

Python 3.12 or 3.13 is recommended.

```bash
git clone https://github.com/DeadPirateZac/chess-with-ai-engine.git
cd chess-with-ai-engine

python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
# source .venv/bin/activate

python -m pip install -r requirements.txt
```

## Running

```bash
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
| `Q`, `R`, `B`, `N` or click | Choose the promotion piece |
| `Esc` | Cancel a promotion choice |

## How the AI Works

The AI lives in `chessapp/ChessAI.py` and uses a negamax search with alpha-beta pruning. Each technique below is a switchable option in `SearchOptions`, and each was kept because benchmarks in `benchmarks/` showed a benefit.

| Technique | What it does |
|---|---|
| Move ordering | Tries captures (most valuable victim first) and promotions first, so pruning cuts more. |
| Killer moves | Remembers quiet moves that caused cutoffs at the same depth. |
| Iterative deepening | Searches depth 1, 2, 3... and reuses the best move to order the next pass. Also allows a time limit. |
| Transposition table | Caches results by position, so a position reached by different move orders can reuse previous search results. |
| Quiescence search | Keeps searching captures at the horizon, so it doesn't misjudge positions in the middle of an exchange. |

Evaluation uses material, piece-square tables, a king table that changes between middlegame and endgame, the bishop pair, doubled, isolated and passed pawns, and rooks on open files.

Mate scores prefer faster mates, and draws score zero.

### Performance Measurements

Measurements from one development machine. Your timings will differ.

- Ordering, killers, iterative deepening and the transposition table return exactly the same scores as plain alpha-beta, only faster. At depth 4, over five test positions, node counts fell from about 960,000 to about 18,000, and time from 147 seconds to 2.3 seconds.
- Quiescence search changes the scores on purpose. In a 12-game match at depth 2 against the same search without it, it won 11, lost 0 and drew 1.
- Average time per move in self-play: about 0.01 seconds at depth 1, 0.1 seconds at depth 2, 0.3 seconds at depth 3 and 1.4 seconds at depth 4, with some depth-4 moves taking around 4 seconds.

To reproduce the measurements:

```bash
python benchmarks/bench_ai.py 3
python benchmarks/match.py 2 12
```

## Evaluation Weights and Tuning Parameters

All values are in centipawns (100 = one pawn). They live at the top of `chessapp/ChessAI.py`, so they are easy to change and re-benchmark.

### Piece Values

| Piece | Value |
|---|---:|
| Pawn | 100 |
| Knight | 320 |
| Bishop | 330 |
| Rook | 500 |
| Queen | 900 |
| King | Not counted (it cannot be captured) |

### Positional Features

| Feature | Weight | Notes |
|---|---:|---|
| Piece-square tables | See below | Added to each piece's value, per square. Black uses the same tables flipped vertically. |
| Bishop pair | +30 | For a side that still has two bishops. |
| Doubled pawns | -15 | For each extra pawn on the same file. |
| Isolated pawn | -15 | No friendly pawn on either neighbouring file. |
| Passed pawn | 5, 10, 20, 35, 60, 100 | Bonus based on advancement from the starting rank. |
| Rook on a half-open file | +12 | No friendly pawn on the file. |
| Rook on an open file | +24 | No pawns of either colour. |
| King position | Blended | Safety table in the middlegame, activity table in the endgame. |

### King Phase Blend

The game phase is measured by the total non-pawn material of both sides (knights, bishops, rooks and queens).

The middlegame weight is:

`clamp((material - 1000) / 3000, 0, 1)`

It is 1.0 with plenty of pieces on the board, falls linearly, and reaches 0 when 1000 or less is left.

The king score is:

`weight * middlegame_table + (1 - weight) * endgame_table`

### Search Parameters

| Parameter | Value | Meaning |
|---|---|---|
| Difficulty levels | Easy 1, Medium 2, Hard 3, Expert 4 | Search depth in plies. |
| Mate score | 100,000 | A mate in N plies scores `100,000 - N`, so faster mates are preferred. |
| Draw score | 0 | Stalemate, threefold repetition, fifty-move rule and insufficient material. |
| Quiescence depth limit | 6 plies | How far capture-only search can extend past the horizon. When in check, all moves are searched. |
| Killer moves | 2 per ply | Quiet moves that caused a cutoff at the same depth. |
| Time limit | Off by default | `TIME_LIMIT` in seconds, used with iterative deepening. The last completed depth's move is returned. |
| Root move shuffle | On | Equal moves are shuffled so the AI doesn't always play the same game. |

## Move Generation

`chessapp/ChessEngine.py` generates moves that follow piece rules and then discards any that leave the mover's king attacked, using a direct "is this square attacked" scan rather than building the opponent's move list.

Castling checks the squares the king crosses, pins and en passant discovered checks are handled by the same test, and promotion generates all four piece choices.

## Testing

Install the development dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Run the tests:

```bash
python -m pytest -v
```

The test suite contains 58 tests:

- **Engine (32):** Perft counts on six standard positions, special moves, undo restoring exact state, draw rules, and a cross-check of every legal move list and the checkmate and stalemate flags against python-chess over random games.
- **AI (20):** Colour-symmetric evaluation, finding mates, preferring mate over stalemate, returning a move when every move loses, never returning an illegal move, search leaving the position unchanged, the time limit, and the worker process.
- **UI logic (6):** Promotion picker and click handling, run with mocked Pygame so no window is needed.

GitHub Actions runs the test suite on Python 3.11, 3.12 and 3.13 for every push to the main branch.

## Project Layout

```text
main.py              Launcher
chessapp/
    ChessMain.py     Pygame interface, menu and AI worker process
    ChessEngine.py   Board state, legal moves and rules
    ChessAI.py       Evaluation and search
    images/          Piece images

tests/               Pytest suite
benchmarks/          Search benchmark and self-play match

.github/
    workflows/
        tests.yml    Automated test workflow
```

## Known Limitations

- The AI is written in pure Python, so it searches far fewer positions per second than a compiled engine. It plays reasonable chess, but it is not a strong engine, and its rating has not been measured.
- There is no opening book, no endgame tablebase, and the evaluation does not count mobility.
- The move list uses simple notation: no check or mate symbols, and no disambiguation when two identical pieces can reach a square.
- No save or load, no clocks, no sound, and no drag-and-drop.
- The transposition table can occasionally reuse a score for a position reached by a different path, which may hide a repetition draw.
- The graphical interface was checked by hand. Its drawing code has no automated tests; only the click and keyboard logic is tested.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.