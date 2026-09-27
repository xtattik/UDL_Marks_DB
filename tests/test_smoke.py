from helpers import q


def test_demo_database_is_populated(client, db_path):
    assert q(db_path, "SELECT COUNT(*) FROM students")[0][0] == 20
    assert q(db_path, "SELECT COUNT(*) FROM attempts")[0][0] == 6
    assert q(db_path, "SELECT COUNT(*) FROM student_classes")[0][0] > 0
    assert client.get('/').status_code == 200
