"""password hashing and token helpers that need no database."""

from app.core.security import hash_password, hash_token, new_token, tokens_match, verify_password


def test_password_hash_is_argon2_and_verifies() -> None:
    hashed = hash_password("correct-horse-battery")
    assert hashed.startswith("$argon2")
    assert verify_password("correct-horse-battery", hashed)
    assert not verify_password("wrong-password", hashed)


def test_session_token_hash_is_not_the_raw_token() -> None:
    token = new_token()
    digest = hash_token(token)
    assert digest != token
    assert len(digest) == 64
    assert hash_token(token) == digest


def test_csrf_compare_rejects_mismatch() -> None:
    assert tokens_match("abc", "abc")
    assert not tokens_match("abc", "abd")
