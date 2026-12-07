"""Unit tests for spoken and transcribed ticket number extraction."""

from app.spoken_numbers import extract_ticket_numbers_from_text


def _digits(text: str) -> list[str]:
    return [item["digits"] for item in extract_ticket_numbers_from_text(text)]


def test_whisper_hyphenated_and_spaced_digits():
    assert _digits("The next winning number is 0-32-80-46 from Action Communications.") == ["0328046"]
    assert _digits("Winning ticket 0 64 20 01, call 918-336-1001!") == ["0642001"]
    assert _digits("Number is 0, 11, 33, 67.") == ["0113367"]
    assert _digits("Ticket 0130083 wins a hundred dollar gift card") == ["0130083"]


def test_spoken_english_paired_tens():
    assert _digits("zero thirty-two eighty forty-six") == ["0328046"]
    assert _digits("zero sixty-four twenty zero one") == ["0642001"]
    assert _digits("zero eighteen eighty oh three") == ["0188003"]
    assert _digits("oh twenty-one forty seventeen") == ["0214017"]
    assert _digits("zero fifteen ninety five fifty one") == ["0159551"]


def test_spoken_digit_by_digit_and_multipliers():
    assert _digits("zero three two eight zero four six") == ["0328046"]
    assert _digits("oh one three double zero eighty-three") == ["0130083"]
    assert _digits("zero triple zero one two three") == ["0000123"]
    assert _digits("zero double one thirty-three sixty-seven") == ["0113367"]


def test_spoken_teens_and_zeros():
    assert _digits("zero eleven thirty-three sixty-seven") == ["0113367"]
    assert _digits("zero nineteen twenty eighty-one") == ["0192081"]
    assert _digits("zero twelve ten eighty-four") == ["0121084"]


def test_excludes_phone_numbers_and_station_frequencies():
    assert _digits("Call KWON at 918-336-1001 on 1400 AM or 93.3 FM!") == []
    assert _digits("Listen to KYFM 100.1, KRIG 104.9, or KPGM 1500 AM 99.1 FM") == []
    assert _digits("Call 336-1001 right now! Ticket is 0-32-28-13.") == ["0322813"]


def test_multiple_numbers_in_one_transcript():
    text = "First winner is zero thirty two eighty forty six, and second is 0-19-58-86."
    found = _digits(text)
    assert len(found) == 2
    assert set(found) == {"0328046", "0195886"}
