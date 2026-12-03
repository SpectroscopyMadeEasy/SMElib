"""UpdateLineList checks all replacements before it changes any line. It used to stop at
the first bad one with the earlier lines already replaced, and to accept wavelengths out
of order, with which the adaptive wavelength grid can drop other lines."""

from os.path import dirname, join

import numpy as np
import pytest

from pymodule.smelib import SME_DLL, libfile as smelib_libfile
from test_call import get_abund, get_atmo, get_linelist

DATADIR = join(dirname(__file__), "../share/libsme/")
GRID = np.linspace(6430, 6450, 2001)
WAVES = [6434.0, 6438.0, 6442.0, 6446.0]
NLINES = len(WAVES)
UNSORTED = "not be sorted in wavelength"
OUT_OF_RANGE = "out of range"
OTHER_LINE = "with another line"


def _lines(waves, loggf=-0.5):
    """Ca I lines that differ only in wavelength."""
    linelist = get_linelist()
    atomic = np.tile(linelist["atomic"][0], (len(waves), 1))
    atomic[:, 2] = waves
    atomic[:, 4] = loggf
    return {"species": np.repeat(linelist["species"][:1], len(waves)), "atomic": atomic}


def _load(dll, lines):
    dll.SetLibraryPath(DATADIR)
    dll.InputLineList(lines)
    dll.InputModel(5770, 4.44, 0.7, get_atmo())
    dll.InputAbund(lambda *_, **__: get_abund())
    dll.SetVWscale(1.0)
    dll.SetH2broad(True)
    dll.Ionization(0)


def _synthesize(dll, adaptive=False, **kwargs):
    if not kwargs:
        dll.InputWaveRange(6430, 6450)
        dll.Opacity()
    _, wave, sint, cint = dll.Transf([1.0], wave=None if adaptive else GRID, **kwargs)
    return np.array(wave), sint[0] / cint[0]


def _update(dll, replacement, indices):
    dll.UpdateLineList(
        replacement["atomic"], replacement["species"].astype("S8"),
        np.array(indices, dtype=np.int16))


@pytest.fixture(scope="module")
def dll():
    return SME_DLL(smelib_libfile, DATADIR)


def _rejected(case):
    """A replacement of two lines in which the first is acceptable on its own and
    would change the spectrum, and the whole is not acceptable."""
    waves, indices, message = [6434.1, 6438.0], [0, 1], OTHER_LINE
    if case == "index -1":
        indices, message = [0, -1], OUT_OF_RANGE
    elif case == "index past the end":
        indices, message = [0, NLINES], OUT_OF_RANGE
    replacement = _lines(waves, loggf=0.5)
    if case == "other excitation":
        replacement["atomic"][1, 3] += 1.0
    elif case == "other species":
        replacement["species"] = np.array(["Ca 1", "Fe 1"])
    elif case == "past the next line":
        replacement, message = _lines([6434.1, 6443.0], loggf=0.5), UNSORTED
    elif case == "before the previous line":
        replacement, message = _lines([6434.1, 6433.0], loggf=0.5), UNSORTED
    return replacement, indices, message


@pytest.mark.parametrize("case", [
    "index -1", "index past the end", "other excitation", "other species",
    "past the next line", "before the previous line",
])
def test_a_rejected_update_changes_nothing(dll, case):
    _load(dll, _lines(WAVES))
    spectrum = _synthesize(dll)[1]
    linelist = dll.OutputLineList().copy()
    replacement, indices, message = _rejected(case)

    with pytest.raises(RuntimeError, match=message):
        _update(dll, replacement, indices)

    np.testing.assert_array_equal(dll.OutputLineList(), linelist)
    # The line data stay prepared, so they can be used again as they are
    np.testing.assert_array_equal(_synthesize(dll, keep_lineop=True)[1], spectrum)
    np.testing.assert_array_equal(_synthesize(dll)[1], spectrum)


@pytest.mark.parametrize("adaptive", [False, True])
@pytest.mark.parametrize("waves, indices", [
    # within the gaps to the neighbouring lines
    ([6435.0], [0]),
    # out of order after the first replacement, in order after both
    ([6439.0, 6440.0], [0, 1]),
    ([6436.0, 6435.0], [2, 1]),
    # equal wavelengths are in order, as for InputLineList
    ([6438.0], [0]),
    # of two replacements of one line the last one counts
    ([6447.0, 6435.0], [0, 0]),
], ids=["within gaps", "both up", "both down", "equal", "repeated index"])
def test_an_update_that_ends_in_order_matches_a_fresh_line_list(
        dll, waves, indices, adaptive):
    final = np.array(WAVES)
    for index, wave in zip(indices, waves):
        final[index] = wave
    assert np.all(np.diff(final) >= 0)
    _load(dll, _lines(final))
    expected_wave, expected = _synthesize(dll, adaptive)
    _load(dll, _lines(WAVES))
    _synthesize(dll, adaptive)

    _update(dll, _lines(waves), indices)

    wave, spectrum = _synthesize(dll, adaptive)
    np.testing.assert_array_equal(wave, expected_wave)
    np.testing.assert_array_equal(spectrum, expected)
