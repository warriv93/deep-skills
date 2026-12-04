def to_card(diffed, holes, apps=None) -> dict:
    card = {"views": [], "path": [], "schedule": [], "holes": [h.__dict__ for h in holes]}
    if apps is not None:
        card["apps"] = apps
    return card
