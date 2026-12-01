"""Per-line isotope state, binary32 profile storage and transfer preparation."""
import ctypes as ct
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from pymodule import _smelib
from pymodule.smelib import SME_DLL, libfile
from test_call import get_abund, get_atmo

ROOT = Path(__file__).resolve().parents[1]
DATA = str(ROOT / "share/libsme") + "/"
WAVES = np.array([6437.2, 6438.0, 6439.0, 6440.0])
GRID = np.linspace(6436., 6441., 501)
IDS = np.array([-1, 0, 1, -1], dtype=np.int32)
A = ([0.73, 0.02], [30., -15.], [27., 26.])
B = ([0.01, 0.92], [63., 17.], [26., 28.])
NDEPTH = len(get_atmo()["temp"])


def lines():
    atomic = np.array([
        [26, 1, WAVES[0], 2.5, -1., 7., -6., -7.5],
        [0, 1, WAVES[1], 0.5, -1., 7., -6., 239.249],
        [0, 1, WAVES[2], 0.5, -1., 7., -6., 239.249],
        [20, 1, WAVES[3], 2.5, -1., 7., -6., -7.5],
    ])
    return {"atomic": atomic, "species": np.array(["Fe 1", "CN 1", "CN 1", "Ca 1"], dtype="S8")}


def inputs(dll, linelist=None):
    dll.InputLineList(lines() if linelist is None else linelist)
    dll.InputModel(5770., 4.44, 0.7, get_atmo())
    dll.InputAbund(lambda *args, **kwargs: get_abund())
    dll.SetVWscale(1.)
    dll.SetH2broad(True)
    dll.Ionization(0)
    dll.InputWaveRange(GRID[0], GRID[-1])
    dll.Opacity()


def profile_cache(name):
    rows = (ct.POINTER(ct.c_float) * NDEPTH).in_dll(ct.CDLL(libfile), name)
    return np.stack([np.ctypeslib.as_array(row, shape=(len(IDS),)) for row in rows])


def snapshot(dll, keep=False):
    _, wave, intensity, continuum = dll.Transf([1.], wave=GRID, keep_lineop=keep, accrt=1e-4)
    arrays = [profile_cache(name) for name in ("LINEOP", "AVOIGT", "VVOIGT")]
    return tuple(arrays + [np.array(a, copy=True) for a in (wave, intensity, continuum, dll.GetLineRange())])


def identical(actual, expected):
    assert len(actual) == len(expected)
    for a, b in zip(actual, expected):
        assert a.dtype == b.dtype and a.shape == b.shape
        assert a.tobytes() == b.tobytes()


@pytest.fixture
def dll():
    dll = SME_DLL(libfile, DATA)
    inputs(dll)
    return dll


def install(dll, table, ids=IDS):
    dll.SetIsotopologues(len(IDS), ids, len(table[0]), *table)


def native_call(name, *args):
    func = getattr(ct.CDLL(libfile), name)
    func.argtypes = (ct.c_int, ct.POINTER(ct.c_void_p))
    func.restype = ct.c_char_p
    pointers = [arg.ctypes.data if isinstance(arg, np.ndarray) else
                ct.addressof(arg) if arg is not None else None for arg in args]
    return func(len(args), (ct.c_void_p * len(args))(*pointers))


def test_off_unlabelled_and_clear_are_bit_identical(dll):
    baseline = snapshot(dll)
    old_state = dll.GetIsotopologueState()
    assert old_state[:3] == (False, 4, 0)
    for ids in (None, np.full(4, -1)):
        install(dll, A, ids)
        assert dll.GetIsotopologueState()[:3] == (True, 4, 2)
        identical(snapshot(dll), baseline)
        assert dll.GetIsotopologueDiagnostic(1, 27)[0] == 1.
    install(dll, A)
    changed = snapshot(dll)
    assert np.any(changed[4] != baseline[4])
    for a, b in zip(changed[:3], baseline[:3]):
        assert a[:, [0, 3]].tobytes() == b[:, [0, 3]].tobytes()
    dll.SetIsotopologues(0, None, 0, None, None, None)
    identical(snapshot(dll), baseline)
    assert dll.GetIsotopologueState()[4] == old_state[4]


