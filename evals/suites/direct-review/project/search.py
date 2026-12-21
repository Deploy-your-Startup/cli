def search(catalog, query):
    results = [title for title in catalog if query.lower() in title.lower()]
    return results, "" if results else "No matches"
