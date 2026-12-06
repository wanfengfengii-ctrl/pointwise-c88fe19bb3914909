from rehearsal_api import BusinessError, record_id, text


def register_scene(db, scene, scene_title, curtain, curtain_title, position):
    scene = text(scene, 'scene')
    curtain = text(curtain, 'curtain')
    scene_title = text(scene_title, 'scene_title')
    curtain_title = text(curtain_title, 'curtain_title')
    position = record_id(position, 'position')
    existing_scene = db.execute('SELECT title FROM scenes WHERE scene = ?', (scene,)).fetchone()
    if existing_scene is None:
        db.execute('INSERT INTO scenes (scene, title) VALUES (?, ?)', (scene, scene_title))
    elif existing_scene['title'] != scene_title:
        raise BusinessError('scene_conflict', 'The scene title is already registered.', 409)

    existing = find_curtain(db, scene, curtain)
    if existing is not None:
        if existing['title'] != curtain_title or existing['position'] != position:
            raise BusinessError('curtain_conflict', 'The curtain details are already registered.', 409)
        return existing
    occupying = db.execute(
        'SELECT curtain FROM curtains WHERE scene = ? AND position = ?', (scene, position)
    ).fetchone()
    if occupying is not None:
        raise BusinessError('curtain_conflict', 'The curtain position is occupied.', 409)
    db.execute(
        'INSERT INTO curtains (scene, curtain, title, position) VALUES (?, ?, ?, ?)',
        (scene, curtain, curtain_title, position),
    )
    return read_curtain(db, scene, curtain)


def find_curtain(db, scene, curtain):
    row = db.execute(
        'SELECT scene, curtain, title, position FROM curtains WHERE scene = ? AND curtain = ?',
        (scene, curtain),
    ).fetchone()
    return dict(row) if row is not None else None


def read_curtain(db, scene, curtain):
    result = find_curtain(db, scene, curtain)
    if result is None:
        raise BusinessError('unknown_curtain', 'The curtain is not registered in this scene.', 404)
    return result


def list_curtains(db, scene):
    return [dict(row) for row in db.execute(
        'SELECT scene, curtain, title, position FROM curtains WHERE scene = ? ORDER BY position',
        (scene,),
    )]
