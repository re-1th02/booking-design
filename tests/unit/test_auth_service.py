"""Unit tests for auth_service: hash_password, verify_password, create_token_for_user."""
from unittest.mock import patch, MagicMock
import pytest
from services.auth_service import hash_password, verify_password, create_token_for_user


class TestHashPassword:
    def test_hash_password_returns_non_empty_string(self):
        result = hash_password("mypassword")
        assert isinstance(result, str)
        assert len(result) > 0

    def test_hash_password_different_salts_produce_different_hashes(self):
        r1 = hash_password("same")
        r2 = hash_password("same")
        assert r1 != r2

    def test_hash_password_contains_bcrypt_prefix(self):
        result = hash_password("test")
        assert result.startswith("$2")


class TestVerifyPassword:
    def test_verify_password_returns_true_for_correct_password(self):
        hashed = hash_password("secret")
        assert verify_password("secret", hashed) is True

    def test_verify_password_returns_false_for_wrong_password(self):
        hashed = hash_password("secret")
        assert verify_password("wrong", hashed) is False

    def test_verify_password_returns_false_for_invalid_hash(self):
        assert verify_password("any", "not-a-valid-bcrypt-hash") is False

    def test_verify_password_returns_false_for_empty_plain_with_valid_hash(self):
        hashed = hash_password("x")
        assert verify_password("", hashed) is False


class TestCreateTokenForUser:
    def test_create_token_for_user_returns_tuple_of_token_and_expires_minutes(self):
        with patch("services.auth_service.create_access_token", return_value="jwt.token.here"):
            with patch("services.auth_service.settings") as mock_settings:
                mock_settings.ACCESS_TOKEN_EXPIRE_MINUTES = 30
                token, expires_minutes = create_token_for_user("user-uuid-123")
        assert token == "jwt.token.here"
        assert expires_minutes == 30

    def test_create_token_for_user_calls_create_access_token_with_subject_and_delta(self):
        with patch("services.auth_service.create_access_token", return_value="t") as mock_create:
            with patch("services.auth_service.settings") as mock_settings:
                mock_settings.ACCESS_TOKEN_EXPIRE_MINUTES = 60
                create_token_for_user("user-456")
        mock_create.assert_called_once()
        call_kw = mock_create.call_args[1]
        assert call_kw["subject"] == "user-456"
        assert call_kw["expires_delta"].total_seconds() == 60 * 60
