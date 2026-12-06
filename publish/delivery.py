import json

from publish.history import IssueRecord


def deliver_issue(record: IssueRecord):
    return json.loads(record.payload)
