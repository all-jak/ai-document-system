import pytest

from docintel.domain.dates import find_dates


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Date: 05/12/2026 14:32", ["05/12/2026"]),
        ("Date:05/12/202614:32", ["05/12/2026"]),
        ("Issued on 3rd May 2026 in Leeds", ["3rd May 2026"]),
        ("May 3, 2026", ["May 3, 2026"]),
        ("Dated May 3. 2026 in Leeds", ["May 3. 2026"]),
        ("Period 01.02.2026 - 28.02.2026", ["01.02.2026", "28.02.2026"]),
        ("2026-05-29T10:00", ["2026-05-29"]),
        ("28-Feb-2026", ["28-Feb-2026"]),
        ("Berlin, den 7. März 2026", ["7. März 2026"]),
        ("Version 12.10.14.15", []),
        ("Order 2026-1234", []),
        ("31/02/2026", []),
        ("Part 10-20-3000X", []),
    ],
)
def test_dates_are_found_inside_longer_text(text, found):
    assert find_dates(text) == found
