from unittest.mock import patch

from app.infrastructure.geocoding.nominatim import NominatimGeocoder
from app.schemas.llm_output import InterpretationOutput


def test_interpretation_accepts_important_location():
    result = InterpretationOutput.model_validate({
        'document_type': 'appointment_invitation',
        'detected_language': 'de',
        'sender_name': None,
        'reference_number': None,
        'letter_date': None,
        'summary': 'Bitte erscheinen Sie beim Bürgeramt.',
        'obligations': [],
        'uncertainties': [],
        'page_texts': [],
        'important_locations': [{
            'name': 'Bürgeramt Berlin Mitte',
            'category': 'public_office',
            'address': 'Karl-Marx-Allee 31',
            'city': 'Berlin',
            'country': 'DE',
            'source_page': 1,
            'source_quote': 'Bitte erscheinen Sie beim Bürgeramt Berlin Mitte.',
            'confidence': 'high',
        }],
    }, context={'page_count': 1, 'visual_pages': []})

    assert result.to_domain().important_locations[0]['name'] == 'Bürgeramt Berlin Mitte'


def test_nominatim_geocoder_returns_resolved_coordinates():
    response = type('Response', (), {
        'raise_for_status': lambda self: None,
        'json': lambda self: [{'lat': '52.517', 'lon': '13.425', 'display_name': 'Berlin'}],
    })()
    with patch('app.infrastructure.geocoding.nominatim.httpx.get', return_value=response):
        result = NominatimGeocoder('https://geocoder.test').geocode(
            {'address': 'Karl-Marx-Allee 31', 'city': 'Berlin', 'country': 'DE'},
            deadline=9999999999,
        )

    assert result == {
        'geocoding_status': 'resolved',
        'coordinates': {'latitude': 52.517, 'longitude': 13.425},
        'normalized_address': 'Berlin',
    }
