import os


def square_or_abort(n: int) -> int:
    if n == 3:
        os.abort()
    return n * n
