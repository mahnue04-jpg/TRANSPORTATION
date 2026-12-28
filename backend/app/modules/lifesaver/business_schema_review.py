from .business_models import BusinessPilotRecord

def provision_review_schema(engine, *, isolated_review_confirmed=False):
    if isolated_review_confirmed is not True or engine.dialect.name != "sqlite":
        raise PermissionError("Only explicitly confirmed isolated SQLite review databases supported")
    BusinessPilotRecord.__table__.create(bind=engine, checkfirst=True)
