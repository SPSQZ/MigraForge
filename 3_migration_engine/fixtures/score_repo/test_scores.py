import pytest

from scores import score


@pytest.mark.parametrize(
    ("x", "w", "expected"),
    [([1, 2], [3, 4], 11.0), ([-1, 2], [2, 1], 0.0), ([], [], 0.0)],
)
def test_dot(x, w, expected):
    assert score(x, w) == pytest.approx(expected, abs=1e-6)


def test_unequal_lengths():
    with pytest.raises(ValueError, match="length_mismatch"):
        score([1], [1, 2])
