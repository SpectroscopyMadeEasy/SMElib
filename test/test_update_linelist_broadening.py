"""gamvw can be a log damping constant (< 0), a packed ABO value (> 10) or 0 (Unsold).
UpdateLineList must treat a line as InputLineList does when an update switches between
these. It used to keep the van der Waals form of the line it replaced."""

from os.path import dirname, join

import numpy as np
import pytest

from pymodule.smelib import SME_DLL, libfile as smelib_libfile
from test_call import get_abund, get_atmo, get_linelist

DATADIR = join(dirname(__file__), "../share/libsme/")
GRID = np.linspace(6436, 6442, 601)
GAMVW = {"log": -7.569, "ABO": 1000.280, "Unsold": 0.0}


def _lines(gamvw):
    """One Ca I line at 6439 A with the given van der Waals parameter."""
    linelist = get_linelist()
    atomic = linelist["atomic"][:1].copy()
    atomic[0, 7] = gamvw
    return {"species": linelist["species"][:1], "atomic": atomic}


def _load(dll, gamvw):
    dll.SetLibraryPath(DATADIR)
    dll.InputLineList(_lines(gamvw))
    dll.InputModel(5770, 4.44, 0.7, get_atmo())
    dll.InputAbund(lambda *_, **__: get_abund())
    dll.SetVWscale(1.0)
    dll.SetH2broad(True)
    dll.Ionization(0)


def _synthesize(dll):
    dll.InputWaveRange(6436, 6442)
    dll.Opacity()
    _, _, sint, cint = dll.Transf([1.0], wave=GRID)
    return sint[0] / cint[0]


@pytest.fixture(scope="module")
def dll():
    return SME_DLL(smelib_libfile, DATADIR)


@pytest.fixture(scope="module")
def fresh(dll):
    """Spectrum for each form, from a line list loaded with InputLineList."""
    spectra = {}
    for form, gamvw in GAMVW.items():
        _load(dll, gamvw)
        spectra[form] = _synthesize(dll)
    return spectra


def test_the_three_forms_give_different_spectra(fresh):
    """Otherwise the comparison below could not tell them apart."""
    for first, second in (("log", "ABO"), ("log", "Unsold"), ("ABO", "Unsold")):
        assert np.max(np.abs(fresh[first] - fresh[second])) > 1e-3


@pytest.mark.parametrize("synthesize_first", [True, False])
@pytest.mark.parametrize("new", list(GAMVW))
@pytest.mark.parametrize("old", list(GAMVW))
def test_update_matches_a_fresh_line_list(dll, fresh, old, new, synthesize_first):
    _load(dll, GAMVW[old])
    if synthesize_first:
        _synthesize(dll)
    lines = _lines(GAMVW[new])

    dll.UpdateLineList(
        lines["atomic"], lines["species"].astype("S8"), np.array([0], dtype=np.int16))

    np.testing.assert_array_equal(_synthesize(dll), fresh[new])
