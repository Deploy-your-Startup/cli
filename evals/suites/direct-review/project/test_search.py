from search import search


def test_empty_state():
    assert search(["Apple"], "zzz") == ([], "No matches")