@pytest.mark.parametrize("equal_mass", [True, False], ids=["equal-mass", "isotope-mass"])
def test_layer_population_doppler_abo_and_stored_opacity(dll, equal_mass):
    snapshot(dll)
    line = 1
    native = ct.CDLL(libfile)
    species = ct.POINTER(ct.c_int).in_dll(native, "SPINDEX")[line]
    parent_mass = ct.POINTER(ct.c_float).in_dll(native, "MOLWEIGHT")[species]
    mass = parent_mass if equal_mass else 27.
    install(dll, ([0.73, 0.], [30., 1.e9], [mass, 28.]))
    op, damping, inverse_width = snapshot(dll)[:3]
    # Zero scale is an absent isotopologue even when the exponential overflows.
    assert np.all(op[:, 2] == 0.)
    assert dll.GetIsotopologueDiagnostic(2, 27)[0] == 0.
    assert np.isnan(dll.GetIsotopologueDiagnostic(0, 27)[3:]).all()

    rows = ct.POINTER(ct.POINTER(ct.c_float)).in_dll(native, "FRACT")
    parent = np.array([rows[i][species] for i in range(NDEPTH)])

    def layers(name, dtype):
        return np.array((dtype * NDEPTH).in_dll(native, name), dtype=np.float64)

    t = layers("T", ct.c_double)
    wave = WAVES[line]
    c = 2.99792458e18
    p = 0.73 * np.exp(30. / t)
    dopl = np.sqrt((1.66355e24 * t / mass + 1.e26 * 0.7**2) / c**2)
    velocity = np.sqrt(8. * 1.380658e-23 * t / (np.pi * 1.660540e-27) *
                       (1. / 1.008 + 1. / mass))
    values = np.array([dll.GetIsotopologueDiagnostic(line, i) for i in range(NDEPTH)]).T
    np.testing.assert_allclose(values[0], p, rtol=1e-12, atol=0.)
    np.testing.assert_array_equal(values[1], mass)
    np.testing.assert_allclose(values[2], dopl, rtol=1e-10, atol=0.)
    np.testing.assert_array_equal(values[3], mass)
    np.testing.assert_allclose(values[4], velocity, rtol=1e-10, atol=0.)
    np.testing.assert_array_max_ulp(inverse_width[:, line], (1. / (wave*dopl)).astype("f4"), 2)

    gf = dll.OutputLineList()[line, 1]
    stim = -np.expm1(-c * 6.6256e-27 / (wave * 1.38054e-16 * t))
    integrated = (parent * p * np.exp(-0.5/(8.6171e-5*t)) * (4.9946686e-21 * gf)
                  * stim / layers("RHO", ct.c_double))
    width = values[2] / wave
    np.testing.assert_array_max_ulp(op[:, line], (integrated / width).astype("f4"), 2)
    np.testing.assert_array_max_ulp((op[:, line].astype(float)*width).astype("f4"),
                                    integrated.astype("f4"), 2)
    # Check actual ABO damping storage too, independently of the diagnostic.
    alpha = 239.249 - 239
    gx = 1. - alpha / 2.
    gamma = np.polynomial.polynomial.polyval(gx, [1., -.5748646, .9512363,
                                                   -.6998588, .4245549, -.1010678])
    perturbers = (layers("H1FRACT", ct.c_float) + 0.413*layers("HE1FRACT", ct.c_float)
                  + 0.876*layers("H2molFRACT", ct.c_float))
    gvw = ((4./np.pi)**(alpha/2.) * gamma * 1.e4 * 239 * (5.29177249e-11)**2 *
           (velocity/1.e4)**(1.-alpha) * perturbers * 2.e6)
    total = 1.e7 + 1.e-6*(t/10000.)**(1./6.)*layers("XNE", ct.c_double) + gvw
    np.testing.assert_array_max_ulp(damping[:, line], (total/(width*c*4*np.pi)).astype("f4"), 2)


@pytest.mark.parametrize("table_only", [False, True], ids=["full", "table-only"])
def test_a_to_b_to_a_matches_cold(dll, table_only, tmp_path):
    path = tmp_path / "cold-B.npz"
    program = """
import sys
sys.path.insert(0, "test")
from test_isotopologues import *
verify_library()
dll = SME_DLL(libfile, DATA)
inputs(dll)
install(dll, B)
np.savez(sys.argv[1], *snapshot(dll))
"""
    subprocess.run([sys.executable, "-c", program, str(path)], cwd=ROOT, check=True)
    install(dll, A)
    a = snapshot(dll)
    install(dll, B, None if table_only else IDS)
    b = snapshot(dll)
    with np.load(path) as cold:
        identical(b, list(cold.values()))
    assert np.any(b[4] != a[4])
    install(dll, A, None if table_only else IDS)
    identical(snapshot(dll), a)


def verify_library():
    path = Path(libfile).resolve(strict=True)
    assert path.parent == ROOT / ("bin" if os.name == "nt" else "lib")
    if os.name != "nt":
        linked = ct.CDLL(_smelib.__file__).InputLineList
        staged = ct.CDLL(str(path)).InputLineList
        assert ct.cast(linked, ct.c_void_p).value == ct.cast(staged, ct.c_void_p).value
    print(f"Loaded SMElib {path}", flush=True)


@pytest.fixture(scope="module", autouse=True)
def local_library():
    verify_library()


