import pytest

from pola.openfoodfacts.models import Product
from pola.openfoodfacts.samples import delete_samples, load_samples

pytestmark = pytest.mark.django_db


def test_load_and_delete_samples():
    assert load_samples() == 100
    assert Product.objects.count() == 100
    assert Product.objects.get(code='5900000000001').product_name == 'Mleko owsiane'
    assert Product.objects.get(code='5900000000003').energy_kcal is None
    assert Product.objects.get(code='5900000000100').product_name == 'Jabłka suszone 100'

    delete_samples()

    assert not Product.objects.exists()
