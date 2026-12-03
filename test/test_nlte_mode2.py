"""Native contracts for line-inclusive scattering with fixed departure coefficients."""

import ctypes

import numpy as np
import pytest

from pymodule import _smelib
from pymodule.smelib import libfile
from test_call import get_atmo, get_linelist
from test_prepared_line_state import GRID, WAVE, dll


def _native(name, *args):
    function = getattr(ctypes.CDLL(libfile), name)
    function.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)]
    function.restype = ctypes.c_char_p
    arguments = (ctypes.c_void_p * len(args))(
        *(a.ctypes.data if isinstance(a, np.ndarray) else ctypes.addressof(a)
          for a in args)
    )
    message = function(len(args), arguments)
    if message:
        raise RuntimeError(message.decode())


def _almax(dll):
    nlines = len(get_linelist()["species"])
    _native("ALMAXRange", np.zeros(nlines), np.zeros((nlines, 2)),
            ctypes.c_int(nlines), ctypes.c_double(1e-4))


def _departures(dll, lower=1.0, upper=1.0):
    b = np.ones((len(get_atmo()["temp"]), 2))
    b[:, 1] = upper
    b[0, 0] = lower
    dll.InputDepartureCoefficients(b, 0)


def _precomputed_ranges(lo, hi):
    nlines = len(get_linelist()["species"])
    _native("SetLineInfoMode", ctypes.c_int(2))
    _native("InputLinePrecomputedInfo", ctypes.c_int(nlines),
            np.full(nlines, lo, dtype=float), np.full(nlines, hi, dtype=float),
            np.ones(nlines, dtype=np.uint8))


@pytest.fixture
def mode_two(dll):
    dll.SetContinuumScatteringSourceMode(2)
    yield dll
    dll.SetContinuumScatteringSourceMode(0)
    _native("SetLineInfoMode", ctypes.c_int(0))
    _native("SetAdaptiveTransferGridMode", ctypes.c_int(1))


ENTRY_POINTS = {
    "Transf": lambda dll: dll.Transf([1.0], wave=GRID),
    "ALMAXRange": _almax,
    "CentralDepth": lambda dll: dll.CentralDepth([1.0], 1e-4),
    "GetLineOpacity": lambda dll: dll.GetLineOpacity(WAVE),
    "Contribution_functions": lambda dll: _smelib.ContributionFunctions(
        np.array([1.0]), np.array([WAVE]), 2, 1),
}


@pytest.mark.parametrize("entry_point", ENTRY_POINTS)
@pytest.mark.parametrize("invalid", [-1.0, 0.0, np.inf, np.nan])
def test_invalid_departure_coefficient_reaches_caller(mode_two, entry_point, invalid):
    _departures(mode_two, lower=invalid)
    with pytest.raises(
        RuntimeError,
        match=r"lower departure coefficient at 6439.07500000 A, depth 0 .*"
              r"use continuum_scattering_mode = 0",
    ):
        ENTRY_POINTS[entry_point](mode_two)


@pytest.mark.parametrize("entry_point", ENTRY_POINTS)
def test_nonpositive_thermal_opacity_reaches_caller(mode_two, entry_point):
    dll = mode_two
    _departures(dll, upper=1e12)
    if entry_point in ("CentralDepth", "GetLineOpacity", "Contribution_functions"):
        # Prepare line data with the same coefficients using the legacy source.
        dll.SetContinuumScatteringSourceMode(0)
        _almax(dll)
        dll.SetContinuumScatteringSourceMode(2)
    with pytest.raises(
        RuntimeError, match=r"thermal opacity at .* A, depth .*continuum_scattering_mode = 0"
    ):
        ENTRY_POINTS[entry_point](dll)


@pytest.mark.parametrize("bad_coefficients", [True, False])
@pytest.mark.parametrize("grid_method", [0, 1], ids=["legacy", "batched"])
def test_adaptive_transfer_recovers_after_error(mode_two, bad_coefficients, grid_method):
    dll = mode_two
    # Supply ranges so Refine and the seed generation run without the prior
    # range search reporting the thermal-opacity error first.
    _native("SetAdaptiveTransferGridMode", ctypes.c_int(grid_method))
    _precomputed_ranges(GRID[0], GRID[-1])
    _departures(dll)
    expected = dll.Transf([1.0])
    if bad_coefficients:
        _departures(dll, lower=-1)
        quantity = "departure coefficient"
    else:
        _departures(dll, upper=1e12)
        quantity = "thermal opacity"
    with pytest.raises(RuntimeError, match=quantity):
        dll.Transf([1.0])
    _departures(dll)
    actual = dll.Transf([1.0])
    for left, right in zip(actual, expected):
        np.testing.assert_array_equal(left, right)


