"""Buffs que ficam na tela sem nome: aparecem no painel e o jogador diz quais são."""

from pathlib import Path

from core.buff_look import is_debuff, likeness, portrait
from core.buff_memory import LookMemory
from core.buffs import EFFECTS_FILE, NO_NAME, Effect, read_effects_table, save_effects
from core.nameless import MAX_WAITING, NAMELESS_FILE, NamelessBuffs
from tests.hud_scene import RED, Y, Scene, shape_of
from tests.test_buffs import GAME, LEFT, Harness, badged, badged_look, scene_look
from ui.theme import EMBER, LIGHT

WAIT = 6  # leituras de 1 s: mais que o tempo de um nome na tela, e mais uma para confirmar o desenho


def shown(h: Harness) -> list[tuple]:
    return [(v.name, v.duration, v.stacks, v.amount) for v in h.shown[-1]] if h.shown else []


# --- o arquivo ---


def test_a_drawing_waits_for_its_name_across_sessions(tmp_path: Path) -> None:
    file = tmp_path / NAMELESS_FILE
    NamelessBuffs(file).saw(scene_look("box"), "", "60%")
    NamelessBuffs(file).saw(scene_look("box"), "", "60%")  # o mesmo, na missão seguinte
    NamelessBuffs(file).saw(badged_look("cross"), "x3", "12,7")
    waiting = NamelessBuffs(file).waiting()
    assert [(one.badge, one.value) for one in waiting] == [("x3", "12,7"), ("", "60%")]  # o mais novo primeiro


def red_look(kind: str):
    return portrait(Scene().row([(300, kind, "6,0")], color=RED).image, 300, Y)


def test_the_drawing_of_a_debuff_waits_too(tmp_path: Path) -> None:
    file = tmp_path / NAMELESS_FILE
    NamelessBuffs(file).saw(scene_look("box"), "", "60%")
    NamelessBuffs(file).saw(red_look("box"), "", "6,0")  # o mesmo desenho, em vermelho, é outra coisa
    assert [(one.value, is_debuff(one.look)) for one in NamelessBuffs(file).waiting()] == [("6,0", True), ("60%", False)]


def test_the_name_given_is_handed_over_once(tmp_path: Path) -> None:
    file = tmp_path / NAMELESS_FILE
    NamelessBuffs(file).saw(scene_look("box"), "", "60%")
    NamelessBuffs(file).saw(scene_look("cross"), "", "x3")
    chosen = next(one for one in NamelessBuffs(file).waiting() if one.value == "60%")
    NamelessBuffs(file).give(chosen.id, "Wellspring")
    assert [one.value for one in NamelessBuffs(file).waiting()] == ["x3"]
    assert [(one.name, one.value) for one in NamelessBuffs(file).collect()] == [("Wellspring", "60%")]
    assert NamelessBuffs(file).collect() == []


def test_what_is_not_a_buff_does_not_come_back(tmp_path: Path) -> None:
    file = tmp_path / NAMELESS_FILE
    NamelessBuffs(file).saw(scene_look("box"), "", "60%")
    NamelessBuffs(file).ignore([one.id for one in NamelessBuffs(file).waiting()])
    assert NamelessBuffs(file).waiting() == []
    NamelessBuffs(file).saw(scene_look("box"), "", "61%")
    assert NamelessBuffs(file).waiting() == [] and NamelessBuffs(file).is_ignored(scene_look("box"), "")
    assert not NamelessBuffs(file).is_ignored(scene_look("cross"), "")


def test_a_named_drawing_leaves_the_list() -> None:
    store = NamelessBuffs(None)
    store.saw(scene_look("box"), "", "60%")
    store.saw(scene_look("cross"), "", "x3")
    store.forget(scene_look("box"), "")
    assert [one.value for one in store.waiting()] == ["x3"]


