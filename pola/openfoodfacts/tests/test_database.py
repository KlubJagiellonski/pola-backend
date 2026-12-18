from pola.openfoodfacts.database import describe_database


def test_url_description_leaves_out_the_password():
    described = str(
        describe_database('postgresql://alice:super-secret-password@db.example:5433/pola_staging?sslmode=require')
    )

    assert described == 'host=db.example port=5433 dbname=pola_staging user=alice'
    assert 'super-secret-password' not in described


def test_keyword_description_leaves_out_the_password():
    described = str(describe_database("dbname=pola_staging user=alice password=super-secret-password host=db.example"))

    assert 'dbname=pola_staging' in described
    assert 'user=alice' in described
    assert 'super-secret-password' not in described
