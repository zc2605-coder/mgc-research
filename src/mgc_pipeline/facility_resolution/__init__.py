from ..entity_resolution import Resolver
from ..models import Database


class FacilityResolver(Resolver):
    """Complexes, physical facilities and unclassified assets are distinct identities."""

    def __init__(self, db: Database):
        super().__init__(db, {"asset_complex", "facility", "unclassified_asset"}, "Complexes_Facilities")
