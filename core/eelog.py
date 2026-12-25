"""Leitura do EE.log: somente leitura, sem escrita e sem manter lock.

O arquivo é aberto, lido e fechado a cada consulta, com compartilhamento total
(leitura, escrita e exclusão) para nunca atrapalhar o jogo. A leitura começa do
fim do arquivo. Só com o jogo já aberto o final do log é lido uma vez para trás,
para achar a missão em andamento.

As regex que identificam a missão e a volta para a nave vêm da config; os
valores padrão foram calibrados com um EE.log real (build 2026.10.28).
"""

from __future__ import annotations

import os
import re
import sys
import threading
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import BinaryIO

MISSION_GROUP = "mission"
NO_MISSION = ""  # evento "saiu da missão"
MAX_READ_BYTES = 4 * 1024 * 1024
LOOK_BACK_BYTES = (1 << 20, 4 << 20, 16 << 20)  # quanto do final do log procurar, por tentativa


def default_log_path() -> Path | None:
    """%LocalAppData%\\Warframe\\EE.log, ou None fora do Windows."""
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "Warframe" / "EE.log" if base else None


def open_shared_readonly(path: Path) -> BinaryIO:
    """Abre para leitura sem bloquear ninguém.

    No Windows, o open() comum não concede FILE_SHARE_DELETE, o que impediria o
    jogo de apagar ou renomear o log enquanto lemos. Aqui o arquivo é aberto
    com leitura, escrita e exclusão compartilhadas.
    """
    if sys.platform != "win32":
        return open(path, "rb")

    import ctypes
    import msvcrt
    from ctypes import wintypes

    generic_read = 0x80000000
    share_all = 0x1 | 0x2 | 0x4  # FILE_SHARE_READ | WRITE | DELETE
    open_existing = 3
    attribute_normal = 0x80

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    handle = kernel32.CreateFileW(
        str(path), generic_read, share_all, None, open_existing, attribute_normal, None
    )
    if handle is None or handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        kernel32.CloseHandle(wintypes.HANDLE(handle))
        raise
    return os.fdopen(fd, "rb")


class LogStatus(Enum):
    """Situação do arquivo na última consulta."""

    OK = "ok"
    MISSING = "EE.log não encontrado"
    EMPTY = "EE.log vazio"


class EELogTail:
    """Devolve as linhas novas do EE.log a cada chamada, como um `tail -f`.

    - Arquivo já existente na primeira consulta: começa do fim.
    - Arquivo ausente: status MISSING; quando aparecer, é lido do início
      (é um log novo, criado depois do overlay).
    - Arquivo menor que a posição guardada (rotacionado ou recriado pelo
      jogo): volta a ler do início.
    - Linha ainda incompleta no fim: fica para a próxima consulta.
    """

    def __init__(
        self,
        path: Path,
        opener: Callable[[Path], BinaryIO] = open_shared_readonly,
        max_read_bytes: int = MAX_READ_BYTES,
    ) -> None:
        self.path = path
        self.status = LogStatus.MISSING
        self._opener = opener
        self._max_read = max_read_bytes
        self._offset: int | None = None  # None = ainda não vimos o arquivo
        self._seen_missing = False
        self.restarted = False  # a última consulta achou um log novo (o jogo foi reaberto)

    def read_back(self, enough: Callable[[list[str]], bool]) -> list[str]:
        """Linhas do final do log, até `enough(linhas)` aceitar ou o limite de busca.

        A próxima consulta continua de onde esta parou. Nunca levanta OSError.
        """
        lines: list[str] = []
        try:
            with self._opener(self.path) as handle:
                size = os.fstat(handle.fileno()).st_size
                for back in LOOK_BACK_BYTES:
                    start = max(0, size - back)
                    handle.seek(start)
                    chunk = handle.read(size - start)
                    first = chunk.find(b"\n") + 1 if start else 0  # a primeira pode vir cortada
                    end = chunk.rfind(b"\n") + 1
                    lines = _decode(chunk[first : end - 1]) if end > first else []
                    self._offset = start + end if end else size
                    if not start or enough(lines):
                        break
        except OSError:
            return []
        return lines

    def read_new_lines(self) -> list[str]:
        """Linhas completas adicionadas desde a última chamada. Nunca levanta OSError."""
        try:
            with self._opener(self.path) as handle:
                size = os.fstat(handle.fileno()).st_size
                start = self._start_offset(size)
                if size == 0:
                    self.status = LogStatus.EMPTY
                    self._offset = 0
                    return []
                self.status = LogStatus.OK
                if start >= size:
                    self._offset = size
                    return []
                handle.seek(start)
                chunk = handle.read(min(size - start, self._max_read))
        except OSError:
            self.status = LogStatus.MISSING
            self._seen_missing = True
            self._offset = None
            return []

        end = chunk.rfind(b"\n")
        if end < 0:
            # Sem linha completa. Só descarta se o bloco estourou o limite,
            # para não ficar preso em uma linha gigante.
            self._offset = start + len(chunk) if len(chunk) >= self._max_read else start
            return []
        self._offset = start + end + 1
        return _decode(chunk[:end])

    def _start_offset(self, size: int) -> int:
        self.restarted = False
        if self._offset is None:
            self.restarted = self._seen_missing
            return 0 if self._seen_missing else size
        if size < self._offset:
            self.restarted = True
            return 0  # rotacionado, truncado ou recriado
        return self._offset


def _decode(data: bytes) -> list[str]:
    return [line.rstrip("\r") for line in data.decode("utf-8", errors="replace").split("\n")]


