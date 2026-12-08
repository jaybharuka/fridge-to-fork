"""
SECRET_KEY seals the Swiggy token and signs the session cookie, so the login gate is only as private as it is. The
fallback used when it is unset is public (it is in the repo): a hosted server must refuse to start with it.
"""

import pytest

import app as a


@pytest.mark.parametrize("host", [{"K_SERVICE": "fridge-to-fork"}, {"RENDER": "true"}], ids=["cloud-run", "render"])
@pytest.mark.parametrize("secret", [None, "", "   ", "dev-secret-fallback-change-in-prod", "change-me-to-a-random-secret"])
def test_a_hosted_server_refuses_a_missing_or_public_secret(host, secret):
    env = {**host, **({} if secret is None else {"SECRET_KEY": secret})}
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        a._session_secret(env)


def test_a_hosted_server_with_its_own_secret_starts():
    assert a._session_secret({"K_SERVICE": "s", "SECRET_KEY": "a-long-random-value"}) == "a-long-random-value"


def test_local_development_still_needs_no_setup():
    assert a._session_secret({}) == "dev-secret-fallback-change-in-prod"
    assert a._session_secret({"SECRET_KEY": "mine"}) == "mine"
