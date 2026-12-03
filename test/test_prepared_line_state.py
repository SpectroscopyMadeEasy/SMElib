"""GetLineOpacity, CentralDepth, Contribution_functions and Transf(keep_lineop=True) read line
flags, ranges and strengths that only Transf and ALMAXRange fill. Without that, or after an input
changed, they used to return success with the lines missing or out of date. Now the last three
refuse, and GetLineOpacity, which also serves the continuum, returns NaN for the line opacity and
the total source function."""

import ctypes
from os.path import dirname, join

import numpy as np
import pytest

from pymodule import _smelib
from pymodule.smelib import SME_DLL, libfile as smelib_libfile
from test_call import get_abund, get_atmo, get_linelist

DATADIR = join(dirname(__file__), "../share/libsme/")
MESSAGE = "line opacities are not prepared"
GRID = np.linspace(6436, 6442, 101)
WAVE = get_linelist()["atomic"][0, 2]


def _abund(dll):
    dll.InputAbund(lambda *_, **__: get_abund())


def _model(dll):
    dll.InputModel(5770, 4.44, 0.7, get_atmo())


def _almax_range(dll):
    nlines = ctypes.c_int(len(get_linelist()["species"]))
    accrt = ctypes.c_double(1e-4)
    almax = np.zeros(nlines.value)
    ranges = np.zeros((nlines.value, 2))
    arguments = (ctypes.c_void_p * 4)(
        almax.ctypes.data, ranges.ctypes.data,
        ctypes.addressof(nlines), ctypes.addressof(accrt))
    function = ctypes.CDLL(smelib_libfile).ALMAXRange
    function.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    function.restype = ctypes.c_char_p
    message = function(4, arguments)
    assert not message, message


def _inputs(dll):
    dll.SetLibraryPath(DATADIR)
    dll.InputLineList(get_linelist())
    _model(dll)
    _abund(dll)
    dll.SetVWscale(1.0)
    dll.SetH2broad(True)
    dll.Ionization(0)
    dll.InputWaveRange(6436, 6442)
    dll.Opacity()


@pytest.fixture
def dll():
    lib = SME_DLL(smelib_libfile, DATADIR)
    _inputs(lib)
    yield lib
    lib.ResetDepartureCoefficients()
    lib.SetHydrogenProfileMode(1)
    lib.SetHydrogenOccupation(0)


READERS = {
    "CentralDepth": lambda dll: dll.CentralDepth([1.0], 1e-4),
    "Contribution_functions": lambda dll: _smelib.ContributionFunctions(
        np.array([1.0]), GRID, 400000, 1),
    "Transf with keep_lineop": lambda dll: dll.Transf([1.0], wave=GRID, keep_lineop=True),
}


def _line_opacity_outputs(dll):
    return [np.asarray(v).copy() for v in dll.GetLineOpacity(WAVE)]


def _assert_unprepared(dll):
    lop, cop, scr, tsf, csf = _line_opacity_outputs(dll)
    assert np.isnan(lop).all() and np.isnan(tsf).all()
    assert np.isfinite(cop).all() and np.isfinite(scr).all() and np.isfinite(csf).all()
    for read in READERS.values():
        with pytest.raises(Exception, match=MESSAGE):
            read(dll)


def _assert_prepared(dll):
    outputs = _line_opacity_outputs(dll)
    assert all(np.isfinite(v).all() for v in outputs)
    assert outputs[0].max() > 0
    for read in READERS.values():
        read(dll)


@pytest.mark.parametrize("reader", list(READERS))
def test_readers_refuse_before_preparation(dll, reader):
    with pytest.raises(Exception, match=MESSAGE) as error:
        READERS[reader](dll)
    assert reader in str(error.value)


def test_line_opacity_before_preparation_gives_only_the_continuum(dll):
    _assert_unprepared(dll)
    before = _line_opacity_outputs(dll)
    dll.Transf([1.0], wave=GRID)
    after = _line_opacity_outputs(dll)
    for index in (1, 2, 4):  # continuum opacity, scattering, continuum source function
        np.testing.assert_array_equal(before[index], after[index])


def test_transf_prepares_all_readers(dll):
    dll.Transf([1.0], wave=GRID)
    _assert_prepared(dll)


def test_almaxrange_prepares_all_readers(dll):
    _almax_range(dll)
    _assert_prepared(dll)


def test_early_calls_do_not_change_the_synthesis(dll):
    expected = dll.Transf([1.0], wave=GRID)[2].copy()
    _inputs(dll)
    _assert_unprepared(dll)
    np.testing.assert_array_equal(dll.Transf([1.0], wave=GRID)[2], expected)


CHANGES = {
    "InputLineList": lambda dll: dll.InputLineList(get_linelist()),
    "UpdateLineList": lambda dll: dll.UpdateLineList(
        get_linelist()["atomic"][:1], get_linelist()["species"][:1].astype("S8"),
        np.array([0], dtype=np.int16)),
    "InputModel": _model,
    "InputAbund": _abund,
    "Ionization": lambda dll: dll.Ionization(0),
    "InputDepartureCoefficients": lambda dll: dll.InputDepartureCoefficients(
        np.ones((len(get_atmo()["temp"]), 2)), 0),
    "SetVWscale": lambda dll: dll.SetVWscale(2.0),
    "SetH2broad": lambda dll: dll.SetH2broad(False),
    "SetHydrogenProfileMode": lambda dll: dll.SetHydrogenProfileMode(0),
    "SetHydrogenOccupation": lambda dll: dll.SetHydrogenOccupation(1),
}


def _redo_what_the_change_requires(dll, change):
    """Steps the library already asks for after some changes, short of preparing the lines."""
    if change == "InputLineList":
        _model(dll)  # the line arrays are allocated per model
    if change in ("InputLineList", "InputModel"):
        dll.Ionization(0)
    dll.Opacity()


@pytest.mark.parametrize("change", list(CHANGES))
def test_a_changed_input_requires_a_new_preparation(dll, change):
    dll.Transf([1.0], wave=GRID)
    CHANGES[change](dll)
    _redo_what_the_change_requires(dll, change)
    _assert_unprepared(dll)
    dll.Transf([1.0], wave=GRID)
    _assert_prepared(dll)


def test_reset_of_departure_coefficients_requires_a_new_preparation(dll):
    CHANGES["InputDepartureCoefficients"](dll)
    dll.Opacity()
    dll.Transf([1.0], wave=GRID)
    dll.ResetDepartureCoefficients()
    dll.Opacity()
    _assert_unprepared(dll)


def test_unchanged_settings_and_a_new_segment_keep_the_preparation(dll):
    """PySME sets these before every call, and shares one preparation between segments."""
    dll.Transf([1.0], wave=GRID)
    dll.SetVWscale(1.0)
    dll.SetH2broad(True)
    dll.SetHydrogenProfileMode(1)
    dll.SetHydrogenOccupation(0)
    dll.SetHydrogenTB09(0)
    dll.SetContinuumScatteringSourceMode(0)
    assert np.isfinite(_line_opacity_outputs(dll)[0]).all()
    dll.InputWaveRange(6437, 6441)
    dll.Opacity()
    dll.Transf([1.0], wave=np.linspace(6437, 6441, 51), keep_lineop=True)
    assert _line_opacity_outputs(dll)[0].max() > 0
    dll.CentralDepth([1.0], 1e-4)