def test_only_the_newest_wait() -> None:
    store = NamelessBuffs(None)
    kinds = ("box", "cross", "diag", "blob")
    looks = [badged_look(kind, badge) for kind in kinds for badge in ("x3", "55%", "5", "9s")]
    badges = [badge for _ in kinds for badge in ("x3", "55%", "5", "9s")]
    for n, (look, badge) in enumerate(zip(looks, badges)):
        store.saw(look, badge, str(n))
    assert [one.value for one in store.waiting()] == [str(n) for n in range(15, 15 - MAX_WAITING, -1)]


def test_a_broken_file_or_disk_never_stops_the_reader(tmp_path: Path) -> None:
    broken = tmp_path / NAMELESS_FILE
    broken.write_bytes(b"lixo")
    assert NamelessBuffs(broken).waiting() == []
    NamelessBuffs(broken).saw(scene_look("box"), "", "60%")
    assert len(NamelessBuffs(broken).waiting()) == 1
    folder = tmp_path / "pasta"
    folder.mkdir()
    NamelessBuffs(folder).saw(scene_look("box"), "", "60%")  # não grava, não levanta
    assert not NamelessBuffs(folder).is_ignored(scene_look("box"), "")


def test_the_players_word_beats_what_was_remembered() -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    memory.give("Cat's Eye", scene_look("box"))
    assert memory.recall(scene_look("box"), badge="") == "Cat's Eye"


# --- no leitor ---


def test_an_icon_nobody_recognized_shows_up_without_a_name() -> None:
    h = Harness(nameless=NamelessBuffs(None))
    h.frame([(100, "box", "60%"), (143, "cross", "28,0")], name="Wellspring", under=143)
    for n in range(1, 4):  # o nome ainda pode aparecer
        h.frame([(100, "box", "60%"), (143, "cross", f"{28 - n},0")])
        assert [v.name for v in h.shown[-1]] == ["Wellspring"]
    h.frame([(100, "box", "60%"), (143, "cross", "24,0")])
    assert shown(h) == [("Wellspring", "24,0s", None, ""), (NO_NAME, "", None, "60%")]
    assert [v.nameless > 0 for v in h.shown[-1]] == [False, True]


def test_nameless_buffs_have_their_own_clock_and_leave_at_the_end() -> None:
    h = Harness(nameless=NamelessBuffs(None))
    for n in range(WAIT):
        h.frame([(100, "box", f"{20 - n},0"), (143, "cross", f"{30 - n},0"), (186, "blob", "x3")])
    assert sorted(shown(h)) == sorted([
        (NO_NAME, "15,0s", None, ""), (NO_NAME, "25,0s", None, ""), (NO_NAME, "", 3, ""),
    ])
    assert len({v.nameless for v in h.shown[-1]}) == 3
    for n in range(8):  # o do meio acaba, e a fila anda
        h.frame([(143, "box", f"{14 - n},0"), (186, "blob", "x3")])
    assert sorted(shown(h)) == sorted([(NO_NAME, "7,0s", None, ""), (NO_NAME, "", 3, "")])


def test_the_name_takes_the_place_of_the_nameless() -> None:
    store = NamelessBuffs(None)
    h = Harness(nameless=store)
    for _ in range(WAIT):
        h.frame([(100, "box", "60%")])
    assert shown(h) == [(NO_NAME, "", None, "60%")] and len(store.waiting()) == 1
    h.frame([(100, "box", "60%")], name="Wellspring", under=100)
    assert shown(h) == [("Wellspring", "", None, "60%")]
    h.frame([(100, "box", "60%")])
    assert store.waiting() == []  # já se sabe quem é


def test_the_same_buff_twice_on_screen_has_the_same_name() -> None:
    """Gravação de 2026-12-25: o Momentous Bond acende um ícone por elemento, com o mesmo número e o
    mesmo tempo. O segundo aparecia como "Sem nome"."""
    store = NamelessBuffs(None)
    h = Harness(nameless=store)
    for n in range(WAIT):
        scene = badged(badged(Scene(), 300, "box", "120%", f"{20 - n},0"), 386, "box", "120%", f"{20 - n},0")
        if not n:
            scene.write_name("Wellspring", 300)
        h.show(scene)
    assert shown(h) == [("Wellspring", "15,0s", None, "120%")] * 2
    assert len({v.nameless for v in h.shown[-1]}) == 2  # cada um com o seu anel
    assert store.waiting() == []  # não há o que perguntar


