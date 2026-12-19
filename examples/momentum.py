"""Exhaustively compare two one-step forecasts on unit moves."""

from collections import Counter
from itertools import product


def compare(moves):
    """Return the outcome for momentum and the number of direction reversals."""
    level = moves[0]
    last_change = moves[0]
    persistence_error = momentum_error = reversals = 0

    for change in moves[1:]:
        persistence = level
        momentum = level + last_change

        level += change
        persistence_error += abs(level - persistence)
        momentum_error += abs(level - momentum)
        reversals += change != last_change
        last_change = change

    if momentum_error < persistence_error:
        return "wins", reversals
    if momentum_error > persistence_error:
        return "losses", reversals
    return "ties", reversals


def main():
    steps = 8
    outcomes = Counter()
    for moves in product((-1, 1), repeat=steps + 1):
        outcome, reversals = compare(moves)
        outcomes[outcome] += 1
        if (outcome == "wins") != (2 * reversals < steps):
            raise AssertionError(f"Counterexample to the proposed rule: {moves}")

    print(f"Checked {sum(outcomes.values())} paths with {steps} forecasts each.")
    for outcome in ("wins", "ties", "losses"):
        print(f"Momentum {outcome:<6} {outcomes[outcome]:3}")
    print("Momentum wins exactly when fewer than half the steps reverse direction.")


if __name__ == "__main__":
    main()
