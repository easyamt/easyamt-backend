from unittest.mock import MagicMock
from sqlalchemy.exc import OperationalError
from app.infrastructure.persistence.session import Database

def test_missing_or_invalid_configuration_is_not_ready():
    for value in ("", "not a url", "sqlite://"):
        db = Database(value)
        assert not db.is_ready()
        db.close()

def test_query_checks_database_response():
    db = Database("")
    db.engine = MagicMock()
    connection = db.engine.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = 1
    assert db.is_ready()
    assert str(connection.execute.call_args.args[0]) == "SELECT 1"
    db.close()
    db.engine.dispose.assert_called_once()

def test_connection_error_is_not_exposed():
    db = Database("")
    db.engine = MagicMock()
    db.engine.connect.side_effect = OperationalError("secret", {}, Exception("password"))
    assert not db.is_ready()
