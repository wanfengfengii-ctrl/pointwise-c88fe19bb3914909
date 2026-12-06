from sqlite3 import IntegrityError


def build_delivered_sequence(claimed_pages):
    sequence = []
    for page in sorted(claimed_pages, key=lambda item: item['page']):
        left = sorted(page['routes']['left'], key=lambda cue: cue['slot'])
        right = sorted(page['routes']['right'], key=lambda cue: cue['slot'])
        if len(left) != len(right):
            raise IntegrityError('Delivered routes must have the same number of cues.')
        for lead, guide in zip(left, right):
            position = (lead['slot'], lead['name'], lead['beat'])
            if position != (guide['slot'], guide['name'], guide['beat']):
                raise IntegrityError('Delivered routes must align within the page.')
            sequence.append({
                'page': page['page'], 'slot': lead['slot'], 'name': lead['name'], 'beat': lead['beat'],
                'left': lead['text'], 'right': guide['text'],
            })
    return sequence
