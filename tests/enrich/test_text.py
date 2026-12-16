from deckbuilder.enrich.text import canonical_text, name_variants, remove_reminder_text


def test_removes_reminder_text_including_nested() -> None:
    text = "Flying (This creature can't be blocked (except by flying ones).)\nWard {2}"
    assert remove_reminder_text(text) == "Flying\nWard {2}"


def test_replaces_full_name_and_possessive() -> None:
    text = "Psychosis Crawler's power is X. Whenever Psychosis Crawler attacks, draw."
    assert canonical_text(text, "Psychosis Crawler") == (
        "CARDNAME's power is X. Whenever CARDNAME attacks, draw."
    )


def test_legendary_short_names() -> None:
    assert canonical_text("When Worf enters", "Worf, Defiant Commander", legendary=True) == (
        "When CARDNAME enters"
    )
    assert "Lurrus" in name_variants("Lurrus of the Dream-Den", legendary=True)
    assert "Gandalf" in name_variants("Gandalf the Grey", legendary=True)
    assert "Rosie Cotton" in name_variants("Rosie Cotton of South Lane", legendary=True)


def test_non_legendary_names_are_not_shortened() -> None:
    assert name_variants("Out of the Tombs") == ["Out of the Tombs"]
    assert canonical_text("Out of time.", "Out of the Tombs") == "Out of time."


def test_faces_are_joined_and_face_names_replaced() -> None:
    text = "Brazen Borrower can block only flyers.\n//\nReturn target permanent."
    result = canonical_text(
        text, "Brazen Borrower // Petty Theft", ["Brazen Borrower", "Petty Theft"]
    )
    assert result == "CARDNAME can block only flyers.\n//\nReturn target permanent."
