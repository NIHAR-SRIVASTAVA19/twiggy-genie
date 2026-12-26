import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("host", [{"environment": "production"}, {"vercel": "1"}])
def test_a_deployed_app_refuses_to_start_with_the_public_dev_secret(
    host: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, **host)  # type: ignore[arg-type]
    assert Settings(_env_file=None, jwt_secret="a-real-secret", **host).is_production  # type: ignore[arg-type]