@pytest.mark.parametrize("ids,nlines,table", [
    pytest.param([-1, -2, 0, -1], 4, A, id="negative-id"),
    pytest.param([-1, 0, 2, -1], 4, A, id="out-of-table"),
    pytest.param(IDS, 4, (A[0], [np.nan, 0.], A[2]), id="NaN-B"),
    pytest.param(IDS, 4, ([-1., 0.], A[1], A[2]), id="negative-scale"),
    pytest.param(IDS, 4, ([np.inf, 0.], A[1], A[2]), id="infinite-scale"),
    pytest.param(IDS, 4, (A[0], A[1], [0., 27.]), id="zero-mass"),
    pytest.param(IDS, 4, (A[0], A[1], [27., -1.]), id="negative-mass"),
    pytest.param(IDS, 4, (A[0], A[1], [27., np.nan]), id="NaN-mass"),
    pytest.param(IDS[:3], 3, A, id="wrong-nlines"),
    pytest.param([], 0, A, id="zero-nlines-nonempty-table"),
    pytest.param(None, 4, ([1.], [0.], [26.]), id="stored-id-out-of-table"),
])
def test_rejection_preserves_prepared_state(dll, ids, nlines, table):
    install(dll, A)
    a = snapshot(dll)
    state = dll.GetIsotopologueState()
    with pytest.raises(RuntimeError, match="SetIsotopologues"):
        dll.SetIsotopologues(nlines, ids, len(table[0]), *table)
    assert dll.GetIsotopologueState() == state
    identical(snapshot(dll, keep=True), a)
    identical(snapshot(dll), a)


def test_binding_sizes_and_native_nulls_are_atomic(dll):
    install(dll, A)
    state = dll.GetIsotopologueState()
    for ids in ([0., 0., 0., 0.], [2**32, 0, 0, 0], [[0, 0], [0, 0]], [0]):
        with pytest.raises(ValueError):
            install(dll, A, ids)
    with pytest.raises(ValueError):
        install(dll, (A[0], [0.], A[2]))
    assert native_call("SetIsotopologues", ct.c_int(4), None, ct.c_int(2), None, None, None)
    assert native_call("SetIsotopologues", ct.c_int(4), None, ct.c_int(-1), None, None, None)
    assert dll.GetIsotopologueState() == state


def test_swapped_ids_copies_update_and_reload(dll):
    ids = IDS.copy()
    table = [np.array(col) for col in A]
    install(dll, table, ids)
    original_state = dll.GetIsotopologueState()
    ids[:] = -1
    for col in table:
        col[:] = 1.
    assert dll.GetIsotopologueState() == original_state
    before = snapshot(dll)
    original_gf = dll.OutputLineList().copy()
    swapped = IDS[[0, 2, 1, 3]]
    install(dll, A, swapped)
    assert dll.GetIsotopologueState()[3] == original_state[3]+1
    assert dll.GetIsotopologueState()[4] != original_state[4]
    after = snapshot(dll)
    np.testing.assert_array_equal(dll.OutputLineList(), original_gf)
    assert np.all(after[0][:, 1] < before[0][:, 1])
    assert np.all(after[0][:, 2] > before[0][:, 2])
    for line in (1, 2):
        i = np.argmin(abs(GRID-WAVES[line]))
        assert (after[4][0, i] > before[4][0, i]) == (line == 1)
    state = dll.GetIsotopologueState()
    new = lines()
    new["atomic"][1, 4] += 0.5
    _smelib.UpdateLineList(new["species"][1:2], new["atomic"][1:2].T.copy(),
                           np.array([1], dtype=np.int32))
    assert dll.GetIsotopologueState() == state
    updated = snapshot(dll)
    assert np.all(updated[0][:, 1] > after[0][:, 1])
    inputs(dll, new)
    assert dll.GetIsotopologueState()[:3] == (False, 4, 0)
    install(dll, A, swapped)
    identical(snapshot(dll), updated)
    with pytest.raises(RuntimeError, match="No line list"):
        dll.InputLineList({"species": np.empty(0, dtype="S8"), "atomic": np.empty((0, 8))})
    assert dll.GetIsotopologueState()[:3] == (False, 0, 0)


def set_mode(mode):
    assert not native_call("SetLineInfoMode", ct.c_int(mode))


def set_mask(strong):
    assert not native_call("InputLinePrecomputedInfo", ct.c_int(4), WAVES-1., WAVES+1.,
                           np.array(strong, dtype=np.uint8), np.ones(4))


