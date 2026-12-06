from follow.intake import ReceivedIssue


def find_missing_pages(left: ReceivedIssue, right: ReceivedIssue, claimed_pages):
    missing = {}
    for issued in (left, right):
        route = issued.route
        source = issued.source()
        expected = {page['page'] for page in issued.pages}
        delivered = {
            page['page'] for page in claimed_pages
            if page['sources'].get(route) == source and page['routes'].get(route)
        }
        missing[route] = sorted(expected - delivered)
    return missing
