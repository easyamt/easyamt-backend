import logging
from time import monotonic

import httpx

logger = logging.getLogger(__name__)


class NominatimGeocoder:
    def __init__(self, base_url: str, *, timeout: float = 5, user_agent: str = 'easyamt-backend/0.1'):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self.user_agent = user_agent

    def geocode(self, location: dict, *, deadline: float) -> dict:
        address = ', '.join(filter(None, (location.get('address'), location.get('city'), location.get('country'))))
        if not address:
            return {'geocoding_status': 'not_found', 'coordinates': None, 'normalized_address': None}
        remaining = deadline - monotonic()
        if remaining <= 0:
            return {'geocoding_status': 'unavailable', 'coordinates': None, 'normalized_address': None}
        try:
            response = httpx.get(
                f'{self.base_url}/search',
                params={'q': address, 'format': 'jsonv2', 'limit': 2, 'countrycodes': 'de'},
                headers={'User-Agent': self.user_agent},
                timeout=min(self.timeout, remaining),
            )
            response.raise_for_status()
            results = response.json()
            if not isinstance(results, list) or not results:
                return {'geocoding_status': 'not_found', 'coordinates': None, 'normalized_address': None}
            if len(results) > 1 and results[0].get('importance') == results[1].get('importance'):
                return {'geocoding_status': 'ambiguous', 'coordinates': None, 'normalized_address': None}
            result = results[0]
            latitude, longitude = float(result['lat']), float(result['lon'])
            if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                return {'geocoding_status': 'unavailable', 'coordinates': None, 'normalized_address': None}
            return {
                'geocoding_status': 'resolved',
                'coordinates': {'latitude': latitude, 'longitude': longitude},
                'normalized_address': result.get('display_name'),
            }
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            logger.warning('location_geocoding_unavailable', exc_info=True)
            return {'geocoding_status': 'unavailable', 'coordinates': None, 'normalized_address': None}