def test_a_lookalike_with_other_numbers_stays_without_a_name() -> None:
    """Buffs diferentes podem ter o mesmo desenho: só com tudo igual se diz que é o mesmo."""
    h = Harness(nameless=NamelessBuffs(None))
    for n in range(WAIT):
        scene = badged(badged(Scene(), 300, "box", "120%", f"{20 - n},0"), 386, "box", "120%", f"{12 - n},0")
        if not n:
            scene.write_name("Wellspring", 300)
        h.show(scene)
    assert shown(h) == [("Wellspring", "15,0s", None, "120%"), (NO_NAME, "7,0s", None, "120%")]


def test_the_name_given_by_the_player_is_used_at_once_and_in_the_next_missions() -> None:
    store = NamelessBuffs(None)
    h = Harness(nameless=store)
    for _ in range(WAIT):
        h.frame([(100, "box", "60%")])
    store.give(store.waiting()[0].id, "Wellspring")
    h.reader.reload(h.reader.registry)
    h.frame([(100, "box", "60%")])
    assert shown(h) == [("Wellspring", "", None, "60%")]
    h.reader.reset()
    h.frame([(57, "box", "60%")])
    assert shown(h) == [("Wellspring", "", None, "60%")]


def test_the_players_word_takes_the_name_from_the_wrong_icon() -> None:
    """O painel chamava o "60%" de Wellspring; o jogador diz que Wellspring é o outro."""
    store, memory = NamelessBuffs(None), LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    h = Harness(nameless=store, memory=memory)
    for _ in range(WAIT):
        h.frame([(100, "box", "60%"), (143, "cross", "1")])
    assert sorted(shown(h)) == [(NO_NAME, "", 1, ""), ("Wellspring", "", None, "60%")]
    store.give(store.waiting()[0].id, "Wellspring")
    h.reader.reload(h.reader.registry)
    for _ in range(WAIT):
        h.frame([(100, "box", "60%"), (143, "cross", "1")])
    assert shown(h) == [("Wellspring", "", 1, ""), (NO_NAME, "", None, "60%")]


def test_a_name_given_with_the_reader_off_is_picked_up_when_it_starts() -> None:
    store = NamelessBuffs(None)
    store.saw(scene_look("box"), "", "60%")
    store.give(store.waiting()[0].id, "Wellspring")
    h = Harness(nameless=store)
    h.frame([(100, "box", "60%")])
    assert shown(h) == [("Wellspring", "", None, "60%")]


def test_what_the_player_ignored_is_not_shown() -> None:
    store = NamelessBuffs(None)
    store.saw(scene_look("box"), "", "60%")
    store.ignore([one.id for one in store.waiting()])
    h = Harness(nameless=store)
    for _ in range(2 * WAIT):
        h.frame([(100, "box", "60%")])
    assert shown(h) == []


def test_what_the_player_ignores_leaves_the_panel_at_once() -> None:
    store = NamelessBuffs(None)
    h = Harness(nameless=store)
    for _ in range(WAIT):
        h.frame([(100, "box", "60%")])
    store.ignore([one.id for one in store.waiting()])
    h.reader.reload(h.reader.registry)
    h.frame([(100, "box", "60%")])
    assert shown(h) == [] and h.unnamed[-1] == 0  # nem linha, nem "1 buff na tela, ainda sem nome"


def test_the_drawing_is_kept_only_when_the_scenery_is_not_over_it() -> None:
    store = NamelessBuffs(None)
    h = Harness(nameless=store)
    for n in range(WAIT):  # a cada leitura, o cenário claro apaga um tanto do desenho
        h.frame([(100, ("grid", "faint")[n % 2], "60%")])
    assert shown(h) == [(NO_NAME, "", None, "60%")] and store.waiting() == []
    for _ in range(2):
        h.frame([(100, "grid", "60%")])
    assert [likeness(one.look, scene_look("grid")) > 0.95 for one in store.waiting()] == [True]