class MissionMatcher:
    """Extrai a missão atual das linhas do log com as regex da config.

    pattern: precisa ter o grupo nomeado `mission`. Sem ela (None), o matcher
        fica "não calibrado" e nunca encontra nada.
    end_pattern: opcional; linha que indica que o jogador saiu da missão.
    """

    def __init__(self, pattern: str | None, end_pattern: str | None = None) -> None:
        self._regex = compile_mission_pattern(pattern) if pattern else None
        self._end = compile_pattern(end_pattern) if end_pattern else None

    @property
    def calibrated(self) -> bool:
        return self._regex is not None

    def find(self, lines: list[str]) -> str | None:
        """Último evento nas linhas: nome da missão, NO_MISSION ("") se o
        jogador saiu dela, ou None se nada aconteceu."""
        if self._regex is None:
            return None
        for line in reversed(lines):
            match = self._regex.search(line)
            if match and match.group(MISSION_GROUP):
                return match.group(MISSION_GROUP).strip()
            if self._end is not None and self._end.search(line):
                return NO_MISSION
        return None


class ToggleMatcher:
    """Estado liga/desliga a partir de duas regex (ex.: entrou/saiu de combate).

    Sem uma das regex, nunca encontra nada.
    """

    def __init__(self, on_pattern: str | None, off_pattern: str | None) -> None:
        self._on = compile_pattern(on_pattern) if on_pattern else None
        self._off = compile_pattern(off_pattern) if off_pattern else None

    @property
    def calibrated(self) -> bool:
        return self._on is not None and self._off is not None

    def find(self, lines: list[str]) -> bool | None:
        """Último evento nas linhas: True (ligou), False (desligou) ou None."""
        if not self.calibrated:
            return None
        for line in reversed(lines):
            if self._on.search(line):
                return True
            if self._off.search(line):
                return False
        return None


def compile_pattern(pattern: str) -> re.Pattern[str]:
    try:
        return re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"regex do EE.log inválida: {exc}") from exc


def compile_mission_pattern(pattern: str) -> re.Pattern[str]:
    """Compila a regex da missão e exige o grupo nomeado `mission`."""
    regex = compile_pattern(pattern)
    if MISSION_GROUP not in regex.groupindex:
        raise ValueError("a regex da missão precisa do grupo nomeado (?P<mission>...)")
    return regex


class MissionWatcher(threading.Thread):
    """Acompanha o EE.log em uma thread própria.

    toggles: pares (ToggleMatcher, callback) para estados liga/desliga, como a
    tela de recompensa de relíquia e o combate; o callback recebe True/False
    sempre que o estado muda.

    on_mission(nome) é chamado quando a regex encontra uma missão nova, e com
    "" quando o jogador sai da missão; on_status(status) quando a situação do arquivo muda. Ambos rodam NA
    THREAD DO WATCHER: para a interface, emita sinais Qt.

    game_open: o jogo já está aberto? Se estiver ao começar, a missão em andamento é
    procurada no que já foi escrito. Com o jogo fechado, o log é da sessão passada.
    """

    def __init__(
        self,
        tail: EELogTail,
        matcher: MissionMatcher,
        on_mission: Callable[[str], None],
        on_status: Callable[[LogStatus], None],
        interval_seconds: float = 0.5,
        toggles: tuple[tuple[ToggleMatcher, Callable[[bool], None]], ...] = (),
        game_open: Callable[[], bool] = lambda: False,
    ) -> None:
        super().__init__(name="wf-overlay-eelog", daemon=True)
        self._game_open = game_open
        self._tail = tail
        self._matcher = matcher
        self._on_mission = on_mission
        self._on_status = on_status
        self._interval = interval_seconds
        self._stop_event = threading.Event()
        self._last_status: LogStatus | None = None
        self._last_mission: str | None = None
        self._toggles = toggles
        self._toggle_state: list[bool | None] = [None] * len(toggles)

    @property
    def status(self) -> LogStatus | None:
        """Situação do arquivo; None = ainda não consultado."""
        return self._last_status

    @property
    def mission(self) -> str | None:
        """Missão em andamento, "" fora de missão, None se o log ainda não disse."""
        return self._last_mission

    def stop(self) -> None:
        self._stop_event.set()

    def resume(self) -> None:
        """Procura no log já escrito a missão em andamento e o que mudou desde o começo dela."""
        lines = self._tail.read_back(lambda found: self._matcher.find(found) is not None)
        for index in range(len(lines) - 1, -1, -1):
            if self._matcher.find([lines[index]]) is not None:
                self._report(lines[index:])
                return

    def poll(self) -> None:
        """Uma consulta ao log (usada pelo laço e pelos testes)."""
        lines = self._tail.read_new_lines()
        if self._tail.status != self._last_status:
            self._last_status = self._tail.status
            self._on_status(self._tail.status)
        if self._last_mission and self._tail.restarted:  # o jogo foi reaberto: a missão ficou para trás
            self._last_mission = NO_MISSION
            self._toggle_state = [None] * len(self._toggles)
            self._on_mission(NO_MISSION)
        self._report(lines)

    def _report(self, lines: list[str]) -> None:
        mission = self._matcher.find(lines)
        if mission is not None and mission != self._last_mission:
            self._last_mission = mission
            self._on_mission(mission)
        for i, (matcher, callback) in enumerate(self._toggles):
            state = matcher.find(lines)
            if state is not None and state != self._toggle_state[i]:
                self._toggle_state[i] = state
                callback(state)

    def run(self) -> None:
        if self._game_open():
            self.resume()
        while not self._stop_event.is_set():
            self.poll()
            self._stop_event.wait(self._interval)