def test_previously_skipped_line_is_recomputed(dll):
    install(dll, A)
    set_mode(1)
    try:
        set_mask([1, 0, 1, 1])
        masked = snapshot(dll)
        assert np.all(masked[0][:, 1] == 0.)
        with pytest.raises(RuntimeError, match="excluded"):
            dll.GetIsotopologueDiagnostic(1, 0)
        install(dll, B, None)
        np.testing.assert_array_equal(dll.GetLineRange(), np.column_stack((WAVES, WAVES)))
        with pytest.raises(RuntimeError, match="not prepared"):
            dll.GetIsotopologueDiagnostic(1, 0)
        with pytest.raises(Exception, match="not prepared"):
            snapshot(dll, keep=True)
        restored = snapshot(dll)
        assert np.all(restored[0][:, 1] > 0.)
    finally:
        set_mode(0)
    inputs(dll)
    install(dll, B)
    identical(snapshot(dll), restored)


def prepare_almax():
    assert not native_call("ALMAXRange", np.zeros(4), np.zeros((4, 2)),
                           ct.c_int(4), ct.c_double(1.e-4))


def test_almax_handoff_is_invalidated_even_with_reinstalled_mask(dll):
    set_mode(2)
    try:
        install(dll, A)
        prepare_almax()
        set_mask([1]*4)
        a = snapshot(dll)  # unchanged ALMAX + strict precomputed: consumes reuse
        prepare_almax()
        install(dll, B, None)
        np.testing.assert_array_equal(dll.GetLineRange(), np.column_stack((WAVES, WAVES)))
        with pytest.raises(Exception, match="precomputed line info missing"):
            snapshot(dll)
        # Rearm the actual hand-off then change tables with no intervening reader.
        prepare_almax()
        install(dll, A, None)
        set_mask([1]*4)
        identical(snapshot(dll), a)
        prepare_almax()
        install(dll, B, None)
        set_mask([1]*4)
        b = snapshot(dll)
        assert np.any(b[4] != a[4])
        inputs(dll)
        install(dll, B)
        set_mask([1]*4)
        identical(snapshot(dll), b)
    finally:
        set_mode(0)


def test_single_layer_lte_and_diagnostic_bounds(dll):
    atmo = get_atmo()
    for key in (atmo["depth"], "temp", "xne", "xna", "rho"):
        atmo[key] = atmo[key][27:28]
    dll.InputModel(5770., 4.44, 0.7, atmo)
    dll.Ionization(0)
    dll.Opacity()
    # A one-layer model suffices for opacity. No transfer integration is needed.
    install(dll, A)
    prepare_almax()
    p, mass, dopl, abo_mass, vbar = dll.GetIsotopologueDiagnostic(1, 0)
    t = atmo["temp"][0]
    assert p == pytest.approx(.73 * np.exp(30./t), rel=1e-12)
    assert mass == abo_mass == 27.
    assert dopl == pytest.approx(np.sqrt((1.66355e24*t/27.+1.e26*.7**2))/2.99792458e18,
                                 rel=1e-10, abs=0.)
    assert vbar == pytest.approx(np.sqrt(8*1.380658e-23*t/(np.pi*1.660540e-27) *
                                         (1/1.008+1/27.)), rel=1e-10)
    for line, layer in [(4, 0), (1, 1)]:
        with pytest.raises(RuntimeError, match="outside range"):
            dll.GetIsotopologueDiagnostic(line, layer)


def test_replacement_mask_and_full_preparation_diagnostic(dll):
    set_mode(2)
    try:
        install(dll, A)
        set_mask([1, 0, 1, 1])
        snapshot(dll)
        set_mask([1]*4)
        with pytest.raises(RuntimeError, match="mask has been replaced"):
            dll.GetIsotopologueDiagnostic(1, 27)
        prepare_almax()
        assert dll.GetIsotopologueDiagnostic(1, 27)[1] == 27.
    finally:
        set_mode(0)


def test_line_40001_and_reload_failure(dll):
    count = 40001
    linelist = lines()
    linelist = {k: np.repeat(v[1:2], count, axis=0) for k, v in linelist.items()}
    linelist["atomic"][:, 2] += np.arange(count)*.001
    linelist["species"][20000] = b"Fe 3"
    dll.InputLineList(linelist)
    ids = np.full(count, -1, dtype=np.int32)
    ids[-1] = 1
    dll.SetIsotopologues(count, ids, 2, *A)
    # Independently serialize native int IDs and the three doubles of each row.
    data = ids.tobytes() + np.array(A, dtype=np.float64).T.tobytes()
    checksum = 14695981039346656037
    for byte in data:
        checksum = (checksum ^ byte) * 1099511628211 % (1 << 64)
    enabled, nlines, nk, _, actual = dll.GetIsotopologueState()
    assert (enabled, nlines, nk, actual) == (True, count, 2, checksum)
    with pytest.raises(RuntimeError, match="outside table"):
        dll.SetIsotopologues(count, None, 1, [1.], [0.], [27.])
    linelist["atomic"][-1, 2] = 1.
    with pytest.raises(RuntimeError, match="not sorted"):
        dll.InputLineList(linelist)
    assert dll.GetIsotopologueState()[:3] == (False, 0, 0)