def test_an_icon_without_a_number_is_not_a_buff() -> None:
    h = Harness(nameless=NamelessBuffs(None))
    for _ in range(WAIT):
        h.frame([(100, "box", "60%"), (143, "cross", "")])
    assert shown(h) == [(NO_NAME, "", None, "60%")]


def test_the_list_starts_over_in_a_new_mission() -> None:
    h = Harness(nameless=NamelessBuffs(None))
    for _ in range(WAIT):
        h.frame([(100, "box", "60%")])
    h.reader.reset()
    assert h.shown[-1] == []


def test_the_badge_is_kept_with_the_drawing() -> None:
    store = NamelessBuffs(None)
    h = Harness(nameless=store)
    for n in range(WAIT):
        h.show(badged(Scene(), LEFT + 100, "box", "5"))
    assert [(one.badge, one.value) for one in store.waiting()] == [("5", "12,5")]


# --- no painel ---


def test_each_nameless_buff_has_its_own_ring(qapp) -> None:
    from core.buffs import BuffView
    from ui.panels import BuffPanel

    panel = BuffPanel()
    panel.update_buffs([BuffView(NO_NAME, duration="20,0s", nameless=1), BuffView(NO_NAME, duration="5,0s", nameless=2)])
    panel.update_buffs([BuffView(NO_NAME, duration="10,0s", nameless=1), BuffView(NO_NAME, duration="4,0s", nameless=2)])
    assert [row.fraction for row in panel._rows] == [0.5, 0.8]
    assert [row.title for row in panel._rows] == [NO_NAME, NO_NAME]


# --- na janela Meus buffs ---


def editor_with(tmp_path: Path, *kinds: str):
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano")), ("Cat's Eye", Effect("Critical Chance"))])
    store = NamelessBuffs(tmp_path / NAMELESS_FILE)
    for n, kind in enumerate(kinds):
        store.saw(scene_look(kind), "", f"x{n}")
    saved: list[bool] = []
    return BuffEditorWindow(tmp_path, lambda: saved.append(True)), store, saved


def test_editor_asks_the_name_of_each_drawing(qapp, tmp_path: Path) -> None:
    editor, store, saved = editor_with(tmp_path, "box", "cross")
    assert not editor.nameless.isHidden()
    first = editor.nameless_rows()[0]
    assert "x1" in first.note.text()
    first.field.setText("cats eye")  # sem apóstrofo nem maiúscula: é o da lista
    first.give()
    assert saved == [True]
    assert [one.value for one in store.waiting()] == ["x0"]
    assert [one.name for one in store.collect()] == ["Cat's Eye"]
    assert len(editor.nameless_rows()) == 1


def test_a_name_out_of_the_list_enters_it(qapp, tmp_path: Path) -> None:
    editor, store, saved = editor_with(tmp_path, "box")
    editor.nameless_rows()[0].field.setText("Void Lullaby")
    editor.nameless_rows()[0].give()
    assert [name for name, _ in read_effects_table(tmp_path / EFFECTS_FILE)] == ["Roar", "Cat's Eye", "Void Lullaby"]
    assert [one.name for one in store.collect()] == ["Void Lullaby"] and saved == [True]
    assert editor.nameless.isHidden()


def test_an_empty_name_changes_nothing(qapp, tmp_path: Path) -> None:
    editor, store, saved = editor_with(tmp_path, "box")
    editor.nameless_rows()[0].give()
    assert saved == [] and len(store.waiting()) == 1 and "nome" in editor.status.text()


def test_naming_does_not_lose_what_was_being_edited(qapp, tmp_path: Path) -> None:
    editor, _, _ = editor_with(tmp_path, "box")
    editor.table.item(0, 1).setText("Damage")
    editor.nameless_rows()[0].field.setText("Roar")
    editor.nameless_rows()[0].give()
    assert editor.table.item(0, 1).text() == "Damage"


