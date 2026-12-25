from docintel.security import hash_password, hash_token, new_token, verify_password


def test_a_password_is_checked_against_its_hash():
    stored = hash_password("correct horse")
    assert "correct horse" not in stored
    assert stored.startswith("$argon2id$")
    assert verify_password("correct horse", stored)
    assert not verify_password("wrong horse", stored)


def test_an_unknown_account_takes_the_same_path_as_a_wrong_password():
    assert not verify_password("anything", None)


def test_equal_passwords_have_different_hashes():
    assert hash_password("same") != hash_password("same")


def test_tokens_are_long_random_and_stored_only_as_a_hash():
    token, stored = new_token("dk_")
    assert token.startswith("dk_")
    assert len(token) >= 40
    assert stored == hash_token(token)
    assert token not in stored
    assert new_token("dk_")[0] != token
