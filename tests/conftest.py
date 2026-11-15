import gc
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    # Destrói as janelas dos testes enquanto o QApplication ainda existe. Sem
    # isso, o coletor do Python pode apagá-las depois dele na saída, e o
    # processo cai (bus error) mesmo com todos os testes passando.
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    app.processEvents()
    gc.collect()
    app.processEvents()