def test_editor_ignores_the_drawings_that_are_not_buffs(qapp, tmp_path: Path) -> None:
    editor, store, saved = editor_with(tmp_path, "box", "cross")
    editor.ignore_nameless()
    assert editor.nameless.isHidden() and store.waiting() == [] and saved == [True]


def test_editor_hides_the_drawings_when_there_are_none(qapp, tmp_path: Path) -> None:
    editor, _, _ = editor_with(tmp_path)
    assert editor.nameless.isHidden()


def test_the_window_keeps_its_height_with_the_drawings(qapp, tmp_path: Path) -> None:
    """A tabela cede o lugar: senão o botão Salvar sai de uma tela de 768 px."""
    heights = []
    for name, kinds in (("sem", ()), ("com", ("box", "cross", "diag"))):
        (tmp_path / name).mkdir()
        editor, _, _ = editor_with(tmp_path / name, *kinds)
        editor.show()
        editor.refit()
        heights.append(editor.height())
        assert editor.table.height() >= editor.px(180)
        editor.hide()
    assert abs(heights[1] - heights[0]) <= editor.px(4)


def test_the_picture_shows_the_drawing(qapp) -> None:
    from ui.buff_editor import look_image

    image = look_image(scene_look("box"))
    drawn = shape_of("box")
    solid = sum(image.pixelColor(x, y).alpha() > 128 for x in range(image.width()) for y in range(image.height()))
    assert abs(solid - int(drawn.sum())) <= 0.1 * drawn.sum()
    assert image.pixelColor(9, 9).name() == LIGHT


def test_the_picture_of_a_debuff_is_a_warning(qapp) -> None:
    from ui.buff_editor import look_image

    white, warm = look_image(scene_look("box")), look_image(red_look("box"))
    assert warm.pixelColor(9, 9).name() == EMBER
    solid = [
        {(x, y) for x in range(one.width()) for y in range(one.height()) if one.pixelColor(x, y).alpha() > 128}
        for one in (white, warm)
    ]
    assert solid[0] == solid[1] and solid[0]


# --- tudo junto ---


def test_from_the_screen_to_the_window_and_back(qapp, tmp_path: Path, monkeypatch) -> None:
    """O leitor anota o desenho, o jogador diz o nome na janela, e o painel passa a mostrá-lo."""
    import time

    from config import DEFAULT_CONFIG
    from core.screens import ScreenWorker
    from tests.hud_scene import Engine
    from tests.test_buffs import FakeGrabber
    from ui.buff_editor import BuffEditorWindow

    monkeypatch.setattr("core.buffs.NAME_LIFE", 0.3)
    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano"))])
    engine, grabber = Engine(), FakeGrabber()
    engine.scene = Scene().row([(LEFT, "box", "60%")])
    grabber.image = engine.scene.image
    grabber.close = lambda: None
    shown: list = [[]]
    worker = ScreenWorker(
        DEFAULT_CONFIG, lambda: GAME, lambda: None, None, lambda: (None, None),
        lambda g, n: None, lambda t: None, lambda p: None, lambda n: None,
        on_buffs=shown.append, buff_folder=tmp_path, tick_seconds=0.01,
        engine_factory=lambda: engine, grabber_factory=lambda: grabber,
    )

    def wait(done) -> bool:
        until = time.monotonic() + 10
        while not done() and time.monotonic() < until:
            time.sleep(0.05)
            grabber.image = grabber.image.copy()
            grabber.image[0:3, 0:3] = (int(grabber.image[0, 0, 0]) + 90) % 250  # o cenário muda sempre
        return done()

    worker.start()
    try:
        assert wait(lambda: [view.name for view in shown[-1]] == [NO_NAME])
        assert wait(lambda: len(NamelessBuffs(tmp_path / NAMELESS_FILE).waiting()) == 1)
        editor = BuffEditorWindow(tmp_path, worker.reload_buffs)
        editor.nameless_rows()[0].field.setText("Roar")
        editor.nameless_rows()[0].give()
        assert wait(lambda: [(view.name, view.amount) for view in shown[-1]] == [("Roar", "60%")])
    finally:
        worker.stop()
        worker.join(5)
