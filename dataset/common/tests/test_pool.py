import os

import pytest

from ifage_common.pool import WorkerCrashed, isolated, run_tolerant
from tests.crashy import square_or_abort


def test_isolated_turns_a_crash_into_an_error():
    assert isolated(square_or_abort, 2) == 4
    with pytest.raises(WorkerCrashed, match="abort crashed"):
        isolated(os.abort)


def test_run_tolerant_isolates_the_crashing_item():
    results, crashes = {}, []
    run_tolerant(
        square_or_abort, range(8), key=lambda n: n, workers=2,
        on_result=lambda n, r: results.__setitem__(n, r), on_crash=lambda n, e: crashes.append(n),
    )
    assert crashes == [3]
    assert results == {n: n * n for n in range(8) if n != 3}
