"""UpdateLineList takes the number of lines and their indices as 16-bit integers, so it
cannot reach line 32768 or later. UpdateLineList32 takes them as 32-bit."""

import ctypes

import numpy as np
import pytest

from pymodule import _smelib
from pymodule.smelib import SME_DLL, libfile as smelib_libfile

NLINES = 70000
GF, NEW_GFLOG = 1, -2.0  # column of OutputLineList, which returns gf and not log(gf)


def _lines():
    """Lines that differ only in wavelength, so the library's check of species and
    excitation potential cannot tell them apart."""
    atomic = np.tile([26.0, 1.0, 0.0, 0.9582, -1.0, 7.19, -6.22, 239.249], (NLINES, 1))
    atomic[:, 2] = 5000 + np.arange(NLINES) * 1e-3
    return {"species": np.full(NLINES, "Fe 1", dtype="S8"), "atomic": atomic}


@pytest.fixture(scope="module")
def lines():
    return _lines()


@pytest.fixture
def loaded(lines):
    """The library with the lines loaded, and its line list."""
    dll = SME_DLL(smelib_libfile)
    dll.InputLineList(lines)
    return dll, dll.OutputLineList().copy()


def _replacement(lines, indices):
    atomic = lines["atomic"][indices].copy()
    atomic[:, 4] = NEW_GFLOG
    return atomic.T.copy(order="C"), lines["species"][indices].copy()


def _assert_replaced(dll, before, indices):
    after = dll.OutputLineList()
    expected = before.copy()
    expected[indices, GF] = 10**NEW_GFLOG
    np.testing.assert_allclose(after, expected, rtol=1e-12)
    assert np.array_equal(np.flatnonzero(np.any(after != before, axis=1)), indices)


@pytest.mark.parametrize(
    "indices",
    [
        [32767],
        [32768],
        [65536],
        [100, 65636],
        np.arange(32768),
        np.arange(NLINES),
    ],
    ids=["32767", "32768", "65536", "mixed", "32768 lines", "all lines"],
)
def test_32bit_update_reaches_every_line(lines, loaded, indices):
    dll, before = loaded
    indices = np.asarray(indices, dtype=np.int32)
    atomic, species = _replacement(lines, indices)

    _smelib.UpdateLineList(species, atomic, indices)

    _assert_replaced(dll, before, indices)


@pytest.mark.parametrize("index", [-1, NLINES, -65536])
def test_32bit_update_rejects_an_index_outside_the_line_list(lines, loaded, index):
    dll, before = loaded
    atomic, species = _replacement(lines, [0])

    with pytest.raises(RuntimeError, match="out of range"):
        _smelib.UpdateLineList(species, atomic, np.array([index], dtype=np.int32))

    np.testing.assert_array_equal(dll.OutputLineList(), before)


class _IDLString(ctypes.Structure):
    _fields_ = [("slen", ctypes.c_int), ("stype", ctypes.c_short), ("s", ctypes.c_char_p)]


def test_16bit_entry_still_takes_16bit_arguments(lines, loaded):
    """Existing callers pass 16-bit integers to UpdateLineList."""
    dll, before = loaded
    indices = np.array([100, 32767], dtype=np.int16)
    atomic, species = _replacement(lines, indices)
    # Names must be padded as when the lines were loaded: 8 bytes, NUL-filled.
    padded = [bytes(name).ljust(8, b"\0") for name in species]
    names = (_IDLString * 2)(*[_IDLString(8, 0, name) for name in padded])
    nlines = ctypes.c_short(len(indices))
    arguments = (ctypes.c_void_p * 4)(
        ctypes.addressof(nlines), ctypes.addressof(names),
        atomic.ctypes.data, indices.ctypes.data)
    function = ctypes.CDLL(smelib_libfile).UpdateLineList
    function.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    function.restype = ctypes.c_char_p

    message = function(4, arguments)

    assert not message, message
    _assert_replaced(dll, before, [100, 32767])
