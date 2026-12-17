def search(catalog, term):
    return [title for title in catalog if term in title]
