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


@pytest.fixture(autouse=True)
def _collect_qt_garbage(request):
    """Coleta o lixo ao fim de cada teste com Qt, num ponto conhecido.

    Sem isso, wrappers de widgets de um teste eram coletados no meio de outro
    (até numa thread de rede) e o processo caía sem dizer qual teste deixou o lixo.
    """
    yield
    if "qapp" in request.fixturenames:
        from PySide6.QtCore import QCoreApplication, QEvent

        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        gc.collect()