def test_emissivity_at_stimulated_emission_cancellation(mode_two):
    temperature = np.asarray(get_atmo()["temp"])
    upper = np.exp(1.43868e8 / WAVE / temperature)
    _precomputed_ranges(WAVE - 0.05, WAVE + 0.05)
    mode_two.InputDepartureCoefficients(np.column_stack((np.ones_like(upper), upper)), 0)
    _, _, line, continuum = mode_two.Transf([1.0], wave=np.array([WAVE]))
    assert np.isfinite(line).all() and np.isfinite(continuum).all()


def test_nonfinite_thermal_source_reaches_caller(mode_two):
    # Keep the line opacity positive and finite as stimulated emission
    # nearly cancels absorption. Use a very large emissivity to overflow B_eff.
    temperature = np.asarray(get_atmo()["temp"])
    depth = len(temperature) - 1
    upper = 1e308
    lower = upper / np.exp(1.43868e8 / WAVE / temperature[depth]) * (1 + 1e-12)
    b = np.ones((len(temperature), 2))
    b[depth] = lower, upper
    _precomputed_ranges(WAVE - 0.05, WAVE + 0.05)
    mode_two.InputDepartureCoefficients(b, 0)
    with pytest.raises(
        RuntimeError, match=rf"B_eff at .* A, depth {depth} .*continuum_scattering_mode = 0"
    ):
        mode_two.Transf([1.0], wave=np.array([WAVE]))


@pytest.mark.parametrize("mode", [0, 1, 2])
@pytest.mark.parametrize("reinput_lines", [False, True], ids=["model", "model_and_lines"])
def test_reinput_preserves_departures(mode_two, mode, reinput_lines):
    dll = mode_two
    dll.SetContinuumScatteringSourceMode(mode)
    _departures(dll, upper=0.8)
    coefficients = dll.GetDepartureCoefficients(0).copy()
    expected = dll.Transf([1.0], wave=GRID)
    if reinput_lines:
        dll.InputLineList(get_linelist())
    dll.InputModel(5770, 4.44, 0.7, get_atmo())
    np.testing.assert_array_equal(dll.GetNLTEflags(), [True, False])
    np.testing.assert_array_equal(dll.GetDepartureCoefficients(0), coefficients)
    dll.Ionization(0)
    dll.Opacity()
    for actual, reference in zip(dll.Transf([1.0], wave=GRID), expected):
        np.testing.assert_array_equal(actual, reference)


def test_reinput_with_same_shape_keeps_invalid_coefficient(mode_two):
    dll = mode_two
    _departures(dll, lower=-1)
    dll.InputLineList(get_linelist())
    dll.InputModel(5770, 4.44, 0.7, get_atmo())
    dll.Ionization(0)
    dll.Opacity()
    with pytest.raises(RuntimeError, match="lower departure coefficient"):
        dll.Transf([1.0], wave=GRID)


def test_mode_two_requires_reload_when_any_allocated_depth_count_differs(mode_two):
    dll = mode_two
    model = get_atmo()
    depth_count = len(model["temp"])
    shorter = {**model}
    for key in ("RHOX", "temp", "xne", "xna", "rho"):
        shorter[key] = model[key][:-1]
    dll.InputModel(5770, 4.44, 0.7, shorter)
    dll.InputDepartureCoefficients(np.ones((depth_count - 1, 2)), 0)
    dll.InputDepartureCoefficients(np.ones((depth_count - 1, 2)), 1)
    dll.InputModel(5770, 4.44, 0.7, model)
    dll.Ionization(0)
    dll.Opacity()
    for line in (0, 1):
        with pytest.raises(RuntimeError, match="reload departure coefficients"):
            dll.Transf([1.0], wave=GRID)
        dll.InputDepartureCoefficients(np.ones((depth_count, 2)), line)
    assert np.isfinite(dll.Transf([1.0], wave=GRID)[2]).all()


def test_mode_two_rejects_line_count_mismatch_and_out_of_allocation_updates(mode_two):
    dll = mode_two
    lines = get_linelist()
    dll.InputLineList({key: value[:1] for key, value in lines.items()})
    _departures(dll)
    dll.InputLineList(lines)
    dll.InputModel(5770, 4.44, 0.7, get_atmo())
    dll.Ionization(0)
    dll.Opacity()
    np.testing.assert_array_equal(dll.GetNLTEflags(), [True, False])
    with pytest.raises(RuntimeError, match="non-existing transition"):
        dll.InputDepartureCoefficients(np.ones((len(get_atmo()["temp"]), 2)), 1)
    with pytest.raises(RuntimeError, match="reload departure coefficients"):
        dll.Transf([1.0], wave=GRID)
    dll.ResetDepartureCoefficients()
    _departures(dll)
    assert np.isfinite(dll.Transf([1.0], wave=GRID)[2]).all()
